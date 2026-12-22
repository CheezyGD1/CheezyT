# CheezyT AI

CheezyT is a mobile-friendly AI workspace for chat, coding, homework and manually approved MCP tools.

## Current features
- Responsive dark-purple web app that can be installed from Safari on iPhone.
- Chat, coding and homework modes using an OpenAI-compatible AI provider.
- Username/password accounts and optional Google OpenID Connect sign-in, with Argon2 password hashing and signed, HttpOnly session cookies.
- Server-side conversation storage and per-account conversation isolation.
- Conversation history follows the account across devices when the same hosted database is configured.
- CSRF token checks, same-site session cookies, login/register throttling and private server-side API keys.
- Chat attachments for files, photo capture and video capture; readable text/PDF/DOCX formats are extracted, while other formats can be attached as metadata until a reader is added.\n- AI-generated downloadable TXT, MD, CSV, JSON, HTML, Python, JavaScript, TypeScript, CSS and XML files.\n- MCP tool discovery and manually confirmed tool calls; MCP is disabled by default until the host has a network egress security gateway.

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

## Google sign-in and account recovery

Google sign-in uses OpenID Connect with Google's verified email claim. Configure a Google OAuth Web application client:
1. Add the exact redirect URI for the deployment you are configuring, for staging: https://cheezyt-staging.onrender.com/api/auth/google/callback (or your own deployed hostname), to Authorized redirect URIs.
2. Set GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET and GOOGLE_REDIRECT_URI in the hosting provider's private environment settings.
3. Set APP_BASE_URL to the public HTTPS origin of this deployment.
4. Redeploy and test the complete Google sign-in callback.

The session cookie uses SameSite=Lax so Google's top-level OAuth callback can return the session state; state validation, HTTPS-only production cookies and CSRF protection remain enabled. Existing username accounts are not silently merged into a Google identity based only on matching email.

New username/password signups collect an email address and send a verification link. Existing signed-in password accounts can add/change an email or resend verification from the account sidebar. Google-linked accounts keep the email verified by their Google identity. Password recovery is available only for verified email addresses. Recovery requests use a generic response to avoid revealing whether an email is registered; reset tokens are stored as hashes, expire after 30 minutes, are single-use, and invalidate existing sessions after a successful password change.

Configure transactional email with SMTP_HOST, SMTP_PORT, SMTP_USERNAME, SMTP_PASSWORD, and SMTP_FROM_EMAIL. The sender must be authorized by the SMTP provider. Without SMTP configuration, account creation and sign-in still work, but email verification and password recovery cannot be completed. Accounts created before an email was added can use Add email after signing in.

Keep Google client secrets and SMTP credentials private. Never paste them into chat, frontend code, or Git commits.

## Image workspace and plans

The Images workspace supports JPG, PNG and WebP photo understanding (8 MB maximum) and text-to-image generation through a separate OpenAI-compatible image provider. Configure IMAGE_API_KEY, IMAGE_API_BASE_URL, IMAGE_VISION_MODEL and IMAGE_GENERATION_MODEL in private hosting settings. The chat composer also has photo and video capture options; photo understanding still requires the image provider, and video files can currently be attached but are not interpreted frame-by-frame. The existing Cerebras text endpoint does not provide these image capabilities; image-provider access may incur separate usage charges. Uploaded photos are processed in memory and are not saved by this feature.

Free accounts receive 10 successful image actions per UTC day, shared between photo analysis and generation. CheezyT Pro is designed for $2/month with 500 image actions per UTC calendar month. Checkout is implemented through Stripe Checkout; Pro entitlement is granted only after a Stripe-signed subscription webhook reports an active or trialing subscription. Cancellation and subscription management use the Stripe customer portal. The app verifies that the configured Stripe Price is exactly USD $2/month before creating checkout.

### Pro billing setup (adult-owned merchant account)

A parent/guardian or other eligible adult must own and manage the merchant/payment account and review the terms, tax, refund, privacy and customer-support obligations. Do not create or operate a payment-processor account independently as a minor.

1. In the adult-owned Stripe account, create a recurring USD $2.00/month Price and copy its Price ID.
2. Configure STRIPE_SECRET_KEY and STRIPE_PRICE_ID in the host's private environment settings. Never put either value in frontend code or GitHub.
3. Set APP_BASE_URL to the public HTTPS origin for the deployment you are configuring.
4. In Stripe, add a webhook endpoint at https://YOUR-HOST/api/billing/webhook and subscribe to checkout.session.completed, customer.subscription.created, customer.subscription.updated, and customer.subscription.deleted.
5. Set the webhook signing secret as STRIPE_WEBHOOK_SECRET.
6. Enable/configure the Stripe customer portal in Stripe so customers can manage or cancel subscriptions.
7. Test in Stripe test mode first. Confirm checkout, successful subscription activation, cancellation, duplicate webhook delivery, and failed/expired subscriptions before enabling live payments.

