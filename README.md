# CheezyT AI

CheezyT is a mobile-friendly AI workspace starter with chat, coding and homework modes. It is designed to run as one web service so you can open it on an iPhone and add it to your Home Screen.

## Current features
- Responsive purple/dark interface for phones and desktop.
- Chat, coding and homework modes.
- FastAPI backend with an OpenAI-compatible chat endpoint.
- Render deployment blueprint.
- PWA manifest; install from Safari using Share → Add to Home Screen.

## Deploy from your phone
1. Open this repository on GitHub.
2. Go to https://render.com and sign in using GitHub.
3. Choose **New → Blueprint** and select `CheezyGD1/CheezyT`.
4. Review the service and deploy. Render will read `render.yaml`.
5. In the Render service's Environment settings, set `AI_API_KEY` to an API key from an AI provider. Keep this key private; never put it in frontend files or commit it to GitHub. The default base URL/model in render.yaml are examples; change them to match the provider you choose.
6. Open the deployed `.onrender.com` URL on your iPhone. In Safari, tap Share → Add to Home Screen.

## Local development
Python 3.10+:
```bash
pip install -r backend/requirements.txt
AI_API_KEY=your_key AI_BASE_URL=https://api.openai.com/v1 AI_MODEL=gpt-4o-mini uvicorn backend.app:app --reload
```
Open http://localhost:8000.

## Costs and limitations
- The web service has a free-tier deployment option, but free hosting may sleep or have usage limits.
- AI inference is not automatically free. You need an API provider and a valid key; provider pricing and free quotas vary.
- Do not commit API keys. Configure them as private environment variables in your host.
- This first deployable version does not yet include user accounts, cloud conversation history, billing, or live MCP server connections. Those require additional secure implementation before public use.
- Before making this a public multi-user service, add authentication, per-user data isolation, rate limits, and stricter CORS/security controls.

## Project structure
- `backend/app.py` — API and static web server.
- `backend/requirements.txt` — Python dependencies.
- `index.html`, `app.js`, `styles.css` — web app.
- `manifest.webmanifest` — installable web-app metadata.
- `render.yaml` — deployment blueprint.
