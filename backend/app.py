import os
from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from openai import AsyncOpenAI

ROOT = Path(__file__).resolve().parent.parent
app = FastAPI(title="CheezyT API", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET", "POST"], allow_headers=["*"])

class ChatRequest(BaseModel):
    messages: list[dict] = Field(default_factory=list, max_length=40)
    mode: str = "chat"

@app.get("/api/health")
async def health():
    return {"ok": True, "app": "CheezyT", "ai_configured": bool(os.getenv("AI_API_KEY"))}

@app.post("/api/chat")
async def chat(body: ChatRequest):
    key = os.getenv("AI_API_KEY")
    if not key:
        raise HTTPException(503, "AI provider is not configured yet. Add AI_API_KEY and AI_BASE_URL in your hosting environment.")
    base_url = os.getenv("AI_BASE_URL", "https://api.openai.com/v1")
    model = os.getenv("AI_MODEL", "gpt-4o-mini")
    client = AsyncOpenAI(api_key=key, base_url=base_url)
    system = (
        "You are CheezyT, a helpful AI assistant. Help with coding, learning, homework, "
        "planning and creative work. Explain concepts clearly and adapt to the user's level. "
        "For homework, teach the reasoning rather than only giving unexplained answers. "
        "For code, provide complete, practical examples and mention assumptions. "
        "Be honest about uncertainty and never claim to have run code unless you did. "
        f"The user's selected mode is {body.mode}."
    )
    try:
        valid = [m for m in body.messages if m.get("role") in ("user", "assistant") and isinstance(m.get("content"), str)]
        response = await client.chat.completions.create(
            model=model,
            messages=[{"role": "system", "content": system}] + valid[-30:],
            temperature=0.5,
        )
        return {"reply": response.choices[0].message.content or ""}
    except Exception as exc:
        raise HTTPException(502, f"AI provider error: {type(exc).__name__}") from exc

app.mount("/", StaticFiles(directory=ROOT, html=True), name="web")
