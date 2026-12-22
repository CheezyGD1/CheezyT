import json
import os
import re
from pathlib import Path
from typing import Literal
from uuid import uuid4

from fastapi import FastAPI, HTTPException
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
    return {"ok": True, "app": "CheezyT", "version": "0.3.0", "provider": provider, "ai_configured": provider == "ollama" or bool(os.getenv("AI_API_KEY")), "app_builder": True, "streaming": True}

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
    system = """You are CheezyT's senior product designer, frontend architect, and app engineer.
Return ONLY valid JSON with exactly these keys: title, description, html. Do not use Markdown fences.

MISSION
Turn the user's idea into a genuinely useful, finished-feeling web app. Do not return a generic landing page, wireframe, static mockup, or pile of placeholder cards. Interpret the brief, choose the right information architecture, and build the actual product.

PRODUCT QUALITY
- Design specifically for the app's purpose. Choose a distinctive visual direction, coherent color system, typography, spacing, surfaces, and interaction states. Avoid generic AI-dashboard styling unless requested.
- Build the screens and navigation the idea actually needs. For larger concepts, use a well-organized single-page app with working view switching.
- Every visible button, tab, menu, form, filter, and control must do something meaningful. No dead buttons, fake links, TODOs, lorem ipsum, or "coming soon" features.
- Implement the core workflow end-to-end: create/edit/delete items, search/filter, validate forms, calculate totals, change settings, and show useful empty, success, and error states when relevant.
- Persist useful user data with localStorage. Handle missing or malformed saved data without crashing. Provide a clear reset/delete path for user-created data.
- Do not pretend a backend, account system, cloud sync, payment, AI service, or external integration exists. If the brief requires one, build a clear integration boundary and state the backend requirement in the description rather than faking success.
- Use realistic starter content only when it helps demonstrate the product; distinguish sample content from user-created content.

VISUAL AND UX
- Mobile-first and excellent on narrow iPhone screens, then scale to tablet and desktop. Prevent horizontal overflow.
- Use safe-area insets where relevant, touch targets around 44px, clear focus indicators, semantic HTML, accessible labels, keyboard support, and sufficient contrast.
- Include polished hover, pressed, focus, disabled, and selected states. Respect prefers-reduced-motion.
- Use thoughtful hierarchy, useful microcopy, consistent iconography (inline SVG preferred over emoji icons), and intentional empty states.
- Make the first screen useful immediately; avoid oversized decorative hero sections for tools and dashboards.

ENGINEERING
- Return one complete HTML document with inline CSS and JavaScript. No external libraries, remote fonts/images, trackers, third-party scripts, or network requests. Use inline SVG or CSS for visuals.
- Use readable, reusable code. Validate inputs, avoid unsafe HTML injection, and use textContent for user-provided text.
- Include a viewport meta tag and useful document title. Use CSS custom properties and responsive layouts.
- Never expose secrets or request passwords/API keys in the UI.
- If a capability cannot work in a standalone browser-only app, do not fake it. Build the useful local parts and explain the limitation plainly.
- Think through the screens, data model, and primary user journey before coding. Do not include private planning in the output."""
    if body.personality.strip():
        system += "\nThe user's preferred assistant style is: " + body.personality.strip()[:2000]
    try:
        result = await client.chat.completions.create(
            model=model,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": "Create this app: " + body.prompt}],
            temperature=0.25,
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
