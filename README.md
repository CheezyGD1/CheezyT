# CheezyT AI

CheezyT is a mobile-friendly AI workspace for chat, coding, homework and manually approved MCP tools.

## Current features
- Responsive dark-purple web app that can be installed from Safari on iPhone.
- Chat, coding and homework modes using an OpenAI-compatible AI provider.
- Username/password accounts and optional Google OpenID Connect sign-in, with Argon2 password hashing and signed, HttpOnly session cookies.
- Server-side conversation storage and per-account conversation isolation.
- Conversation history follows the account across devices when the same hosted database is configured.
- CSRF token checks, same-site session cookies, login/register throttling and private server-side API keys.
- MCP tool discovery and manually confirmed tool calls; MCP is disabled by default until the host has a network egress security gateway.

## Important setup and costs
The CheezyT app code is free. AI responses are not necessarily free:
- Ollama is free software but needs a separate computer/server with the model installed; it does not run inside an iPhone browser.
- Phone-only cloud use requires a hosted OpenAI-compatible provider and its API key. Providers may have limited free quotas or charge per use.
- The web service and database provider may have free tiers, sleep limits, storage limits or paid requirements. No unlimited free hosting or AI API is promised.

Never put provider API keys in frontend files or commit them to GitHub. Set them only in the hosting provider's private environment settings.

## Local development
Requires Python 3.11+ and a computer. Ollama is optional.

~~~bash
python -m venv .venv
# Windows:
.venv\\Scripts\\activate
# macOS/Linux:
source .venv/bin/activate
pip install -r backend/requirements.txt
~~~

Copy `.env.example` to `.env` and set a long random `SESSION_SECRET`. Install/run Ollama and pull `qwen2.5:3b`, or configure a hosted OpenAI-compatible provider. Then start:

~~~bash
uvicorn backend.app:app --host 127.0.0.1 --port 8000
~~~

Open http://127.0.0.1:8000. The local SQLite database is created automatically.

## Accounts and cloud conversations
Create an account with a username (3–24 letters, numbers or underscores) and a password of at least 10 characters. Passwords are hashed with Argon2. Sessions use signed HttpOnly cookies, SameSite=Strict, and CSRF checks. Conversations are stored server-side and filtered by the signed-in account.

Google sign-in is optional and requires the app owner to configure a Google OAuth web client. Existing username/password accounts continue to work. Google identities are linked by their stable Google subject ID; the app does not silently merge an existing username account by email. Do not reuse a password from another service. A production launch should add a carefully designed recovery process before onboarding real users.

For cross-device sync, configure the same durable PostgreSQL `DATABASE_URL` on the deployed service. SQLite is suitable for local development, not multi-instance hosting. Use a managed database with backups and persistent storage. Do not deploy with a missing or ephemeral database URL if you need durable conversations.

## Google sign-in setup

1. In Google Cloud Console, create or select a project and configure the OAuth consent screen.
2. Create an OAuth client with application type **Web application**.
3. Add the exact deployed callback URL to **Authorized redirect URIs**: `https://YOUR-SERVICE.onrender.com/api/auth/google/callback`.
4. In Render → CheezyT service → Environment, set `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, and `GOOGLE_REDIRECT_URI` to the values from Google Cloud. The redirect URI must exactly match the authorized URI.
5. Redeploy the service. The Google button will then start the secure OpenID Connect flow.

Keep the client secret private. Never paste it into chat, frontend code, or a Git commit. Google sign-in creates a separate CheezyT account; if the same email already belongs to a username/password account, sign in to that account using its existing method. Password reset is a separate feature and is not included in this Google sign-in slice.

## Image workspace and plans

The Images workspace supports JPG, PNG and WebP photo understanding (8 MB maximum) and text-to-image generation through a separate OpenAI-compatible image provider. Configure `IMAGE_API_KEY`, `IMAGE_API_BASE_URL`, `IMAGE_VISION_MODEL` and `IMAGE_GENERATION_MODEL` in private hosting settings. The existing Cerebras text endpoint does not provide these image capabilities; image-provider access may incur separate usage charges. Uploaded photos are processed in memory and are not saved by this feature.

Free accounts receive 10 successful image actions per UTC day, shared between photo analysis and generation. The planned Pro tier is $2/month with 500 image actions per billing month. The interface currently displays a Pro preview only: checkout, subscription verification, cancellation and automatic Pro entitlement are NOT implemented. No payment can be taken and no user should be promised paid Pro access until a secure billing provider and adult-owned merchant account are configured. The current plan field is an internal entitlement foundation, not proof of payment.

## Render deployment
The repository includes `render.yaml` as a deployment blueprint:
1. In Render, create a new Blueprint from the GitHub repository.
2. Configure `AI_BASE_URL`, `AI_MODEL`, and `AI_API_KEY` in the service's private environment settings.
3. Configure `DATABASE_URL` to a durable PostgreSQL database URL. The database provider may charge; check its current plan before creating it.
4. `SESSION_SECRET` is generated by the blueprint. Keep `COOKIE_SECURE=true`.
5. Deploy, wait for `/api/health` to report healthy, and open the service URL in Safari.
6. On iPhone, use Share → Add to Home Screen.

I cannot deploy the service without access to your hosting account and its database/provider configuration. GitHub code changes alone do not make the app live.

## MCP security
MCP connections are disabled by default. The URL validation in the app is only a secondary check, not a complete SSRF defense. Do not enable MCP on a public service unless the hosting environment has a real outbound network security gateway that blocks private/loopback/link-local/metadata networks after DNS resolution, prevents DNS rebinding and validates redirect destinations. Only then set `MCP_ENABLED=true` and `MCP_EGRESS_GUARD=true`. These flags are an operator assertion, not a substitute for the gateway itself.

MCP requires a trusted public HTTPS Streamable HTTP server. Each tool call is manually reviewed and confirmed. Do not paste tokens for servers you do not trust.

## CI and production readiness
GitHub Actions validates Python compilation, app import/API route registration and frontend JavaScript syntax. These checks do not replace real deployment, database migration, provider, browser or MCP end-to-end tests.

Before a public launch, add database migrations, backup/restore drills, robust distributed rate limiting, monitoring/alerts, abuse controls, a recovery flow and a formal security review. The current in-process login throttling is per worker and resets on restart; it is a baseline, not production-grade distributed rate limiting.
