# وابل · Wabel web platform

**DevFest Algiers 2026 · web application and backend**

A household can describe several needs in one message, through the web. A synthetic gateway fixture demonstrates how offline requests enter the coordination workflow. Coordinators see each request once, decide who responds, reserve available
supplies, and record what was actually delivered. The dashboard answers **who is still waiting,
for what, and which team is responsible**. Everything works with the language model switched off.

> The implementation brief (organizer requirements and our design decisions) is in
> [docs/dashboard/README.md](docs/dashboard/README.md). All data in this repository is synthetic.

## Team submission checklist (the team owns the final submission)

- [ ] 4–5 page solution document
- [ ] Algeria pilot plan
- [ ] Impact measures
- [ ] 3–5 minute video
- [x] Working source, migrations, seed data, `.env.example`, tests, solution diagram (below)
- [x] Disclosure of libraries and AI assistance ([below](#libraries-and-ai-assistance))

---

## Start without Docker

Use the **native launcher** on a laptop with Python, Node.js and PostgreSQL already installed. It preserves PostgreSQL row locks, the allocation workflow and Alembic migrations. The challenge gives teams the choice of stack and asks for a reproducible installation. The engineering SRS proposes Compose for deployment. Both launch paths run the same application. [Challenge, pp. 5–6](../docs/2.%20DevFest%20challenge%20-%20Connected%20Relief.pdf) · [Engineering SRS](../docs/Connected_Relief_SRS.md)

### First-time setup

Run these commands on Linux or macOS as your regular user, starting at the **Git repository root**. Use Python **3.11 or 3.12** for the pinned wheels, Node.js with npm (the container build uses Node 22), and PostgreSQL server tools. Compose uses PostgreSQL 16. The native workflow was verified with PostgreSQL 18.7, Python 3.11 and Node 26 on Manjaro.

```bash
cd track-a-web
python3 --version
node --version
npm --version
postgres --version
command -v initdb pg_ctl

python3 -m venv .venv
.venv/bin/python -m pip install --no-cache-dir --only-binary=:all: -r backend/requirements.lock
(cd web && npm ci --no-audit --no-fund --cache "${TMPDIR:-/tmp}/ighatha-npm-cache" && npm run build)
.venv/bin/python scripts/init_demo.py
.venv/bin/python scripts/local_demo.py
```

Open **http://127.0.0.1:8000**. To check the database, visit **http://127.0.0.1:8000/api/v1/health**. Both `status` and `database` should read `ok`. The interface opens in Arabic. For the English demo, choose **English → Sign in** and use `coord` with the local demo password printed by `init_demo.py`. The role table below lists volunteer and admin logins. For a first exercise, submit a synthetic request through **Request assistance**, then open the coordinator’s **Inbox** and find that request.

### Stop and restart

Press **Ctrl+C** in the launcher terminal to stop both the web server and its PostgreSQL process. Data persists under `.local-demo/pgdata/`. To restart from `track-a-web/`, run the launcher again.

```bash
.venv/bin/python scripts/local_demo.py
```

The launcher listens on `127.0.0.1:8000`, uses a private Unix socket for PostgreSQL, and starts with language-model calls disabled. It creates and seeds the demo database on first launch. Rerun `scripts/init_demo.py` with the project Python to display the same credentials. If the project database is already running and the dashboard is stopped, run `.venv/bin/python scripts/local_demo.py --reuse-database`. This mode checks the project data directory and leaves PostgreSQL running when the dashboard exits.

### Disk use

To check disk usage for the native demo, run the following from `track-a-web/`.

```bash
du -sh .venv web/node_modules web/dist .local-demo
```

### Optional Docker Compose deployment

With Docker Engine, Compose v2 and Python installed, run these commands from `track-a-web/`.

```bash
python3 scripts/init_demo.py
docker compose up --build
```

Open **http://localhost:8000**. The default Compose profile starts the app and PostgreSQL. Leave the optional model profile disabled to save space. Use `docker system df` to inspect image and build-cache usage. `docker compose down` stops the stack and retains its named database volume. The native demo and Compose use separate databases and both default to web port 8000. Stop one before starting the other.

**Demo accounts** (local only; the password is `DEMO_PASSWORD` in your `.env`, printed by `init_demo.py`):

| Login | Role |
|---|---|
| `coord` | Coordinator for the intake cell, Atlas and Amel |
| `store.atlas` | Warehouse manager with access to the Atlas depot |
| `coord.atlas` | Coordinator for Atlas only (scoping demo) |
| `vol.amel` | Volunteer, School Quarter, verified `delivery` |
| `vol.atlas` | Volunteer, Hall Quarter, verified `delivery`, `driving` |
| `vol.new` | Volunteer, unverified skill (eligibility demo) |
| `admin` | Organization and membership approval, sanitized audit. No access to narratives. |

### Try the workspaces

After sign-in, the header shows your current workspace and association. The selector lists only workspaces available to your account. Use **My contributions** to donate or manage your volunteer activity. A new volunteer application needs approval. An approved member can receive field access from an authorized coordinator. Emergency interventions also require responder authorization and a verified medical, first aid or rescue skill.

To explore the map without sharing your own location, use the browser's developer tools to override geolocation with a test location in the demo environment. From **Request assistance**, select **Emergency SOS**, set the priority and attach the test location. Submit a few requests near each other and sign in as `coord`. Select a marker or a queue entry to see the same case, or open it to review and assign. Reports without coordinates remain in the list. **All my associations** includes the intake cell. Selecting Atlas limits the display to Atlas access.

### Optional: AI Grid preview

Open `.env` in an editor and set `AIGRID_API_KEY=` yourself (never paste it into a chat or commit it). Then recreate the app container:

```sh
docker compose up -d --force-recreate app
```

With `LLM_MODE=auto` and `APP_MODE=demo`, **Review suggested needs** calls AI Grid
(`Qwen/Qwen3.8-27B`) for that explicit preview only. Without a key, or on any failure, the page
falls back to manual entry and **Send as written** is always available. Start-up never contacts a
provider. If your AI Grid instance's **How to use** panel shows a different base URL or model ID,
set `AIGRID_BASE_URL` / `AIGRID_MODEL`.

### Optional: private local model

Place GGUF weights (e.g. `Qwen/Qwen2.5-7B-Instruct-GGUF`) at `./models/relief.gguf`, set `LLM_MODE=local` in `.env`, then:

```sh
docker compose --profile local-llm up -d
docker compose up -d --force-recreate app
```

The `llm` service is internal (port not published). Local mode never sends AI Grid credentials and has no failover.

## 2. Demo path (≈ 4 minutes)

1. **Gateway request, twice.** Feed the synthetic verified school event through two gateways:
   ```sh
   docker compose exec app python -m app.demo_cli mesh-fixture --gateway gw-A
   docker compose exec app python -m app.demo_cli mesh-fixture --gateway gw-B   # result: duplicate
   ```
   Sign in as `coord` → **Inbox** shows **one** incident (source: phone gateway).
2. **Mixed Darija/French request.** Sign out (or use a private window) → **Request assistance** → type
   `في القاعة نحتاجو un kit d'eau و10 بطانيات`, area *Hall Quarter*. *Review suggested needs*
   (manual fallback without a key) → **Send as written** → receipt reference `CR-XXXXX-XXXXX`.
3. **Review.** As `coord`, open the school incident: *Edit* the line → item *Water kit* → *Confirm*; review urgency **High** with a reason.
   Open the hall incident: add lines *Water kit ×1* and *Blanket ×10*; review urgency **High**.
4. **Reserve stock.** Open the school request. On the *Water kit* line, choose *Reserve stock*, select the Amel depot lot and reserve one kit. Repeat for the hall with one kit from the Atlas depot. **Coverage** still shows zero deliveries until someone records a handover.
5. **Assign.** School → assign *Nadia (vol.amel)*. Hall → assign *Yacine (vol.atlas)*; on the *Blanket* line *Reserve stock* → Atlas lot, quantity 6.
6. **Deliver.** Sign in as `vol.amel` → **My tasks** → *Accept* → deliver 1. As `vol.atlas` → *Accept* → deliver 1 kit and 6 blankets.
7. **Shortfall.** As `coord` → **Coverage**: 2 water kits delivered, **4 blankets outstanding in Hall Quarter**, hall incident still open (resolution is refused while lines are unfulfilled).

The same flow is automated end to end in `backend/tests/test_workflow.py` (HTTP + PostgreSQL) and `web/e2e/flow.spec.ts` (browser).

## 3. Solution diagram

```mermaid
flowchart TD
    Public["Public request form (React, same origin)"] --> API
    Staff["Coordinator / responder / admin UI"] --> API
    Phones["Phone gateway"] -->|"signed CBOR (team codec)"| MeshRoute["/api/v1/mesh/events"]
    MeshRoute -->|"verify + decrypt Android v1"| MeshSvc
    Fixture["Verified fixture (tests, demo CLI)"] --> MeshSvc
    subgraph App["FastAPI modular monolith (backend/app)"]
      API["Thin routes /api/v1"] --> Services
      MeshSvc["services.mesh: dedupe, revisions, cancellation, outbox"] --> Services
      Services["Application services: auth/scope, intake, triage, inventory, people, planning, reports"]
      Services --> Planner["solver.plan(snapshot): SciPy milp / HiGHS, CPU only"]
      API --> Preview["adapters.llm.interpret(text): optional, zero writes"]
    end
    Services --> DB[("PostgreSQL: one transaction per mutation, row locks, constraints")]
    Preview -. "explicit preview only" .-> AIGrid["AI Grid (demo mode + key)"]
    Preview -. "LLM_MODE=local" .-> Llama["llama.cpp (internal Compose service)"]
```

**Runtime boundary.** The browser only calls its own origin (enforced with `Content-Security-Policy: default-src 'self'`). Fonts, translations, styles, scripts and map data are bundled locally. The coordinator map uses Leaflet with [local geographic data](../design/README.md). Panning and zooming send no coordinates to an external tile provider. The FastAPI Swagger UI is disabled because it loads remote assets; the contract is served at `/api/v1/openapi.json` and exported to [protocol/openapi.json](protocol/openapi.json). The only permitted external call is an explicitly enabled AI Grid preview, which sends the request text only: never mesh payloads, stock, assignments or history.

## 4. How it works

### Workflow and data integrity

`RECEIVED → TRIAGED → ASSIGNED → ACCEPTED → IN_PROGRESS → RESOLVED` (plus `CANCELLED`). Source revision, operational version, receipt status and cancellation status are separate columns. Receiving, reserving and delivering are three different records.

- **One transaction per mutation**, rows locked in a stable order (incident → need → lot → reservation → task), version checks (`expected_version` → `409 version_conflict`, and the UI keeps the user's unsaved input).
- **Constraints in the database**: `0 ≤ reserved ≤ on_hand`, `consumed + released ≤ allocated`, positive quantities, one active primary task per incident (partial unique index), unique mesh key `(owner_fingerprint, request_id)`, unique web `submission_id`, unique idempotency key per actor and operation.
- **Idempotency**: retryable writes take `Idempotency-Key`; same key and payload return the original result, a changed payload is `409`. Web intake retries reuse the `submission_id`.
- **Quantities** are computed at their own grain (no multiplying joins):
  `still needed = max(requested − delivered, 0)`, `open to allocation = max(still needed − active reservations − undelivered field custody, 0)`. Example: 10 requested, 6 reserved → 10 still needed, 4 open. After delivering 6 → 4 and 4.

### Offline gateway (server side)

`services.mesh.ingest_verified_event` deduplicates by event ID and signed digest (a changed digest is a conflict), applies full snapshots by source revision, stages an early wire UPDATE until CREATE arrives, keeps a terminal cancellation marker (an old or newer packet never revives it), flags stale events and changes to dispatched work, and blocks allocation until a coordinator reconciles changed quantities. The event, incident, audit entry and durable receipt work commit together. Every operational change on a mesh incident queues a status event in the outbox. `/mesh/updates` pages signed items for up to 32 incident keys with a cursor.

### Permissions (enforced on the server)

| Role | Can |
|---|---|
| Public | Submit a request, request a preview. Receives an opaque receipt; there is no public lookup by reference. |
| Coordinator | Incidents of the organizations they coordinate, plus incidents explicitly granted to those organizations. Inventory of those organizations only. Triage, needs, reservations, plans, assignment, reconcile, cancel, resolve. |
| Volunteer | Only incidents with a task assigned to them, with minimum details (no original narrative, no household link). Accept, decline (reason), start, record outcome or deliveries, request reassignment. |
| Warehouse manager (store.atlas) | Receive, adjust and quarantine stock at assigned warehouses, view the ledger and act on the appropriate side of a transfer. |
| Admin | Approve organizations and memberships, view the sanitized audit (no messages or reasons). No narrative access by role alone. |

Self-service signup creates a *pending volunteer* membership only. Passwords use Argon2id. Sessions are server-side and expiring, in HttpOnly SameSite=Lax cookies (`SECURE_COOKIES=true` behind HTTPS), with a CSRF token header on every authenticated change. Login, intake and preview are rate-limited. API responses are `no-store`.

### Allocation algorithm

`solver.plan(snapshot)` is a pure function (numeric data and opaque IDs; no I/O) that runs in a bounded worker thread outside database locks. Integer variables `x[w,n]` exist only for permitted, explicitly covered and reachable warehouse–need pairs. Binaries `y[n]` mark full coverage (`D·y ≤ q ≤ D − 1 + y`). The objective is lexicographic, solved stage by stage with `scipy.optimize.milp` (HiGHS, `mip_rel_gap=0`, 2 s shared budget), fixing each proven optimum before the next stage:

1. allocated critical units → high units → normal units
2. number of fully covered lines
3. Σ waiting-age × units (older first)
4. minimum Σ cost × units

Constant stages are skipped. A deterministic **nearest-first baseline** (urgency, oldest, ID; cheapest warehouse first) runs on the same snapshot and is shown side by side. If the solver times out, the better valid candidate is shown as *best found* or *fallback*. Approval rechecks authorization, need versions, lot versions, coverage, expiry and open demand under lock, then reserves lots earliest-expiry first. Any conflict rejects the whole plan with `409 plan_outdated` and reserves nothing.

### Language adapter

`adapters.llm.interpret(text)` supports `off | auto | aigrid | local`, with no failover. Requests go only to the configured destination, with redirects disabled, `trust_env=False` and a hard end-to-end deadline. Output is validated with strict Pydantic types (extra fields forbidden, bounded lengths, positive nullable counts), and suggestions whose evidence is not a verbatim phrase of the message are dropped. Missing key, quota, timeout or invalid JSON all return `status=manual`. A preview writes nothing. The coordinator confirms item, quantity, area and urgency before anything is allocated.

## 5. Tests

The native verification on Manjaro built and linted the frontend, served the public form and coordinator inbox in Chromium, and authenticated the coordinator, volunteer and admin roles. The backend suite passed 95 tests against a disposable PostgreSQL cluster. The one test for network isolation runs in the offline Compose profile. Restarting the native launcher reused the seeded database.

| Command | What it runs |
|---|---|
| `docker compose run --rm app python -m pytest` | Backend tests (the offline, Android and Chromium tests require separate setup) against a disposable `relief_test` database (the demo database is untouched), using real HTTP routes, Alembic migrations and PostgreSQL |
| `docker compose -p relief-offline -f docker-compose.yml -f docker-compose.offline.yml run --rm -e EXPECT_OFFLINE=1 app python -m pytest` | Same suite on an internal-only network, plus a guard test proving internet egress fails |
| `sh scripts/e2e.sh` | Playwright browser test (desktop and mobile) against a disposable stack on port 8001, model off |
| `docker compose run --rm app python -m app.check_extraction --live --synthetic-only` | **Opt-in** live model smoke test (6 synthetic cases). Run only when you choose to use your key. |

Frontend (from `web/`): `npm ci`, `npm run lint`, `npm run typecheck`, `npm run build`, `npx playwright install chromium`, `npm run test:e2e` (expects a running stack; `scripts/e2e.sh` handles that).

**Coverage of the acceptance tests**

| Area | Where |
|---|---|
| Duplicate event, out-of-order update, cancellation first, old packet cannot reopen | `tests/test_mesh.py` |
| Last kit reserved twice concurrently, same-key delivery applied once (sequential and concurrent), stale multi-line plan commits nothing, concurrent approvals, capacity under lock | `tests/test_concurrency.py` |
| Volunteer isolation, unverified or unavailable responders, unauthorized inventory, expired lots, CSRF, signup, admin without narratives | `tests/test_access.py` |
| 10/6/4 reconciliation, relays and multiple deliveries do not inflate counts, unknown quantities separate | `tests/test_reporting.py` |
| Malformed output, timeout, missing key, embedded instructions, late response, local mode schema and isolation | `tests/test_llm.py` (fake transport) |
| Solver regression set + 40 random instances vs exhaustive enumeration | `tests/test_solver.py` |
| Full demo flow with model off, persistence across restart | `tests/test_workflow.py`, `web/e2e/flow.spec.ts` |

**Interoperability tests.** The Kotlin tests create genuine source envelopes and decrypt returned receipts and staff updates. The Android Room test exercises two local encounters, a relay restart and the real HTTPS client. Verified JSON fixtures remain available for isolated business-rule regressions. See the [milestone report](../docs/implementation-status.md).

## 6. Limitations and pending integrations

- **Physical demonstration pending.** The production CBOR routes use the signed directory and protected gateway credential specified by `RELIEF_MESH_GROUP`. Missing keys result in a 503. The debug Android client can trust the training CA. Run the three-phone encounter sequence before accepting physical radio delivery.
- Live model quality is unmeasured (see above). The local GGUF model is not bundled.
- Rate limiting and the planner pool are in-process (single app container).
- Out of scope, as briefed: prediction, GPS tracking, warehouse transfers, QR scanning, recovery portal. Delivery corrections exist in the schema (`correction_of`) but have no UI.

## 7. Repository layout

```
backend/app/        FastAPI routes (api/), services/, solver/, adapters/ (llm, mesh_codec), models, seed, bootstrap
backend/alembic/    migrations              backend/tests/   pytest suite
web/src/            React + TypeScript UI    web/e2e/         Playwright
protocol/           openapi.json + shared synthetic fixtures (mesh events, end-to-end scenario)
scripts/            init_demo.py, e2e.sh, devtest.sh
docs/dashboard/     implementation brief
```

## Libraries and AI assistance

Backend: FastAPI, Starlette, Uvicorn, Pydantic v2, SQLAlchemy 2, Alembic, psycopg 3, argon2-cffi, httpx, NumPy, SciPy (HiGHS), pytest. Frontend: React 18, Vite, TypeScript, ESLint, Playwright. Database: PostgreSQL 16. Optional: llama.cpp server. Exact versions are pinned in `backend/requirements.lock` and `web/package-lock.json`.

This codebase was written with AI assistance (Claude Code, Anthropic) from the team's implementation brief. Review it before submission.

## Integrated Android gateway on a private LAN

Use the same local training group as the debug APK. From `track-a-web/`, install the updated Python lock file into the existing virtual environment and start the integrated server on this computer's private Wi-Fi IPv4 address (substitute its actual address).

```bash
.venv/bin/python -m pip install --no-cache-dir -r backend/requirements.lock
.venv/bin/python scripts/local_demo.py --gateway-host 192.168.1.20
```

The launcher applies migrations, reuses the local demo database and prints the HTTPS origin. Privately transfer **only** `.local-demo/tls/ca.crt` to the training phone and install it as a user CA. Trust the same public CA in the test browser. Use the printed HTTPS origin for both the dashboard and the phone’s **Settings → Gateway / Backend address → Save address**. Enable relay on the phone. A private LAN with device-to-device connectivity is sufficient. Create a synthetic SOS, reconnect, and check **Inbox** as `coord`. The source should show destination confirmation. Triage the case and check the signed update on the source. Remove the demo CA after the exercise. The normal localhost-only launcher remains available.

The [verification report](../docs/implementation-status.md) includes database upgrade coverage, rollback tests and device limitations. A coordinator can verify households, choose a lead responder and record partial aid. The warehouse account can record stock and accept or dispatch transfers without access to victim narratives.

After upload, sign in as `coord` and open **Inbox → SOS · case reference**. The row shows **Phone gateway** in the Source column. Open **Original message** for the text, nearby landmark and reported details. The platform signs a receipt automatically when it commits the request. To send a reviewed status back, use **Review urgency**, enter a reason and press **Confirm review**. A relay can carry this signed update back to an offline sender.

The [Android gateway build instructions](../track-b-mobile/README.md#optional-https-gateway) explain how to include a permanent HTTPS address in the distributed APK.

For a deployed API, terminate HTTPS at a trusted endpoint and supply `RELIEF_MESH_GROUP` pointing to a protected directory containing `public/root.pub`, `public/directory.cbor` and `private/gateway.crkey`. Mount only these files read-only. Use a system-trusted TLS chain with a release APK. Consult the [wire contract](../docs/mesh-wire-contract.md) for retries, validation and scoped polling.
