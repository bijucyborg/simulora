# Changelog

All notable changes to **Simulora** will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] - 2026-12-29

### Added
- **Rebranded as Simulora:** Complete identity, documentation suite (End-User Guide, Administrator Guide, Architecture Guide), logos, social preview, and community templates.
- **Composable Block Engine & Simulation-Guided Planning:**
  - Modular `flow`, `stock`, `people`, and `rules` blocks balanced generically by `backend/engine/`.
  - Multi-round Google OR-Tools CP-SAT optimization steered by SimPy Monte Carlo stress testing.
  - Independent zero-shared-code rule verifier (`verify.py`) and automated sanity tests (`engine/check.py`).
  - Deterministic work-unit limits, fixed PRNG seeds, and SHA-256 fingerprints (`input`, `result`, `code`) with one-click re-run comparison.
- **Domain Packs:**
  - **Shift Planning:** Multi-skill staffing, station limits, material shortage reporting, reliability-buffered rosters, and Excel export.
  - **3D Load Planning:** Carton-to-pallet, 3D pallet-to-container packing, road/rail/sea departure booking, interactive Three.js 3D viewer with step-by-step loading slider, and accessible text loading lists.
- **Zero-Hallucination AI Assistant:**
  - Powered by Genkit with support for Google Gemini, Anthropic Claude, OpenAI, Amazon Bedrock, Google Cloud Vertex AI, Microsoft Foundry, and OpenAI-compatible servers (Ollama, vLLM).
  - Automatic provenance tracking (flags every assumed value) and numeric grounding checks.
  - Full raw inspection & JSON export for both chat tool calls ("Show every call") and solver runs ("Show the raw record").
- **Read-Only Data Connectors & Safe Shaping:**
  - Excel/CSV uploads, Odoo ERP (via isolated Apache-2.0 Node connector service), PostgreSQL, SQL Server, REST, and OData.
  - Integrator allowlisting (`What may be read`), field-name PII masking, DuckDB parameterized data shaping, and SSRF protection (`BLOCK_PRIVATE_NETWORKS`).
- **Multi-Tenant Enterprise Platform:**
  - Personal and team workspaces isolated by PostgreSQL Row-Level Security (`simulora_app`).
  - Role-based access control (`Viewer`, `Planner`, `Integrator`, `Admin`, `Owner`).
  - Argon2 passwords, one-time invitation/password-reset links (no mail server required), and OpenID Connect SSO (Entra, Google, Okta, Keycloak).
  - WCAG 2.2 AA accessible interface with Atkinson Hyperlegible Next typography.
  - Full live demo stack (`compose.demo.yaml`) with Odoo 18, mock workforce planner, and mock TMS, plus `scripts/start.sh`, `scripts/stop.sh`, and `scripts/backup.sh`.
