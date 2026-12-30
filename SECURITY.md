# Security Policy

Security and operational trust are foundational to **Simulora**. We appreciate responsible disclosure of any potential vulnerability.

## Supported Versions

| Version | Supported |
| :--- | :---: |
| `0.1.x` / `main` | ✅ |

## Reporting a Vulnerability

**Please do not report security vulnerabilities through public GitHub issues or discussions.**

Instead, report them privately via **GitHub Private Vulnerability Reporting** (*Security → Advisories → Report a vulnerability*) on this repository.

Please include:
- A clear description of the vulnerability and its potential impact.
- Step-by-step reproduction instructions or a minimal proof of concept.
- Affected component(s) (e.g., `backend/app/`, `backend/connect/`, `connectors/`, `web/`, Docker configuration).

### What to Expect
- **Acknowledgement:** Within 48 hours of receiving your report.
- **Triage & Update:** Within 5 business days with severity assessment and remediation plan.
- **Coordinated Disclosure:** We will work with you to validate the fix and credit you in the release notes (unless you prefer to remain anonymous).

---

## Security Architecture Highlights

Simulora includes multiple layers of built-in security controls:

- **PostgreSQL Row-Level Security (RLS):** The application runs under the restricted `simulora_app` role (`NOSUPERUSER NOBYPASSRLS`) and enforces workspace isolation inside PostgreSQL itself.
- **Air-Gapped Solver Worker:** The `worker` service runs OR-Tools and SimPy without access to any AI provider API keys.
- **SSRF Protection:** Outbound connector requests pin resolved DNS addresses, refuse cloud metadata and link-local IPs, disable HTTP redirects, and block all RFC 1918 private networks when `BLOCK_PRIVATE_NETWORKS=true`.
- **Read-Only Connectors & Safe Shaping:** Business system connectors only allow read actions; DuckDB data shaping uses parameterized steps rather than raw SQL queries.
- **Credential Protection:** Passwords use Argon2; sessions and invite/reset links are stored as SHA-256 hashes; saved API keys and connector secrets are encrypted with `SECRET_KEY` and bound to their target provider/host; raw connector and provider errors are never logged or returned.
- **Web Hardening:** Strict `Content-Security-Policy`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, CSRF origin validation, and formula-injection-safe Excel exports.

## Deployment Hardening Checklist

Before exposing Simulora beyond localhost, verify:
- [ ] Placed behind a TLS reverse proxy with `PUBLIC_URL=https://...` set in `.env`.
- [ ] Port `8080` remains bound strictly to `127.0.0.1` (not `0.0.0.0`).
- [ ] Strong unique random values generated for `POSTGRES_PASSWORD`, `APP_DB_PASSWORD`, and `SECRET_KEY`.
- [ ] `BLOCK_PRIVATE_NETWORKS=true` enabled if hosting for multiple tenants or untrusted networks.
- [ ] Connected business systems use strictly **read-only** credentials.
- [ ] `compose.demo.yaml` is **never** deployed in production.

See the [Administrator Guide](docs/admin-guide.md) for complete hardening instructions.
