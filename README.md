# CheezyT AI

CheezyT is a mobile-friendly AI workspace for chat, coding and learning. Open it on an iPhone in Safari and add it to the Home Screen.

## Features in this version
- Responsive dark-purple interface for phones and desktop.
- Chat, coding and homework modes.
- FastAPI backend with provider configuration.
- Free local AI option through Ollama.
- PWA manifest and service-worker foundation.
- Conversation stays in the current browser tab for now; cloud accounts and sync are not included.

## Important: free AI vs cloud hosting

**Ollama is free software and does not require a paid API key**, but it runs on a computer/server that has the model installed. It does not run on an iPhone browser, and a free Render web service does not automatically include Ollama.

For a phone-only setup, deploy the web app and connect a hosted AI provider. Some providers offer free API quotas, but they have limits and may change. An API key is still required for those providers. Never put an API key in frontend files or commit it to GitHub.

## Deploy from an iPhone
1. Open https://render.com and sign in with GitHub.
2. Choose **New → Blueprint** and select CheezyGD1/CheezyT.
3. Review the service and deploy.
4. In Render's Environment settings, set AI_PROVIDER to compatible, AI_BASE_URL to your provider's OpenAI-compatible API base URL, AI_MODEL to a model supported by that provider, and AI_API_KEY to the private key from that provider.
5. Open the deployed .onrender.com URL in Safari. Tap Share → Add to Home Screen.

Free hosting plans can sleep, have resource limits, or change their terms. The first request after sleep may take longer.

## Run locally with free Ollama
Requires a computer (Windows, macOS or Linux), Python 3.10+, and Ollama:
~~~bash
ollama pull qwen2.5:3b
ollama serve
pip install -r backend/requirements.txt
AI_PROVIDER=ollama AI_BASE_URL=http://127.0.0.1:11434/v1 AI_MODEL=qwen2.5:3b uvicorn backend.app:app --host 127.0.0.1 --port 8000
~~~
Open http://127.0.0.1:8000 on that computer. A phone can access it on the same Wi-Fi using the computer's local network address, but the computer and Ollama must remain running.

## Current limitations
- MCP connections are not implemented in this version yet; the MCP screen is currently an informational placeholder.
- No user accounts, cloud conversation history, billing, or multi-user data isolation yet.
- Before public multi-user use, add authentication, per-user data isolation, rate limits, strict origin controls, and secure MCP approval flows.
- Do not expose a local Ollama server directly to the public internet.

## Project structure
- backend/app.py — API and static web server.
- backend/requirements.txt — Python dependencies.
- index.html, app.js, styles.css — web app.
- manifest.webmanifest — installable web-app metadata.
- render.yaml — Render deployment blueprint.
