# Simulora Administrator & Operations Guide

This guide covers deploying, securing, configuring, backing up, and operating **Simulora** in self-hosted and enterprise environments.

---

## Table of Contents

1. [Deployment Architecture](#1-deployment-architecture)
2. [Prerequisites & Resource Sizing](#2-prerequisites--resource-sizing)
3. [Quick Installation & Bootstrap](#3-quick-installation--bootstrap)
4. [Environment Variables Reference](#4-environment-variables-reference)
5. [Production Hosting & HTTPS Reverse Proxy](#5-production-hosting--https-reverse-proxy)
6. [Security Architecture & Hardening](#6-security-architecture--hardening)
7. [Workspaces, RBAC & Account Recovery](#7-workspaces-rbac--account-recovery)
8. [Single Sign-On (OpenID Connect / OIDC)](#8-single-sign-on-openid-connect--oidc)
9. [AI Model Providers & Data Boundaries](#9-ai-model-providers--data-boundaries)
10. [Business System Connectors & Network Safety](#10-business-system-connectors--network-safety)
11. [Backups, Restores & Upgrades](#11-backups-restores--upgrades)
12. [Health Checks, Monitoring & Troubleshooting](#12-health-checks-monitoring--troubleshooting)

---

## 1. Deployment Architecture

A standard Simulora deployment (`compose.yaml`) runs five tightly scoped containers:

| Service | Image / Runtime | Network Exposure | Purpose |
| :--- | :--- | :--- | :--- |
| **`postgres`** | `postgres:17-alpine` | Internal only | Primary datastore (`simulora` DB) with Row-Level Security (RLS) and `pgqueuer` job queue. |
| **`migrate`** | `simulora` (Python 3.12) | Internal only (one-shot) | Runs Alembic schema migrations, installs/upgrades `pgqueuer`, and provisions the restricted `simulora_app` role. |
| **`api`** | `simulora` (FastAPI + built React SPA) | `127.0.0.1:8080` → `8000` | Serves the web UI, REST/SSE API, authentication, OIDC SSO, and Genkit AI assistant. **Only service with AI keys.** |
| **`worker`** | `simulora` (`python -m app.worker`) | Internal only | Consumes queued planning jobs from `pgqueuer` and executes OR-Tools + SimPy + independent verifier. **Receives zero AI API keys.** |
| **`connectors`** | `simulora-connectors` (Node 22) | Internal only (`:8100`) | Isolated read-only connector bridge for Odoo ERP (using Apache-2.0 Prismatic components). |

> **Demo Stack (`compose.demo.yaml`):** Adds a real Odoo 18 instance (`erp` + `erp-db`), a mock workforce planner & TMS (`example-systems`), and a seeding job (`example-data`). **Never use `compose.demo.yaml` in production** — the demo Odoo uses public `admin/admin` credentials.

---

## 2. Prerequisites & Resource Sizing

- **Container Runtime:** Docker Engine 24+ (with Docker Compose v2) or Podman with Compose.
- **Minimum Specs (Core Stack):** 2 vCPU, 2 GB RAM, 10 GB disk.
- **Recommended Production Specs:** 4+ vCPU, 4–8 GB RAM, SSD storage for PostgreSQL.
  - The `worker` runs one planning job at a time (`concurrency_limit=1`) because OR-Tools and SimPy utilize CPU intensively during multi-round searches. To increase throughput for large teams, scale `worker` replicas horizontally (`docker compose up -d --scale worker=2`).
  - Note that Argon2 password hashing reserves 64 MB per concurrent check (bounded by a semaphore of 2 in `api`).
- **Demo Stack Overhead:** Add 1.5–2 GB RAM if running `compose.demo.yaml` (Odoo 18 + second Postgres instance).
- **Intel Mac (Colima) Note:** Colima on Intel Macs reads the virtual clock (`hpet`) significantly slower, which can slow OR-Tools by ~4×. Benchmark solver timings on native Linux containers (2+ CPUs) for production sizing.

---

## 3. Quick Installation & Bootstrap

### Step 1: Clone and Configure Secrets

```sh
git clone https://github.com/bijucyborg/simulora.git
cd simulora
cp .env.example .env
chmod 600 .env
```

Generate cryptographically strong secrets and add them to `.env`:

```sh
echo "POSTGRES_PASSWORD=$(openssl rand -hex 24)"
echo "APP_DB_PASSWORD=$(openssl rand -hex 24)"
echo "SECRET_KEY=$(openssl rand -base64 32 | tr '+/' '-_')"
```

> **CRITICAL:** Back up `SECRET_KEY` securely in your password manager or secrets vault. `SECRET_KEY` encrypts all workspace AI API keys, OIDC client secrets, and business system credentials stored in PostgreSQL. If lost, stored credentials cannot be decrypted and must be re-entered.

### Step 2: Build and Start the Stack

```sh
docker compose up -d --build --wait
```

Wait for `migrate` to complete and `api`, `worker`, and `connectors` to report healthy.

### Step 3: Claim the Installation Owner Account

On first boot (when zero users exist), Simulora prints a **one-time setup code** to the `api` container logs:

```sh
docker compose logs api | grep "setup code"
```

Open `http://localhost:8080` (or your HTTPS `PUBLIC_URL`), enter the setup code, and create the first account. This first account becomes the **Installation Owner** and the Admin of the initial workspace.

---

## 4. Environment Variables Reference

| Variable | Required | Default | Description |
| :--- | :---: | :--- | :--- |
| `POSTGRES_PASSWORD` | **Yes** | — | Password for the `simulora` PostgreSQL superuser/owner role (used only by `postgres` and `migrate`). |
| `APP_DB_PASSWORD` | **Yes** | — | Password for the restricted `simulora_app` PostgreSQL role (used by `api` and `worker`). |
| `SECRET_KEY` | Recommended | `""` | URL-safe base64 32-byte Fernet key encrypting stored AI keys, OIDC secrets, and system credentials. Required to save secrets via the UI. |
| `PUBLIC_URL` | Prod: **Yes** | `http://localhost:8080` | External URL where users access Simulora (e.g., `https://plan.example.org`). Enables `Secure` cookies when `https://`, validates CSRF `Origin` headers, and builds the OIDC redirect URI. |
| `SIMULORA_PORT` | No | `8080` | Host port on `127.0.0.1` mapped to the API container's port `8000`. |
| `SIMULORA_VERSION` | No | `dev` | Docker image tag used by `compose.yaml`. |
| `BLOCK_PRIVATE_NETWORKS` | Prod/SaaS: **Yes** | `""` | Set to `true` to prevent business system connectors from resolving or connecting to RFC 1918 / private / loopback IPs (SSRF protection). |
| `GEMINI_API_KEY` | No | `""` | Optional environment-level fallback API key for Google Gemini. |
| `ANTHROPIC_API_KEY` | No | `""` | Optional environment-level fallback API key for Anthropic Claude. |
| `OPENAI_API_KEY` | No | `""` | Optional environment-level fallback API key for OpenAI. |
| `CONNECTOR_URL` | No | `http://connectors:8100` | Internal URL of the Node.js connector bridge. |

---

## 5. Production Hosting & HTTPS Reverse Proxy

By design, `compose.yaml` binds the API strictly to **`127.0.0.1:8080`**. Never expose port 8000/8080 directly over plain HTTP—passwords and session cookies must only traverse TLS.

Always set `PUBLIC_URL=https://plan.example.org` in `.env` so Simulora marks session cookies `Secure` and enforces exact origin matching.

### Option A: Caddy (Automatic HTTPS)

```caddyfile
plan.example.org {
    reverse_proxy 127.0.0.1:8080 {
        flush_interval -1
    }
}
```

### Option B: Nginx (with SSE Streaming Support)

Simulora streams chat progress over Server-Sent Events (SSE). Disable proxy buffering on `/api/` so users see live progress steps immediately:

```nginx
server {
    listen 443 ssl http2;
    server_name plan.example.org;

    ssl_certificate     /etc/letsencrypt/live/plan.example.org/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/plan.example.org/privkey.pem;

    client_max_body_size 25m;

    location / {
        proxy_pass http://127.0.0.1:8080;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;

        # Required for SSE chat streaming and long-running refreshes
        proxy_buffering off;
        proxy_cache off;
        proxy_read_timeout 600s;
    }
}
```

---

## 6. Security Architecture & Hardening

Simulora is engineered with defense-in-depth defaults:

- **Database-Enforced Multi-Tenancy (PostgreSQL RLS):** The `api` and `worker` services connect as `simulora_app` (`NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE`). Every workspace-scoped table (`model_settings`, `conversations`, `systems`, `scenarios`, `runs`, `activity`, `data_sets`) enforces Row-Level Security via `app.workspace` set per transaction. Even a bug in application code cannot leak rows across workspaces.
- **Air-Gapped Planning Worker:** The `worker` container receives **no AI API keys**. Deterministic OR-Tools and SimPy runs execute completely isolated from LLM providers.
- **Credential & Password Hygiene:**
  - Passwords are hashed with **Argon2** (minimum 12 characters, constant-time verification for unknown emails, brute-force rate limiting: 10 attempts per 15-minute window).
  - Session tokens, invitation links, and password-reset links are stored only as **SHA-256 hashes**.
  - Stored AI keys, OIDC secrets, and system credentials are encrypted at rest with `SECRET_KEY` (Fernet) and bound to their exact provider/endpoint/host so a saved key can never be redirected to a different server.
- **HTTP Security Headers & CSRF:** Every response sets `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, strict `Content-Security-Policy` (`default-src 'self'; object-src 'none'; frame-ancestors 'none'`), `Cache-Control: no-store` on `/api/`, and strict `Origin` / `Sec-Fetch-Site` verification on all mutating requests.
- **SSRF Protection:** All outbound web and database connections pass through `backend/connect/net.py`, which resolves DNS once, refuses cloud metadata endpoints (`169.254.169.254`, `fd00:ec2::254`, `100.100.100.200`, `168.63.129.16`), blocks link-local/multicast/unspecified ranges, disables HTTP redirects, pins the resolved IP on the connection (preventing DNS rebinding), and blocks all private RFC 1918 networks when `BLOCK_PRIVATE_NETWORKS=true`.
- **Zero Formula Injection in Excel:** All string cells exported via `openpyxl` are explicitly forced to string data type (`data_type = "s"`), preventing spreadsheet formula injection.

---

## 7. Workspaces, RBAC & Account Recovery

### Hierarchy & Isolation
- **Installation Owner:** The first registered user. Can configure company-wide OIDC SSO, create team workspaces, and issue password reset links for members.
- **Team Admin:** Can manage members, invitations, roles, AI model configuration, activity logs, and rename/delete their team workspace. Any Team Admin can also create new team workspaces.
- **Personal Workspaces:** Automatically created for every user (`personal_for = user.id`). Refuses additional members. Only the Owner can generate password reset links for other accounts (because resetting a password grants access to that user's personal workspace).

### Session & Link Lifetimes
| Token Type | Lifetime | Properties |
| :--- | :--- | :--- |
| Session cookie (`simulora_session`) | 14 days | `HttpOnly`, `SameSite=Lax`, `Secure` under HTTPS |
| Workspace invitation link | 7 days | Single-use (atomically deleted on redemption) |
| Password reset link | 1 day | Single-use, invalidates other sessions on password change |
| OIDC login state (`simulora_sso`) | 10 minutes | Bound to originating browser cookie + PKCE `S256` |

### Quick 1-Command Local Setup (Optional)

For local evaluation or single-node setup without manually generating `.env`:

```sh
./scripts/quickstart.sh             # generates .env secrets, builds locally, prints setup code
./scripts/quickstart.sh --prebuilt  # pulls prebuilt multi-arch GHCR images (no local build)
```

### Scoped Workspace API Keys (MCP & SDK)

Workspace Admins can issue revocable, workspace-scoped Bearer API keys (`sim_...`) under **API keys & MCP** in the sidebar:
- Keys are stored strictly as **SHA-256 hashes** inside the RLS-walled `api_tokens` table.
- Keys are limited to `planner` or read-only `viewer` roles and **never** grant `admin` or cross-workspace access.
- Every key creation and revocation is recorded in the workspace activity log.

### Owner Lockout Recovery
If the Installation Owner forgets their password or loses access, generate a one-time reset link directly from the server:

```sh
docker compose exec api python -m app.auth reset owner@example.org
```

Open the printed URL in a browser to set a new password.

---

## 8. Single Sign-On (OpenID Connect / OIDC)

Simulora supports any standard OpenID Connect provider with discovery (`/.well-known/openid-configuration`), including **Microsoft Entra ID**, **Google Workspace**, **Okta**, and **Keycloak**.

### Setup Steps
1. Ensure `PUBLIC_URL` is set to your `https://` address and `SECRET_KEY` is configured in `.env`.
2. In your Identity Provider, register a new Web/OIDC application:
   - **Redirect URI:** `<PUBLIC_URL>/api/sso/callback` (exact value is also shown in the Simulora UI)
   - **Grant Type:** Authorization Code with PKCE (`S256`)
   - **Scopes:** `openid profile email`
3. In Simulora, sign in as the **Installation Owner**, click your name in the bottom-left sidebar, and expand **Company sign-in**.
4. Enter:
   - **Issuer URL** (must match the `issuer` field in `/.well-known/openid-configuration` exactly; HTTPS required)
   - **Client ID** and **Client Secret** (optional for public PKCE clients)
   - **Button label** (e.g., `Microsoft Entra` or `Company account`)
5. Click **Check and save**. Simulora verifies discovery metadata immediately before saving.

### Identity Matching & Onboarding Policy
- Accounts are matched strictly by `(issuer, subject)` — **never by email address** (preventing account takeover via reassigned emails).
- A company account alone does not auto-provision workspace access. New users must open a workspace invitation link and click the SSO button to join; existing password users can link their company account from their **Account** page.

---

## 9. AI Model Providers & Data Boundaries

AI models are configured **per workspace** by an Admin under **AI model** (or supplied via `.env` as fallback for Google/Anthropic/OpenAI).

| Provider | Configuration Fields | Auth Method |
| :--- | :--- | :--- |
| **Google Gemini** | Model (e.g. `gemini-2.5-flash`) | API Key |
| **Anthropic Claude** | Model | API Key |
| **OpenAI** | Model | API Key |
| **Amazon Bedrock** | Model, AWS Region | Optional API key or host AWS IAM identity |
| **Google Cloud Vertex AI** | Model, GCP Project, Region | Host GCP ADC / Workload Identity (no API key) |
| **Microsoft Foundry** | Deployment name, Endpoint URL | Optional API key or host Azure Managed Identity |
| **OpenAI-Compatible (Ollama, vLLM, LiteLLM)** | Model, Base URL | Optional API key — **keeps all prompts inside your network** |

### What Data Is Sent to the AI Model?
- Chat messages, scenario assumptions, and summarized plan results needed to answer the user (which may include worker names and order labels in the scenario).
- When matching a connected business system or uploaded file, the assistant sees column/field names and a small sample of rows with PII fields (names, emails, phones, addresses, etc.) automatically masked by field name (`backend/connect/mask.py`).
- **For strict data residency / air-gapped environments:** Point Simulora to a self-hosted **Ollama** or **vLLM** endpoint via the *Own server* provider, or use the worked examples / direct system planning without configuring any AI model.

---

## 10. Business System Connectors & Network Safety

- **Always use read-only database/API accounts** when connecting Odoo, PostgreSQL, SQL Server, REST, or OData systems.
- **Integrator Allowlisting:** Connecting a general database or API does not automatically expose it to the AI assistant. An **Integrator** or **Admin** must explicitly tick which tables/collections are readable (`What may be read`). Changing the host, address, or account automatically clears previous allowlists.
- **Error Sanitization:** Raw connector errors are never returned to users or logged (preventing accidental credential leakage such as Odoo XML-RPC tracebacks).
- **TLS for Databases:** PostgreSQL and SQL Server connections default to `tls=True` and refuse unencrypted connections unless explicitly configured otherwise.
- **Multi-Tenant / Public Deployments:** Always set `BLOCK_PRIVATE_NETWORKS=true` in `.env` so users cannot probe internal LAN hosts or cloud metadata services.

---

## 11. Backups, Restores & Upgrades

### Creating a Backup
Run before every upgrade and on a daily cron schedule:

```sh
./scripts/backup.sh
```

This creates a custom-format PostgreSQL dump with `0600` permissions in `backups/simulora-<YYYYMMDD-HHMMSS>.dump`. Also back up `.env` (specifically `SECRET_KEY`) separately in an encrypted vault.

### Restoring a Backup
To restore into a fresh or empty PostgreSQL database and reapply `simulora_app` permissions:

```sh
docker compose up -d --wait postgres
docker compose exec -T postgres pg_restore -U simulora -d simulora --clean --if-exists --no-acl < backups/<filename>.dump
docker compose up -d --wait
```

Running `docker compose up -d --wait` triggers the `migrate` service, which restores all grants for `simulora_app` and updates schema/queue state automatically.

### Upgrading Simulora

```sh
./scripts/backup.sh
git pull
docker compose up -d --build --wait
```

`migrate` runs automatically before `api` and `worker` start. Any in-flight or queued jobs in `pgqueuer` resume cleanly once `worker` restarts.

> **Upgrading from an older `or-simul` installation:** If you have an existing PostgreSQL volume initialized with user/database `orsimul`, either export via `pg_dump -U orsimul -Fc orsimul > backup.dump` and restore into a fresh Simulora volume, or keep `DB_USER=orsimul` / `DB_NAME=orsimul` overrides in a `compose.override.yaml` during migration.

---

## 12. Health Checks, Monitoring & Troubleshooting

### Health Endpoints & Probes

| Component | Check | Expected Response |
| :--- | :--- | :--- |
| **API Liveness** | `GET http://127.0.0.1:8080/health/live` | `200 {"status": "ok"}` |
| **API Readiness** | `GET http://127.0.0.1:8080/health/ready` | `200 {"status": "ok"}` (verifies DB reachability, Alembic head revision, and `pgqueuer` tables; `503` otherwise) |
| **Connectors** | `GET http://connectors:8100/health` (internal) | `200 OK` |
| **Worker Heartbeat** | File mtime `/tmp/simulora-worker-alive` inside `worker` | Updated every 10 seconds (unhealthy if > 30s stale) |

### Common Troubleshooting

| Symptom | Cause & Fix |
| :--- | :--- |
| **`/health/ready` returns 503** | Database is starting or migrations did not finish. Check `docker compose logs migrate`. |
| **Plans stay stuck in "Waiting to start"** | Check `docker compose ps worker` and `docker compose logs worker`. Ensure `worker` is healthy and has enough memory. |
| **Cannot save AI keys or SSO secret in UI** | `SECRET_KEY` is missing or invalid in `.env`. Generate one with `openssl rand -base64 32 \| tr '+/' '-_'` and restart `api`. |
| **403 "This request came from another website"** | `PUBLIC_URL` does not match the hostname/scheme users visit in their browser. Set `PUBLIC_URL=https://your-domain` and ensure your proxy forwards the `Host` header. |
| **Chat hangs without streaming steps** | Reverse proxy is buffering SSE responses. Add `proxy_buffering off;` (Nginx) or `flush_interval -1` (Caddy). |
| **System connection refused ("This address cannot be used")** | Either the target is a cloud metadata/link-local IP, or `BLOCK_PRIVATE_NETWORKS=true` is blocking an internal address. |
