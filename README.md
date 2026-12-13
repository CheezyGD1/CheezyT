# CheezyT AI

Mobile-friendly AI workspace for chat, coding, homework and remote MCP tools.

## Features
- Responsive dark-purple interface; chat, coding and homework modes.
- OpenAI-compatible provider configuration and free local Ollama mode.
- Browser-local conversation history.
- Remote MCP Streamable HTTP tool discovery and manually confirmed tool calls.
- PWA metadata for iPhone Home Screen installation.

## AI costs
Ollama is free software but must run on a computer/server with the model installed; it does not run inside an iPhone browser. For phone-only cloud use, configure a hosted OpenAI-compatible provider. Some providers offer limited free quotas. Set AI_PROVIDER, AI_BASE_URL, AI_MODEL and AI_API_KEY as private environment variables. Never commit API keys.

## Deploy
Use Render → New → Blueprint → CheezyGD1/CheezyT. Configure private AI environment variables, deploy, then open the service URL in Safari → Share → Add to Home Screen. Free hosts may sleep or have limits. Code changes do not deploy the service automatically.

## MCP
Open MCP Connections, enter a public HTTPS Streamable HTTP endpoint and optional bearer token, then connect. Review tool descriptions and input schemas, enter JSON arguments, and confirm each action. Tokens are sent only for the current request and are not saved by the browser. Private/local IPs and non-HTTPS endpoints are rejected. Only connect to trusted servers. Tools are manually invoked, not automatically selected by chat.

## Not yet included
Accounts and cross-device cloud sync are not implemented. Conversation history remains in the current browser. A safe multi-user service needs durable database hosting, authentication, account recovery, rate limits, backups and per-user data isolation. Do not treat this starter as production-ready.

## Local Ollama
Requires Python 3.10+, a computer, and Ollama:
~~~bash
ollama pull qwen2.5:3b
ollama serve
pip install -r backend/requirements.txt
AI_PROVIDER=ollama AI_BASE_URL=http://127.0.0.1:11434/v1 AI_MODEL=qwen2.5:3b uvicorn backend.app:app --host 127.0.0.1 --port 8000
~~~
Open http://127.0.0.1:8000.

## Production security
Add durable database, account authentication, per-user isolation, backups, rate limiting and monitoring. Enforce network egress controls against DNS rebinding and redirect-based SSRF for MCP before public multi-user deployment.
