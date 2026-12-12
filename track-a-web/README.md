# وابل · Wabel web platform

**DevFest Algiers 2026 · web application and backend**

Wabel connects households with local associations and field volunteers. Requests can arrive through a browser or a phone gateway. Coordinators review each request, reserve supplies, assign volunteers and record deliveries.

> The implementation brief (organizer requirements and our design decisions) is in
> [docs/dashboard/README.md](docs/dashboard/README.md). All data in this repository is synthetic.

## Signed-in web assistant

Select the floating chat button at the bottom right of a signed-in workspace to open **Wabel assistant / مساعد وابل**. Type in the composer at the bottom of the page. Enter sends a message and Shift+Enter adds a line. The header switches the interface between English and Arabic. Type questions in any language. The model follows your wording and can answer conversational follow-ups. Ask about your contributions, missions or authorized operations from any workspace. The assistant starts with all records you can access. Name a warehouse or association in the chat to narrow the results, or describe goods to prefill a donation offer. Review the form before submitting. Server configuration, provider privacy and test results are in the [assistant implementation notes](../docs/implementation-status.md).

The backend terminal prints `assistant.selection` as soon as the assistant chooses a tool. The `source` field identifies a model decision, retry, quick action, or replay. A direct answer shows `tool=none`. Match the turn ID to `assistant.turn_finished` for the outcome and elapsed milliseconds.

## Team submission checklist (the team owns the final submission)

