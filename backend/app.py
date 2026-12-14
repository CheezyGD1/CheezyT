import os
import secrets
from pathlib import Path
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

from datetime import datetime, timezone
from uuid import uuid4
from fastapi import FastAPI, HTTPException, Depends, Request, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from starlette.middleware.sessions import SessionMiddleware
from openai import AsyncOpenAI
import io
from pypdf import PdfReader
from docx import Document
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select, desc
from sqlalchemy.orm import Session
from backend.db import get_db, User, Conversation, Message
from backend.auth import router as auth_router, csrf_check
from backend.mcp_routes import router as mcp_router
production = bool(os.getenv("RENDER") or os.getenv("RAILWAY_ENVIRONMENT") or os.getenv("FLY_APP_NAME"))
session_secret = os.getenv("SESSION_SECRET")
if production and not session_secret:
    raise RuntimeError("SESSION_SECRET must be configured in the hosting environment.")
session_secret = session_secret or secrets.token_urlsafe(48)

app = FastAPI(title="CheezyT API", version="0.4.0")
app.add_middleware(
    SessionMiddleware,
    secret_key=session_secret,
    session_cookie="cheezyt_session",
    max_age=60 * 60 * 24 * 14,
    same_site="strict",
    https_only=os.getenv("COOKIE_SECURE", "true" if production else "false").lower() == "true",
)
allowed_origins = [x.strip() for x in os.getenv("CORS_ORIGINS", "").split(",") if x.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["Content-Type", "X-CSRF-Token"],
)
app.include_router(auth_router)
app.include_router(mcp_router)

class ChatMessage(BaseModel):
    role: str
    content: str = Field(min_length=1, max_length=12000)

class ChatRequest(BaseModel):
    messages: list[ChatMessage] = Field(min_length=1, max_length=40)
    mode: str = Field(default="chat", pattern="^(chat|code|study)$")
    conversation_id: str | None = None

    @field_validator("messages")
    @classmethod
    def require_user_message(cls, messages):
        if not any(message.role == "user" for message in messages):
            raise ValueError("At least one user message is required.")
        if any(message.role not in ("user", "assistant") for message in messages):
            raise ValueError("Unsupported message role.")
        return messages

def current_user(request: Request, db: Session):
    user_id = request.session.get("user_id")
    if not user_id:
        raise HTTPException(401, "Sign in to use CheezyT.")
    user = db.get(User, user_id)
    if not user:
        request.session.clear()
        raise HTTPException(401, "Your session expired. Sign in again.")
    return user

def get_ai_client():
    provider = os.getenv("AI_PROVIDER", "ollama").lower()
    if provider == "ollama":
        base_url = os.getenv("AI_BASE_URL", "http://127.0.0.1:11434/v1")
        api_key = os.getenv("AI_API_KEY", "ollama")
        model = os.getenv("AI_MODEL", "qwen2.5:3b")
    else:
        base_url = os.getenv("AI_BASE_URL", "https://api.openai.com/v1")
        api_key = os.getenv("AI_API_KEY", "")
        model = os.getenv("AI_MODEL", "gpt-4o-mini")
        if not api_key:
            raise HTTPException(503, "AI provider key is missing. Configure AI_API_KEY in private hosting settings.")
    return AsyncOpenAI(api_key=api_key, base_url=base_url, timeout=90.0), model

@app.get("/api/health")
async def health():
    provider = os.getenv("AI_PROVIDER", "ollama").lower()
    return {"ok": True, "app": "CheezyT", "version": app.version, "provider": provider,
            "ai_configured": provider == "ollama" or bool(os.getenv("AI_API_KEY")),
            "database": "configured", "mcp_enabled": os.getenv("MCP_ENABLED", "false").lower() == "true"}

@app.get("/api/conversations")
async def list_conversations(request: Request, db: Session = Depends(get_db)):
    user = current_user(request, db)
    rows = db.scalars(select(Conversation).where(Conversation.user_id == user.id).order_by(desc(Conversation.updated_at)).limit(100)).all()
    return {"conversations": [{"id": c.id, "title": c.title, "updated_at": c.updated_at.isoformat()} for c in rows]}

@app.get("/api/conversations/{conversation_id}")
async def read_conversation(conversation_id: str, request: Request, db: Session = Depends(get_db)):
    user = current_user(request, db)
    conversation = db.scalar(select(Conversation).where(Conversation.id == conversation_id, Conversation.user_id == user.id))
    if not conversation:
        raise HTTPException(404, "Conversation not found.")
    return {"id": conversation.id, "title": conversation.title,
            "messages": [{"role": m.role, "content": m.content} for m in conversation.messages]}

