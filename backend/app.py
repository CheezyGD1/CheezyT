import os
from pathlib import Path
from typing import Literal
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from openai import AsyncOpenAI
from pydantic import BaseModel, Field, field_validator

from backend.deco_ai import DecoPlanRequest, generate_deco_plan

ROOT = Path(__file__).resolve().parent.parent
app = FastAPI(title="CheezyT API", version="0.5.0")
allowed_origins = [x.strip() for x in os.getenv("CORS_ORIGINS", "").split(",") if x.strip()]
app.add_middleware(CORSMiddleware, allow_origins=allowed_origins, allow_methods=["GET", "POST"], allow_headers=["Content-Type"])

class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=12000)

class ChatRequest(BaseModel):
    messages: list[ChatMessage] = Field(min_length=1, max_length=40)
    mode: Literal["chat", "code", "study"] = "chat"

    @field_validator("messages")
    @classmethod
    def require_user_message(cls, messages):
        if not any(message.role == "user" for message in messages):
            raise ValueError("At least one user message is required.")
        return messages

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
    return {"ok": True, "app": "CheezyT", "version": app.version, "provider": provider, "ai_configured": provider == "ollama" or bool(os.getenv("AI_API_KEY"))}

@app.get("/api/deco/health")
async def deco_health():
    return {
        "ok": True,
        "service": "deco-ai",
        "provider": "cloudflare-workers-ai",
        "configured": bool(os.getenv("CLOUDFLARE_DECO_AI_URL") and os.getenv("DECO_AI_SHARED_SECRET")),
    }

@app.post("/api/deco/plan")
async def deco_plan(body: DecoPlanRequest):
    return await generate_deco_plan(body)

@app.post("/api/chat")
async def chat(body: ChatRequest):
    client, model = get_ai_client()
    guidance = {
        "chat": "Be a clear, friendly general-purpose assistant.",
        "code": "Act as a careful programming partner. Give runnable code, explain where files go, and state assumptions. Never claim code was tested unless it actually was.",
        "study": "Be a patient tutor. Explain ideas step by step and adapt to the learner's level.",
    }[body.mode]
    system = "You are CheezyT, a helpful AI assistant. Help with coding, learning, homework, planning and creative work. Be honest about uncertainty. Do not invent tool access, repository changes, or test results. " + guidance
    messages = [{"role": "system", "content": system}]
    messages.extend(message.model_dump() for message in body.messages[-30:])
    try:
        response = await client.chat.completions.create(model=model, messages=messages, temperature=0.5)
        return {"reply": response.choices[0].message.content or ""}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(502, f"AI provider request failed ({type(exc).__name__}). Check provider settings and model name.") from exc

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
