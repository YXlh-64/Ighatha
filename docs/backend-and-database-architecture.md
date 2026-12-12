# Wabel (وابل) backend and database architecture

**Engineering reference · 12 December 2026 · API v1.0.0 · Alembic revision `0017`**

Wabel coordinates relief requests, field missions and physical aid across associations. One FastAPI application owns the web API and the mobile gateway. PostgreSQL holds the shared operational record. Android devices keep a separate offline store and exchange signed messages with the gateway. The most important boundary is the database transaction that turns a proposed action into a durable change to a case, stock or an assignment.

This guide describes the code in this checkout and a read-only inspection of the local PostgreSQL catalog. The API still identifies itself as **Connected Relief API**. The code uses *incident* for a case, *family* for a household, *organization* for an association and *task* for a mission. The names below match the source so they are easy to search.

| Where to start | Question answered |
| --- | --- |
| [1. System boundaries](#system) | Which process owns each responsibility? |
| [2. HTTP and access control](#access) | What does a signed-in user have permission to do? |
| [3. Transactions and concurrency](#writes) | What happens on a double submit, failed write or stale edit? |
| [4. Cases and people](#cases) | How do requests become reviewed needs and assigned missions? |
| [5. Inventory and donations](#stock) | How do goods move and how much help is still needed? |
| [6. Planning and reporting](#planning) | How are recommendations, notifications and totals computed? |
| [7. Offline synchronization](#offline) | How does a disconnected device reach the shared record? |
| [8. Physical database](#database) | What does PostgreSQL enforce and how did the schema evolve? |
| [9. Running and recovering the service](#runbook) | How do I start, check, migrate, test and restore it? |
| [A. API reference](#routes) | All 114 operations grouped by router, with links to handlers |
| [B. PostgreSQL dictionary](#dictionary) | All 44 tables, their columns, constraints and indexes |
| [C. Android storage](#room) | Local tables, keys and indexes in the exported Room schema |

### Verified baseline

| Measurement | Observed value | Source of truth |
| --- | --- | --- |
| HTTP contract | 9 routers and 114 method/path pairs under `/api/v1` | [FastAPI assembly](../track-a-web/backend/app/main.py) and [OpenAPI snapshot](../track-a-web/protocol/openapi.json) |
| PostgreSQL | Local 18.7, `public` schema, `read committed` default isolation | Live catalog and [migration chain](../track-a-web/backend/alembic/versions/) |
| Tables | 43 mapped application tables and `alembic_version`, 385 columns in total | [ORM mappings](../track-a-web/backend/app/models.py) and PostgreSQL catalog |
| Integrity | 44 primary keys, 102 foreign keys, 24 unique constraints and 37 checks | `pg_constraint` for these tables |
| Access paths | 94 indexes including indexes that back constraints | `pg_index` and `pg_get_indexdef` |
| Other managed objects | `assessed_need_subjects` view and `outbox_seq_seq` identity sequence | [Archive object selection](../track-a-web/backend/app/database_archive.py) |

The generated OpenAPI document matched the checked-in snapshot. The local revision matched the Alembic head. A metadata comparison found [nine physical indexes missing from ORM metadata](#drift). A hosted environment can differ in database version, grants and configuration. This document contains no account data, connection strings or key material.

<a id="system"></a>
## 1. System boundaries

```mermaid
flowchart LR
  Browser[Browser] -->|HTTPS or local HTTP| API[FastAPI and Uvicorn]
  API -->|Static assets| Bundle[Built web app]
  API -->|JSON and session cookie| Handlers[HTTP routers]
  Phone[Android app] <--> Local[(Room)]
  Phone <-->|Signed packets over HTTPS| Gateway[Mobile gateway in FastAPI]
  Handlers --> Logic[Domain services]
  Handlers -->|Optional preview| LLM[Inference adapter]
  Logic --> Solver[Allocation solver]
  Gateway --> Logic
  Handlers --> DB[(PostgreSQL)]
  Logic -->|SQLAlchemy and psycopg| DB
  Startup[Bootstrap and Alembic] --> DB
```

The application is a **modular monolith**. A router can call multiple services and write multiple domains through one database session. Several routers implement their own business rules directly. For instance, donation approval and stocking live in [`api/donations.py`](../track-a-web/backend/app/api/donations.py). Follow the linked handler first when changing a workflow.

| Layer | Main entry points | Responsibility |
| --- | --- | --- |
| Startup and configuration | [`bootstrap.py`](../track-a-web/backend/app/bootstrap.py), [`config.py`](../track-a-web/backend/app/config.py) | Environment validation, database readiness, serialized migration and optional initialization |
| HTTP boundary | [`main.py`](../track-a-web/backend/app/main.py), [`api/`](../track-a-web/backend/app/api/), [`schemas.py`](../track-a-web/backend/app/schemas.py) | Routing, middleware, Pydantic input validation, response projection and status mapping. Some request models live next to their handlers. |
| Identity and scope | [`api/deps.py`](../track-a-web/backend/app/api/deps.py), [`security.py`](../track-a-web/backend/app/security.py), [`services/auth.py`](../track-a-web/backend/app/services/auth.py) | Sessions, CSRF, rate limits, memberships, grants and object visibility |
| Domain operations | [`services/`](../track-a-web/backend/app/services/) | Intake, assignment, stock, ledger calculations, planning, gateway processing and reporting |
| Computation and integration | [`solver/planner.py`](../track-a-web/backend/app/solver/planner.py), [`adapters/`](../track-a-web/backend/app/adapters/) | Allocation, optional language model calls, CBOR, signatures and protocol validation |
| Persistence | [`db.py`](../track-a-web/backend/app/db.py), [`models.py`](../track-a-web/backend/app/models.py), [`alembic/`](../track-a-web/backend/alembic/) | Session lifecycle, mappings and versioned PostgreSQL DDL |

The [direct dependencies](../track-a-web/backend/requirements.in) pin FastAPI 0.115.6, Uvicorn 0.34.0, Pydantic 2.10.4, SQLAlchemy 2.0.36, psycopg 3.2.3 and Alembic 1.14.0. The app also uses SciPy and NumPy for allocation, HTTPX for inference, Argon2 for password hashes, QR encoding, CBOR and cryptographic libraries. The core web workflows can run with inference disabled and mobile keys absent. They require PostgreSQL.

<a id="access"></a>
## 2. HTTP and access control

### Request and response path

1. The middleware accepts up to 64 characters of `X-Correlation-ID` or generates a UUID hex value. Responses normally carry the ID, `nosniff`, a no-referrer policy and a content security policy. API responses use `Cache-Control: no-store`.
2. FastAPI resolves path, query and body parameters and dependencies. A session dependency loads the current principal for protected handlers. The router or service checks permissions on the actual resource.
3. A handler runs its reads or starts a write transaction. A successful mutation returns after the transaction has completed. Many responses are hand-built projections. Consult the handler when OpenAPI supplies only a generic object.
4. `/api/v1/openapi.json` serves the contract. Interactive Swagger and ReDoc pages are disabled. When the bundle exists, `/assets` serves static resources. The final GET handler serves files within the static directory or the SPA shell. Unknown `api/` paths return an API error.

Cross-origin access is opt-in through exact `ALLOWED_FRONTEND_ORIGINS` values. Credentials are enabled for configured origins. Allowed methods are GET, POST, PATCH and PUT. The configured request headers are `Content-Type`, `X-CSRF-Token` and `Idempotency-Key`. The bundled app's policy restricts connections to the same origin.

### Authentication and authorization

- **Registration.** `POST /auth/signup` normalizes the login, enforces a minimum password length of ten and creates a user. Selecting an approved organization requests volunteer enrollment. The membership starts pending and the profile starts unavailable. Signup returns an ID and status. Login establishes the session.
- **Login.** A successful Argon2id check for an active account creates a random token and a separate CSRF token. The browser receives `cr_session` as an HttpOnly, SameSite=Lax cookie at `/`. Secure depends on configuration. PostgreSQL holds the SHA-256 token digest, CSRF value, expiry and revocation state. The default lifetime is 12 hours.
- **Subsequent requests.** `GET /auth/me` returns current roles, organization and warehouse scopes, volunteer information and the CSRF token. Send the cookie and `X-CSRF-Token` on protected writes. The dependency compares the token for methods outside GET, HEAD and OPTIONS when a valid session is present. Public intake and device authentication use their own rules.
- **Logout.** `POST /auth/logout` revokes the session and deletes the cookie. A disabled account, expired token or revoked session fails authentication. Each new request rebuilds authorization from approved memberships and approved organizations.

| Capability | Source | Boundary |
| --- | --- | --- |
| Public visitor | No session | Health, impact, approved directory, areas, intake preview and submission |
| Personal contributions | Authenticated account | Own offers and personal actions. Donor is a use of the account. It has no separate entry in `Principal.roles()`. |
| Administrator | `users.is_admin` | Association review, account access, memberships, oversight and filtered audit history. Coordinating cases needs a separate association scope. |
| Coordinator | Approved membership with role `coordinator` | Intake organization or explicit incident grant, scoped reports, triage, assignment, planning and association management |
| Field member | `field_authorized` on an eligible membership | Field operations for authorized associations. `require_field` also accepts coordinators in their own associations. |
| Warehouse manager | Eligible membership joined to `warehouse_grants` for a site in the same organization | Access is computed from granted warehouse IDs. A role label alone grants no site. |
| Volunteer | Volunteer profile linked to an eligible membership | Own profile and allocated tasks. A pending profile may be editable before operational access. |
| Responder | `responder_authorized` and verified `medical`, `first_aid` or `rescue` skill on an eligible profile | Additional qualification used by operational checks. This capability is separate from the displayed role list. |

One user can have several organization memberships and a single volunteer profile. A coordinator can narrow reports by organization. `incident_grants`, `family_grants` and `warehouse_grants` each authorize a different resource. Take particular care with cross-association queries. A case visible through a grant does not imply access to every household or lot in the other association.

An inaccessible case can produce `404` to avoid revealing its existence. A role check may produce `403`. No row-level security was enabled on the inspected public tables. The API's predicates and response projections are the operational access boundary. Database users with direct read privileges bypass those checks.

### Error contract and throttling

Errors normally contain `code`, `message` and `correlation_id`. Some handlers add fields such as `field_errors`. Validation locations are flattened into field paths. The correlation ID may be supplied by a client. It is useful for diagnosis and carries no authorization.

| HTTP result | Typical cause | Caller action |
| --- | --- | --- |
| 400, 413, 415, 422 | Invalid event, excessive packet size, wrong media type or invalid fields | Correct the request using the error code and field details. |
| 401, 403, 404 | Missing session, missing CSRF, forbidden action or unavailable resource | Refresh session state, then check the resource scope. |
| 409 | Stale version, incompatible transition, conflicting retry or integrity error | Reload the record and reconcile intent before submitting another change. |
| 425 | Mobile update arrived before its original creation | Deliver the original event and retry through the device protocol. |
| 429 | Rate limit reached | Honor `Retry-After`, set to 60 seconds for application rate-limit errors. |
| 500, 503 | Unexpected exception, database failure or unavailable integration | Keep the correlation ID. Verify state before repeating a write. |

The in-process limiter permits 10 login attempts per minute per client/login pair, 5 signups, 20 previews and 30 public submissions per minute per client. The canonical mesh body reader permits 1,200 packets per minute per process and 180 per peer. Client identity uses the request peer host. A reverse proxy and multiple workers affect these limits. They are process-local counters.

<a id="writes"></a>
## 3. Transactions and concurrency

[`db.py`](../track-a-web/backend/app/db.py) builds a synchronous engine lazily with connection pre-ping and hidden SQL parameters. The session factory sets `autoflush=False` and `expire_on_commit=False`. A request receives a session through `get_db` and the dependency closes it in a `finally` block. A service that needs to query new objects or use their generated IDs calls `flush()` explicitly.

[`tx(db)`](../track-a-web/backend/app/api/deps.py) rolls back an existing implicit transaction, usually the authentication read, then enters `db.begin()`. Normal exit commits. Exceptions escaping that block roll it back. Perform all related writes inside that block. Pending writes made before entering it can be lost. Startup jobs can use `transaction()` to own both session and transaction. Plan preview has a separate read, compute and persist sequence.

```mermaid
sequenceDiagram
    participant C as Client
    participant A as FastAPI
    participant S as Domain logic
    participant P as PostgreSQL
    C->>A: Authorized mutation with version and retry key
    A->>P: Load current session and scope
    A->>P: End implicit read and begin write
    A->>S: Validate intent and permissions
    S->>P: Claim retry key and lock affected records
    alt Same request already committed
        P-->>S: Stored result reference
    else First valid attempt
        S->>P: Check versions and balances
        S->>P: Write domain records, audit and result
    end
    A->>P: Commit
    A-->>C: Result
```

The diagram illustrates the common pattern. Exact lock order and the point where the key is claimed depend on the operation. Direct delivery locks its domain rows before checking for a replay.

### Three protections with different purposes

| Mechanism | What it protects | Implementation |
| --- | --- | --- |
| Row locks | Concurrent use of a finite resource | `SELECT … FOR UPDATE` or `with_for_update=True`. Direct delivery takes incident → need → lot → reservation → task. Plan approval orders multiple rows deterministically. |
| Version check | An edit made against an outdated screen | `check_version` compares a supplied expected value with the row. `bump` increments explicitly. The helper skips the comparison when the expected value is absent. Individual request schemas can require it. |
| Idempotency | A retry after a lost response | [`services/common.py`](../track-a-web/backend/app/services/common.py) claims `(scope, operation, key)` by unique insert with `ON CONFLICT DO NOTHING`. The business result and key are stored together. |

For an operation supporting `Idempotency-Key`, create one opaque key per user intent and reuse it for the same payload after a transport failure. The shared helper caps keys at 128 characters, hashes sorted JSON, and returns the saved `result_ref` on replay. A changed payload under the same key produces `409 idempotency_mismatch`. A missing stored result produces `409 idempotency_in_progress`. With no key the shared helper invokes the operation directly. [Appendix A](#routes) distinguishes mandatory headers from optional ones.

Web and field intake instead use a unique `submission_id` and normalized submission digest. The mobile gateway tracks signed source identities and revisions. These identifiers have different namespaces and retention needs. A new key can permit a second action even if the intended business operation looks identical.

### Audit and side effects

- `audit_events` records actor, action, object type and ID, optional object version, incident, reason, details and time. The object type and ID form a polymorphic reference. Use the type as well as the ID when following it.
- The shared audit helper filters specific top-level detail keys including raw text, password, token and authorization. It stores `reason` separately and does no general recursive redaction. Free text, precise positions, incident reports, household records and archives must be handled as sensitive data.
- Some GET requests record access. The sensitive-read helper constructs a deterministic UUID from resource, object, actor and a 900-second UTC time bucket. Concurrent duplicate reads collapse through `ON CONFLICT DO NOTHING`. This records whether the user viewed the object during the interval. Repeated views within it count once.
- `touch` updates incident version and time. For a mesh incident it can also enqueue a status in `outbox` within the transaction. A successful database commit and delivery to an offline device are separate events.
- **A conflict can include a committed change.** For a new direct delivery against expired or quarantined stock, the service sets `reservations.needs_release` and bumps the reservation. The [delivery handler](../track-a-web/backend/app/api/coordination.py) catches `LotExpired` inside the transaction, commits the flag, then returns `409 lot_expired`. No delivery is posted. Refresh the reservation before releasing or replanning.

<a id="cases"></a>
## 4. Cases and people

### Organization, access and household relationships

```mermaid
erDiagram
    USERS ||--o{ SESSIONS : authenticates
    USERS ||--o{ MEMBERSHIPS : holds
    ORGANIZATIONS ||--o{ MEMBERSHIPS : approves
    MEMBERSHIPS ||--o{ WAREHOUSE_GRANTS : receives
    WAREHOUSES ||--o{ WAREHOUSE_GRANTS : scopes
    MEMBERSHIPS ||--o{ TEAM_MEMBERS : joins
    TEAMS ||--o{ TEAM_MEMBERS : contains
    USERS ||--o| VOLUNTEERS : profiles
    VOLUNTEERS ||--o{ VOLUNTEER_SKILLS : declares
    ORGANIZATIONS ||--o{ FAMILIES : maintains
    FAMILIES ||--o{ HOUSEHOLD_MEMBERS : includes
    FAMILIES ||--o{ FAMILY_GRANTS : shares
    FAMILIES o|--o{ INCIDENTS : identifies
    AREAS o|--o{ INCIDENTS : locates
    ORGANIZATIONS ||--o{ INCIDENTS : coordinates
```

[Association operations](../track-a-web/backend/app/api/teams.py) cover applications, profile changes, rosters, teams, enrollment, invitations and responsibilities. [Administration](../track-a-web/backend/app/api/admin.py) handles approval, rejection, account access and membership changes. Check `organizations.approved` and the review fields together when explaining a pending, rejected or suspended association. Changing account access revokes outstanding sessions. Removing association approval removes that association from newly constructed principals.

An administrator registering an association through `POST /organizations` creates an unapproved organization. A personal application through `POST /organization-applications` also creates a pending coordinator membership for the applicant. Organization approval and membership approval are separate checks. The responsibilities endpoint replaces the member’s warehouse grants as a set and updates field and responder flags. It rejects self-assignment.

An invitation targets a membership. The issuer receives a raw token, while the database stores its digest with a 24-hour expiry. Issuance invalidates earlier unused invitations for that membership. Acceptance checks the invitation and account before approving the membership and marking the token used. A team links to approved memberships within the same organization. Team inclusion alone confers no warehouse permission.

[Household operations](../track-a-web/backend/app/api/households.py) keep a family record, individual members and optional read grants. The household helper allows an owning coordinator to make changes. Field users in scope can read, and a coordinator can read a shared record through a grant. QR rotation produces an opaque token and an SVG representation and retains a digest for lookup. Rotation invalidates the previous code.

A merge locks both records in sorted ID order, moves incident and member links to the canonical family, marks affected incidents for review, clears the alias QR digest and records `merged_into`. The alias remains for lineage. History queries should use the canonical household and respect its current scope.

### Intake and assessment

| Source | Entry | Persistent effect |
| --- | --- | --- |
| Web | `POST /intake/requests` | Validates area if supplied, resolves the default intake organization, stores a `WEB` incident with report text, location evidence, submission identity, review flag and any reported need lines. Returns a receipt. |
| Field | `POST /intake/field` | Checks association, area and optional canonical household. Records an `ASSESSMENT` with counts, location or access observations, updates the area's assessment time and can create confirmed needs attributed to the reviewer. |
| Mesh | `POST /mesh/events` | Verifies signed evidence and reconciles source revisions against the existing case. See [offline synchronization](#offline). |

The public receipt has the form `CR-XXXXX-XXXXX` and contains no geographic or database identifiers. Missing default intake configuration produces `503 not_configured`. The source timestamp, server arrival time, location fix time and last operational update have different meanings. A position with stated accuracy of at most 100 metres is classified as precise by the location helper. A coarser fix, a described place and an unknown location remain distinct.

**Optional interpretation.** [`adapters/llm.py`](../track-a-web/backend/app/adapters/llm.py) handles `POST /intake/preview`. It makes no operational database writes. It validates structured output and filters need evidence and reported receipts against the normalized input text. Disabled inference, missing configuration, provider errors, timeouts or malformed responses return manual entry. Local mode uses the configured compatible endpoint. External intake interpretation in `auto` or `openai` mode is gated by `APP_MODE=provider-check`, a configured key and HTTPS. With inference enabled, submitted preview text can reach that endpoint. User confirmation and submission remain separate steps.

### Case review and ownership

```mermaid
flowchart LR
    A[RECEIVED] -->|Triage| B[TRIAGED]
    B -->|Primary assignment| C[ASSIGNED]
    C -->|Accept| D[ACCEPTED]
    D -->|Start or deliver| E[IN_PROGRESS]
    C -->|Decline| B
    E -->|Outcome and needs checked| F[RESOLVED]
    F -->|Reopen with reason| B
    G[Open case] -->|Confirm cancellation| H[CANCELLED]
```

This diagram shows the common path. The code also supports service-only work and closing a case without traversing every mission state. [`services/incidents.py`](../track-a-web/backend/app/services/incidents.py) controls the case, while [`api/review.py`](../track-a-web/backend/app/api/review.py) handles handoffs, reopening and evidence links.

- **Triage and reconciliation.** A coordinator checks scope and version, records operational assessment and moves a newly received case to `TRIAGED`. Flags such as `needs_review`, `stale`, `needs_reconcile` and `cancellation_status` are independent of the main state. Reconciliation clears review and stale indicators and records the reason.
- **Need lines.** A need belongs to one incident. Its review status, kind, item and quantity determine how it can be fulfilled. An unknown quantity stays unknown. Confirming a line requires a household or area. Linking another incident as evidence requires access to both cases and a matching row in `assessed_need_subjects`. The `need_sources` link avoids creating a duplicate demand line.
- **Handoff.** The receiving association reviews a pending `case_handoffs` row. Acceptance rechecks the source owner, open state, cancellation and absence of active assignments, then changes `intake_org_id`. Declining keeps ownership unchanged. A separate incident grant can extend visibility without transferring responsibility.
- **Closure.** Resolution checks every open line. Rejected or explicitly closed lines are excluded. A completed linked task can satisfy a confirmed service need. Remaining or unquantified demand otherwise blocks resolution. Resolution releases active reservations and records outcome, resolver and time. Reopening a resolved case clears the resolution fields and returns it to triage for review.
- **Cancellation.** Confirming cancellation releases active reservations and cancels active or proposed tasks with a reason. Previously issued field stock and posted deliveries have their own accounting records. Reconcile them through the logistics workflow.

### Volunteer location and availability

A volunteer sharing a position must supply both coordinates and consent. The service rounds coordinates to two decimal places and timestamps them. The position helper returns a stale indicator after four hours and withholds the coordinates from that projection. Withdrawing consent clears the coordinates and timestamp. Assignment uses the service area and availability window. A recently shared location alone gives no eligibility.

### Mission lifecycle

[`services/people.py`](../track-a-web/backend/app/services/people.py) validates assignment against current account and membership, availability window, matching area, verified skill and workload capacity. Specialized response also requires authorization. A health service requires a medical or first aid skill. Proposals may exist without an assignee. Replacing an active primary requires an explicit reason and cancels the old assignment.

| Assignee action | Permitted current task states | Result |
| --- | --- | --- |
| `accept` | assigned | accepted |
| `decline` | assigned, accepted | declined with reason |
| `start` | accepted | in_progress |
| `progress`, `arrive` | in_progress | Remains in progress. Progress needs a note. Arrival checks current responder authority and prior arrival. |
| `fail` | accepted, in_progress | failed with reason |
| `complete` | accepted, in_progress | done with outcome |
| `request_reassignment` | assigned, accepted, in_progress | reassign_requested with reason |

Capacity counts `assigned`, `accepted`, `in_progress` and `reassign_requested`. A request for reassignment still consumes capacity. Task completion and case resolution are separate operations. Primary-task actions update the case state where applicable. The volunteer projection restricts what an assignee sees compared with a coordinator.

<a id="stock"></a>
## 5. Inventory and donations

### Physical and accounting records

```mermaid
erDiagram
    INCIDENTS ||--o{ NEEDS : contains
    INCIDENTS ||--o{ TASKS : schedules
    NEEDS o|--o{ TASKS : specifies
    WAREHOUSES ||--o{ LOTS : stores
    ITEMS ||--o{ LOTS : classifies
    LOTS ||--o{ STOCK_MOVEMENTS : records
    LOTS ||--o{ RESERVATIONS : provides
    NEEDS ||--o{ RESERVATIONS : receives
    RESERVATIONS ||--o{ FIELD_CUSTODY : issues
    TASKS ||--o{ FIELD_CUSTODY : carries
    RESERVATIONS ||--o{ DELIVERIES : fulfills
    TASKS ||--o{ DELIVERIES : performs
    NEEDS ||--o{ DELIVERIES : satisfies
    FIELD_CUSTODY o|--o{ DELIVERIES : accounts
    DONATIONS ||--o{ DONATION_ITEMS : contains
    LOTS o|--o{ DONATION_ITEMS : traces
```

A catalog item defines the unit. A warehouse stores batches of an item as `lots`. A lot holds current balances and expiry or quarantine status. A stock movement explains a change to the batch. A reservation commits particular units of a lot to one need. Field custody tracks issued goods until they are delivered, returned or lost. Only signed delivery quantities reduce the outstanding demand in the ledger.

### Quantities used by the API

[`services/ledger.py`](../track-a-web/backend/app/services/ledger.py) aggregates each relation separately. In particular, `quantities_for` subtracts goods already in the field after applying the basic `compute` calculation.

```text
For one need, in the item's unit

D = sum(deliveries.quantity) including negative corrections
R = sum(allocated - consumed - released) over positive reservation balances
F = sum(issued - delivered - returned - lost) over linked field custody
still_needed       = max(requested - D, 0)
open_to_allocation = max(still_needed - R - F, 0)

For one lot, at the time of the check

available = 0                   if quarantined or expired
available = on_hand - reserved  otherwise
```

Unknown requested quantity produces null `still_needed` and `open_to_allocation`. Treating it as zero hides cases that need assessment. A lot's `reserved` includes commitments for transfers as well as needs. Joining deliveries, reservations and custody rows together before summing multiplies rows and inflates totals. Aggregate each relation to one row per need before joining.

**Worked example.** One case requires 12 units. One usable lot starts with 20. A team reserves eight, carries five to the field, posts a delivery and later corrects one unit.

| Event | Original lot on hand | Lot reserved | Field balance F | Net delivered D | Still needed | Open to allocate |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Initial state | 20 | 0 | 0 | 0 | 12 | 12 |
| Reserve 8 | 20 | 8 | 0 | 0 | 12 | 4 |
| Issue 5 | 15 | 3 | 5 | 0 | 12 | 4 |
| Deliver 4 from custody | 15 | 3 | 1 | 4 | 8 | 4 |
| Correct 1 delivered unit | 15 | 3 | 2 | 3 | 9 | 4 |
| Return the remaining 2 | 15 | 3 | 0 | 3 | 9 | 6 |

The final two units enter a **new quarantined lot**. Physical conservation is 15 at the original lot, 2 in quarantine and 3 delivered. The three reserved units are part of the 15. They must be counted only once.

### Reservation, fulfillment and reversal

| Operation | Checks and resulting writes |
| --- | --- |
| Receipt or stock correction | Site access and a valid lot. A correction needs a reason and cannot leave on-hand quantity below the reserved balance. Movement kind determines the meaning of quantity. |
| Direct reservation | Lock case, need and lot. Require case authority and site access, an open reconciled case, a confirmed item and quantity, matching item, open demand and usable supply. Increase `lots.reserved` and create the reservation, movement and audit entry. |
| Requested reservation | A coordinator can submit a `reservation_requests` row to a warehouse in scope. Approval rechecks the active requester's permissions and a matching lot, calls the shared reservation logic and stores the resulting reservation ID. Rejection or cancellation records a reason. The pending request holds no stock. |
| Release | Reduce the reserved balance and increase `reservations.released`. Releasing an unused commitment leaves on-hand stock unchanged. |
| Direct delivery | Assignee, or incident coordinator with site permission, checks the accepted or in-progress task, incident, need and unconsumed reservation. Decrease on-hand and reserved quantities, increase consumed units and write the delivery and distribution movement. |
| Issue to field | Consume reservation and remove goods from the warehouse once. Create `field_custody` and an issue movement against the task and reservation. |
| Deliver from custody | Validate the remaining field quantity and need, increment the delivered counter and append a delivery. The lot was already debited at issue time. |
| Loss or return | Document a reason. A loss reduces the field balance. A return creates a quarantined lot at the original warehouse with the original expiry and a return movement. Both actions can account for goods after task activity ends. |
| Delivery correction | Coordinator with site permission supplies the need version and reason. The cumulative reversal is bounded by the original delivery. Append a negative row with `correction_of`, restore the quantity to existing or new custody and flag the case for review. |

Follow [inventory services](../track-a-web/backend/app/services/inventory.py), [logistics services](../track-a-web/backend/app/services/logistics.py), [warehouse routes](../track-a-web/backend/app/api/logistics.py) and [stock requests](../track-a-web/backend/app/api/operations.py). Editing a balance directly would skip these linked movements, audit records, version changes and rechecks.

### Inter-warehouse transfers

A transfer moves goods between two distinct warehouses. It is independent of household fulfillment.

1. A destination operator can create a `requested` transfer. A source-only initiator creates `awaiting_destination`, which the destination endorses before source approval.
2. Source approval chooses a matching lot and reserves the approved quantity. Rejection applies before reservation. Cancellation before dispatch frees any reserved balance.
3. Dispatch verifies the batch again and decrements the source lot's on-hand and reserved quantities. The in-transit balance is `dispatched − received − lost`.
4. Destination receipts add stock at the receiving site. Partial receipts and discrepancies keep a balance open. Documented loss reduces the balance. The final state is `received` or `closed_with_loss` when all dispatched units are accounted for.

### Physical donations

[`api/donations.py`](../track-a-web/backend/app/api/donations.py) separates the offer header, individual lines and event history. The ordinary sequence is `SUBMITTED` → `UNDER_REVIEW` → `ACCEPTED` → `AWAITING_HANDOVER` → `RECEIVED` → `INSPECTED` → `STOCKED`.

- A donor can cancel in allowed pre-receipt states. The coordinator reviews, accepts or rejects, and arranges handover. Rejection and arrangements require notes.
- Warehouse staff record actual receipt and inspection quantities. `PARTIALLY_RECEIVED` and `PARTIALLY_ACCEPTED` preserve differences from the offer. Inspection can reject the entire offer.
- Damaged or expired goods cannot be stocked. Health items require new condition, traceable batch and expiry. Acceptance at inspection also checks that the inspector has a verified medical skill and is independent of the donor.
- Stocking rechecks usability and creates a linked lot for each accepted line. Receiving or accepting an offer by itself creates no available inventory. `donation_events` retains the actor and per-action history.

<a id="planning"></a>
## 6. Planning and reporting

### Allocation planner

[`services/planning.py`](../track-a-web/backend/app/services/planning.py) builds the snapshot and commits approved recommendations. [`solver/planner.py`](../track-a-web/backend/app/solver/planner.py) receives numerical inputs and opaque IDs and has no database, HTTP or inference dependency.

1. **Select a scope.** The coordinator chooses an item, catalog unit and optional area or need filters. Eligible warehouses must be granted sites in coordinated organizations. The service computes usable lots, reachable coverage, costs and current demand. It excludes cases with pending cancellation, reconciliation, stale evidence, incomplete review, no area, unknown quantity, unit mismatch or zero open demand. Exclusion reasons accompany the proposal.
2. **End the read transaction.** The service releases the database transaction before running the solver. The snapshot includes need and lot versions and a coverage digest. Several reads at read-committed isolation may observe intervening commits. Approval performs fresh checks.
3. **Compute alternatives.** A feasible baseline and a SciPy HiGHS mixed-integer program allocate whole units subject to supply, demand and reachability. The solver maximizes critical units, then high units, then normal units, fully covered lines and age-weighted quantities, and finally minimizes route cost. Each proven optimum is fixed before the next stage. Age is capped at 525,600 minutes and stages share a default two-second budget.
4. **Store the proposal.** The plan records scope, snapshot, baseline, proposal, solver metadata, version and expiry. Possible solver results include `optimal`, `best_found`, `fallback`, `empty` and `failed`. The default proposal lifetime is 15 minutes. A preview persists the proposal without reserving inventory.
5. **Approve atomically.** The coordinator chooses the proposal or baseline. The service locks the plan, then affected incidents, needs and snapshot lots in stable order. It checks plan state and expiry, versions, case status, item, coverage digest, site permissions, remaining demand and route reachability. Newly added lots alone do not invalidate an existing snapshot. The service reserves eligible batches in earliest-expiry order, with undated batches last. On-hand quantities remain unchanged at this step. An outdated plan must be recalculated. The transaction either commits all reservations and approval or rolls back.

This separation explains why two valid previews can suggest the same supply. The first successful approval changes the balances and versions checked by the second.

### Read models and notifications

| Read surface | Data source and interpretation |
| --- | --- |
| Public impact | Counts approved associations excluding default intake, completed tasks and stocked donations. No household or location detail. |
| Analytics | Scoped incidents, needs, active leads and net deliveries. Outstanding goods are grouped by item, unit and area. Unquantified lines and services are counted separately. A single delivered-unit total is suppressed across different units. |
| Dashboard summary and operations | Current organization and site scopes, case workload, missions, availability, donations, transfers, stock and time-window measures. Check which timestamp each metric filters before comparing counts. |
| Geography | Filters by organization, area and resource kind and returns a scoped operational projection. Access to a map does not grant write access to the mapped resources. |
| Stock alerts | Checks available stock against per-item site minimum and maximum, plus dated batches within seven days of expiry or already expired. Active conditions are compared with `stock_alert_states` to detect changes. |
| Notifications | Selects visible audit events under current user, case, organization and site predicates. `notification_reads` records acknowledgment per user and event. Polling can refresh stock alert state in a transaction. |
| Administrative audit | Exposes time, actor, action, object, version and the presence of a reason. The endpoint projection omits the full stored reason and details. |

See [report queries](../track-a-web/backend/app/services/reports.py), [operations](../track-a-web/backend/app/api/operations.py) and [public totals](../track-a-web/backend/app/api/public.py). Alert and notification reads can write state. Routing every GET to a read-only database would break those paths and sensitive-read auditing.

<a id="offline"></a>
## 7. Offline synchronization

### Three data stores and their responsibilities

| Store | Durable data | How changes leave it |
| --- | --- | --- |
| Android Room database, version 2 | Original packets, device incident and response projections, locally sealed material | Peer forwarding and HTTPS gateway exchange through the mobile repository |
| Platform PostgreSQL | Verified inbound events, operational cases, needs, assignments, receipts and return statuses | Authorized API reads and scoped signed outbox pages |
| Standalone Python gateway SQLite | Its own accepted packets, case summaries, updates and cursor configuration | Its own gateway responses. The standalone implementation has no direct PostgreSQL replication path. |

The [wire specification](../track-b-mobile/protocol/wire.md) defines the bytes. The [platform contract](../docs/mesh-wire-contract.md) describes the bridge. [`wire.py`](../track-a-web/backend/app/adapters/wire.py) implements validation and cryptographic operations. [`mobile.py`](../track-a-web/backend/app/adapters/mobile.py) maps a verified snapshot to domain fields. [`mobile_gateway.py`](../track-a-web/backend/app/services/mobile_gateway.py) owns the Android exchange. [`mesh.py`](../track-a-web/backend/app/services/mesh.py) applies source revisions and creates return work.

### Event lifecycle

```mermaid
sequenceDiagram
    participant A as Origin device
    participant B as Carrier
    participant G as HTTPS gateway
    participant D as PostgreSQL
    participant W as Coordinator
    A->>B: Original signed encrypted packet
    B->>G: POST mesh/events
    G->>G: Verify packet and source identity
    G->>D: Lock event and case identity
    G->>D: Save event, projection and receipt
    D-->>G: Commit
    G-->>B: Bound receipt or pending result
    W->>D: Update case through authenticated API
    Note over D: Queue operational status in outbox
    B->>G: POST mesh/updates with scoped cursor
    G->>D: Find and sign eligible work
    G-->>B: Return packets and new cursors
    B-->>A: Forward signed responses
```

1. **Identity and verification.** The incident key is the SHA-256 fingerprint of the owner's public key paired with the request ID. It is distinct from the individual event ID and internal incident UUID. The canonical v1 format uses deterministic CBOR, Ed25519 signatures, recipient key wraps and AES-GCM encrypted bodies. Carriers forward immutable bytes. A device identity has no authority to sign in as staff.
2. **Admission.** With `RELIEF_MESH_GROUP` configured, events and update queries require HTTPS and `application/cbor`. Body limits are 2,048 bytes per event and 8,192 bytes per update request. The trust-directory route serves the signed public directory. When keys are absent the router can use an explicitly installed [codec adapter](../track-a-web/backend/app/adapters/mesh_codec.py), which has a separate compatibility contract. Without either provider the route returns `503`.
3. **Serialization and replay.** The canonical path takes transaction advisory locks on event ID and owner/request identity. An exact duplicate can retrieve the stored receipt. A conflicting event digest or competing immutable packet for the same source revision returns `409`. The source revision identifies the sender's update. The incident version also advances for platform actions.
4. **Out-of-order arrival.** An UPDATE before the original CREATE can be committed as `staged` and reported as `425 source_pending`. A source arrival can replay staged updates in revision order. Incompatible types or reply keys can be marked rejected. A response referencing an absent or staged source can produce `425 target_pending`.
5. **Projection.** Older source revisions can be ignored. The service flags old or expired evidence for review using a default 24-hour age threshold. Changes after dispatch and conflicts with stock-backed needs can require human review or reconciliation. A signed Android cancellation requests review. A confirmed cancellation prevents a later snapshot from reopening the case.
6. **Return path.** The receipt binds to the signed source. Operational changes enqueue status work with a source revision and operational version. The gateway can sign pending work when polled. It retains signed bytes and expiry. A poll can carry up to 32 distinct identities and receive at most 32 packets. Each cursor is authenticated for its owner/request pair and encodes an outbox sequence. A carrier advancing a cursor leaves other carriers free to request the same page.

For diagnosis, follow `mesh_events.event_id` → `incident_id` → `outbox.incident_id` and compare source revision, operational version, event reference, signing status and expiry. A receipt proves acceptance of that packet. A later operational status describes the progress of the case. Expiry limits eligibility for return. It does not establish that every expired record has been deleted.

### Device and standalone gateway persistence

[`Store.kt`](../track-b-mobile/mobile/app/src/main/java/dz/connectedrelief/app/Store.kt) declares Room entities, DAO queries and an automatic migration from version 1 to 2. [`Repository.kt`](../track-b-mobile/mobile/app/src/main/java/dz/connectedrelief/app/Repository.kt) coordinates transactions and uses a vault backed by the Android Keystore to seal selected identities and snapshots with AES-GCM. Other searchable fields remain in the Room schema. [`Gateway.kt`](../track-b-mobile/mobile/app/src/main/java/dz/connectedrelief/app/Gateway.kt) manages platform exchange. [Appendix C](#room) gives the physical schema.

The [standalone gateway](../track-b-mobile/tools/gateway.py) shares the platform wire implementation and enables SQLite WAL mode. Its schema is created directly at startup.

| SQLite table | Primary key | Other columns and purpose |
| --- | --- | --- |
| `events` | `id BLOB` | `hash`, `incident`, `raw`, `receipt` are required BLOBs for packet identity and exact replay. |
| `cases` | `id BLOB` | Required integers `rev`, `kind`, `type`, `stale` and required `event BLOB`. Optional `reply BLOB` addresses the response. |
| `updates` | `seq INTEGER` | Required `incident BLOB`, `raw BLOB` and `expires INTEGER`. Index `update_incident(incident, seq)` supports scoped polling. |
| `config` | `id INTEGER` | Required `cursor_key BLOB` persists the local cursor authentication secret. |

An archive of the platform covers neither Android state nor the standalone gateway's SQLite file. Plan device and gateway recovery separately.

<a id="database"></a>
## 8. Physical database

### Design conventions

- **Identifiers.** Most entities use UUIDs generated by the application. Join tables often use composite primary keys. Public receipts, submission IDs, external mesh identities and warehouse lot IDs serve different purposes. The [dictionary](#dictionary) gives exact types and key membership.
- **Time.** Stored operational timestamps use `timestamp with time zone`. The application uses UTC-aware time. Arrival time, source time, observation time, assignment time and completion time support different reporting questions.
- **State.** Current state and balances live in relational rows. Histories such as `stock_movements`, `donation_events`, `deliveries` and `audit_events` explain selected changes. The service reads the current projections directly. Replaying audit entries alone cannot reconstruct every field.
- **Structured payloads.** JSONB holds plan inputs and alternatives, event details, return payloads and retry references. Original signed packets and receipts use binary storage. Business keys, quantities and ownership remain directly queryable columns.
- **Deletion.** Of 102 foreign keys, 9 explicitly specify `ON DELETE CASCADE`. The other 93 use the default `NO ACTION`. Inspect every inbound reference before maintenance. Workflows normally revoke, suspend, merge, close, release or compensate records to preserve history.
- **Enforcement.** No user-defined triggers were found on these tables. The inspected schema had no table with row-level security enabled. The database enforces local keys and selected value bounds. The services enforce cross-table consistency, scope and most state transitions.

| Invariant | Database mechanism | Additional application rule |
| --- | --- | --- |
| Default intake | Partial unique index `uq_single_default_intake` permits at most one | Intake needs an existing default organization. |
| Assignment and handoff | `uq_one_active_primary_task` and `uq_pending_handoff` limit concurrent active rows | Check availability, workload, handoff ownership and reasons. |
| Stock balance | `0 ≤ reserved ≤ on_hand` and `on_hand ≥ 0` | Verify expiry, quarantine, grants and agreement with reservation and transfer records. |
| Reservation | Positive allocation, nonnegative consumption and release, sum bounded by allocation | Lock the relevant lot and need. Prevent over-allocation across multiple rows. |
| Custody and transit | Issued or dispatched quantities bound their respective dispositions | Check active task, source and destination, reasons and physical return. |
| Donation | `0 ≤ accepted ≤ received ≤ offered` with positive offered quantity | Enforce inspection, batch eligibility and event sequence. |
| Delivery | Nonzero signed quantity with references to need, reservation and task | Bound delivery by demand and reservation or custody. Limit negative corrections to the remaining original posting. |
| Signed events | Unique event and scoped revision enforcement, unique outbox work and sequence | Verify signatures, source binding, ordering and replay. |

### View and sequence

[Revision 0006](../track-a-web/backend/alembic/versions/0006_operational_review.py) defines the ordinary view `assessed_need_subjects`. Its logic is equivalent to the following query.

```sql
SELECT n.id AS need_id,
       i.family_id AS household_id,
       CASE WHEN i.family_id IS NULL THEN i.area_id END AS area_id
FROM public.needs AS n
JOIN public.incidents AS i ON i.id = n.incident_id
WHERE n.review_status = 'confirmed'
  AND (i.family_id IS NOT NULL OR i.area_id IS NOT NULL);
```

A household takes precedence over a geographic area. Each qualifying need contributes its own row. The view has no quantity test, case-state filter, association filter or deduplication across needs. Apply authorization separately. `outbox.seq` uses the identity sequence `public.outbox_seq_seq`. Cursors compare sequence values and can tolerate gaps. Preserve the sequence state during migration.

### Migration history

| Revision | Change |
| --- | --- |
| [`0001`](../track-a-web/backend/alembic/versions/0001_initial_schema.py) | Initial cases, accounts, sessions, grants, stock, assignments, planning, audit and synchronization tables. |
| [`0002`](../track-a-web/backend/alembic/versions/0002_mesh_wire.py) | Keep original signed bytes and the public return address beside existing projections. |
| [`0003`](../track-a-web/backend/alembic/versions/0003_teams.py) | Scoped teams and suspension reason. |
| [`0004`](../track-a-web/backend/alembic/versions/0004_households.py) | Manual household identity, revocable QR and explicit aid-history grants. |
| [`0005`](../track-a-web/backend/alembic/versions/0005_logistics.py) | In-transit stock, custody and quarantine. All existing quantities retain their meaning. |
| [`0006`](../track-a-web/backend/alembic/versions/0006_operational_review.py) | Human verification, cross-association handoff and canonical need subjects. |
| [`0007`](../track-a-web/backend/alembic/versions/0007_custody_corrections.py) | Reference issued goods when posting a delivery or a compensating entry. |
| [`0008`](../track-a-web/backend/alembic/versions/0008_report_times.py) | Keep source timestamps separate from server time and allow bounded volunteer availability. |
| [`0009`](../track-a-web/backend/alembic/versions/0009_volunteer_position.py) | Voluntary coarse position with a short disclosure window. |
| [`0010`](../track-a-web/backend/alembic/versions/0010_directory.py) | Organization contact, service areas and expiring account-bound invitations. |
| [`0011`](../track-a-web/backend/alembic/versions/0011_warehouse_grants.py) | Preserve existing site access as individual grants. New warehouses start undelegated. |
| [`0012`](../track-a-web/backend/alembic/versions/0012_responsibilities.py) | Explicit field and emergency permissions, and volunteer declarations. |
| [`0013`](../track-a-web/backend/alembic/versions/0013_physical_donations.py) | Offers, item-level receipts, inspections and inventory provenance. |
| [`0014`](../track-a-web/backend/alembic/versions/0014_field_inventory.py) | Household members, warehouse location, stock limits, field losses and notification reads. |
| [`0015`](../track-a-web/backend/alembic/versions/0015_mission_progress.py) | Persist proposed missions before nomination, assignment time and reasoned failures. |
| [`0016`](../track-a-web/backend/alembic/versions/0016_stock_requests.py) | Warehouse approval before reservations and persistent stock alert changes. |
| [`0017`](../track-a-web/backend/alembic/versions/0017_field_observations.py) | Optional field observations and warehouse operating details. |

<a id="drift"></a>
### Migration and mapping differences

The schema contains 68 indexes backing primary or unique constraints and 26 standalone indexes. A read-only Alembic `compare_metadata` run with `compare_type=True` against `Base.metadata` reported **nine `remove_index` differences**. All nine indexes exist in the deployed local schema and appear in migrations. The table below identifies the migration and the lookup or rule that would be affected.

| Index | Table | Revision | Purpose |
| --- | --- | --- | --- |
| `ix_mesh_wire_revision` | `mesh_events` | [`0002`](../track-a-web/backend/alembic/versions/0002_mesh_wire.py) | Enforce one original wire snapshot or cancellation per scoped source revision. |
| `ix_mesh_outbox_poll` | `outbox` | [`0002`](../track-a-web/backend/alembic/versions/0002_mesh_wire.py) | Poll one incident in sequence order. |
| `ix_custody_res` | `field_custody` | [`0005`](../track-a-web/backend/alembic/versions/0005_logistics.py) | Find issued goods by reservation. |
| `ix_transfer_dest` | `transfers` | [`0005`](../track-a-web/backend/alembic/versions/0005_logistics.py) | List inbound transfers by destination and time. |
| `ix_transfer_src` | `transfers` | [`0005`](../track-a-web/backend/alembic/versions/0005_logistics.py) | List outbound transfers by source and time. |
| `ix_delivery_correction` | `deliveries` | [`0007`](../track-a-web/backend/alembic/versions/0007_custody_corrections.py) | Find reversals of a delivery. |
| `ix_stock_movement_lot_time` | `stock_movements` | [`0007`](../track-a-web/backend/alembic/versions/0007_custody_corrections.py) | Trace a lot’s movement history in time order. |
| `ix_mesh_expiry` | `mesh_events` | [`0008`](../track-a-web/backend/alembic/versions/0008_report_times.py) | Find packets by expiration time. |
| `ix_mesh_scope_revision` | `mesh_events` | [`0008`](../track-a-web/backend/alembic/versions/0008_report_times.py) | Look up an owner, request and source revision together. |

**Review generated migrations before applying them.** In particular, dropping `ix_mesh_wire_revision` would remove a partial uniqueness rule. Decide whether to represent these indexes in the mappings or explicitly retain them as migration-managed objects. The comparison covers what the configured Alembic inspector checks. It does not certify view definitions, server defaults, every check constraint, grants or production settings.

### Read-only diagnostic queries

Run these only through a database account authorized to inspect the relevant scope. They return aggregate counts without case text, identities or packet bytes.

```sql
SELECT version_num FROM public.alembic_version;

SELECT kind, status, count(*) AS jobs, min(created_at) AS oldest
FROM public.outbox
GROUP BY kind, status
ORDER BY kind, status;

SELECT count(*) AS reservations_to_review
FROM public.reservations
WHERE needs_release AND allocated > consumed + released;
```

The next check compares the recorded lot commitment with unconsumed reservations and transfers awaiting dispatch. Each child relation is summed separately to avoid multiplying quantities. A nonzero result calls for investigation against stock movement history.

```sql
WITH need_holds AS (
    SELECT lot_id, sum(allocated - consumed - released) AS units
    FROM public.reservations
    GROUP BY lot_id
), transfer_holds AS (
    SELECT lot_id, sum(approved) AS units
    FROM public.transfers
    WHERE state = 'reserved'
    GROUP BY lot_id
)
SELECT count(*) AS lots_with_different_balances
FROM public.lots AS l
LEFT JOIN need_holds AS n ON n.lot_id = l.id
LEFT JOIN transfer_holds AS t ON t.lot_id = l.id
WHERE l.reserved <> coalesce(n.units, 0) + coalesce(t.units, 0);
```

<a id="runbook"></a>
## 9. Running and recovering the service

### Native workstation

Use Python 3.11 or 3.12, Node.js with npm and PostgreSQL server tools including `initdb`, `pg_ctl` and `postgres` on PATH. From the repository root, the first setup is as follows.

```bash
cd track-a-web
python3 -m venv .venv
.venv/bin/python -m pip install --only-binary=:all: -r backend/requirements.lock
(cd web && npm ci && npm run build)
.venv/bin/python scripts/init_local.py
.venv/bin/python scripts/run_local.py
```

For a normal restart from `track-a-web/` use `.venv/bin/python scripts/run_local.py`. Open `http://127.0.0.1:8000`. [The launcher](../track-a-web/scripts/run_local.py) uses a private Unix socket, checks the cluster data directory, selects the `wabel` database, points static serving at `web/dist` and overrides both database URLs, migration mode, app mode and inference mode. It uses `.local-wabel/pgdata` for a new installation and can reuse the original private cluster directory on upgrades. An existing `relief` database is separate.

| Option | Use |
| --- | --- |
| `--initialize-only` | Prepare the database and exit before serving HTTP. |
| `--reuse-database --port 8001` | Attach another dashboard to the already-running project cluster. Both servers share data. Keep the process owning PostgreSQL running. |
| `--gateway-host PRIVATE_LAN_IP` | Start TLS on port 8443 with the provisioned mobile group and a device-trusted local CA. Keep the gateway's private credentials on the host. |

[`scripts/init_local.py`](../track-a-web/scripts/init_local.py) fills missing local configuration values and attempts to set `.env` permissions to owner-only. [`local_data.py`](../track-a-web/backend/app/local_data.py) initializes synthetic operational data once in local mode. Its `app_meta` marker is `wabel_local_v1`. Without the marker, preexisting users, organizations, areas, items, incidents or warehouses cause initialization to stop to prevent an accidental merge. Changing the local initialization password after population does not rewrite existing password hashes.

### Container and hosted environments

[Compose](../track-a-web/docker-compose.yml) runs a private PostgreSQL 16 service with a `wabeldata` volume and the `relief` database. The app listens on port 8000 inside its container. `APP_PORT` controls the host mapping. The [Dockerfile](../track-a-web/Dockerfile) builds the web bundle, installs the backend and runs `python -m app.bootstrap` before Uvicorn. The optional `local-llm` profile runs a separate inference server and requires a compatible model. [Offline](../track-a-web/docker-compose.offline.yml) and [browser test](../track-a-web/docker-compose.e2e.yml) configurations serve separate purposes.

| Setting | Meaning and deployment consequence |
| --- | --- |
| `APP_MODE` | Default `standalone`. `local` initializes local data. `browser-test` uses isolated fixtures. `production` and `staging` enforce stronger configuration checks. |
| `DATABASE_URL` | Runtime SQLAlchemy connection. Keep credentials in server-side configuration. |
| `MIGRATION_DATABASE_URL` | Optional separate migration connection. Defaults to the runtime URL. Both must target the same intended database. |
| `MIGRATE_ON_START` | Defaults to true. Disable for a deployment that runs migrations separately. |
| `SESSION_SECRET`, `SECURE_COOKIES`, `SESSION_HOURS` | Hosted mode requires a secret of at least 32 characters and secure cookies. Sessions are persisted server-side. The default lifetime is 12 hours. |
| `ALLOWED_FRONTEND_ORIGINS` | Comma-separated exact origins. Omit for the same-origin bundle. |
| `STATIC_DIR` | Built frontend directory. The default container path is `/app/static`. |
| `RATE_LIMIT_ENABLED` | Enables the process-local limiter by default. |
| `LLM_MODE`, `LLM_TIMEOUT_SECONDS` | Select the configured model endpoint and timeout. Native startup reads the settings in the local .env file. |
| `LOCAL_LLM_BASE_URL`, `LOCAL_LLM_MODEL` | Server-side local inference endpoint and model name. |
| `OPENAI_BASE_URL`, `OPENAI_MODEL`, `OPENAI_API_KEY` | OpenAI-compatible chat endpoint, model identifier, and server-side bearer credential. Public intake preview uses its own provider-check gate. |
| `RELIEF_MESH_GROUP` | Path to provisioned gateway configuration. The private parts must stay outside the served bundle. |
| `WABEL_PASSWORD`, `BROWSER_TEST_PASSWORD` | Separate initialization inputs for local and isolated browser-test accounts. |

For hosted installations, use the [project deployment guide](../docs/supabase-deployment.md) for database privileges and cutover. Keep schema ownership and DDL with the migration identity. Limit the runtime identity to the required application objects and sequence access. Avoid exposing the application schema through a separate client-facing database API. The web service applies authorization on behalf of its users.

### Bootstrap and release order

1. [`app.bootstrap`](../track-a-web/backend/app/bootstrap.py) validates settings and probes the runtime database up to 60 times with one-second delays.
2. With startup migration enabled, a dedicated connection holds PostgreSQL advisory lock `72026` while Alembic upgrades to head. The runner passes that connection into [`alembic/env.py`](../track-a-web/backend/alembic/env.py), commits and releases the lock. The lock is session-scoped, so the migration connection needs session affinity.
3. Only local and browser-test modes enter an initialization transaction guarded by advisory transaction lock `72027`. Standalone and hosted installations require their own approved provisioning of initial operators and default intake.
4. Uvicorn loads `app.main:app`. Starting Uvicorn directly skips the separate bootstrap command. A successful process start alone does not establish that the intended schema is ready.

For an explicitly configured environment, start in `track-a-web/backend/` with the target URLs already supplied by the deployment. The shell does not inherit the native launcher's generated socket URL automatically.

```bash
../.venv/bin/python -m alembic heads
../.venv/bin/python -m alembic current
../.venv/bin/python -m alembic history
```

For a planned upgrade, take a verified backup, review the migration in staging and run `../.venv/bin/python -m alembic upgrade head` once from the same directory with the intended migration identity. Coordinate this with startup migration. Recheck current revision, grants, readiness and role-scoped reads. Review data loss and compatibility before considering any downgrade.

### Backups and restore verification

[`app.database_archive`](../track-a-web/backend/app/database_archive.py) selects existing managed objects in `public` from ORM metadata plus the Alembic table, assessed-need view and outbox sequence. It relies on libpq service definitions, `pg_dump` and `pg_restore`. The example service names below are placeholders. Run from `track-a-web/backend/` using a protected service file and a private archive parent directory.

```bash
../.venv/bin/python -m app.database_archive backup \
  --service source_service --directory /secure/backups/wabel-release

../.venv/bin/python -m app.database_archive restore \
  --service empty_staging_service --directory /secure/backups/wabel-release
```

- **Backup.** The destination directory must be new. The tool creates it with mode `0700`, starts a repeatable-read, read-only transaction, exports its snapshot and writes `application.dump` in custom format plus `manifest.json`. Freeze writes for a final cutover so source changes and sequence advances cannot outrun the archive.
- **Manifest.** Per-relation checks include row counts and a SHA-256 digest over sorted MD5 values of JSONB row representations, including duplicates, with UTC time handling. Sequence state includes `last_value` and `is_called`. Protect both files. The manifest checks content consistency. Verify the archive’s origin separately.
- **Restore.** Choose a fresh isolated target. The tool rejects unrecognized managed relation names and an existing managed schema. Restore uses a single transaction with exit-on-error and excludes ownership and ACLs. Content verification runs **after** restore. A verification mismatch blocks cutover and requires investigation. It cannot roll back a restore that already committed.
- **Acceptance.** Verify object inventory, content, next outbox sequence, runtime grants, default intake, readiness and application behavior. Rehearse against the actual target PostgreSQL version. Restore credentials, private gateway material and deployment configuration through their separate protected process. Keep the previous database intact until cutover is accepted.

### Health and diagnosis

```bash
curl -fsS http://127.0.0.1:8000/api/v1/health/live
curl -fsS http://127.0.0.1:8000/api/v1/health/ready
curl -fsS http://127.0.0.1:8000/api/v1/health
```

| Observation | First checks |
| --- | --- |
| Live works, ready fails | Liveness only checks the HTTP process. Readiness executes `SELECT 1`. Inspect target database, socket or network, grants and connectivity. |
| Health says degraded or manual | Inspect the JSON fields for database, inference, mode and mesh availability. The inference field describes configuration and does not probe model quality or reachability. |
| Ready works, intake fails | Confirm the active database, schema revision, default intake and valid area. Readiness alone does not query application tables. |
| Sign-in succeeds but a workspace is empty | Check `/auth/me`, association approval, membership, current grants and reporting filters. Check whether a different launcher is pointing to another database. |
| Delivery conflicts or stock appears missing | Compare net deliveries, positive reservations, field balance, transfer holds, quarantine and expiry. Check for `needs_release`. |
| Plan approval fails | Refresh permissions, lot and need versions, case review, coverage and plan expiry, then recalculate. |
| Device receives no response | Check TLS trust, gateway provisioning, source event and revision, pending or rejected state, recipient keys, signed outbox rows, expiry and per-identity cursor. |

### Testing and change checklist

The isolated runner [`scripts/test_postgres.py`](../track-a-web/scripts/test_postgres.py) starts a temporary PostgreSQL cluster and invokes pytest from the backend directory. The [test harness](../track-a-web/backend/tests/conftest.py) recreates a disposable database with a `_test` suffix. Keep it isolated from working data. From `track-a-web/` run one of the following.

```bash
.venv/bin/python scripts/test_postgres.py
.venv/bin/python scripts/test_postgres.py tests/test_concurrency.py tests/test_logistics.py
```

The [backend tests](../track-a-web/backend/tests/) cover access, workflow, households, donations, logistics, planning, reporting, concurrency, migrations and archive recovery, gateway behavior and mobile wire compatibility. The [browser runner](../track-a-web/scripts/e2e.sh) exercises the UI against an isolated stack. The [standalone interoperability test](../track-b-mobile/tools/test_interop.py) covers the independent receiver.

When a change touches persistence, update the mapping and migration together, review custom indexes and views, test a fresh install and an upgrade, and check whether the archive selection needs to include a new non-table object. For API changes, compare `app.openapi()` with the checked-in contract and verify authentication, denied access, retry and stale-version behavior. For quantity changes, include a concurrent claim and an audited reversal. For wire changes, verify original signed bytes and old-client compatibility.

The catalogs below describe this revision. Refresh the route list from `app.routes` and OpenAPI, inspect `pg_class`, `pg_attribute`, `pg_constraint` and `pg_index` in a read-only session, and compare the exported Room schema when updating the document.

<a id="routes"></a>
## Appendix A. API reference

Every path below is relative to `/api/v1`. The inventory includes **42 GET, 65 POST, 4 PATCH and 3 PUT** operations. The generated OpenAPI endpoint and the SPA fallback are infrastructure routes outside this count. Links in the first column jump to the handler in this checkout.

**Access** describes the entry requirement. Session means a valid principal, plus CSRF for writes, and covers 101 operations. Each handler applies its own additional role and object checks. Optional means the organization directory changes its projection for a signed-in administrator. Device means the canonical gateway protocol. Directory is a public signed document.

**Inputs** name the JSON body model, query parameters and `Idempotency-Key` requirement where applicable. Braced path segments are required path parameters. A question mark after a body model indicates an optional body. The success column gives the declared HTTP code. For field formats, defaults, bounds and response models use the [OpenAPI document](../track-a-web/protocol/openapi.json). Action-specific logic lives in the linked handlers.

| Router source | Operations | Subject |
| --- | --- | --- |
| [`public.py`](../track-a-web/backend/app/api/public.py) | 15 | [Sessions, intake and device exchange](#api-public) |
| [`teams.py`](../track-a-web/backend/app/api/teams.py) | 15 | [Associations and responsibilities](#api-teams) |
| [`admin.py`](../track-a-web/backend/app/api/admin.py) | 9 | [Platform administration](#api-admin) |
| [`households.py`](../track-a-web/backend/app/api/households.py) | 7 | [Household identity and history](#api-households) |
| [`coordination.py`](../track-a-web/backend/app/api/coordination.py) | 35 | [Cases, inventory, people and allocation](#api-coordination) |
| [`review.py`](../track-a-web/backend/app/api/review.py) | 7 | [Case handoff and field review](#api-review) |
| [`operations.py`](../track-a-web/backend/app/api/operations.py) | 13 | [Alerts, geography, missions and stock requests](#api-operations) |
| [`logistics.py`](../track-a-web/backend/app/api/logistics.py) | 10 | [Transfers, custody and corrections](#api-logistics) |
| [`donations.py`](../track-a-web/backend/app/api/donations.py) | 3 | [Physical contributions](#api-donations) |

<a id="api-public"></a>
### A1. Sessions, intake and device exchange

| Method and route | Access | Inputs | Success and purpose |
| --- | --- | --- | --- |
| [`GET /health/live`](../track-a-web/backend/app/api/public.py#L35) | Public | — | `200` Check HTTP liveness |
| [`GET /health/ready`](../track-a-web/backend/app/api/public.py#L40) | Public | — | `200` Test the database connection |
| [`GET /health`](../track-a-web/backend/app/api/public.py#L46) | Public | — | `200` Read dependency and mode indicators |
| [`POST /auth/login`](../track-a-web/backend/app/api/public.py#L77) | Public | `LoginIn` | `200` Start a session and return the principal |
| [`POST /auth/logout`](../track-a-web/backend/app/api/public.py#L88) | Session | — | `200` Revoke the current session |
| [`GET /auth/me`](../track-a-web/backend/app/api/public.py#L97) | Session | — | `200` Read permissions and CSRF token |
| [`POST /auth/signup`](../track-a-web/backend/app/api/public.py#L102) | Public | `SignupIn` | `201` Create an account and optional enrollment |
| [`GET /impact`](../track-a-web/backend/app/api/public.py#L113) | Public | — | `200` Get public platform totals |
| [`GET /areas`](../track-a-web/backend/app/api/public.py#L124) | Public | — | `200` List bilingual areas |
| [`GET /organizations`](../track-a-web/backend/app/api/public.py#L130) | Optional | — | `200` List the directory with pending entries for administrators |
| [`POST /intake/preview`](../track-a-web/backend/app/api/public.py#L139) | Public | `PreviewIn` | `200` Suggest structured entries from a report |
| [`POST /intake/requests`](../track-a-web/backend/app/api/public.py#L146) | Public | `IntakeIn` | `201` Submit a case and return its receipt |
| [`POST /mesh/events`](../track-a-web/backend/app/api/public.py#L185) | Device | Binary CBOR | `200` Verify and ingest a signed event |
| [`POST /mesh/updates`](../track-a-web/backend/app/api/public.py#L218) | Device | Binary CBOR | `200` Poll scoped return packets |
| [`GET /mesh/trust-directory`](../track-a-web/backend/app/api/public.py#L236) | Directory | — | `200` Fetch the signed public roster |

<a id="api-teams"></a>
### A2. Associations and responsibilities

| Method and route | Access | Inputs | Success and purpose |
| --- | --- | --- | --- |
| [`POST /organizations`](../track-a-web/backend/app/api/teams.py#L27) | Session | `NameIn` | `201` Register an association for review |
| [`POST /admin/organizations/{org_id}/suspend`](../track-a-web/backend/app/api/teams.py#L38) | Session | `Reason` | `200` Suspend an association |
| [`GET /organizations/{org_id}/roster`](../track-a-web/backend/app/api/teams.py#L52) | Session | — | `200` Read the association roster |
| [`POST /organizations/{org_id}/teams`](../track-a-web/backend/app/api/teams.py#L86) | Session | `NameIn` | `201` Create a named team |
| [`PUT /teams/{team_id}/members/{member_id}`](../track-a-web/backend/app/api/teams.py#L99) | Session | — | `200` Add an approved membership to a team |
| [`POST /organizations/{org_id}/members/{member_id}/approve`](../track-a-web/backend/app/api/teams.py#L117) | Session | — | `200` Approve a member within an association |
| [`GET /organizations/{oid}/profile`](../track-a-web/backend/app/api/teams.py#L141) | Session | — | `200` Read directory details |
| [`PATCH /organizations/{oid}/profile`](../track-a-web/backend/app/api/teams.py#L162) | Session | `DirectoryProfile` | `200` Update the association profile and areas |
| [`POST /organizations/{oid}/members/{mid}/invite`](../track-a-web/backend/app/api/teams.py#L188) | Session | — | `201` Issue a membership invitation |
| [`POST /invitations/accept`](../track-a-web/backend/app/api/teams.py#L220) | Session | `InviteToken` | `200` Redeem an invitation |
| [`POST /organizations/{oid}/volunteer`](../track-a-web/backend/app/api/teams.py#L249) | Session | — | `200` Request volunteer enrollment |
| [`PUT /organizations/{oid}/members/{mid}/responsibilities`](../track-a-web/backend/app/api/teams.py#L262) | Session | `Responsibilities` | `200` Set operational responsibilities |
| [`POST /organizations/{oid}/members/{mid}/revoke`](../track-a-web/backend/app/api/teams.py#L286) | Session | — | `200` Revoke a membership |
| [`GET /organizations/{oid}/receiving-sites`](../track-a-web/backend/app/api/teams.py#L303) | Session | — | `200` List receiving warehouses |
| [`POST /organization-applications`](../track-a-web/backend/app/api/teams.py#L311) | Session | `NameIn` | `201` Submit an association application |

<a id="api-admin"></a>
### A3. Platform administration

| Method and route | Access | Inputs | Success and purpose |
| --- | --- | --- | --- |
| [`GET /admin/audit`](../track-a-web/backend/app/api/admin.py#L17) | Session | Query `limit`, `offset` | `200` Read filtered audit history |
| [`GET /admin/organizations`](../track-a-web/backend/app/api/admin.py#L23) | Session | — | `200` Inspect association records |
| [`POST /admin/organizations/{org_id}/approve`](../track-a-web/backend/app/api/admin.py#L29) | Session | — | `200` Approve an association |
| [`GET /admin/accounts`](../track-a-web/backend/app/api/admin.py#L36) | Session | — | `200` Inspect accounts and memberships |
| [`POST /admin/memberships/{membership_id}/approve`](../track-a-web/backend/app/api/admin.py#L41) | Session | — | `200` Approve a membership |
| [`POST /admin/accounts/{uid}/access`](../track-a-web/backend/app/api/admin.py#L62) | Session | `AccountChange` | `200` Change account access and revoke sessions |
| [`POST /admin/accounts/{uid}/membership`](../track-a-web/backend/app/api/admin.py#L84) | Session | `Affiliation` | `200` Manage an account’s affiliation |
| [`GET /admin/overview`](../track-a-web/backend/app/api/admin.py#L104) | Session | — | `200` Read platform management totals |
| [`POST /admin/organizations/{oid}/reject`](../track-a-web/backend/app/api/admin.py#L116) | Session | `Rejection` | `200` Reject an association application |

<a id="api-households"></a>
### A4. Household identity and history

| Method and route | Access | Inputs | Success and purpose |
| --- | --- | --- | --- |
| [`POST /families/qr/lookup`](../track-a-web/backend/app/api/households.py#L76) | Session | `Token` | `200` Find a household by QR token |
| [`POST /families/{fid}/qr/rotate`](../track-a-web/backend/app/api/households.py#L86) | Session | `Version` | `200` Replace the current QR token |
| [`GET /families/{fid}/aid-history`](../track-a-web/backend/app/api/households.py#L103) | Session | — | `200` Retrieve scoped assistance history |
| [`POST /families/{fid}/share`](../track-a-web/backend/app/api/households.py#L151) | Session | `Link` | `200` Grant another association read access |
| [`POST /families/{fid}/merge`](../track-a-web/backend/app/api/households.py#L166) | Session | `Link` | `200` Merge an alias into a canonical household |
| [`POST /families/{fid}/verify`](../track-a-web/backend/app/api/households.py#L189) | Session | `Version` | `200` Record household verification |
| [`POST /families/{fid}/members`](../track-a-web/backend/app/api/households.py#L208) | Session | `MemberIn` | `201` Add a household member |

<a id="api-coordination"></a>
### A5. Cases, inventory, people and allocation

| Method and route | Access | Inputs | Success and purpose |
| --- | --- | --- | --- |
| [`GET /incidents`](../track-a-web/backend/app/api/coordination.py#L54) | Session | Query `area_id`, `type`, `state`, `owner_org_id`, `org_id`, `min_age_minutes`, `needs_review`, `view`, `item_id`, `limit`, `offset` | `200` Search scoped incidents |
| [`GET /incidents/{incident_id}`](../track-a-web/backend/app/api/coordination.py#L82) | Session | — | `200` Retrieve one case by internal ID |
| [`GET /incidents/{owner}/{request_id}`](../track-a-web/backend/app/api/coordination.py#L92) | Session | — | `200` Retrieve one case by device identity |
| [`POST /incidents/{incident_id}/triage`](../track-a-web/backend/app/api/coordination.py#L104) | Session | `TriageIn` | `200` Record a coordinator assessment |
| [`POST /incidents/{incident_id}/assign`](../track-a-web/backend/app/api/coordination.py#L110) | Session | `AssignIn`<br>Key optional | `200` Assign a volunteer or fill a proposal |
| [`POST /incidents/{incident_id}/reconcile`](../track-a-web/backend/app/api/coordination.py#L123) | Session | `ReasonIn` | `200` Acknowledge and reconcile a changed report |
| [`POST /incidents/{incident_id}/cancel-confirm`](../track-a-web/backend/app/api/coordination.py#L129) | Session | `ReasonIn` | `200` Confirm cancellation and release commitments |
| [`POST /incidents/{incident_id}/resolve`](../track-a-web/backend/app/api/coordination.py#L136) | Session | `ResolveIn` | `200` Close the case with an outcome |
| [`POST /incidents/{owner}/{request_id}/{action}`](../track-a-web/backend/app/api/coordination.py#L142) | Session | `Object` | `200` Apply triage, assignment, reconciliation, cancellation confirmation or resolution by device identity |
| [`POST /intake/field`](../track-a-web/backend/app/api/coordination.py#L159) | Session | `FieldAssessmentIn` | `201` Record a field assessment |
| [`GET /needs`](../track-a-web/backend/app/api/coordination.py#L168) | Session | Query `incident_id` | `200` List need lines for the requested scope |
| [`POST /needs`](../track-a-web/backend/app/api/coordination.py#L173) | Session | `NeedCreateIn` | `201` Add a reviewed need |
| [`PATCH /needs/{need_id}`](../track-a-web/backend/app/api/coordination.py#L180) | Session | `NeedPatchIn` | `200` Edit or close a need |
| [`GET /families`](../track-a-web/backend/app/api/coordination.py#L187) | Session | Query `org_id`, `q` | `200` Find scoped households |
| [`POST /families`](../track-a-web/backend/app/api/coordination.py#L200) | Session | `FamilyIn` | `201` Register a household |
| [`GET /items`](../track-a-web/backend/app/api/coordination.py#L216) | Session | — | `200` Read the catalog |
| [`POST /items`](../track-a-web/backend/app/api/coordination.py#L221) | Session | `ItemIn` | `201` Create a catalog item |
| [`GET /warehouses`](../track-a-web/backend/app/api/coordination.py#L227) | Session | — | `200` Read scoped sites and lot summaries |
| [`POST /warehouses`](../track-a-web/backend/app/api/coordination.py#L232) | Session | `WarehouseIn` | `201` Register a warehouse |
| [`POST /warehouses/{warehouse_id}/coverage`](../track-a-web/backend/app/api/coordination.py#L238) | Session | `CoverageIn` | `200` Change site reachability and costs |
| [`GET /lots`](../track-a-web/backend/app/api/coordination.py#L246) | Session | — | `200` List accessible stock batches |
| [`POST /lots`](../track-a-web/backend/app/api/coordination.py#L251) | Session | `LotIn`<br>Key optional | `201` Receive a new batch |
| [`POST /stock/movements`](../track-a-web/backend/app/api/coordination.py#L260) | Session | `StockMovementIn`<br>Key optional | `200` Post receipt, correction, reservation or release |
| [`GET /volunteers`](../track-a-web/backend/app/api/coordination.py#L275) | Session | Query `incident_id`, `skill` | `200` Find volunteers against the requested criteria |
| [`PATCH /volunteers/me`](../track-a-web/backend/app/api/coordination.py#L281) | Session | `VolunteerPatchIn` | `200` Edit own volunteer profile |
| [`GET /volunteers/me`](../track-a-web/backend/app/api/coordination.py#L288) | Session | — | `200` Read own volunteer profile |
| [`POST /volunteers/{volunteer_id}/skills/{skill}/verify`](../track-a-web/backend/app/api/coordination.py#L301) | Session | — | `200` Confirm a volunteer qualification |
| [`GET /tasks`](../track-a-web/backend/app/api/coordination.py#L309) | Session | — | `200` Read own mission list |
| [`POST /tasks/{task_id}/transition`](../track-a-web/backend/app/api/coordination.py#L320) | Session | `TaskTransitionIn` | `200` Record an assignee action |
| [`POST /deliveries`](../track-a-web/backend/app/api/coordination.py#L328) | Session | `DeliveryIn`<br>Key optional | `201` Post a direct delivery |
| [`POST /plans/preview`](../track-a-web/backend/app/api/coordination.py#L347) | Session | `PlanPreviewIn` | `200` Compute and store allocation alternatives |
| [`GET /plans/{plan_id}`](../track-a-web/backend/app/api/coordination.py#L352) | Session | — | `200` Read a saved proposal |
| [`POST /plans/{plan_id}/approve`](../track-a-web/backend/app/api/coordination.py#L357) | Session | `PlanApproveIn` | `200` Convert a chosen alternative to reservations |
| [`GET /analytics`](../track-a-web/backend/app/api/coordination.py#L364) | Session | — | `200` Summarize visible demand and delivery |
| [`GET /dashboard/summary`](../track-a-web/backend/app/api/coordination.py#L369) | Session | Query `org_id`, `hours` | `200` Read a scoped dashboard summary |

<a id="api-review"></a>
### A6. Case handoff and field review

| Method and route | Access | Inputs | Success and purpose |
| --- | --- | --- | --- |
| [`POST /incidents/{iid}/handoff`](../track-a-web/backend/app/api/review.py#L51) | Session | `Offer` | `201` Offer responsibility to another association |
| [`GET /handoffs`](../track-a-web/backend/app/api/review.py#L71) | Session | — | `200` Read incoming handoff proposals |
| [`POST /handoffs/{hid}/{decision}`](../track-a-web/backend/app/api/review.py#L87) | Session | — | `200` Accept or decline a handoff |
| [`POST /incidents/{iid}/reopen`](../track-a-web/backend/app/api/review.py#L112) | Session | `ReasonIn` | `200` Reopen a resolved case for review |
| [`POST /needs/{nid}/link-source`](../track-a-web/backend/app/api/review.py#L136) | Session | `Source` | `200` Link another report to an assessed need |
| [`POST /volunteers/me/position`](../track-a-web/backend/app/api/review.py#L172) | Session | `Position` | `200` Update voluntary position information |
| [`POST /volunteers/me/skills/{skill}`](../track-a-web/backend/app/api/review.py#L208) | Session | `Credential`? | `200` Declare a skill for verification |

<a id="api-operations"></a>
### A7. Alerts, geography, missions and stock requests

| Method and route | Access | Inputs | Success and purpose |
| --- | --- | --- | --- |
| [`GET /notifications`](../track-a-web/backend/app/api/operations.py#L138) | Session | Query `offset` | `200` Read visible events and acknowledgment state |
| [`POST /notifications/{eid}/acknowledge`](../track-a-web/backend/app/api/operations.py#L177) | Session | — | `200` Mark an event as read |
| [`PUT /warehouses/{wid}/threshold`](../track-a-web/backend/app/api/operations.py#L200) | Session | `Threshold` | `200` Set warehouse item limits |
| [`GET /warehouses/{wid}/alerts`](../track-a-web/backend/app/api/operations.py#L233) | Session | — | `200` Refresh active site alerts |
| [`PATCH /warehouses/{wid}/location`](../track-a-web/backend/app/api/operations.py#L313) | Session | `SiteDetails` | `200` Update warehouse location or operating details |
| [`GET /geography`](../track-a-web/backend/app/api/operations.py#L342) | Session | Query `org_id`, `area_id`, `kind`, `offset` | `200` Read scoped map data |
| [`GET /dashboard/operations`](../track-a-web/backend/app/api/operations.py#L499) | Session | Query `org_id`, `area_id`, `category`, `hours` | `200` Summarize operations over the selected window |
| [`POST /incidents/{iid}/missions/{tid}/cancel`](../track-a-web/backend/app/api/operations.py#L666) | Session | `ReasonIn` | `200` Cancel a mission with a reason |
| [`POST /incidents/{iid}/mission-proposals`](../track-a-web/backend/app/api/operations.py#L720) | Session | `MissionProposal` | `201` Record mission requirements before assignment |
| [`GET /stock-request-sites`](../track-a-web/backend/app/api/operations.py#L784) | Session | — | `200` List eligible sites for stock requests |
| [`POST /needs/{nid}/stock-requests`](../track-a-web/backend/app/api/operations.py#L797) | Session | `RequestStock`<br>Key required | `201` Ask a site to reserve goods |
| [`GET /stock-requests`](../track-a-web/backend/app/api/operations.py#L854) | Session | Query `need_id`, `warehouse_id`, `offset` | `200` List scoped reservation requests |
| [`POST /stock-requests/{rid}/{action}`](../track-a-web/backend/app/api/operations.py#L901) | Session | `StockDecision`<br>Key required | `200` Approve, reject or cancel a request |

<a id="api-logistics"></a>
### A8. Transfers, custody and corrections

| Method and route | Access | Inputs | Success and purpose |
| --- | --- | --- | --- |
| [`GET /transfer-sites`](../track-a-web/backend/app/api/logistics.py#L48) | Session | — | `200` List warehouse transfer options |
| [`GET /transfers`](../track-a-web/backend/app/api/logistics.py#L63) | Session | — | `200` Read visible transfers |
| [`POST /transfers`](../track-a-web/backend/app/api/logistics.py#L68) | Session | `TransferIn`<br>Key required | `201` Initiate a site transfer |
| [`POST /transfers/{tid}/{action}`](../track-a-web/backend/app/api/logistics.py#L76) | Session | `Step`<br>Key required | `200` Endorse, approve, reject, cancel, dispatch, receive or document transfer loss |
| [`POST /stock/lots/{lid}/quarantine`](../track-a-web/backend/app/api/logistics.py#L89) | Session | `BatchStatus` | `200` Change batch quarantine status |
| [`POST /tasks/{task_id}/reservations/{rid}/issue`](../track-a-web/backend/app/api/logistics.py#L107) | Session | `Issue`<br>Key required | `200` Issue reserved stock to a task |
| [`POST /custody/{cid}/{action}`](../track-a-web/backend/app/api/logistics.py#L120) | Session | `Issue`<br>Key required | `200` Deliver, return or report loss from custody |
| [`POST /deliveries/{did}/correct`](../track-a-web/backend/app/api/logistics.py#L136) | Session | `Issue`<br>Key required | `200` Post a compensating delivery |
| [`GET /warehouses/{wid}/movements`](../track-a-web/backend/app/api/logistics.py#L148) | Session | Query `limit`, `offset` | `200` Read movement history for one site |
| [`GET /incidents/{iid}/deliveries`](../track-a-web/backend/app/api/logistics.py#L193) | Session | Query `limit`, `offset` | `200` Read deliveries and corrections for one case |

<a id="api-donations"></a>
### A9. Physical contributions

| Method and route | Access | Inputs | Success and purpose |
| --- | --- | --- | --- |
| [`POST /donations`](../track-a-web/backend/app/api/donations.py#L107) | Session | `Offer`<br>Key required | `201` Submit a physical donation offer |
| [`GET /donations`](../track-a-web/backend/app/api/donations.py#L158) | Session | Query `view`, `org_id`, `warehouse_id`, `queue`, `limit`, `offset` | `200` Read own, review or warehouse offers |
| [`POST /donations/{did}/{action}`](../track-a-web/backend/app/api/donations.py#L270) | Session | `Decision`<br>Key required | `200` Review, accept, reject, arrange, cancel, receive, inspect or stock an offer |

<a id="dictionary"></a>
## Appendix B. PostgreSQL dictionary

This catalog lists the 44 tables in `public` by domain. Each heading links to the mapped class or the migration environment. Column order follows PostgreSQL. **Nullable** answers whether the database permits SQL null. **Server default** shows the stored default or identity mode. A dash means there is no server default. SQLAlchemy can still supply a value at insert time, including UUIDs and initial versions.

The constraint list includes every named primary key, unique constraint, foreign key and check. Foreign keys without an explicit delete action use `NO ACTION`. Indexes created by primary and unique constraints carry the constraint name and appear once, with the constraint. Additional indexes appear separately. Check and index expressions use the catalog's PostgreSQL notation, including type casts. Use the migration files to reproduce the schema.

| Domain | Tables | Columns | Direct links |
| --- | --- | --- | --- |
| [Installation and migrations](#group-1) | 2 | 3 | [`app_meta`](#db-app_meta), [`alembic_version`](#db-alembic_version) |
| [Accounts and associations](#group-2) | 10 | 69 | [`users`](#db-users), [`sessions`](#db-sessions), [`organizations`](#db-organizations), [`memberships`](#db-memberships), [`membership_invitations`](#db-membership_invitations), [`organization_areas`](#db-organization_areas), [`teams`](#db-teams), [`team_members`](#db-team_members), [`volunteers`](#db-volunteers), [`volunteer_skills`](#db-volunteer_skills) |
| [Geography and households](#group-3) | 4 | 25 | [`areas`](#db-areas), [`families`](#db-families), [`household_members`](#db-household_members), [`family_grants`](#db-family_grants) |
| [Incidents and missions](#group-4) | 6 | 91 | [`incidents`](#db-incidents), [`incident_grants`](#db-incident_grants), [`case_handoffs`](#db-case_handoffs), [`needs`](#db-needs), [`need_sources`](#db-need_sources), [`tasks`](#db-tasks) |
| [Warehouses and transfers](#group-5) | 9 | 63 | [`items`](#db-items), [`warehouses`](#db-warehouses), [`warehouse_areas`](#db-warehouse_areas), [`warehouse_grants`](#db-warehouse_grants), [`lots`](#db-lots), [`stock_thresholds`](#db-stock_thresholds), [`stock_alert_states`](#db-stock_alert_states), [`stock_movements`](#db-stock_movements), [`transfers`](#db-transfers) |
| [Allocation and fulfillment](#group-6) | 5 | 59 | [`plans`](#db-plans), [`reservation_requests`](#db-reservation_requests), [`reservations`](#db-reservations), [`field_custody`](#db-field_custody), [`deliveries`](#db-deliveries) |
| [Donations](#group-7) | 3 | 28 | [`donations`](#db-donations), [`donation_items`](#db-donation_items), [`donation_events`](#db-donation_events) |
| [Device synchronization](#group-8) | 2 | 27 | [`mesh_events`](#db-mesh_events), [`outbox`](#db-outbox) |
| [Audit and request handling](#group-9) | 3 | 20 | [`idempotency_keys`](#db-idempotency_keys), [`audit_events`](#db-audit_events), [`notification_reads`](#db-notification_reads) |

<a id="group-1"></a>
### B1. Installation and migrations

<a id="db-app_meta"></a>
#### `app_meta` · [`AppMeta`](../track-a-web/backend/app/models.py#L603)

Application markers used to recognize a completed local initialization.

| Column | PostgreSQL type | Nullable | Server default |
| --- | --- | --- | --- |
| `key` | `character varying(60)` | No | — |
| `value` | `character varying(200)` | No | — |

| Constraint or index | Definition |
| --- | --- |
| `app_meta_pkey` | `PRIMARY KEY (key)` |

<a id="db-alembic_version"></a>
#### `alembic_version` · [Alembic](../track-a-web/backend/alembic/env.py)

Alembic control record identifying the applied revision.

| Column | PostgreSQL type | Nullable | Server default |
| --- | --- | --- | --- |
| `version_num` | `character varying(32)` | No | — |

| Constraint or index | Definition |
| --- | --- |
| `alembic_version_pkc` | `PRIMARY KEY (version_num)` |

<a id="group-2"></a>
### B2. Accounts and associations

<a id="db-users"></a>
#### `users` · [`User`](../track-a-web/backend/app/models.py#L88)

Login identity, display name, password verifier, account status and platform administrator flag.

| Column | PostgreSQL type | Nullable | Server default |
| --- | --- | --- | --- |
| `id` | `uuid` | No | — |
| `login` | `character varying(80)` | No | — |
| `display_name` | `character varying(120)` | No | — |
| `password_hash` | `character varying(255)` | No | — |
| `status` | `character varying(20)` | No | — |
| `is_admin` | `boolean` | No | — |
| `created_at` | `timestamp with time zone` | No | `now()` |

| Constraint or index | Definition |
| --- | --- |
| `users_pkey` | `PRIMARY KEY (id)` |
| `users_login_key` | `UNIQUE (login)` |
| `ck_user_status` | `CHECK (status::text = ANY (ARRAY['active'::character varying, 'disabled'::character varying]::text[]))` |

**Referenced by** [`audit_events`](#db-audit_events), [`case_handoffs`](#db-case_handoffs), [`deliveries`](#db-deliveries), [`donation_events`](#db-donation_events), [`donations`](#db-donations), [`family_grants`](#db-family_grants), [`household_members`](#db-household_members), [`incident_grants`](#db-incident_grants), [`incidents`](#db-incidents), [`membership_invitations`](#db-membership_invitations), [`memberships`](#db-memberships), [`need_sources`](#db-need_sources), [`needs`](#db-needs), [`notification_reads`](#db-notification_reads), [`organizations`](#db-organizations), [`plans`](#db-plans), [`reservation_requests`](#db-reservation_requests), [`reservations`](#db-reservations), [`sessions`](#db-sessions), [`stock_movements`](#db-stock_movements), [`tasks`](#db-tasks), [`volunteer_skills`](#db-volunteer_skills), [`volunteers`](#db-volunteers).

<a id="db-sessions"></a>
#### `sessions` · [`SessionRow`](../track-a-web/backend/app/models.py#L118)

Server-side session, token digest, CSRF value and validity window for an account.

| Column | PostgreSQL type | Nullable | Server default |
| --- | --- | --- | --- |
| `id` | `uuid` | No | — |
| `token_hash` | `character varying(64)` | No | — |
| `csrf_token` | `character varying(64)` | No | — |
| `user_id` | `uuid` | No | — |
| `created_at` | `timestamp with time zone` | No | `now()` |
| `expires_at` | `timestamp with time zone` | No | — |
| `revoked_at` | `timestamp with time zone` | Yes | — |

| Constraint or index | Definition |
| --- | --- |
| `sessions_pkey` | `PRIMARY KEY (id)` |
| `sessions_token_hash_key` | `UNIQUE (token_hash)` |
| `sessions_user_id_fkey` | `FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE` |

<a id="db-organizations"></a>
#### `organizations` · [`Organization`](../track-a-web/backend/app/models.py#L65)

Association identity, approval, suspension or rejection information, directory fields and default intake designation.

| Column | PostgreSQL type | Nullable | Server default |
| --- | --- | --- | --- |
| `id` | `uuid` | No | — |
| `name` | `character varying(200)` | No | — |
| `approved` | `boolean` | No | — |
| `approved_by` | `uuid` | Yes | — |
| `approved_at` | `timestamp with time zone` | Yes | — |
| `is_default_intake` | `boolean` | No | — |
| `created_at` | `timestamp with time zone` | No | `now()` |
| `suspension_reason` | `character varying(300)` | Yes | — |
| `contact` | `character varying(160)` | Yes | — |
| `legal_name` | `character varying(200)` | Yes | — |
| `version` | `integer` | No | `1` |

| Constraint or index | Definition |
| --- | --- |
| `organizations_pkey` | `PRIMARY KEY (id)` |
| `organizations_name_key` | `UNIQUE (name)` |
| `organizations_approved_by_fkey` | `FOREIGN KEY (approved_by) REFERENCES users(id)` |
| `uq_single_default_intake` | `UNIQUE INDEX USING btree (is_default_intake) WHERE is_default_intake` |

**Referenced by** [`case_handoffs`](#db-case_handoffs), [`donations`](#db-donations), [`families`](#db-families), [`family_grants`](#db-family_grants), [`incident_grants`](#db-incident_grants), [`incidents`](#db-incidents), [`memberships`](#db-memberships), [`organization_areas`](#db-organization_areas), [`teams`](#db-teams), [`volunteers`](#db-volunteers), [`warehouses`](#db-warehouses).

<a id="db-memberships"></a>
#### `memberships` · [`Membership`](../track-a-web/backend/app/models.py#L100)

One account’s role and approval in an association, with separate field and responder permissions.

| Column | PostgreSQL type | Nullable | Server default |
| --- | --- | --- | --- |
| `id` | `uuid` | No | — |
| `user_id` | `uuid` | No | — |
| `org_id` | `uuid` | No | — |
| `role` | `character varying(20)` | No | — |
| `status` | `character varying(20)` | No | — |
| `approved_by` | `uuid` | Yes | — |
| `created_at` | `timestamp with time zone` | No | `now()` |
| `field_authorized` | `boolean` | No | `false` |
| `responder_authorized` | `boolean` | No | `false` |

| Constraint or index | Definition |
| --- | --- |
| `memberships_pkey` | `PRIMARY KEY (id)` |
| `uq_membership_user_org` | `UNIQUE (user_id, org_id)` |
| `memberships_approved_by_fkey` | `FOREIGN KEY (approved_by) REFERENCES users(id)` |
| `memberships_org_id_fkey` | `FOREIGN KEY (org_id) REFERENCES organizations(id) ON DELETE CASCADE` |
| `memberships_user_id_fkey` | `FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE` |
| `ck_membership_role` | `CHECK (role::text = ANY (ARRAY['volunteer'::character varying, 'coordinator'::character varying, 'warehouse_manager'::character varying]::text[]))` |
| `ck_membership_status` | `CHECK (status::text = ANY (ARRAY['pending'::character varying, 'approved'::character varying, 'revoked'::character varying]::text[]))` |

**Referenced by** [`membership_invitations`](#db-membership_invitations), [`team_members`](#db-team_members), [`warehouse_grants`](#db-warehouse_grants).

<a id="db-membership_invitations"></a>
#### `membership_invitations` · [`Invitation`](../track-a-web/backend/app/models.py#L687)

Account-bound invitation digest, issuer, expiry and use time.

| Column | PostgreSQL type | Nullable | Server default |
| --- | --- | --- | --- |
| `id` | `uuid` | No | — |
| `membership_id` | `uuid` | No | — |
| `digest` | `character varying(64)` | No | — |
| `issuer` | `uuid` | No | — |
| `expires_at` | `timestamp with time zone` | No | — |
| `used_at` | `timestamp with time zone` | Yes | — |

| Constraint or index | Definition |
| --- | --- |
| `membership_invitations_pkey` | `PRIMARY KEY (id)` |
| `membership_invitations_digest_key` | `UNIQUE (digest)` |
| `membership_invitations_issuer_fkey` | `FOREIGN KEY (issuer) REFERENCES users(id)` |
| `membership_invitations_membership_id_fkey` | `FOREIGN KEY (membership_id) REFERENCES memberships(id)` |

<a id="db-organization_areas"></a>
#### `organization_areas` · [`OrganizationArea`](../track-a-web/backend/app/models.py#L681)

Association coverage for the directory. Warehouse reachability is managed separately.

| Column | PostgreSQL type | Nullable | Server default |
| --- | --- | --- | --- |
| `org_id` | `uuid` | No | — |
| `area_id` | `uuid` | No | — |

| Constraint or index | Definition |
| --- | --- |
| `organization_areas_pkey` | `PRIMARY KEY (org_id, area_id)` |
| `organization_areas_area_id_fkey` | `FOREIGN KEY (area_id) REFERENCES areas(id)` |
| `organization_areas_org_id_fkey` | `FOREIGN KEY (org_id) REFERENCES organizations(id)` |

<a id="db-teams"></a>
#### `teams` · [`Team`](../track-a-web/backend/app/models.py#L611)

Named group belonging to one association.

| Column | PostgreSQL type | Nullable | Server default |
| --- | --- | --- | --- |
| `id` | `uuid` | No | — |
| `org_id` | `uuid` | No | — |
| `name` | `character varying(120)` | No | — |
| `created_at` | `timestamp with time zone` | No | `now()` |

| Constraint or index | Definition |
| --- | --- |
| `teams_pkey` | `PRIMARY KEY (id)` |
| `uq_team_name` | `UNIQUE (org_id, name)` |
| `teams_org_id_fkey` | `FOREIGN KEY (org_id) REFERENCES organizations(id)` |

**Referenced by** [`team_members`](#db-team_members).

<a id="db-team_members"></a>
#### `team_members` · [`TeamMember`](../track-a-web/backend/app/models.py#L620)

Link from an association team to a membership.

| Column | PostgreSQL type | Nullable | Server default |
| --- | --- | --- | --- |
| `team_id` | `uuid` | No | — |
| `membership_id` | `uuid` | No | — |

| Constraint or index | Definition |
| --- | --- |
| `team_members_pkey` | `PRIMARY KEY (team_id, membership_id)` |
| `team_members_membership_id_fkey` | `FOREIGN KEY (membership_id) REFERENCES memberships(id)` |
| `team_members_team_id_fkey` | `FOREIGN KEY (team_id) REFERENCES teams(id)` |

<a id="db-volunteers"></a>
#### `volunteers` · [`Volunteer`](../track-a-web/backend/app/models.py#L393)

Operational profile for a user with area, capacity, availability, voluntary position and contact information.

| Column | PostgreSQL type | Nullable | Server default |
| --- | --- | --- | --- |
| `id` | `uuid` | No | — |
| `user_id` | `uuid` | No | — |
| `org_id` | `uuid` | No | — |
| `area_id` | `uuid` | Yes | — |
| `capacity` | `integer` | No | — |
| `available` | `boolean` | No | — |
| `version` | `integer` | No | — |
| `available_from` | `timestamp with time zone` | Yes | — |
| `available_until` | `timestamp with time zone` | Yes | — |
| `area_lat` | `double precision` | Yes | — |
| `area_lon` | `double precision` | Yes | — |
| `position_at` | `timestamp with time zone` | Yes | — |
| `contact` | `character varying(160)` | Yes | — |
| `experience` | `character varying(300)` | Yes | — |

| Constraint or index | Definition |
| --- | --- |
| `volunteers_pkey` | `PRIMARY KEY (id)` |
| `volunteers_user_id_key` | `UNIQUE (user_id)` |
| `volunteers_area_id_fkey` | `FOREIGN KEY (area_id) REFERENCES areas(id)` |
| `volunteers_org_id_fkey` | `FOREIGN KEY (org_id) REFERENCES organizations(id)` |
| `volunteers_user_id_fkey` | `FOREIGN KEY (user_id) REFERENCES users(id)` |
| `ck_available_interval` | `CHECK (available_from IS NULL OR available_until IS NULL OR available_from < available_until)` |
| `ck_vol_capacity` | `CHECK (capacity >= 0)` |
| `ck_vol_position` | `CHECK (area_lat IS NULL AND area_lon IS NULL AND position_at IS NULL OR area_lat >= '-90'::integer::double precision AND area_lat <= 90::double precision AND area_lon >= '-180'::integer::double precision AND area_lon <= 180::double precision AND area_lat IS NOT NULL AND area_lon IS NOT NULL AND position_at IS NOT NULL)` |

**Referenced by** [`tasks`](#db-tasks), [`volunteer_skills`](#db-volunteer_skills).

<a id="db-volunteer_skills"></a>
#### `volunteer_skills` · [`VolunteerSkill`](../track-a-web/backend/app/models.py#L414)

Declared skill, current verification status and verifier for a volunteer.

| Column | PostgreSQL type | Nullable | Server default |
| --- | --- | --- | --- |
| `id` | `uuid` | No | — |
| `volunteer_id` | `uuid` | No | — |
| `skill` | `character varying(40)` | No | — |
| `verified` | `boolean` | No | — |
| `verified_by` | `uuid` | Yes | — |
| `verified_at` | `timestamp with time zone` | Yes | — |
| `qualification_ref` | `character varying(160)` | Yes | — |

| Constraint or index | Definition |
| --- | --- |
| `volunteer_skills_pkey` | `PRIMARY KEY (id)` |
| `uq_vol_skill` | `UNIQUE (volunteer_id, skill)` |
| `volunteer_skills_verified_by_fkey` | `FOREIGN KEY (verified_by) REFERENCES users(id)` |
| `volunteer_skills_volunteer_id_fkey` | `FOREIGN KEY (volunteer_id) REFERENCES volunteers(id) ON DELETE CASCADE` |

<a id="group-3"></a>
### B3. Geography and households

<a id="db-areas"></a>
#### `areas` · [`Area`](../track-a-web/backend/app/models.py#L132)

Bilingual geographic reference with the last recorded assessment time.

| Column | PostgreSQL type | Nullable | Server default |
| --- | --- | --- | --- |
| `id` | `uuid` | No | — |
| `name` | `character varying(120)` | No | — |
| `name_ar` | `character varying(120)` | No | — |
| `last_assessed_at` | `timestamp with time zone` | Yes | — |

| Constraint or index | Definition |
| --- | --- |
| `areas_pkey` | `PRIMARY KEY (id)` |
| `areas_name_key` | `UNIQUE (name)` |

**Referenced by** [`families`](#db-families), [`incidents`](#db-incidents), [`organization_areas`](#db-organization_areas), [`volunteers`](#db-volunteers), [`warehouse_areas`](#db-warehouse_areas), [`warehouses`](#db-warehouses).

<a id="db-families"></a>
#### `families` · [`Family`](../track-a-web/backend/app/models.py#L147)

Canonical or merged household, local reference, size, QR digest, verification and optional contact or support data.

| Column | PostgreSQL type | Nullable | Server default |
| --- | --- | --- | --- |
| `id` | `uuid` | No | — |
| `opaque_ref` | `character varying(40)` | No | — |
| `household_size` | `integer` | Yes | — |
| `area_id` | `uuid` | Yes | — |
| `org_id` | `uuid` | No | — |
| `created_at` | `timestamp with time zone` | No | `now()` |
| `qr_digest` | `character varying(64)` | Yes | — |
| `merged_into` | `uuid` | Yes | — |
| `version` | `integer` | No | `1` |
| `verified_at` | `timestamp with time zone` | Yes | — |
| `contact` | `character varying(160)` | Yes | — |
| `support` | `character varying(300)` | Yes | — |

| Constraint or index | Definition |
| --- | --- |
| `families_pkey` | `PRIMARY KEY (id)` |
| `families_opaque_ref_key` | `UNIQUE (opaque_ref)` |
| `families_qr_digest_key` | `UNIQUE (qr_digest)` |
| `families_area_id_fkey` | `FOREIGN KEY (area_id) REFERENCES areas(id)` |
| `families_merged_into_fkey` | `FOREIGN KEY (merged_into) REFERENCES families(id)` |
| `families_org_id_fkey` | `FOREIGN KEY (org_id) REFERENCES organizations(id)` |
| `ck_family_merge_other` | `CHECK (merged_into IS NULL OR merged_into <> id)` |
| `ck_family_size` | `CHECK (household_size IS NULL OR household_size > 0)` |

**Referenced by** [`families`](#db-families), [`family_grants`](#db-family_grants), [`household_members`](#db-household_members), [`incidents`](#db-incidents).

<a id="db-household_members"></a>
#### `household_members` · [`HouseholdMember`](../track-a-web/backend/app/models.py#L752)

Household member label and support information with registration provenance.

| Column | PostgreSQL type | Nullable | Server default |
| --- | --- | --- | --- |
| `id` | `uuid` | No | — |
| `family_id` | `uuid` | No | — |
| `label` | `character varying(80)` | No | — |
| `support` | `character varying(160)` | No | — |
| `registered_by` | `uuid` | No | — |
| `registered_at` | `timestamp with time zone` | No | `now()` |

| Constraint or index | Definition |
| --- | --- |
| `household_members_pkey` | `PRIMARY KEY (id)` |
| `household_members_family_id_fkey` | `FOREIGN KEY (family_id) REFERENCES families(id)` |
| `household_members_registered_by_fkey` | `FOREIGN KEY (registered_by) REFERENCES users(id)` |
| `ix_household_member_family` | `INDEX USING btree (family_id)` |

<a id="db-family_grants"></a>
#### `family_grants` · [`FamilyGrant`](../track-a-web/backend/app/models.py#L140)

Explicit read sharing between a household and an association.

| Column | PostgreSQL type | Nullable | Server default |
| --- | --- | --- | --- |
| `family_id` | `uuid` | No | — |
| `org_id` | `uuid` | No | — |
| `granted_by` | `uuid` | No | — |

| Constraint or index | Definition |
| --- | --- |
| `family_grants_pkey` | `PRIMARY KEY (family_id, org_id)` |
| `family_grants_family_id_fkey` | `FOREIGN KEY (family_id) REFERENCES families(id)` |
| `family_grants_granted_by_fkey` | `FOREIGN KEY (granted_by) REFERENCES users(id)` |
| `family_grants_org_id_fkey` | `FOREIGN KEY (org_id) REFERENCES organizations(id)` |

<a id="group-4"></a>
### B4. Incidents and missions

<a id="db-incidents"></a>
#### `incidents` · [`Incident`](../track-a-web/backend/app/models.py#L180)

Operational case projection for a web, field or mesh source, including geography, review state, lifecycle and source identity.

| Column | PostgreSQL type | Nullable | Server default |
| --- | --- | --- | --- |
| `id` | `uuid` | No | — |
| `public_ref` | `character varying(24)` | No | — |
| `source` | `character varying(10)` | No | — |
| `type` | `character varying(20)` | No | — |
| `intake_org_id` | `uuid` | No | — |
| `family_id` | `uuid` | Yes | — |
| `area_id` | `uuid` | Yes | — |
| `landmark` | `character varying(300)` | Yes | — |
| `lat` | `double precision` | Yes | — |
| `lon` | `double precision` | Yes | — |
| `accuracy_m` | `double precision` | Yes | — |
| `location_quality` | `character varying(20)` | No | — |
| `original_text` | `text` | No | — |
| `households` | `integer` | Yes | — |
| `people` | `integer` | Yes | — |
| `reported_severity` | `character varying(10)` | Yes | — |
| `reviewed_severity` | `character varying(10)` | Yes | — |
| `needs_review` | `boolean` | No | — |
| `needs_reconcile` | `boolean` | No | — |
| `stale` | `boolean` | No | — |
| `review_note` | `character varying(300)` | Yes | — |
| `state` | `character varying(20)` | No | — |
| `cancellation_status` | `character varying(20)` | No | — |
| `cancelled_at` | `timestamp with time zone` | Yes | — |
| `outcome` | `text` | Yes | — |
| `resolved_by` | `uuid` | Yes | — |
| `resolved_at` | `timestamp with time zone` | Yes | — |
| `source_created_at` | `timestamp with time zone` | Yes | — |
| `arrived_at` | `timestamp with time zone` | No | `now()` |
| `updated_at` | `timestamp with time zone` | No | `now()` |
| `version` | `integer` | No | — |
| `mesh_owner_fp` | `character varying(128)` | Yes | — |
| `mesh_request_id` | `character varying(128)` | Yes | — |
| `source_revision` | `integer` | Yes | — |
| `submission_id` | `uuid` | Yes | — |
| `submission_digest` | `character varying(64)` | Yes | — |
| `mesh_reply_key` | `bytea` | Yes | — |
| `reported_condition` | `character varying(16)` | Yes | — |
| `fix_at` | `timestamp with time zone` | Yes | — |
| `accessibility` | `character varying(200)` | Yes | — |

| Constraint or index | Definition |
| --- | --- |
| `incidents_pkey` | `PRIMARY KEY (id)` |
| `incidents_public_ref_key` | `UNIQUE (public_ref)` |
| `incidents_submission_id_key` | `UNIQUE (submission_id)` |
| `uq_incident_mesh_key` | `UNIQUE (mesh_owner_fp, mesh_request_id)` |
| `incidents_area_id_fkey` | `FOREIGN KEY (area_id) REFERENCES areas(id)` |
| `incidents_family_id_fkey` | `FOREIGN KEY (family_id) REFERENCES families(id)` |
| `incidents_intake_org_id_fkey` | `FOREIGN KEY (intake_org_id) REFERENCES organizations(id)` |
| `incidents_resolved_by_fkey` | `FOREIGN KEY (resolved_by) REFERENCES users(id)` |
| `ck_incident_cancel` | `CHECK (cancellation_status::text = ANY (ARRAY['none'::character varying, 'requested'::character varying, 'confirmed'::character varying]::text[]))` |
| `ck_incident_reported_sev` | `CHECK (reported_severity IS NULL OR (reported_severity::text = ANY (ARRAY['critical'::character varying, 'high'::character varying, 'normal'::character varying]::text[])))` |
| `ck_incident_reviewed_sev` | `CHECK (reviewed_severity IS NULL OR (reviewed_severity::text = ANY (ARRAY['critical'::character varying, 'high'::character varying, 'normal'::character varying]::text[])))` |
| `ck_incident_source` | `CHECK (source::text = ANY (ARRAY['WEB'::character varying, 'MESH'::character varying, 'FIELD'::character varying]::text[]))` |
| `ck_incident_state` | `CHECK (state::text = ANY (ARRAY['RECEIVED'::character varying, 'TRIAGED'::character varying, 'ASSIGNED'::character varying, 'ACCEPTED'::character varying, 'IN_PROGRESS'::character varying, 'RESOLVED'::character varying, 'CANCELLED'::character varying]::text[]))` |
| `ix_incidents_open` | `INDEX USING btree (intake_org_id, state, reviewed_severity, arrived_at)` |

**Referenced by** [`case_handoffs`](#db-case_handoffs), [`incident_grants`](#db-incident_grants), [`mesh_events`](#db-mesh_events), [`need_sources`](#db-need_sources), [`needs`](#db-needs), [`outbox`](#db-outbox), [`tasks`](#db-tasks).

<a id="db-incident_grants"></a>
#### `incident_grants` · [`IncidentGrant`](../track-a-web/backend/app/models.py#L246)

Association access to a particular incident in addition to the intake organization.

| Column | PostgreSQL type | Nullable | Server default |
| --- | --- | --- | --- |
| `id` | `uuid` | No | — |
| `incident_id` | `uuid` | No | — |
| `org_id` | `uuid` | No | — |
| `granted_by` | `uuid` | Yes | — |
| `created_at` | `timestamp with time zone` | No | `now()` |

| Constraint or index | Definition |
| --- | --- |
| `incident_grants_pkey` | `PRIMARY KEY (id)` |
| `uq_grant` | `UNIQUE (incident_id, org_id)` |
| `incident_grants_granted_by_fkey` | `FOREIGN KEY (granted_by) REFERENCES users(id)` |
| `incident_grants_incident_id_fkey` | `FOREIGN KEY (incident_id) REFERENCES incidents(id) ON DELETE CASCADE` |
| `incident_grants_org_id_fkey` | `FOREIGN KEY (org_id) REFERENCES organizations(id)` |

<a id="db-case_handoffs"></a>
#### `case_handoffs` · [`Handoff`](../track-a-web/backend/app/models.py#L659)

Proposed transfer of operational responsibility between two associations.

| Column | PostgreSQL type | Nullable | Server default |
| --- | --- | --- | --- |
| `id` | `uuid` | No | — |
| `incident_id` | `uuid` | No | — |
| `source_org` | `uuid` | No | — |
| `target_org` | `uuid` | No | — |
| `offered_by` | `uuid` | No | — |
| `state` | `character varying(12)` | No | — |
| `created_at` | `timestamp with time zone` | No | `now()` |

| Constraint or index | Definition |
| --- | --- |
| `case_handoffs_pkey` | `PRIMARY KEY (id)` |
| `case_handoffs_incident_id_fkey` | `FOREIGN KEY (incident_id) REFERENCES incidents(id)` |
| `case_handoffs_offered_by_fkey` | `FOREIGN KEY (offered_by) REFERENCES users(id)` |
| `case_handoffs_source_org_fkey` | `FOREIGN KEY (source_org) REFERENCES organizations(id)` |
| `case_handoffs_target_org_fkey` | `FOREIGN KEY (target_org) REFERENCES organizations(id)` |
| `ck_handoff` | `CHECK (source_org <> target_org AND (state::text = ANY (ARRAY['pending'::character varying, 'accepted'::character varying, 'declined'::character varying]::text[])))` |
| `uq_pending_handoff` | `UNIQUE INDEX USING btree (incident_id) WHERE ((state)::text = 'pending'::text)` |

<a id="db-needs"></a>
#### `needs` · [`Need`](../track-a-web/backend/app/models.py#L311)

Individual goods or service line, original evidence, review, assessed quantity and closure.

| Column | PostgreSQL type | Nullable | Server default |
| --- | --- | --- | --- |
| `id` | `uuid` | No | — |
| `incident_id` | `uuid` | No | — |
| `kind` | `character varying(10)` | No | — |
| `original_label` | `character varying(300)` | No | — |
| `category` | `character varying(20)` | No | — |
| `item_id` | `uuid` | Yes | — |
| `quantity` | `integer` | Yes | — |
| `unit` | `character varying(20)` | Yes | — |
| `evidence` | `character varying(500)` | Yes | — |
| `source` | `character varying(20)` | No | — |
| `source_line_ref` | `character varying(64)` | Yes | — |
| `review_status` | `character varying(20)` | No | — |
| `reviewer_id` | `uuid` | Yes | — |
| `reviewed_at` | `timestamp with time zone` | Yes | — |
| `closure_reason` | `character varying(300)` | Yes | — |
| `closed_at` | `timestamp with time zone` | Yes | — |
| `version` | `integer` | No | — |
| `created_at` | `timestamp with time zone` | No | `now()` |

| Constraint or index | Definition |
| --- | --- |
| `needs_pkey` | `PRIMARY KEY (id)` |
| `needs_incident_id_fkey` | `FOREIGN KEY (incident_id) REFERENCES incidents(id) ON DELETE CASCADE` |
| `needs_item_id_fkey` | `FOREIGN KEY (item_id) REFERENCES items(id)` |
| `needs_reviewer_id_fkey` | `FOREIGN KEY (reviewer_id) REFERENCES users(id)` |
| `ck_need_kind` | `CHECK (kind::text = ANY (ARRAY['goods'::character varying, 'service'::character varying, 'other'::character varying]::text[]))` |
| `ck_need_qty_positive` | `CHECK (quantity IS NULL OR quantity > 0)` |
| `ck_need_review` | `CHECK (review_status::text = ANY (ARRAY['reported'::character varying, 'confirmed'::character varying, 'rejected'::character varying, 'closed'::character varying]::text[]))` |
| `ix_needs_incident` | `INDEX USING btree (incident_id)` |

**Referenced by** [`deliveries`](#db-deliveries), [`need_sources`](#db-need_sources), [`reservation_requests`](#db-reservation_requests), [`reservations`](#db-reservations), [`tasks`](#db-tasks).

<a id="db-need_sources"></a>
#### `need_sources` · [`NeedSource`](../track-a-web/backend/app/models.py#L674)

Additional incident evidence linked to a canonical assessed need.

| Column | PostgreSQL type | Nullable | Server default |
| --- | --- | --- | --- |
| `need_id` | `uuid` | No | — |
| `incident_id` | `uuid` | No | — |
| `linked_by` | `uuid` | No | — |

| Constraint or index | Definition |
| --- | --- |
| `need_sources_pkey` | `PRIMARY KEY (need_id, incident_id)` |
| `need_sources_incident_id_fkey` | `FOREIGN KEY (incident_id) REFERENCES incidents(id)` |
| `need_sources_linked_by_fkey` | `FOREIGN KEY (linked_by) REFERENCES users(id)` |
| `need_sources_need_id_fkey` | `FOREIGN KEY (need_id) REFERENCES needs(id)` |

<a id="db-tasks"></a>
#### `tasks` · [`Task`](../track-a-web/backend/app/models.py#L429)

Mission proposal or assignment with skill, optional need, status, outcome and progress timestamps.

| Column | PostgreSQL type | Nullable | Server default |
| --- | --- | --- | --- |
| `id` | `uuid` | No | — |
| `incident_id` | `uuid` | No | — |
| `need_id` | `uuid` | Yes | — |
| `assignee_id` | `uuid` | Yes | — |
| `role` | `character varying(10)` | No | — |
| `kind` | `character varying(20)` | No | — |
| `skill` | `character varying(40)` | No | — |
| `state` | `character varying(20)` | No | — |
| `reason` | `character varying(300)` | Yes | — |
| `outcome` | `text` | Yes | — |
| `created_by` | `uuid` | No | — |
| `created_at` | `timestamp with time zone` | No | `now()` |
| `updated_at` | `timestamp with time zone` | No | `now()` |
| `accepted_at` | `timestamp with time zone` | Yes | — |
| `started_at` | `timestamp with time zone` | Yes | — |
| `completed_at` | `timestamp with time zone` | Yes | — |
| `version` | `integer` | No | — |
| `assigned_at` | `timestamp with time zone` | Yes | — |

| Constraint or index | Definition |
| --- | --- |
| `tasks_pkey` | `PRIMARY KEY (id)` |
| `tasks_assignee_id_fkey` | `FOREIGN KEY (assignee_id) REFERENCES volunteers(id)` |
| `tasks_created_by_fkey` | `FOREIGN KEY (created_by) REFERENCES users(id)` |
| `tasks_incident_id_fkey` | `FOREIGN KEY (incident_id) REFERENCES incidents(id)` |
| `tasks_need_id_fkey` | `FOREIGN KEY (need_id) REFERENCES needs(id)` |
| `ck_task_assignee` | `CHECK (assignee_id IS NOT NULL OR (state::text = ANY (ARRAY['proposed'::character varying, 'cancelled'::character varying]::text[])))` |
| `ck_task_role` | `CHECK (role::text = ANY (ARRAY['primary'::character varying, 'support'::character varying]::text[]))` |
| `ck_task_state` | `CHECK (state::text = ANY (ARRAY['proposed'::character varying, 'assigned'::character varying, 'accepted'::character varying, 'in_progress'::character varying, 'reassign_requested'::character varying, 'declined'::character varying, 'done'::character varying, 'cancelled'::character varying, 'failed'::character varying]::text[]))` |
| `ix_tasks_assignee_state` | `INDEX USING btree (assignee_id, state)` |
| `uq_one_active_primary_task` | `UNIQUE INDEX USING btree (incident_id) WHERE (((role)::text = 'primary'::text) AND ((state)::text = ANY ((ARRAY['assigned'::character varying, 'accepted'::character varying, 'in_progress'::character varying, 'reassign_requested'::character varying])::text[])))` |

**Referenced by** [`deliveries`](#db-deliveries), [`field_custody`](#db-field_custody).

<a id="group-5"></a>
### B5. Warehouses and transfers

<a id="db-items"></a>
#### `items` · [`Item`](../track-a-web/backend/app/models.py#L301)

Catalog identity, bilingual labels, category and canonical unit.

| Column | PostgreSQL type | Nullable | Server default |
| --- | --- | --- | --- |
| `id` | `uuid` | No | — |
| `code` | `character varying(40)` | No | — |
| `name` | `character varying(120)` | No | — |
| `name_ar` | `character varying(120)` | No | — |
| `category` | `character varying(20)` | No | — |
| `unit` | `character varying(20)` | No | — |

| Constraint or index | Definition |
| --- | --- |
| `items_pkey` | `PRIMARY KEY (id)` |
| `items_code_key` | `UNIQUE (code)` |

**Referenced by** [`donation_items`](#db-donation_items), [`lots`](#db-lots), [`needs`](#db-needs), [`plans`](#db-plans), [`reservation_requests`](#db-reservation_requests), [`stock_thresholds`](#db-stock_thresholds), [`transfers`](#db-transfers).

<a id="db-warehouses"></a>
#### `warehouses` · [`Warehouse`](../track-a-web/backend/app/models.py#L341)

Site belonging to one organization, with area, optional coordinates, capacity note and operating status.

| Column | PostgreSQL type | Nullable | Server default |
| --- | --- | --- | --- |
| `id` | `uuid` | No | — |
| `org_id` | `uuid` | No | — |
| `name` | `character varying(120)` | No | — |
| `area_id` | `uuid` | Yes | — |
| `version` | `integer` | No | — |
| `address` | `character varying(240)` | Yes | — |
| `latitude` | `double precision` | Yes | — |
| `longitude` | `double precision` | Yes | — |
| `capacity_note` | `character varying(200)` | Yes | — |
| `operational_status` | `character varying(16)` | No | `'unknown'::character varying` |

| Constraint or index | Definition |
| --- | --- |
| `warehouses_pkey` | `PRIMARY KEY (id)` |
| `warehouses_area_id_fkey` | `FOREIGN KEY (area_id) REFERENCES areas(id)` |
| `warehouses_org_id_fkey` | `FOREIGN KEY (org_id) REFERENCES organizations(id)` |
| `ck_site_status` | `CHECK (operational_status::text = ANY (ARRAY['unknown'::character varying, 'open'::character varying, 'limited'::character varying, 'closed'::character varying]::text[]))` |
| `ck_warehouse_coordinates` | `CHECK (latitude IS NULL AND longitude IS NULL OR latitude IS NOT NULL AND longitude IS NOT NULL AND latitude >= '-90'::integer::double precision AND latitude <= 90::double precision AND longitude >= '-180'::integer::double precision AND longitude <= 180::double precision)` |

**Referenced by** [`donations`](#db-donations), [`lots`](#db-lots), [`reservation_requests`](#db-reservation_requests), [`stock_alert_states`](#db-stock_alert_states), [`stock_thresholds`](#db-stock_thresholds), [`transfers`](#db-transfers), [`warehouse_areas`](#db-warehouse_areas), [`warehouse_grants`](#db-warehouse_grants).

<a id="db-warehouse_areas"></a>
#### `warehouse_areas` · [`WarehouseArea`](../track-a-web/backend/app/models.py#L357)

Reachability and travel cost from a site to an area for allocation.

| Column | PostgreSQL type | Nullable | Server default |
| --- | --- | --- | --- |
| `warehouse_id` | `uuid` | No | — |
| `area_id` | `uuid` | No | — |
| `travel_cost` | `integer` | No | — |
| `reachable` | `boolean` | No | — |

| Constraint or index | Definition |
| --- | --- |
| `warehouse_areas_pkey` | `PRIMARY KEY (warehouse_id, area_id)` |
| `warehouse_areas_area_id_fkey` | `FOREIGN KEY (area_id) REFERENCES areas(id) ON DELETE CASCADE` |
| `warehouse_areas_warehouse_id_fkey` | `FOREIGN KEY (warehouse_id) REFERENCES warehouses(id) ON DELETE CASCADE` |
| `ck_cost_nonneg` | `CHECK (travel_cost >= 0)` |

<a id="db-warehouse_grants"></a>
#### `warehouse_grants` · [`WarehouseGrant`](../track-a-web/backend/app/models.py#L697)

Explicit site permission attached to a membership.

| Column | PostgreSQL type | Nullable | Server default |
| --- | --- | --- | --- |
| `warehouse_id` | `uuid` | No | — |
| `membership_id` | `uuid` | No | — |

| Constraint or index | Definition |
| --- | --- |
| `warehouse_grants_pkey` | `PRIMARY KEY (warehouse_id, membership_id)` |
| `warehouse_grants_membership_id_fkey` | `FOREIGN KEY (membership_id) REFERENCES memberships(id)` |
| `warehouse_grants_warehouse_id_fkey` | `FOREIGN KEY (warehouse_id) REFERENCES warehouses(id)` |

<a id="db-lots"></a>
#### `lots` · [`Lot`](../track-a-web/backend/app/models.py#L372)

Batch of one item at one site with on-hand and committed balances, expiry and quarantine.

| Column | PostgreSQL type | Nullable | Server default |
| --- | --- | --- | --- |
| `id` | `uuid` | No | — |
| `warehouse_id` | `uuid` | No | — |
| `item_id` | `uuid` | No | — |
| `expires_at` | `timestamp with time zone` | Yes | — |
| `on_hand` | `integer` | No | — |
| `reserved` | `integer` | No | — |
| `version` | `integer` | No | — |
| `created_at` | `timestamp with time zone` | No | `now()` |
| `quarantined` | `boolean` | No | `false` |

| Constraint or index | Definition |
| --- | --- |
| `lots_pkey` | `PRIMARY KEY (id)` |
| `lots_item_id_fkey` | `FOREIGN KEY (item_id) REFERENCES items(id)` |
| `lots_warehouse_id_fkey` | `FOREIGN KEY (warehouse_id) REFERENCES warehouses(id)` |
| `ck_lot_balance` | `CHECK (reserved >= 0 AND reserved <= on_hand)` |
| `ck_lot_on_hand` | `CHECK (on_hand >= 0)` |
| `ix_lots_wh_item_exp` | `INDEX USING btree (warehouse_id, item_id, expires_at)` |

**Referenced by** [`donation_items`](#db-donation_items), [`reservations`](#db-reservations), [`stock_movements`](#db-stock_movements), [`transfers`](#db-transfers).

<a id="db-stock_thresholds"></a>
#### `stock_thresholds` · [`StockThreshold`](../track-a-web/backend/app/models.py#L763)

Minimum and maximum available quantities for an item at a warehouse.

| Column | PostgreSQL type | Nullable | Server default |
| --- | --- | --- | --- |
| `warehouse_id` | `uuid` | No | — |
| `item_id` | `uuid` | No | — |
| `minimum` | `integer` | No | — |
| `maximum` | `integer` | No | — |

| Constraint or index | Definition |
| --- | --- |
| `stock_thresholds_pkey` | `PRIMARY KEY (warehouse_id, item_id)` |
| `stock_thresholds_item_id_fkey` | `FOREIGN KEY (item_id) REFERENCES items(id)` |
| `stock_thresholds_warehouse_id_fkey` | `FOREIGN KEY (warehouse_id) REFERENCES warehouses(id)` |
| `ck_stock_threshold` | `CHECK (minimum >= 0 AND maximum >= minimum)` |

<a id="db-stock_alert_states"></a>
#### `stock_alert_states` · [`StockAlertState`](../track-a-web/backend/app/models.py#L796)

Current alert conditions keyed by site, subject and kind. The subject can be a batch or an item.

| Column | PostgreSQL type | Nullable | Server default |
| --- | --- | --- | --- |
| `warehouse_id` | `uuid` | No | — |
| `subject_id` | `uuid` | No | — |
| `kind` | `character varying(16)` | No | — |

| Constraint or index | Definition |
| --- | --- |
| `stock_alert_states_pkey` | `PRIMARY KEY (warehouse_id, subject_id, kind)` |
| `stock_alert_states_warehouse_id_fkey` | `FOREIGN KEY (warehouse_id) REFERENCES warehouses(id)` |

<a id="db-stock_movements"></a>
#### `stock_movements` · [`StockMovement`](../track-a-web/backend/app/models.py#L550)

Explanation of a batch operation with actor and links to the relevant reservation, delivery, transfer or custody entry.

| Column | PostgreSQL type | Nullable | Server default |
| --- | --- | --- | --- |
| `id` | `uuid` | No | — |
| `lot_id` | `uuid` | No | — |
| `kind` | `character varying(20)` | No | — |
| `quantity` | `integer` | No | — |
| `reservation_id` | `uuid` | Yes | — |
| `delivery_id` | `uuid` | Yes | — |
| `actor_id` | `uuid` | Yes | — |
| `reason` | `character varying(300)` | Yes | — |
| `created_at` | `timestamp with time zone` | No | `now()` |
| `transfer_id` | `uuid` | Yes | — |
| `custody_id` | `uuid` | Yes | — |

| Constraint or index | Definition |
| --- | --- |
| `stock_movements_pkey` | `PRIMARY KEY (id)` |
| `stock_movements_delivery_id_key` | `UNIQUE (delivery_id)` |
| `stock_movements_actor_id_fkey` | `FOREIGN KEY (actor_id) REFERENCES users(id)` |
| `stock_movements_custody_id_fkey` | `FOREIGN KEY (custody_id) REFERENCES field_custody(id)` |
| `stock_movements_delivery_id_fkey` | `FOREIGN KEY (delivery_id) REFERENCES deliveries(id)` |
| `stock_movements_lot_id_fkey` | `FOREIGN KEY (lot_id) REFERENCES lots(id)` |
| `stock_movements_reservation_id_fkey` | `FOREIGN KEY (reservation_id) REFERENCES reservations(id)` |
| `stock_movements_transfer_id_fkey` | `FOREIGN KEY (transfer_id) REFERENCES transfers(id)` |
| `ck_movement_kind` | `CHECK (kind::text = ANY (ARRAY['receipt'::character varying, 'reserve'::character varying, 'release'::character varying, 'distribution'::character varying, 'correction'::character varying, 'issue'::character varying, 'return'::character varying, 'transfer_dispatch'::character varying, 'transfer_receive'::character varying]::text[]))` |
| `ix_stock_movement_lot_time` | `INDEX USING btree (lot_id, created_at)` |

<a id="db-transfers"></a>
#### `transfers` · [`Transfer`](../track-a-web/backend/app/models.py#L626)

Source and destination, batches and quantities from request through dispatch, receipt and loss.

| Column | PostgreSQL type | Nullable | Server default |
| --- | --- | --- | --- |
| `id` | `uuid` | No | — |
| `version` | `integer` | No | `1` |
| `created_at` | `timestamp with time zone` | No | `now()` |
| `source_wh` | `uuid` | No | — |
| `destination_wh` | `uuid` | No | — |
| `item_id` | `uuid` | No | — |
| `lot_id` | `uuid` | Yes | — |
| `destination_lot` | `uuid` | Yes | — |
| `requested` | `integer` | No | — |
| `approved` | `integer` | No | `0` |
| `dispatched` | `integer` | No | `0` |
| `received` | `integer` | No | `0` |
| `lost` | `integer` | No | `0` |
| `state` | `character varying(24)` | No | — |

| Constraint or index | Definition |
| --- | --- |
| `transfers_pkey` | `PRIMARY KEY (id)` |
| `transfers_destination_lot_fkey` | `FOREIGN KEY (destination_lot) REFERENCES lots(id)` |
| `transfers_destination_wh_fkey` | `FOREIGN KEY (destination_wh) REFERENCES warehouses(id)` |
| `transfers_item_id_fkey` | `FOREIGN KEY (item_id) REFERENCES items(id)` |
| `transfers_lot_id_fkey` | `FOREIGN KEY (lot_id) REFERENCES lots(id)` |
| `transfers_source_wh_fkey` | `FOREIGN KEY (source_wh) REFERENCES warehouses(id)` |
| `ck_transfer_balance` | `CHECK (source_wh <> destination_wh AND requested > 0 AND approved >= 0 AND approved <= requested AND dispatched >= 0 AND dispatched <= approved AND received >= 0 AND lost >= 0 AND (received + lost) <= dispatched)` |
| `ix_transfer_dest` | `INDEX USING btree (destination_wh, created_at)` |
| `ix_transfer_src` | `INDEX USING btree (source_wh, created_at)` |

**Referenced by** [`stock_movements`](#db-stock_movements).

<a id="group-6"></a>
### B6. Allocation and fulfillment

<a id="db-plans"></a>
#### `plans` · [`Plan`](../track-a-web/backend/app/models.py#L473)

Stored allocation snapshot, baseline and proposed alternatives, exclusions, timing, expiry and approval.

| Column | PostgreSQL type | Nullable | Server default |
| --- | --- | --- | --- |
| `id` | `uuid` | No | — |
| `item_id` | `uuid` | No | — |
| `unit` | `character varying(20)` | No | — |
| `scope` | `jsonb` | No | — |
| `snapshot` | `jsonb` | No | — |
| `baseline` | `jsonb` | No | — |
| `proposed` | `jsonb` | No | — |
| `uncovered` | `jsonb` | No | — |
| `excluded` | `jsonb` | No | — |
| `status` | `character varying(20)` | No | — |
| `solver_status` | `character varying(30)` | No | — |
| `elapsed_ms` | `integer` | No | — |
| `author_id` | `uuid` | No | — |
| `created_at` | `timestamp with time zone` | No | `now()` |
| `expires_at` | `timestamp with time zone` | No | — |
| `approved_by` | `uuid` | Yes | — |
| `approved_at` | `timestamp with time zone` | Yes | — |
| `version` | `integer` | No | — |

| Constraint or index | Definition |
| --- | --- |
| `plans_pkey` | `PRIMARY KEY (id)` |
| `plans_approved_by_fkey` | `FOREIGN KEY (approved_by) REFERENCES users(id)` |
| `plans_author_id_fkey` | `FOREIGN KEY (author_id) REFERENCES users(id)` |
| `plans_item_id_fkey` | `FOREIGN KEY (item_id) REFERENCES items(id)` |
| `ck_plan_status` | `CHECK (status::text = ANY (ARRAY['proposed'::character varying, 'approved'::character varying, 'invalidated'::character varying, 'expired'::character varying]::text[]))` |

**Referenced by** [`reservations`](#db-reservations).

<a id="db-reservation_requests"></a>
#### `reservation_requests` · [`ReservationRequest`](../track-a-web/backend/app/models.py#L779)

Coordinator request to a warehouse and its decision, with a link to any resulting reservation.

| Column | PostgreSQL type | Nullable | Server default |
| --- | --- | --- | --- |
| `id` | `uuid` | No | — |
| `need_id` | `uuid` | No | — |
| `item_id` | `uuid` | No | — |
| `warehouse_id` | `uuid` | No | — |
| `quantity` | `integer` | No | — |
| `requested_by` | `uuid` | No | — |
| `decided_by` | `uuid` | Yes | — |
| `reservation_id` | `uuid` | Yes | — |
| `status` | `character varying(12)` | No | — |
| `reason` | `character varying(300)` | No | — |
| `created_at` | `timestamp with time zone` | No | `now()` |

| Constraint or index | Definition |
| --- | --- |
| `reservation_requests_pkey` | `PRIMARY KEY (id)` |
| `reservation_requests_reservation_id_key` | `UNIQUE (reservation_id)` |
| `reservation_requests_decided_by_fkey` | `FOREIGN KEY (decided_by) REFERENCES users(id)` |
| `reservation_requests_item_id_fkey` | `FOREIGN KEY (item_id) REFERENCES items(id)` |
| `reservation_requests_need_id_fkey` | `FOREIGN KEY (need_id) REFERENCES needs(id)` |
| `reservation_requests_requested_by_fkey` | `FOREIGN KEY (requested_by) REFERENCES users(id)` |
| `reservation_requests_reservation_id_fkey` | `FOREIGN KEY (reservation_id) REFERENCES reservations(id)` |
| `reservation_requests_warehouse_id_fkey` | `FOREIGN KEY (warehouse_id) REFERENCES warehouses(id)` |
| `ck_res_request` | `CHECK (quantity > 0 AND (status::text = ANY (ARRAY['pending'::character varying, 'approved'::character varying, 'rejected'::character varying, 'cancelled'::character varying]::text[])))` |
| `ix_res_request_site` | `INDEX USING btree (warehouse_id, status)` |

<a id="db-reservations"></a>
#### `reservations` · [`Reservation`](../track-a-web/backend/app/models.py#L500)

Commitment of a batch to a need with optional plan provenance and consumed or released balances.

| Column | PostgreSQL type | Nullable | Server default |
| --- | --- | --- | --- |
| `id` | `uuid` | No | — |
| `need_id` | `uuid` | No | — |
| `lot_id` | `uuid` | No | — |
| `plan_id` | `uuid` | Yes | — |
| `allocated` | `integer` | No | — |
| `consumed` | `integer` | No | — |
| `released` | `integer` | No | — |
| `needs_release` | `boolean` | No | — |
| `created_by` | `uuid` | No | — |
| `created_at` | `timestamp with time zone` | No | `now()` |
| `version` | `integer` | No | — |

| Constraint or index | Definition |
| --- | --- |
| `reservations_pkey` | `PRIMARY KEY (id)` |
| `reservations_created_by_fkey` | `FOREIGN KEY (created_by) REFERENCES users(id)` |
| `reservations_lot_id_fkey` | `FOREIGN KEY (lot_id) REFERENCES lots(id)` |
| `reservations_need_id_fkey` | `FOREIGN KEY (need_id) REFERENCES needs(id)` |
| `reservations_plan_id_fkey` | `FOREIGN KEY (plan_id) REFERENCES plans(id)` |
| `ck_res_alloc_pos` | `CHECK (allocated > 0)` |
| `ck_res_balance` | `CHECK (consumed >= 0 AND released >= 0 AND (consumed + released) <= allocated)` |
| `ix_res_active_lot` | `INDEX USING btree (lot_id) WHERE ((consumed + released) < allocated)` |
| `ix_res_active_need` | `INDEX USING btree (need_id) WHERE ((consumed + released) < allocated)` |

**Referenced by** [`deliveries`](#db-deliveries), [`field_custody`](#db-field_custody), [`reservation_requests`](#db-reservation_requests), [`stock_movements`](#db-stock_movements).

<a id="db-field_custody"></a>
#### `field_custody` · [`FieldCustody`](../track-a-web/backend/app/models.py#L645)

Goods issued against a reservation and task, split into delivered, returned, lost and outstanding units.

| Column | PostgreSQL type | Nullable | Server default |
| --- | --- | --- | --- |
| `id` | `uuid` | No | — |
| `version` | `integer` | No | `1` |
| `created_at` | `timestamp with time zone` | No | `now()` |
| `reservation_id` | `uuid` | No | — |
| `task_id` | `uuid` | No | — |
| `issued` | `integer` | No | — |
| `delivered` | `integer` | No | `0` |
| `returned` | `integer` | No | `0` |
| `lost` | `integer` | No | `0` |

| Constraint or index | Definition |
| --- | --- |
| `field_custody_pkey` | `PRIMARY KEY (id)` |
| `field_custody_reservation_id_fkey` | `FOREIGN KEY (reservation_id) REFERENCES reservations(id)` |
| `field_custody_task_id_fkey` | `FOREIGN KEY (task_id) REFERENCES tasks(id)` |
| `ck_custody_balance` | `CHECK (issued > 0 AND delivered >= 0 AND returned >= 0 AND lost >= 0 AND (delivered + returned + lost) <= issued)` |
| `ix_custody_res` | `INDEX USING btree (reservation_id)` |

**Referenced by** [`deliveries`](#db-deliveries), [`stock_movements`](#db-stock_movements).

<a id="db-deliveries"></a>
#### `deliveries` · [`Delivery`](../track-a-web/backend/app/models.py#L532)

Signed fulfillment quantity. A negative correction links to the earlier delivery and is included in net totals.

| Column | PostgreSQL type | Nullable | Server default |
| --- | --- | --- | --- |
| `id` | `uuid` | No | — |
| `need_id` | `uuid` | No | — |
| `reservation_id` | `uuid` | No | — |
| `task_id` | `uuid` | No | — |
| `quantity` | `integer` | No | — |
| `actor_id` | `uuid` | No | — |
| `correction_of` | `uuid` | Yes | — |
| `note` | `character varying(300)` | Yes | — |
| `created_at` | `timestamp with time zone` | No | `now()` |
| `custody_id` | `uuid` | Yes | — |

| Constraint or index | Definition |
| --- | --- |
| `deliveries_pkey` | `PRIMARY KEY (id)` |
| `deliveries_actor_id_fkey` | `FOREIGN KEY (actor_id) REFERENCES users(id)` |
| `deliveries_correction_of_fkey` | `FOREIGN KEY (correction_of) REFERENCES deliveries(id)` |
| `deliveries_custody_id_fkey` | `FOREIGN KEY (custody_id) REFERENCES field_custody(id)` |
| `deliveries_need_id_fkey` | `FOREIGN KEY (need_id) REFERENCES needs(id)` |
| `deliveries_reservation_id_fkey` | `FOREIGN KEY (reservation_id) REFERENCES reservations(id)` |
| `deliveries_task_id_fkey` | `FOREIGN KEY (task_id) REFERENCES tasks(id)` |
| `ck_delivery_nonzero` | `CHECK (quantity <> 0)` |
| `ix_deliveries_need` | `INDEX USING btree (need_id)` |
| `ix_delivery_correction` | `INDEX USING btree (correction_of)` |

**Referenced by** [`deliveries`](#db-deliveries), [`stock_movements`](#db-stock_movements).

<a id="group-7"></a>
### B7. Donations

<a id="db-donations"></a>
#### `donations` · [`Donation`](../track-a-web/backend/app/models.py#L703)

Physical offer, donor and intended recipient, handover details and current status.

| Column | PostgreSQL type | Nullable | Server default |
| --- | --- | --- | --- |
| `id` | `uuid` | No | — |
| `donor_id` | `uuid` | No | — |
| `org_id` | `uuid` | No | — |
| `warehouse_id` | `uuid` | Yes | — |
| `status` | `character varying(24)` | No | — |
| `method` | `character varying(10)` | No | — |
| `location` | `character varying(240)` | No | — |
| `availability` | `character varying(160)` | No | — |
| `notes` | `character varying(500)` | No | — |
| `version` | `integer` | No | — |
| `created_at` | `timestamp with time zone` | No | `now()` |

| Constraint or index | Definition |
| --- | --- |
| `donations_pkey` | `PRIMARY KEY (id)` |
| `donations_donor_id_fkey` | `FOREIGN KEY (donor_id) REFERENCES users(id)` |
| `donations_org_id_fkey` | `FOREIGN KEY (org_id) REFERENCES organizations(id)` |
| `donations_warehouse_id_fkey` | `FOREIGN KEY (warehouse_id) REFERENCES warehouses(id)` |
| `ck_donation_method` | `CHECK (method::text = ANY (ARRAY['pickup'::character varying, 'dropoff'::character varying]::text[]))` |
| `ck_donation_status` | `CHECK (status::text = ANY (ARRAY['SUBMITTED'::character varying, 'UNDER_REVIEW'::character varying, 'ACCEPTED'::character varying, 'AWAITING_HANDOVER'::character varying, 'RECEIVED'::character varying, 'PARTIALLY_RECEIVED'::character varying, 'INSPECTED'::character varying, 'PARTIALLY_ACCEPTED'::character varying, 'STOCKED'::character varying, 'CANCELLED'::character varying, 'REJECTED'::character varying]::text[]))` |
| `ix_donation_donor` | `INDEX USING btree (donor_id, created_at)` |
| `ix_donation_org` | `INDEX USING btree (org_id, created_at)` |

**Referenced by** [`donation_events`](#db-donation_events), [`donation_items`](#db-donation_items).

<a id="db-donation_items"></a>
#### `donation_items` · [`DonationItem`](../track-a-web/backend/app/models.py#L724)

Product, condition, batch and offered, received and accepted quantities, plus stock provenance.

| Column | PostgreSQL type | Nullable | Server default |
| --- | --- | --- | --- |
| `id` | `uuid` | No | — |
| `donation_id` | `uuid` | No | — |
| `item_id` | `uuid` | No | — |
| `offered` | `integer` | No | — |
| `received` | `integer` | No | — |
| `accepted` | `integer` | No | — |
| `condition` | `character varying(16)` | No | — |
| `expires_at` | `timestamp with time zone` | Yes | — |
| `batch` | `character varying(80)` | No | — |
| `lot_id` | `uuid` | Yes | — |

| Constraint or index | Definition |
| --- | --- |
| `donation_items_pkey` | `PRIMARY KEY (id)` |
| `donation_items_lot_id_key` | `UNIQUE (lot_id)` |
| `donation_items_donation_id_fkey` | `FOREIGN KEY (donation_id) REFERENCES donations(id)` |
| `donation_items_item_id_fkey` | `FOREIGN KEY (item_id) REFERENCES items(id)` |
| `donation_items_lot_id_fkey` | `FOREIGN KEY (lot_id) REFERENCES lots(id)` |
| `ck_donation_quantities` | `CHECK (offered > 0 AND received >= 0 AND received <= offered AND accepted >= 0 AND accepted <= received)` |
| `ix_donation_lines` | `INDEX USING btree (donation_id)` |

<a id="db-donation_events"></a>
#### `donation_events` · [`DonationEvent`](../track-a-web/backend/app/models.py#L740)

Status history with actor, time, notes and recorded quantities.

| Column | PostgreSQL type | Nullable | Server default |
| --- | --- | --- | --- |
| `id` | `uuid` | No | — |
| `donation_id` | `uuid` | No | — |
| `actor_id` | `uuid` | No | — |
| `status` | `character varying(24)` | No | — |
| `note` | `character varying(300)` | No | — |
| `quantities` | `jsonb` | No | — |
| `created_at` | `timestamp with time zone` | No | `now()` |

| Constraint or index | Definition |
| --- | --- |
| `donation_events_pkey` | `PRIMARY KEY (id)` |
| `donation_events_actor_id_fkey` | `FOREIGN KEY (actor_id) REFERENCES users(id)` |
| `donation_events_donation_id_fkey` | `FOREIGN KEY (donation_id) REFERENCES donations(id)` |
| `ix_donation_history` | `INDEX USING btree (donation_id, created_at)` |

<a id="group-8"></a>
### B8. Device synchronization

<a id="db-mesh_events"></a>
#### `mesh_events` · [`MeshEvent`](../track-a-web/backend/app/models.py#L256)

Inbound event identity, source revision, digest, application result, packet and receipt bytes.

| Column | PostgreSQL type | Nullable | Server default |
| --- | --- | --- | --- |
| `id` | `uuid` | No | — |
| `event_id` | `character varying(128)` | No | — |
| `event_digest` | `character varying(128)` | No | — |
| `owner_fp` | `character varying(128)` | No | — |
| `request_id` | `character varying(128)` | No | — |
| `source_revision` | `integer` | No | — |
| `kind` | `character varying(20)` | No | — |
| `gateway_id` | `character varying(128)` | Yes | — |
| `result` | `character varying(30)` | No | — |
| `incident_id` | `uuid` | Yes | — |
| `receipt_event_bytes` | `bytea` | Yes | — |
| `received_at` | `timestamp with time zone` | No | `now()` |
| `wire_bytes` | `bytea` | Yes | — |
| `expires_at` | `timestamp with time zone` | Yes | — |

| Constraint or index | Definition |
| --- | --- |
| `mesh_events_pkey` | `PRIMARY KEY (id)` |
| `mesh_events_event_id_key` | `UNIQUE (event_id)` |
| `mesh_events_incident_id_fkey` | `FOREIGN KEY (incident_id) REFERENCES incidents(id)` |
| `ix_mesh_expiry` | `INDEX USING btree (expires_at)` |
| `ix_mesh_scope_revision` | `INDEX USING btree (owner_fp, request_id, source_revision)` |
| `ix_mesh_wire_revision` | `UNIQUE INDEX USING btree (owner_fp, request_id, source_revision) WHERE ((wire_bytes IS NOT NULL) AND ((kind)::text = ANY ((ARRAY['snapshot'::character varying, 'cancel'::character varying])::text[])))` |

<a id="db-outbox"></a>
#### `outbox` · [`Outbox`](../track-a-web/backend/app/models.py#L274)

Ordered outbound receipt or operational status with signing state and expiration.

| Column | PostgreSQL type | Nullable | Server default |
| --- | --- | --- | --- |
| `id` | `uuid` | No | — |
| `seq` | `bigint` | No | `GENERATED BY DEFAULT AS IDENTITY` |
| `incident_id` | `uuid` | No | — |
| `kind` | `character varying(20)` | No | — |
| `source_revision` | `integer` | No | — |
| `op_version` | `integer` | No | — |
| `event_ref` | `character varying(128)` | No | — |
| `status` | `character varying(20)` | No | — |
| `payload` | `jsonb` | No | — |
| `signed_bytes` | `bytea` | Yes | — |
| `created_at` | `timestamp with time zone` | No | `now()` |
| `wire_id` | `character varying(32)` | Yes | — |
| `expires_at` | `timestamp with time zone` | Yes | — |

| Constraint or index | Definition |
| --- | --- |
| `outbox_pkey` | `PRIMARY KEY (id)` |
| `outbox_seq_key` | `UNIQUE (seq)` |
| `uq_outbox_wire_id` | `UNIQUE (wire_id)` |
| `uq_outbox_work` | `UNIQUE (incident_id, kind, source_revision, op_version, event_ref)` |
| `outbox_incident_id_fkey` | `FOREIGN KEY (incident_id) REFERENCES incidents(id) ON DELETE CASCADE` |
| `ix_mesh_outbox_poll` | `INDEX USING btree (incident_id, seq)` |

<a id="group-9"></a>
### B9. Audit and request handling

<a id="db-idempotency_keys"></a>
#### `idempotency_keys` · [`IdempotencyKey`](../track-a-web/backend/app/models.py#L576)

Retry identity scoped by caller and operation, normalized request digest and durable result reference.

| Column | PostgreSQL type | Nullable | Server default |
| --- | --- | --- | --- |
| `id` | `uuid` | No | — |
| `scope` | `character varying(80)` | No | — |
| `operation` | `character varying(60)` | No | — |
| `key` | `character varying(128)` | No | — |
| `request_digest` | `character varying(64)` | No | — |
| `result_ref` | `jsonb` | Yes | — |
| `created_at` | `timestamp with time zone` | No | `now()` |

| Constraint or index | Definition |
| --- | --- |
| `idempotency_keys_pkey` | `PRIMARY KEY (id)` |
| `uq_idempotency` | `UNIQUE (scope, operation, key)` |

<a id="db-audit_events"></a>
#### `audit_events` · [`AuditEvent`](../track-a-web/backend/app/models.py#L588)

Attributable action or sensitive-read record with object identity, version, optional case, reason and structured details.

| Column | PostgreSQL type | Nullable | Server default |
| --- | --- | --- | --- |
| `id` | `uuid` | No | — |
| `actor_id` | `uuid` | Yes | — |
| `action` | `character varying(60)` | No | — |
| `object_type` | `character varying(40)` | No | — |
| `object_id` | `uuid` | Yes | — |
| `object_version` | `integer` | Yes | — |
| `incident_id` | `uuid` | Yes | — |
| `reason` | `character varying(300)` | Yes | — |
| `details` | `jsonb` | No | — |
| `created_at` | `timestamp with time zone` | No | `now()` |

| Constraint or index | Definition |
| --- | --- |
| `audit_events_pkey` | `PRIMARY KEY (id)` |
| `audit_events_actor_id_fkey` | `FOREIGN KEY (actor_id) REFERENCES users(id)` |
| `ix_audit_incident` | `INDEX USING btree (incident_id, created_at)` |

**Referenced by** [`notification_reads`](#db-notification_reads).

<a id="db-notification_reads"></a>
#### `notification_reads` · [`NotificationRead`](../track-a-web/backend/app/models.py#L772)

User acknowledgment of a specific visible audit event.

| Column | PostgreSQL type | Nullable | Server default |
| --- | --- | --- | --- |
| `user_id` | `uuid` | No | — |
| `event_id` | `uuid` | No | — |
| `read_at` | `timestamp with time zone` | No | `now()` |

| Constraint or index | Definition |
| --- | --- |
| `notification_reads_pkey` | `PRIMARY KEY (user_id, event_id)` |
| `notification_reads_event_id_fkey` | `FOREIGN KEY (event_id) REFERENCES audit_events(id)` |
| `notification_reads_user_id_fkey` | `FOREIGN KEY (user_id) REFERENCES users(id)` |

<a id="room"></a>
## Appendix C. Android storage

The [Room version 2 export](../track-b-mobile/mobile/app/schemas/dz.connectedrelief.app.ReliefDb/2.json) defines four SQLite tables. The exported schema declares no foreign keys between them. The repository associates records by identity and handles related writes in Room transactions. SQLite affinity is shown exactly as exported. The local `incidents` table is a device projection with its own identity and revision fields.

<a id="room-packets"></a>
### C1. `packets`

Original messages, forwarding information and delivery state used by the relay.

| Column | Affinity | Nullable | Default |
| --- | --- | --- | --- |
| `id` | `TEXT` | No | — |
| `incident` | `TEXT` | No | — |
| `revision` | `INTEGER` | No | — |
| `kind` | `INTEGER` | No | — |
| `digest` | `TEXT` | No | — |
| `raw` | `BLOB` | No | — |
| `hops` | `INTEGER` | No | — |
| `priority` | `INTEGER` | No | — |
| `created` | `INTEGER` | No | — |
| `expires` | `INTEGER` | No | — |
| `local` | `INTEGER` | No | — |
| `forward` | `INTEGER` | No | — |
| `reported` | `INTEGER` | No | — |
| `uploaded` | `INTEGER` | No | — |
| `uploadAttempts` | `INTEGER` | No | `0` |
| `nextUpload` | `INTEGER` | No | `0` |
| `rejected` | `INTEGER` | No | `0` |

**Primary key** `id`

| Index | Columns in order | Unique |
| --- | --- | --- |
| `index_packets_incident` | `incident` | No |
| `index_packets_expires` | `expires` | No |
| `index_packets_forward_priority` | `forward`, `priority` | No |

<a id="room-incidents"></a>
### C2. `incidents`

Current source and local case state for the device inbox.

| Column | Affinity | Nullable | Default |
| --- | --- | --- | --- |
| `id` | `TEXT` | No | — |
| `event` | `TEXT` | No | — |
| `revision` | `INTEGER` | No | — |
| `kind` | `INTEGER` | No | — |
| `type` | `INTEGER` | No | — |
| `priority` | `INTEGER` | No | — |
| `updated` | `INTEGER` | No | — |
| `expires` | `INTEGER` | No | — |
| `own` | `INTEGER` | No | — |
| `snapshot` | `BLOB` | Yes | — |
| `identity` | `BLOB` | Yes | — |
| `readable` | `INTEGER` | No | — |
| `confirmed` | `INTEGER` | No | — |
| `reported` | `INTEGER` | No | — |

**Primary key** `id`

<a id="room-responses"></a>
### C3. `responses`

Responses associated with a particular incident and target packet.

| Column | Affinity | Nullable | Default |
| --- | --- | --- | --- |
| `id` | `TEXT` | No | — |
| `incident` | `TEXT` | No | — |
| `target` | `TEXT` | No | — |
| `digest` | `TEXT` | No | — |
| `signer` | `TEXT` | No | — |
| `sequence` | `INTEGER` | No | — |
| `action` | `INTEGER` | No | — |
| `time` | `INTEGER` | No | — |
| `authority` | `INTEGER` | No | — |
| `detail` | `BLOB` | Yes | — |

**Primary key** `id`

| Index | Columns in order | Unique |
| --- | --- | --- |
| `index_responses_incident` | `incident` | No |
| `index_responses_target` | `target` | No |

<a id="room-secrets"></a>
### C4. `secrets`

Named device-local values used by the repository and identity vault.

| Column | Affinity | Nullable | Default |
| --- | --- | --- | --- |
| `name` | `TEXT` | No | — |
| `value` | `BLOB` | No | — |

**Primary key** `name`

[Back to the guide](#system) · [API reference](#routes) · [PostgreSQL dictionary](#dictionary)