@app.delete("/api/conversations/{conversation_id}")
async def delete_conversation(conversation_id: str, request: Request, db: Session = Depends(get_db)):
    csrf_check(request)
    user = current_user(request, db)
    conversation = db.scalar(select(Conversation).where(Conversation.id == conversation_id, Conversation.user_id == user.id))
    if not conversation:
        raise HTTPException(404, "Conversation not found.")
    db.delete(conversation)
    db.commit()
    return {"ok": True}


@app.post("/api/files/extract")
async def extract_file(request: Request, file: UploadFile = File(...), db: Session = Depends(get_db)):
    csrf_check(request)
    current_user(request, db)
    suffix = Path(file.filename or "").suffix.lower()
    allowed = {".txt", ".md", ".csv", ".json", ".py", ".js", ".ts", ".html", ".css", ".xml", ".pdf", ".docx"}
    if suffix not in allowed:
        raise HTTPException(415, "Supported files: TXT, Markdown, CSV, JSON, code, PDF and DOCX.")
    raw = await file.read(5 * 1024 * 1024 + 1)
    if len(raw) > 5 * 1024 * 1024:
        raise HTTPException(413, "Files must be 5 MB or smaller.")
    try:
        if suffix == ".pdf":
            reader = PdfReader(io.BytesIO(raw))
            if len(reader.pages) > 80:
                raise HTTPException(413, "PDFs are limited to 80 pages.")
            extracted = "\n".join(page.extract_text() or "" for page in reader.pages)
        elif suffix == ".docx":
            doc = Document(io.BytesIO(raw))
            extracted = "\n".join(p.text for p in doc.paragraphs)
        else:
            extracted = raw.decode("utf-8-sig")
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(400, "This file could not be read. Try exporting it as TXT or PDF.") from exc
    if not extracted.strip():
        raise HTTPException(422, "No readable text was found in this file.")
    return {"filename": Path(file.filename or "upload").name[:160], "text": extracted[:10000], "truncated": len(extracted) > 10000}

@app.post("/api/chat")
async def chat(body: ChatRequest, request: Request, db: Session = Depends(get_db)):
    csrf_check(request)
    user = current_user(request, db)
    latest_user = next((m for m in reversed(body.messages) if m.role == "user"), None)
    if latest_user is None:
        raise HTTPException(400, "A user message is required.")
    if body.conversation_id:
        conversation = db.scalar(select(Conversation).where(Conversation.id == body.conversation_id, Conversation.user_id == user.id))
        if not conversation:
            raise HTTPException(404, "Conversation not found.")
    else:
        conversation = Conversation(id=str(uuid4()), user_id=user.id, title=latest_user.content[:72].strip() or "New chat")
        db.add(conversation)
        db.flush()
    client, model = get_ai_client()
    guidance = {
        "chat": "Be a clear, friendly general-purpose assistant.",
        "code": "Act as a careful programming partner. Give runnable code, explain where files go, and state assumptions. Never claim code was tested unless it actually was.",
        "study": "Be a patient tutor. Explain ideas step by step and adapt to the learner's level.",
    }[body.mode]
    system = "You are CheezyT, a helpful AI assistant. Help with coding, learning, homework, planning and creative work. Be honest about uncertainty. Do not invent tool access, repository changes, or test results. " + guidance
    messages = [{"role": "system", "content": system}]
    messages.extend({"role": m.role, "content": m.content} for m in body.messages[-30:])
    try:
        response = await client.chat.completions.create(model=model, messages=messages, temperature=0.5)
        reply = response.choices[0].message.content or ""
    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        raise HTTPException(502, f"AI provider request failed ({type(exc).__name__}). Check provider settings and model name.") from exc
    db.add(Message(conversation_id=conversation.id, role="user", content=latest_user.content))
    db.add(Message(conversation_id=conversation.id, role="assistant", content=reply))
    conversation.updated_at = datetime.now(timezone.utc)
    db.commit()
    return {"reply": reply, "conversation_id": conversation.id}

@app.get("/", include_in_schema=False)
async def home():
    return FileResponse(ROOT / "index.html")

@app.get("/styles.css", include_in_schema=False)
async def styles():
    return FileResponse(ROOT / "styles.css", media_type="text/css")

@app.get("/app.js", include_in_schema=False)
async def frontend_script():
    return FileResponse(ROOT / "app.js", media_type="application/javascript")

@app.get("/manifest.webmanifest", include_in_schema=False)
async def manifest():
    return FileResponse(ROOT / "manifest.webmanifest", media_type="application/manifest+json")

@app.get("/sw.js", include_in_schema=False)
async def service_worker():
    return FileResponse(ROOT / "sw.js", media_type="application/javascript")