The app never grants Pro from the browser's success redirect. Stripe webhook signatures are verified and event IDs are recorded for idempotency. If billing settings are missing, the Upgrade control remains unavailable. The UI's plan and usage are not proof of payment; the verified webhook is authoritative.

## Render deployment
The repository includes `render.yaml` as a deployment blueprint. It includes optional private image-provider environment fields; adding those fields does not supply a provider key or make image generation free:
1. In Render, create a new Blueprint from the GitHub repository.
2. Configure `AI_BASE_URL`, `AI_MODEL`, and `AI_API_KEY` in the service's private environment settings.
3. Configure `DATABASE_URL` to a durable PostgreSQL database URL. The database provider may charge; check its current plan before creating it.
4. `SESSION_SECRET` is generated by the blueprint. Keep `COOKIE_SECURE=true`.
5. Deploy, wait for `/api/health` to report healthy, and open the service URL in Safari.
6. On iPhone, use Share → Add to Home Screen.

I cannot deploy the service without access to your hosting account and its database/provider configuration. GitHub code changes alone do not make the app live.

## MCP security
MCP connections are disabled by default. The app now requires an HTTPS outbound gateway URL in the private `MCP_EGRESS_PROXY` setting and routes MCP HTTP traffic through that proxy with environment proxy settings disabled. It also applies secondary URL checks: HTTPS only, standard port 443, no embedded URL credentials, no local hostnames, and DNS results must be public IP addresses.

**The proxy is the actual security boundary.** It must independently resolve each destination and block loopback, private, link-local, multicast, reserved and cloud-metadata addresses for both IPv4 and IPv6; pin the validated DNS result to the actual connection to prevent DNS rebinding; restrict CONNECT to port 443; and reject redirects to a different origin. A generic forward proxy without these destination controls is not sufficient. Do not set `MCP_EGRESS_GUARD=true` or `MCP_ENABLED=true` until the gateway has been deployed and these protections have been verified. The Render blueprint keeps both flags false and exposes `MCP_EGRESS_PROXY` as a private, unsynced setting.

The MCP SDK dependency is pinned to the 1.x line. Keep it updated and review upstream security advisories before production use. MCP requires a trusted public HTTPS Streamable HTTP server. Each tool call is manually reviewed and confirmed. Never paste tokens for servers you do not trust.

## CI and production readiness
GitHub Actions validates Python compilation, app import/API route registration and frontend JavaScript syntax. These checks do not replace real deployment, database migration, provider, browser or MCP end-to-end tests.

Before a public launch, add database migrations, backup/restore drills, robust distributed rate limiting, monitoring/alerts, abuse controls, a recovery flow and a formal security review. The current in-process login throttling is per worker and resets on restart; it is a baseline, not production-grade distributed rate limiting.


## MCP outbound gateway

The MCP client is locked unless an authenticated outbound gateway is configured. The standalone gateway source and deployment requirements are in `gateway/`. It requires a host that supports raw TCP/TLS CONNECT traffic on port 443; a regular HTTP web service is not sufficient. Set `MCP_EGRESS_PROXY` and `MCP_EGRESS_PROXY_TOKEN` privately in the CheezyT app, and use the same token on the gateway. Keep both `MCP_ENABLED` and `MCP_EGRESS_GUARD` false until the gateway is deployed, verified and independently reviewed.

## Image generation provider

CheezyT supports Cloudflare Workers AI for image generation. Cloudflare is the default and only automatic image provider. The legacy OpenAI-compatible image provider is used only when `IMAGE_PROVIDER=openrouter` or `IMAGE_PROVIDER=openai-compatible` is explicitly set, so a missing Cloudflare token will not silently trigger a potentially billed provider. The default model is `@cf/black-forest-labs/flux-1-schnell`; set `CLOUDFLARE_IMAGE_MODEL` to override it.

Cloudflare's current Workers Free allocation includes 10,000 Neurons per day at no charge. Usage beyond that allocation is not available on the Workers Free plan; Cloudflare documents a paid-plan requirement for higher usage. CheezyT does not automatically upgrade or enable billing. The app's own free-account limit remains 10 successful image actions per UTC day, shared with photo analysis. Cloudflare's daily allowance resets at 00:00 UTC. See the [official pricing page](https://developers.cloudflare.com/workers-ai/platform/pricing/) and [FLUX.1 schnell model documentation](https://developers.cloudflare.com/workers-ai/models/flux-1-schnell/).

To configure Cloudflare, set `CLOUDFLARE_ACCOUNT_ID` and a private API token with the Workers AI permissions Cloudflare requires in the host's secret environment settings. Never put the token in frontend code, a public repository, or chat. If Cloudflare is not configured, CheezyT falls back to the existing OpenAI-compatible image provider settings. Vision analysis remains on the configured OpenAI-compatible vision provider and is not automatically moved to Cloudflare.
