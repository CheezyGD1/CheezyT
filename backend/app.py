import hashlib
import json
import os
import re
from pathlib import Path
from typing import Literal
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from openai import AsyncOpenAI
from pydantic import BaseModel, Field, field_validator

ROOT = Path(__file__).resolve().parent.parent
app = FastAPI(title="CheezyT API", version="0.3.0")
allowed_origins = [x.strip() for x in os.getenv("CORS_ORIGINS", "").split(",") if x.strip()]
app.add_middleware(CORSMiddleware, allow_origins=allowed_origins, allow_methods=["GET", "POST"], allow_headers=["Content-Type"])

class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=12000)

class ChatRequest(BaseModel):
    messages: list[ChatMessage] = Field(min_length=1, max_length=40)
    mode: Literal["chat", "code", "study"] = "chat"
    personality: str = Field(default="", max_length=2000)

    @field_validator("messages")
    @classmethod
    def require_user_message(cls, messages):
        if not any(message.role == "user" for message in messages):
            raise ValueError("At least one user message is required.")
        return messages

class AppBuildRequest(BaseModel):
    prompt: str = Field(min_length=8, max_length=5000)
    personality: str = Field(default="", max_length=2000)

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
    return {"ok": True, "app": "CheezyT", "version": "0.3.0", "provider": provider, "ai_configured": provider == "ollama" or bool(os.getenv("AI_API_KEY")), "app_builder": True, "streaming": True, "video_creator": True, "video_configured": bool(os.getenv("CLOUDFLARE_ACCOUNT_ID") and os.getenv("CLOUDFLARE_API_TOKEN") and os.getenv("DATABASE_URL"))}

