from datetime import timedelta
from urllib.parse import urlparse
import ipaddress, socket, os
from fastapi import APIRouter, HTTPException, Request, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from backend.db import get_db, User
from backend.auth import csrf_check
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

router = APIRouter(prefix="/api/mcp", tags=["MCP"])

class ConnectBody(BaseModel):
    url: str = Field(min_length=8, max_length=2048)
    bearer_token: str | None = Field(default=None, max_length=4096)

class CallBody(ConnectBody):
    tool_name: str = Field(min_length=1, max_length=200)
    arguments: dict = Field(default_factory=dict)

def authorize(request: Request, db: Session, mutation: bool = True):
    if mutation:
        csrf_check(request)
    user_id = request.session.get("user_id")
    if not user_id or not db.get(User, user_id):
        raise HTTPException(401, "Sign in to use MCP connections.")
    if os.getenv("MCP_ENABLED", "false").lower() != "true":
        raise HTTPException(503, "MCP is disabled on this deployment until an outbound network security gateway is configured.")
    if os.getenv("MCP_EGRESS_GUARD", "false").lower() != "true":
        raise HTTPException(503, "MCP is locked until the host has network-level outbound protections against private-network access, DNS rebinding and redirects.")

def checked_url(value):
    parsed = urlparse(value)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise HTTPException(400, "Use a public HTTPS MCP URL without embedded credentials.")
    host = parsed.hostname.lower()
    if host == "localhost" or host.endswith(".local"):
        raise HTTPException(400, "Local/private MCP hosts are blocked.")
    try:
        if not ipaddress.ip_address(host).is_global:
            raise HTTPException(400, "Private IP addresses are blocked.")
    except ValueError:
        try:
            addresses = socket.getaddrinfo(host, parsed.port or 443, type=socket.SOCK_STREAM)
        except OSError:
            raise HTTPException(400, "MCP hostname could not be resolved.")
        if any(not ipaddress.ip_address(a[4][0]).is_global for a in addresses):
            raise HTTPException(400, "MCP hostname resolves to a private address.")
    return value

def auth_headers(token):
    if not token:
        return {}
    if "\\r" in token or "\\n" in token:
        raise HTTPException(400, "Invalid bearer token.")
    return {"Authorization": "Bearer " + token}

@router.post("/tools")
async def discover(body: ConnectBody, request: Request, db: Session = Depends(get_db)):
    authorize(request, db)
    try:
        async with streamablehttp_client(checked_url(body.url), headers=auth_headers(body.bearer_token), timeout=timedelta(seconds=20), sse_read_timeout=timedelta(seconds=30)) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                result = await session.list_tools()
                return {"tools": [{"name": t.name, "description": t.description or "", "inputSchema": t.inputSchema} for t in result.tools]}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(502, "MCP connection failed: " + type(exc).__name__) from exc

@router.post("/call")
async def call_tool(body: CallBody, request: Request, db: Session = Depends(get_db)):
    authorize(request, db)
    try:
        async with streamablehttp_client(checked_url(body.url), headers=auth_headers(body.bearer_token), timeout=timedelta(seconds=20), sse_read_timeout=timedelta(seconds=60)) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = await session.list_tools()
                if body.tool_name not in {t.name for t in tools.tools}:
                    raise HTTPException(404, "Tool is not available on this MCP server.")
                result = await session.call_tool(body.tool_name, arguments=body.arguments)
                output = [{"type": "text", "text": item.text[:12000]} if hasattr(item, "text") else {"type": type(item).__name__} for item in result.content]
                return {"isError": bool(result.isError), "content": output}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(502, "MCP tool call failed: " + type(exc).__name__) from exc
