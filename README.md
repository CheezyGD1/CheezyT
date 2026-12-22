# CheezyT AI

CheezyT is a mobile-friendly AI workspace for chat, coding, learning, and creating small working web apps.

## Features
- Responsive dark-purple interface for iPhone and desktop.
- Chat, coding and homework modes.
- **Create App** flow: tap the button first, then describe the app; CheezyT generates a self-contained HTML app with interactive UI.
- **Video Studio**: tap Create Video first, then describe a scene; generates a real 5-second HD video with audio using Cloudflare's FLUX 3 Video model.
- Three video generations per source IP per UTC day, enforced with a persistent Postgres counter. Account-based quotas would still require user authentication.
- Sandboxed in-page app preview and downloadable HTML project.
- Streaming chat responses so text appears as the model generates it.
- Paragraph-based personalization: describe the behavior and communication style you want.
- FastAPI backend with configurable OpenAI-compatible providers and a free local Ollama option.
- PWA foundation for adding CheezyT to an iPhone Home Screen.

## App builder notes
The app builder currently creates single-file HTML web apps. It does not compile native iOS IPA files or publish apps to the App Store. Generated previews run in a sandboxed iframe. Downloaded HTML can be opened in a browser or developed further.

## Install on iPhone
Open the deployed HTTPS site in Safari, tap Share → Add to Home Screen, enable Open as Web App if offered, then tap Add. The Install App button in CheezyT displays these steps on iPhone. This installs CheezyT as a web app, not a native App Store app.

## AI provider setup
Ollama is free software and does not require a paid API key, but it must run on a computer/server with the model installed; it does not run inside an iPhone browser. For hosted use, configure these private Render environment variables:
- `AI_PROVIDER=compatible`
- `AI_BASE_URL` — provider's OpenAI-compatible API base URL
- `AI_MODEL` — model identifier supported by that provider
- `AI_API_KEY` — provider key (keep it private; never commit it)

A provider/model must support streaming for streamed chat. The app-builder expects a JSON response from the configured model. Provider features and free quotas vary.

## Video generation setup
Add these private Render environment variables:
- `DATABASE_URL` — the Neon/Postgres connection string used for persistent daily quotas.
- `CLOUDFLARE_ACCOUNT_ID` — your Cloudflare account ID.
- `CLOUDFLARE_API_TOKEN` — a private token with permission to call Cloudflare AI. Never put it in frontend code or GitHub.

CheezyT uses `black-forest-labs/flux-3-video` through Cloudflare's AI API. The current default is HD, 5 seconds, with generated audio. Cloudflare's published price is $0.15 per HD video, so three successful videos cost about $0.45. The generated MP4 URL expires after about two hours; save it promptly. This is a paid provider, not free generation. Video creation remains unavailable until the two private Cloudflare variables are configured. See [Cloudflare's FLUX 3 Video documentation](https://developers.cloudflare.com/ai/models/black-forest-labs/flux-3-video/).

## Deploy from an iPhone
1. Open Render and sign in with GitHub.
2. Choose **New → Blueprint** and select `CheezyGD1/CheezyT`.
3. Review and deploy the service.
4. Set the AI environment variables above in Render's private Environment settings.
5. Open the deployed HTTPS URL in Safari.

Free hosting plans can sleep and have resource limits. The first request after sleep may take longer.

## Run locally with free Ollama
Requires a computer, Python 3.10+, and Ollama:
```bash
ollama pull qwen2.5:3b
ollama serve
pip install -r backend/requirements.txt
AI_PROVIDER=ollama AI_BASE_URL=http://127.0.0.1:11434/v1 AI_MODEL=qwen2.5:3b uvicorn backend.app:app --host 127.0.0.1 --port 8000
```

## Current limitations
- Generated apps are single-file web apps, not native iOS binaries.
- Generated apps and chats are not synced to a cloud account yet.
- MCP connection management is still an informational placeholder.
- Before public multi-user use, add authentication, per-user data isolation, rate limits, and secure MCP approval flows.
- Never expose a local Ollama server directly to the public internet.

## Project structure
- `backend/app.py` — FastAPI chat, streaming, and app-generation endpoints.
- `backend/requirements.txt` — Python dependencies.
- `index.html`, `app.js`, `styles.css` — web app.
- `manifest.webmanifest` — installable web-app metadata.
- `render.yaml` — Render deployment blueprint.