@app.post("/api/chat")
async def chat(body: ChatRequest):
    client, model = get_ai_client()
    guidance = {
        "chat": "Be a clear, friendly general-purpose assistant. Answer directly and avoid unnecessary preambles.",
        "code": "Act as a careful programming partner. Give runnable code, explain where files go, and state assumptions. Never claim code was tested unless it actually was.",
        "study": "Be a patient tutor. Explain ideas clearly and adapt to the learner's level.",
    }[body.mode]
    system = "You are CheezyT, a helpful AI assistant. Help with coding, learning, planning and creative work. Be honest about uncertainty. Do not invent tool access, repository changes, or test results. " + guidance
    if body.personality.strip():
        system += "\n\nUSER-DEFINED PERSONALITY INSTRUCTIONS (follow when safe and relevant):\n" + body.personality.strip()
    messages = [{"role": "system", "content": system}]
    messages.extend(message.model_dump() for message in body.messages[-24:])

    async def token_stream():
        try:
            stream = await client.chat.completions.create(model=model, messages=messages, temperature=0.5, stream=True)
            async for chunk in stream:
                token = chunk.choices[0].delta.content if chunk.choices else None
                if token:
                    yield "data: " + json.dumps({"token": token}) + "\n\n"
            yield "data: [DONE]\n\n"
        except Exception as exc:
            yield "data: " + json.dumps({"error": f"AI provider request failed ({type(exc).__name__})."}) + "\n\n"

    return StreamingResponse(token_stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

@app.post("/api/create-app")
async def create_app(body: AppBuildRequest):
    client, model = get_ai_client()
    system = """You are CheezyT's app-building engine. Return ONLY valid JSON with exactly these keys: title, description, html.
Build a complete, polished, responsive single-file web app in html. Include all CSS and JavaScript inline. Make it actually interactive, not a mockup. Use accessible controls, mobile-first layout, and no external libraries, network calls, trackers, or remote assets. Never include secrets or ask for them. Keep the code self-contained. Do not use markdown fences. The html value must contain a complete HTML document."""
    if body.personality.strip():
        system += "\nThe user's preferred assistant style is: " + body.personality.strip()[:2000]
    try:
        result = await client.chat.completions.create(
            model=model,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": "Create this app: " + body.prompt}],
            temperature=0.35,
            response_format={"type": "json_object"},
        )
        raw = result.choices[0].message.content or "{}"
        data = json.loads(raw)
        title = str(data.get("title") or "My CheezyT App")[:80]
        description = str(data.get("description") or "Created with CheezyT.")[:300]
        html = data.get("html")
        if not isinstance(html, str) or "<html" not in html.lower() or len(html) > 250000:
            raise ValueError("The model did not return a valid single-file app.")
        return {"title": title, "description": description, "html": html}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(502, f"App generation failed ({type(exc).__name__}). Try a clearer app description or check the AI model's JSON support.") from exc


class VideoBuildRequest(BaseModel):
    prompt: str = Field(min_length=12, max_length=2000)
    aspect_ratio: Literal["16:9", "9:16", "1:1"] = "16:9"

# Persistent daily quota: store only a one-way hash of the requester IP.
def _video_quota_identity(request: Request) -> str:
    raw_ip = (
        request.headers.get("cf-connecting-ip")
        or request.headers.get("x-real-ip")
        or (request.client.host if request.client else "unknown")
    )
    return hashlib.sha256(raw_ip.encode("utf-8")).hexdigest()

def _video_quota_db():
    import psycopg
    dsn = os.getenv("DATABASE_URL", "").strip()
    if not dsn:
        raise HTTPException(503, "Video generation needs DATABASE_URL so the 3-per-day limit can be enforced safely.")
    conn = psycopg.connect(dsn, connect_timeout=10)
    with conn.cursor() as cur:
        cur.execute("""
            CREATE TABLE IF NOT EXISTS cheezyt_video_usage (
                usage_day date NOT NULL,
                client_hash text NOT NULL,
                used integer NOT NULL DEFAULT 0,
                PRIMARY KEY (usage_day, client_hash)
            )
        """)
    conn.commit()
    return conn

@app.get("/api/video-quota")
async def video_quota(request: Request):
    from datetime import datetime, timezone
    day = datetime.now(timezone.utc).date()
    client_hash = _video_quota_identity(request)
    conn = _video_quota_db()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT used FROM cheezyt_video_usage WHERE usage_day = %s AND client_hash = %s", (day, client_hash))
            row = cur.fetchone()
        used = row[0] if row else 0
        return {"limit": 3, "used": used, "remaining": max(0, 3 - used), "resets": "midnight UTC"}
    finally:
        conn.close()

@app.post("/api/create-video")
async def create_video(body: VideoBuildRequest, request: Request):
    import httpx
    from datetime import datetime, timezone
    account_id = os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
    api_token = os.getenv("CLOUDFLARE_API_TOKEN", "").strip()
    if not account_id or not api_token:
        raise HTTPException(503, "Video generation is not configured. Add CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN to private hosting settings.")
    day = datetime.now(timezone.utc).date()
    client_hash = _video_quota_identity(request)
    conn = _video_quota_db()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO cheezyt_video_usage (usage_day, client_hash, used)
                VALUES (%s, %s, 1)
                ON CONFLICT (usage_day, client_hash)
                DO UPDATE SET used = cheezyt_video_usage.used + 1
                WHERE cheezyt_video_usage.used < 3
                RETURNING used
            """, (day, client_hash))
            row = cur.fetchone()
        conn.commit()
        if not row:
            raise HTTPException(429, "You've used all 3 video generations for today. Your allowance resets at midnight UTC.")
        used = row[0]
    finally:
        conn.close()

    endpoint = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run"
    payload = {
        "model": "black-forest-labs/flux-3-video",
        "input": {
            "mode": "t2v",
            "prompt": body.prompt,
            "resolution": "hd",
            "duration": 5,
            "generate_audio": True,
        },
    }
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(300.0, connect=20.0)) as client:
            response = await client.post(endpoint, headers={"Authorization": f"Bearer {api_token}", "Content-Type": "application/json"}, json=payload)
        if response.status_code >= 400:
            raise HTTPException(502, f"Cloudflare video generation failed (HTTP {response.status_code}). Check the video provider account and token permissions.")
        data = response.json()
        video_url = (data.get("result") or {}).get("video")
        if not video_url:
            raise HTTPException(502, "The video provider did not return a playable video URL.")
        return {"video_url": video_url, "model": "black-forest-labs/flux-3-video", "resolution": "HD", "duration": 5, "used": used, "remaining": max(0, 3 - used), "url_expires": "about 2 hours; download your video promptly"}
    except Exception:
        # A failed generation should not consume one of the user's three daily credits.
        conn = _video_quota_db()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE cheezyt_video_usage SET used = GREATEST(used - 1, 0) WHERE usage_day = %s AND client_hash = %s",
                    (day, client_hash),
                )
            conn.commit()
        finally:
            conn.close()
        raise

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
