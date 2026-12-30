# Simulora Public Launch Playbook (10k-Star Checklist)

Everything in this repository is pre-built for a high-trust, high-velocity open-source launch. Follow this checklist before making the repository public.

---

## 1. Repository Settings on GitHub (5 Minutes)

1. **Rename repo slug** (if still `or-simul`) → `simulora`.
2. **Replace `<your-org>` / `OWNER` placeholders:**
   - Update `<your-org>` in `README.md` and `docs/admin-guide.md`.
   - Update `OWNER` in `.github/ISSUE_TEMPLATE/config.yml`.
3. **Set Repository "About" Description** (Settings / right sidebar):
   > `Open-source, chat-first operations planning & discrete-event simulation powered by Google OR-Tools and SimPy. Verified, deterministic, zero-hallucination.`
4. **Add GitHub Topics** (discoverability gold):
   `operations-research` · `or-tools` · `simpy` · `discrete-event-simulation` · `simul8-alternative` · `supply-chain` · `shift-scheduling` · `3d-bin-packing` · `logistics` · `optimization` · `self-hosted` · `fastapi` · `threejs` · `duckdb` · `apache-2`
5. **Upload the Social Preview Card:**
   - Go to **Settings → General → Social preview → Edit → Upload an image**.
   - Upload [`docs/assets/social-preview.png`](assets/social-preview.png) (exact `1280×640` PNG).
6. **Enable Community Features:**
   - Enable **GitHub Discussions** (categories: *Announcements*, *Q&A*, *Show & Tell / Domain Packs*, *Ideas*).
   - Enable **Private Vulnerability Reporting** under *Settings → Code security & analysis*.
   - Protect `main` branch and require the `ci` workflow (`backend`, `web`, `connectors`, `end-to-end`) to pass before merging.
7. **Publish `v0.1.0` GitHub Release:**
   - Tag `v0.1.0` and paste highlights from `CHANGELOG.md`.

---

## 2. High-Impact Visuals to Record Before Launch Day

Repos that cross 10,000 stars almost always show **motion** within the first 5 seconds. Record two short, crisp 15–30 second `.mp4` / `.gif` clips (clean browser window, 1280×720, zero personal data) and drop them right below the README hero banner:

1. **Clip 1 — Live Odoo → Simulora Refresh & Compare (20s):**
   Show the shift plan flagging 30 missing play kits → update stock in Odoo → click **Read again and make a new version** → show green *"Every order can be finished in time"* + **Compare** diff + **How it was worked out** SHA-256 fingerprint check.
2. **Clip 2 — Interactive 3D Container & Pallet Loading (15s):**
   Orbit the Three.js container → drag the **Pallet X of Y** loading-order slider → click a pallet to zoom into carton layers → drag the **Layer X of Y** slider.

*(GitHub natively renders drag-and-dropped `.mp4` videos inline in `README.md` with autoplay/loop controls!)*

---

## 3. Ready-to-Post Launch Copy

### Show HN (Hacker News)
- **Title:** `Show HN: Simulora – Open-source Simul8 alternative with OR-Tools, SimPy, and zero-hallucination chat`
- **First Comment (Author's Note):**
  > Hi HN! I built **Simulora** (Apache-2.0) because operations teams—shift leads, warehouse supervisors, logistics planners—are stuck choosing between $$$$ legacy simulation suites (Simul8/AnyLogic), fragile Excel sheets, or LLM chatbots that cheerfully hallucinate impossible schedules.
  >
  > **How Simulora works under the hood:**
  > 1. **The AI never writes solver code.** It populates typed scenario schemas via tools; Google OR-Tools (CP-SAT) optimizes and SimPy stress-tests hundreds of stochastic runs in an air-gapped worker with zero AI keys.
  > 2. **Closed-loop resilience:** OR-Tools starts from the cheapest plan; SimPy hits it with absences, task variance, and transit delays; OR-Tools adds capacity right where bottlenecks break until reliability hits your target (e.g. 80% on-time) within a cost cap.
  > 3. **Independent verification & SHA-256 repeatability:** A completely separate verifier (zero shared code with the solver) checks every rule. Fixed work limits + fixed seeds mean the same input gives the exact same plan—verifiable with one click.
  > 4. **Honest AI guardrails:** Every value the user didn't give is flagged under "What it assumes", and every number in a reply is checked against tool outputs.
  > 5. **Live read-only data:** Works with Excel/CSV, Odoo 18/19, PostgreSQL, SQL Server, REST, and OData using parameterized DuckDB shaping (never raw LLM SQL), plus multi-tenant Postgres RLS, OIDC SSO, and an interactive Three.js 3D container/pallet loader.
  >
  > You can run it locally in ~60 seconds with Docker Compose (the built-in Shift Planning and 3D Load Planning examples need no AI key at all). Would love feedback from OR engineers, SimPy users, and anyone running real warehouse/shift ops!

### Reddit (`r/operationsresearch`, `r/selfhosted`, `r/Python`, `r/supplychain`)
- Tailor the lead paragraph to each community:
  - `r/operationsresearch`: Emphasize the decoupled block engine (`flow`/`stock`/`people`/`rules`), deterministic CP-SAT `interleave_search` work limits, SimPy-steered optimization with disjoint selection vs. reporting seeds, and independent `verify.py`.
  - `r/selfhosted`: Emphasize Apache-2.0, Docker Compose, Postgres RLS multi-tenancy, OIDC SSO, Ollama/vLLM local-only LLM option, read-only connectors with SSRF guard, and Excel export.
  - `r/Python`: Emphasize Python 3.12 + OR-Tools + SimPy + FastAPI + DuckDB + PgQueuer + Genkit + `uv`.

### X / LinkedIn Launch Thread
- **Hook:** *"We built an open-source, chat-first alternative to Simul8—powered by Google OR-Tools + SimPy—where the AI is forbidden from writing solver code or inventing numbers."*
- Attach the 3D container slider video + `docs/assets/architecture.svg`.
- Highlight the 4 pillars: Optimize↔Simulate loop, Zero-shared-code Verifier, SHA-256 Repeatability, Live Odoo/Postgres/Excel connectors.
