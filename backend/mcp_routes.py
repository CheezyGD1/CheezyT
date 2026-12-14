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
import httpx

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
    user = db.get(User, user_id) if user_id else None
    if not user or request.session.get("sv", 0) != user.session_version:
        request.session.clear()
        raise HTTPException(401, "Sign in again to use MCP connections.")
    if os.getenv("MCP_ENABLED", "false").lower() != "true":
        raise HTTPException(503, "MCP is disabled on this deployment until an outbound network security gateway is configured.")
    if os.getenv("MCP_EGRESS_GUARD", "false").lower() != "true":
        raise HTTPException(503, "MCP is locked until the outbound security gateway has been verified.")
    proxy = os.getenv("MCP_EGRESS_PROXY", "").strip()
    try:
        parsed_proxy = urlparse(proxy)
        proxy_port = parsed_proxy.port
    except ValueError:
        raise HTTPException(503, "MCP_EGRESS_PROXY is invalid.")
    if parsed_proxy.scheme != "https" or not parsed_proxy.hostname or parsed_proxy.username or parsed_proxy.password or proxy_port not in (None, 443) or parsed_proxy.path not in ("", "/") or parsed_proxy.query or parsed_proxy.fragment:
        raise HTTPException(503, "MCP_EGRESS_PROXY must be an HTTPS gateway URL on port 443 without embedded credentials.")
    if not os.getenv("MCP_EGRESS_PROXY_TOKEN", "").strip():
        raise HTTPException(503, "MCP_EGRESS_PROXY_TOKEN is required to authenticate to the outbound gateway.")
    return proxy

def checked_url(value):
    try:
        parsed = urlparse(value)
        port = parsed.port
    except ValueError:
        raise HTTPException(400, "Invalid MCP URL.")
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise HTTPException(400, "Use a public HTTPS MCP URL without embedded credentials.")
    if port not in (None, 443):
        raise HTTPException(400, "Only standard HTTPS port 443 is allowed for MCP servers.")
    if parsed.fragment:
        raise HTTPException(400, "MCP URLs must not contain fragments.")
    host = parsed.hostname.lower().rstrip(".")
    blocked_suffixes = (".localhost", ".local", ".internal", ".home.arpa", ".test", ".invalid", ".example")
    if host in {"localhost", "localhost.localdomain"} or host.endswith(blocked_suffixes):
        raise HTTPException(400, "Local/private MCP hosts are blocked.")
    try:
        addresses = [ipaddress.ip_address(host)]
    except ValueError:
        try:
            addresses = [ipaddress.ip_address(item[4][0]) for item in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)]
        except (OSError, ValueError):
            raise HTTPException(400, "MCP hostname could not be resolved.")
    if not addresses or any(not address.is_global for address in addresses):
        raise HTTPException(400, "MCP hostname must resolve only to public IP addresses.")
    return value

def make_http_client_factory(token, proxy_url):
    # The gateway resolves DNS and connects to the validated IP itself, preventing
    # a second DNS lookup from rebinding the destination. Proxy auth is separate
    # from the MCP server's bearer token.
    proxy_token = os.getenv("MCP_EGRESS_PROXY_TOKEN", "").strip()
    if not proxy_token:
        raise HTTPException(503, "Outbound gateway authentication is not configured.")
    proxy = httpx.Proxy(proxy_url, auth=("cheezyt", proxy_token))
    def factory(**kwargs):
        return httpx.AsyncClient(
            headers=kwargs.get("headers"),
            auth=kwargs.get("auth"),
            timeout=kwargs.get("timeout") or httpx.Timeout(30.0, read=60.0),
            proxy=proxy,
            follow_redirects=False,
            trust_env=False,
            limits=httpx.Limits(max_connections=10, max_keepalive_connections=5),
        )
    return factory

def auth_headers(token):
    if not token:
        return {}
    if "\r" in token or "\n" in token:
        raise HTTPException(400, "Invalid bearer token.")
    return {"Authorization": "Bearer " + token}

@router.post("/tools")
async def discover(body: ConnectBody, request: Request, db: Session = Depends(get_db)):
    proxy = authorize(request, db)
    try:
        async with streamablehttp_client(checked_url(body.url), headers=auth_headers(body.bearer_token), timeout=timedelta(seconds=20), sse_read_timeout=timedelta(seconds=30), httpx_client_factory=make_http_client_factory(body.bearer_token, proxy)) as (read, write, _):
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
    proxy = authorize(request, db)
    try:
        async with streamablehttp_client(checked_url(body.url), headers=auth_headers(body.bearer_token), timeout=timedelta(seconds=20), sse_read_timeout=timedelta(seconds=60), httpx_client_factory=make_http_client_factory(body.bearer_token, proxy)) as (read, write, _):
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