- [ ] 4–5 page solution document
- [ ] Algeria pilot plan
- [ ] Impact measures
- [ ] 3–5 minute video
- [x] Working source, migrations, seed data, `.env.example`, tests, solution diagram (below)
- [x] Disclosure of libraries and AI assistance ([below](#libraries-and-ai-assistance))

---

## Start without Docker

Use the **native launcher** on a laptop with Python, Node.js and PostgreSQL already installed. The native launcher and Docker Compose run the same application, including PostgreSQL row locks, the allocation workflow and Alembic migrations. [Challenge, pp. 5–6](../docs/2.%20DevFest%20challenge%20-%20Connected%20Relief.pdf) · [Backend and database architecture](../docs/backend-and-database-architecture.md)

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
.venv/bin/python scripts/init_local.py
.venv/bin/python scripts/run_local.py
```

Open [Wabel](http://127.0.0.1:8000) and check [database health](http://127.0.0.1:8000/api/v1/health). The interface starts in Arabic. Choose **English** to change language. Requesting help requires no account. Sign in as `coord` to open the operations map.

### Stop and restart

Press **Ctrl+C** in the launcher terminal to stop both the web server and its PostgreSQL process. Data persists under `.local-wabel/pgdata/`. Upgrades keep the existing project cluster in its original directory. To restart from `track-a-web/`, run the launcher again.

```bash
.venv/bin/python scripts/run_local.py
```

The launcher uses a private PostgreSQL socket, listens on loopback and disables model calls. The first start creates the `wabel` database and populates it once. An older `relief` database stays separate. To attach a second server to the existing project cluster, run `.venv/bin/python scripts/run_local.py --reuse-database --port 8001`. This process leaves PostgreSQL running on exit. If upgrading from a previous version, rerun `scripts/init_local.py` and rebuild the web interface before launching.

### Disk use

To check disk usage for the native launcher, run the following from `track-a-web/`.

```bash
du -sh .venv web/node_modules web/dist .local-wabel
```

### Optional Docker Compose deployment

With Docker Engine, Compose v2 and Python installed, run these commands from `track-a-web/`.

```bash
python3 scripts/init_local.py
docker compose up --build
```

Open **http://localhost:8000**. The default Compose profile starts the app and PostgreSQL. Leave the optional model profile disabled to save space. Use `docker system df` to inspect image and build-cache usage. `docker compose down` stops the stack and retains its named database volume. The native launcher and Compose use separate databases and both default to web port 8000. Stop one before starting the other.

### Local accounts

Use the value of `WABEL_PASSWORD` in your private `.env` for these accounts. The initializer generates the password once. Changing it later in the file does not reset existing users. Keep the file private.

| Login | Access |
| --- | --- |
| `admin` | Review associations, accounts, permissions and audit history |
| `coord` | Coordinate the intake team and the three approved associations |
| `baraka` | Coordinate جمعية البركة للتكافل only |
| `warehouse` | Receive donations, inspect goods, manage stock and transfers |
| `field` | Register households, record assessments and follow field tasks |
| `responder` | Review emergency interventions |
| `volunteer` | View assignments and maintain skills and availability |
| `donor` | Offer supplies and follow their progress |

The people, cases, locations and associations are synthetic. No affiliation with a real association is implied. `APP_MODE=local` is for a private, empty installation only. Hosted modes do not populate this dataset. Compose uses its own `wabeldata` volume. Older volumes remain separate.

### Try the workspaces

The header shows your association when applicable. If your account has more than one workspace, use **Switch workspace** at the bottom of the sidebar or at the top of the phone menu. **My contributions** is your optional personal space for donations and volunteer activity. Administrators can stay in **Administrator** for all management tasks. A new volunteer application needs approval. An approved member can receive field access from an authorized coordinator. Emergency interventions also require responder authorization and a verified medical, first aid or rescue skill.

The sidebar moves to the right for Arabic and the left for English. On a phone, use the menu button. Select a contribution type on the homepage, then choose **Create an account**. For an existing account, use **Sign in**. **Register association** is a separate application that requires administrator approval.

### Suggested needs

Manual submission works without a model. For a provider connectivity check using synthetic input, configure a server-side key in a separate environment and run the opt-in command in the tests section. For assistant chat, set `ASSISTANT_ENABLED=true`, `OPENAI_BASE_URL` (including the API version), `OPENAI_MODEL` and `OPENAI_API_KEY` in the server’s .env file, then restart the backend.

### Optional: private local model

Place GGUF weights (e.g. `Qwen/Qwen2.5-7B-Instruct-GGUF`) at `./models/relief.gguf`, set `LLM_MODE=local` in `.env`, then:

```sh
docker compose --profile local-llm up -d
docker compose up -d --force-recreate app
```

The `llm` service is internal (port not published). Local mode uses its own endpoint without the hosted credential and has no failover.

## 2. Follow a request

1. Submit a request through **Request assistance**. Keep the reference shown after submission.
2. Sign in as `coord` and find the reference in **Inbox**. Review the reported needs and urgency, select eligible volunteers and reserve available stock.
3. Use the assigned volunteer account to accept the task, record the delivery and complete the task.
4. Return to the coordinator workspace to review outstanding needs and close the case. **Coverage** summarizes fulfillment and unmet needs.

## 3. Solution diagram

```mermaid
flowchart TD
    Public["Public request form (React, same origin)"] --> API
    Staff["Coordinator / responder / admin UI"] --> API
    Phones["Phone gateway"] -->|"signed CBOR (team codec)"| MeshRoute["/api/v1/mesh/events"]
    MeshRoute -->|"verify + decrypt Android v1"| MeshSvc
    Fixture["Verified event (integration tests)"] --> MeshSvc
    subgraph App["FastAPI modular monolith (backend/app)"]
      API["Thin routes /api/v1"] --> Services
      MeshSvc["services.mesh: dedupe, revisions, cancellation, outbox"] --> Services
      Services["Application services: auth/scope, intake, triage, inventory, people, planning, reports"]
      Services --> Planner["solver.plan(snapshot): SciPy milp / HiGHS, CPU only"]
      API --> Preview["adapters.llm.interpret(text): optional, zero writes"]
    end
    Services --> DB[("PostgreSQL: one transaction per mutation, row locks, constraints")]
    Preview -. "explicit preview only" .-> Provider["Configured model (provider check)"]
    Preview -. "LLM_MODE=local" .-> Llama["llama.cpp (internal Compose service)"]
```

**Runtime boundary.** The browser only calls its own origin (enforced with `Content-Security-Policy: default-src 'self'`). Fonts, translations, styles, scripts and map data are bundled locally. The coordinator map uses Leaflet with [local geographic data](../design/README.md). Panning and zooming send no coordinates to an external tile provider. The FastAPI Swagger UI is disabled because it loads remote assets; the contract is served at `/api/v1/openapi.json` and exported to [protocol/openapi.json](protocol/openapi.json). The configured chat endpoint receives typed messages and recent conversation context. Intake extraction has its own provider-check gate. Workspace records stay on the server.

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

Self-service signup creates a personal account. Choosing volunteer participation also creates a pending membership. Passwords use Argon2id. Sessions are server-side and expiring, in HttpOnly SameSite=Lax cookies (`SECURE_COOKIES=true` behind HTTPS), with a CSRF token header on every authenticated change. Login, intake and preview are rate-limited. API responses are `no-store`.

### Allocation algorithm

`solver.plan(snapshot)` is a pure function (numeric data and opaque IDs; no I/O) that runs in a bounded worker thread outside database locks. Integer variables `x[w,n]` exist only for permitted, explicitly covered and reachable warehouse–need pairs. Binaries `y[n]` mark full coverage (`D·y ≤ q ≤ D − 1 + y`). The objective is lexicographic, solved stage by stage with `scipy.optimize.milp` (HiGHS, `mip_rel_gap=0`, 2 s shared budget), fixing each proven optimum before the next stage:

1. allocated critical units → high units → normal units
2. number of fully covered lines
3. Σ waiting-age × units (older first)
4. minimum Σ cost × units

Constant stages are skipped. A deterministic **nearest-first baseline** (urgency, oldest, ID; cheapest warehouse first) runs on the same snapshot and is shown side by side. If the solver times out, the better valid candidate is shown as *best found* or *fallback*. Approval rechecks authorization, need versions, lot versions, coverage, expiry and open demand under lock, then reserves lots earliest-expiry first. Any conflict rejects the whole plan with `409 plan_outdated` and reserves nothing.

### Language adapter

`adapters.llm.interpret(text)` supports `off | auto | openai | local`, with no failover. Requests go only to the configured destination, with redirects disabled, `trust_env=False` and a hard end-to-end deadline. Output is validated with strict Pydantic types (extra fields forbidden, bounded lengths, positive nullable counts), and suggestions whose evidence is not a verbatim phrase of the message are dropped. Missing key, quota, timeout or invalid JSON all return `status=manual`. A preview writes nothing. The coordinator confirms item, quantity, area and urgency before anything is allocated.

## 5. Tests

The native verification on Manjaro built and linted the frontend, served the public form and coordinator inbox in Chromium, and authenticated the coordinator, volunteer and admin roles. The backend suite passed 95 tests against a disposable PostgreSQL cluster. The one test for network isolation runs in the offline Compose profile. Restarting the native launcher reused the seeded database.

| Command | What it runs |
|---|---|
| `docker compose run --rm app python -m pytest` | Backend tests (the offline, Android and Chromium tests require separate setup) against a disposable `relief_test` database (the application database is untouched), using real HTTP routes, Alembic migrations and PostgreSQL |
| `docker compose -p relief-offline -f docker-compose.yml -f docker-compose.offline.yml run --rm -e EXPECT_OFFLINE=1 app python -m pytest` | Same suite on an internal-only network, plus a guard test proving internet egress fails |
| `sh scripts/e2e.sh` | Playwright browser test (desktop and mobile) against a disposable stack on port 8001 with an internal model fixture |
| `docker compose run --rm -e APP_MODE=provider-check app python -m app.check_extraction --live --synthetic-only` | **Opt-in** live model smoke test (6 synthetic cases). Run only when you choose to use your key. |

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
| Full request workflow with model off, persistence across restart | `tests/test_workflow.py`, `web/e2e/flow.spec.ts` |

**Interoperability tests.** The Kotlin tests create genuine source envelopes and decrypt returned receipts and staff updates. The Android Room test exercises two local encounters, a relay restart and the real HTTPS client. Verified JSON fixtures remain available for isolated business-rule regressions. See the [offline synchronization guide](../docs/backend-and-database-architecture.md#offline).

## 6. Limitations and pending integrations

- **Physical verification pending.** The production CBOR routes use the signed directory and protected gateway credential specified by `RELIEF_MESH_GROUP`. Missing keys result in a 503. The debug Android client can trust the local CA. Run the three-phone encounter sequence before accepting physical radio delivery.
- Live model quality is unmeasured (see above). The local GGUF model is not bundled.
- Rate limiting and the planner pool are in-process (single app container).
- Out of scope, as briefed: prediction, GPS tracking, warehouse transfers, QR scanning, recovery portal. Delivery corrections exist in the schema (`correction_of`) but have no UI.

## 7. Repository layout

```
backend/app/        FastAPI routes (api/), services/, solver/, adapters/ (llm, mesh_codec), models, seed, bootstrap
backend/alembic/    migrations              backend/tests/   pytest suite
web/src/            React + TypeScript UI    web/e2e/         Playwright
protocol/           openapi.json + shared synthetic fixtures (mesh events, end-to-end scenario)
scripts/            init_local.py, e2e.sh, devtest.sh
docs/dashboard/     implementation brief
```

## Libraries and AI assistance

Backend: FastAPI, Starlette, Uvicorn, Pydantic v2, SQLAlchemy 2, Alembic, psycopg 3, argon2-cffi, httpx, NumPy, SciPy (HiGHS), pytest. Frontend: React 18, Vite, TypeScript, ESLint, Playwright. Database: PostgreSQL 16. Optional: llama.cpp server. Exact versions are pinned in `backend/requirements.lock` and `web/package-lock.json`.

This codebase was written with AI assistance (Claude Code, Anthropic) from the team's implementation brief. Review it before submission.

## Integrated Android gateway on a private LAN

Use the same local device group as the debug APK. From `track-a-web/`, install the updated Python lock file into the existing virtual environment and start the integrated server on this computer's private Wi-Fi IPv4 address (substitute its actual address).

```bash
.venv/bin/python -m pip install --no-cache-dir -r backend/requirements.lock
.venv/bin/python scripts/run_local.py --gateway-host 192.168.1.20
```

The launcher applies migrations, reuses the local Wabel database and prints the HTTPS origin. Privately transfer **only** the public `ca.crt` file at the path printed by the launcher to the designated phone and install it as a user CA. Trust the same public CA in the test browser. Use the printed HTTPS origin for both the dashboard and the phone’s **Settings → Gateway / Backend address → Save address**. Enable relay on the phone. A private LAN with device-to-device connectivity is sufficient. Create a synthetic SOS, reconnect, and check **Inbox** as `coord`. The source should show destination confirmation. Triage the case and check the signed update on the source. Remove the local CA after the exercise. The normal localhost-only launcher remains available.

The [operations runbook](../docs/backend-and-database-architecture.md#runbook) covers database upgrades, restore verification and testing. A coordinator can verify households, choose a lead responder and record partial aid. The warehouse account can record stock and accept or dispatch transfers without access to victim narratives.

After upload, sign in as `coord` and open **Inbox → SOS · case reference**. The row shows **Phone gateway** in the Source column. Open **Original message** for the text, nearby landmark and reported details. The platform signs a receipt automatically when it commits the request. To send a reviewed status back, use **Review urgency**, enter a reason and press **Confirm review**. A relay can carry this signed update back to an offline sender.

The [Android gateway build instructions](../track-b-mobile/README.md#optional-https-gateway) explain how to include a permanent HTTPS address in the distributed APK.

For a deployed API, terminate HTTPS at a trusted endpoint and supply `RELIEF_MESH_GROUP` pointing to a protected directory containing `public/root.pub`, `public/directory.cbor` and `private/gateway.crkey`. Mount only these files read-only. Use a system-trusted TLS chain with a release APK. Consult the [wire contract](../docs/mesh-wire-contract.md) for retries, validation and scoped polling.
