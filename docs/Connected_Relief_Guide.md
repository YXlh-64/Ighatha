# Connected Relief — Web Platform & Mobile Gateway Integration

**Implementation guideline for Codex | Phase 2 | Revision 2: mandatory unified UI/UX | 11 December 2026**

## 0. Read this first

Implement one integrated relief system, not two independent applications. **Unified, accessible and crisis-friendly UI/UX is a mandatory P0 deliverable, not a final styling task.** Mobile and web must feel like one product; see §12.1–12.5 and the UX acceptance gates in §14. A civilian must be able to create an SOS without internet or an account, have it carried by ordinary phones, see it become a real incident in the online coordination platform, and eventually receive a verified status update through the mesh.

**Source and scope:** This guide expands the DevFest 26 Algiers Connected Relief challenge, especially pp. 3–5 (coordination, mesh, integration and technical foundations), pp. 6–7 (deliverables) and p. 9 (real integration and synthetic data), and the previously agreed mesh design/SRS v1.1 as described in the project discussion. The exact earlier `Connected_Relief_SRS.md` and actual application source code were not available for direct inspection when authoring this guide. Therefore, endpoint names, schema names, state names and numerical defaults below are proposed implementation contracts, not claims about existing code. Codex MUST read the actual repository, SRS, mesh README and any existing backend documentation before writing code; reconcile conflicts explicitly in `docs/implementation-status.md`, preserve compatible working code and coordinate any necessary protocol changes across mobile and backend. Do not silently replace the wire format or framework. The challenge's list of feature ideas is not itself a mandatory checklist; this guide specifies our chosen implementation scope.

**Explicitly deferred:** natural-language chatbot, LLM inference, automatic/dynamic resource allocation, optimization solvers, automatic inter-association redistribution and predictive recommendations. Manual assignments, skill/location filtering, inventory, reservations, partial deliveries, transfers and deterministic shortage/expiry alerts are IN scope. No external AI API, model, paid map API or proprietary identity provider is required for this phase.

### Required workflow for Codex

1. Inspect the repository structure, migrations, current mobile protocol, gateway queue, signing/encryption libraries, dashboard and tests. Identify what already works. Record the actual contracts and any gaps before changing them.
2. Implement in milestones M0–M6 (§14). Complete a vertical slice before broad UI work. Reuse existing modules; avoid parallel competing backends, databases or duplicate entity models.
3. Build real features with migrations and tests. Keep the app runnable after each milestone. Report exact executed commands and results; distinguish simulation, emulator and physical-device testing.
4. Maintain `docs/implementation-status.md` (requirement ID, status, code path, test evidence, limitations). Commit no secrets, real beneficiary data or unsafe debug bypasses. Do not introduce features explicitly deferred above.
5. Where an actual SRS contract differs, retain the actual contract where feasible and update this guide's implementation mapping. If a conflict affects security or interoperability, resolve it with a versioned contract and tests rather than pretending both are supported.
6. Audit the existing mobile and web UI at M0; establish shared design tokens, terminology and reusable components before expanding screens. At every milestone implement the relevant complete user flow, run functional and UI/UX tests, capture representative screenshots of both platforms where applicable, fix regressions, and record PASS/FAIL/NOT RUN evidence. Do not postpone accessibility, Arabic RTL or visual consistency until M6. Do not replace a working UI or networking implementation simply to change its appearance.

## 1. Scope and priorities

| ID | Priority | Capability | Completion condition |
|---|---|---|---|
| INT-01 | P0 | Accountless gateway sync | Original signed mesh packets reach backend over HTTPS; offline usage does not require login. |
| INT-02 | P0 | Ingestion and deduplication | Many gateways and retries produce one incident, one record per unique event. |
| INT-03 | P0 | Reverse synchronization | Signed receipt and operational updates reach a victim through any eligible relay path. |
| INC-01 | P0 | SOS and aid inbox | Authorized dispatcher can view priority, location, age, needs and status; triage and assign. |
| AUTH-01 | P0 | Identity and RBAC | Verified staff accounts and server-enforced organization scopes; anonymous device identity separate. |
| ORG-01 | P0 | Association/team management | Admin approves associations; coordinators manage membership, teams and permissions within scope. |
| VOL-01 | P0 | Volunteer management | Profiles, skill verification, availability, location consent, assignments and progress. |
| BEN-01 | P1 | Unified household records | Stable household ID, QR lookup, duplicate review and shared aid history with scoped access. |
| NEED-01 | P1 | Needs monitoring | Family/area need, urgency, requested, delivered, remaining quantities and updates. |
| INV-01 | P1 | Warehouse/inventory | Association-owned warehouses, item categories, batches, expiry, balances and manual reservations. |
| DEL-01 | P1 | Aid distribution | Atomic, auditable partial delivery and remaining need updates, safe retries. |
| TRF-01 | P1 | Inter-association transfers | Manual request, approval, dispatch and receipt with stock consistency. |
| STAT-01 | P1 | Coordination and statistics | Genuine database-driven map/list, shortages, stock, volunteer availability and delivery statistics. |
| UX-01 | P0 | Unified cross-platform design system | Shared tokens, components, terminology, semantic status colors and consistent brand; platform-appropriate layouts. |
| UX-02 | P0 | Crisis-friendly mobile experience | Accountless SOS in at most three primary actions from ready home screen in normal flow; truthful offline status, safe cancellation, large touch targets and no mandatory GPS fix. |
| UX-03 | P0 | Action-oriented web experience | Role-scoped navigation, urgent inbox, clear next actions, accessible responsive views and explicit confirmations. |
| UX-04 | P0 | Accessibility and continuous usability testing | Arabic RTL, readable contrast, keyboard/screen reader use, scalable text, error recovery and milestone UX evidence. |

P0 is the first integrated demonstration; P1 is the complete current-phase goal, not an invitation to skip required management features. Existing offline responder support must be preserved. Do not begin future enhancements until all current-phase tests pass or blockers are documented.

## 2. Architecture and technology

```mermaid
flowchart LR
  V[Offline victim phone] <-->|Nearby Connections| R[Relay phone]
  R <-->|Store carry forward| G[Gateway phone]
  G <-->|HTTPS encrypted events and signed updates| API[Backend API]
  API <--> DB[(PostgreSQL)]
  API <--> WEB[Online coordination dashboard]
  WEB --- S[Authorized staff]
```

The gateway is a **role at runtime**, not a privileged user: any participating phone with a usable connection to the backend can upload and retrieve eligible encrypted/signed packets. The backend is the online authority for incidents, assignments, permissions, stock and statistics. The browser and mobile never connect directly to PostgreSQL. Relays/gateways do not need to decrypt the packet. A direct online victim uses the same ingestion path; no separate incident type for that case.

Use a modular monolith: one deployable API and one PostgreSQL database, shared domain services and transaction boundaries. Reuse the current project stack. If absent, use the proposed SRS defaults: Kotlin/Jetpack Compose, Room, Nearby Connections `P2P_CLUSTER`; FastAPI, SQLAlchemy, Alembic, PostgreSQL; React/TypeScript; Docker Compose for local reproducibility (native run steps may be provided too). Pin versions to compatible existing dependencies. Simple REST + dashboard polling (e.g. every 5–10 seconds while visible); SSE can be added if already supported but is not required. Use OpenAPI and generated/typed clients where practical. Do not introduce Kafka, Kubernetes, microservices or distributed databases. A list view is sufficient without third-party maps; optional map adapter with offline/unavailable fallback and no sensitive coordinate transmission to third parties by default.

Suggested logical modules (adapt paths to repository): `mesh_ingest`, `identity`, `organizations`, `incidents`, `volunteers`, `beneficiaries`, `needs`, `inventory`, `deliveries`, `transfers`, `statistics`, `audit`, `security`, `outbox`. Mobile keeps `transport`, `routing`, `crypto`, `local_store`, `gateway_sync`, `ui` separate. Dashboard calls backend services via APIs; no business rules implemented only in the frontend. Domain service interfaces should make future chatbot/planner read/write integration possible through the same authorization and transaction rules, without implementing them now.

## 3. Roles, account creation and access

| Actor | Rights | Restrictions |
|---|---|---|
| Civilian (local device identity) | Create/update/cancel own requests; verify own receipts; relay; gateway sync. | No account, no incident list, no staff operations. |
| Beneficiary (optional online account) | Read permitted own household/requests if verified and explicitly linked. | Never infer linkage from a device ID; no other families' records. No mandatory login for mesh. |
| Volunteer | Manage own profile, availability; view and accept assigned tasks; record field progress and permitted delivery actions. | No self-verification or access to unrelated cases/warehouses. |
| Verified responder / field worker | Assigned case access, field verification, intervention updates; offline responder capability only if separately credentialed and addressed. | Skills/credentials and assignment scopes enforced; cannot grant roles. |
| Association coordinator | Manage own members, teams, warehouses, triage/assign cases within jurisdiction, approve stock movements and transfers, view authorized shared household history. | Cannot edit other associations' stock or grant platform admin. |
| Warehouse manager (scoped membership permission) | Receive stock, reserve/issue stock, manage approved transfers and batches for own warehouse. | No broad access to medical or beneficiary details. |
| Platform administrator | Approve/suspend organizations and accounts, manage access, configure categories, oversee audit and authorized cross-association coordination. | Administrative role alone need not reveal sensitive medical contents; explicit operational permission required. |

Use `users`, `roles`/permissions, `organization_memberships`, scoped team assignments. A user may have multiple approved memberships. Every request derives user and scope from verified server credentials, never from submitted organization IDs alone. A volunteer can sign up with pending status, but coordinator/admin approves membership; verified professional status requires authorized manual review of synthetic credentials in demo. Admin accounts created through a protected bootstrap command, never public self-assignment. Enforce suspended user/organization status on every privileged request. Test direct ID guessing and cross-organization access.

Anonymous mobile signing identities are not staff accounts. Their signatures attest to key possession, not medical truth, identity or trustworthiness. Do not create a fake named user for each SOS. A local device public key may be recorded as a pseudonymous fingerprint when its event is accepted. Separate staff authentication (hashed passwords, secure sessions/tokens, rate limits) from device event signatures and responder credential trust.

## 4. Mobile-to-backend communication contract

### 4.1 Gateway behavior

Use existing immutable mesh event bytes (CBOR in the previous design) exactly as signed. Do not decode/re-encode on gateway, change original IDs, insert GPS of relay, replace source timestamps, decrypt payload or sign on behalf of the victim. Mutable transport metadata (remaining hops, local transfer ID) stays separate and is never treated as verified origin information. A hop budget is a compliant-peer control, not proof of the route. The gateway can upload any stored eligible event, including a request from its own phone. Backend access is a connectivity test, not just Wi-Fi icon or cellular status.

```mermaid
sequenceDiagram
  participant V as Victim
  participant R as Relay
  participant G as Gateway
  participant B as Backend
  participant D as Dashboard
  V->>R: Signed encrypted CREATE
  R->>G: Store-and-forward original bytes
  G->>B: POST mesh ingest
  B->>B: Validate, persist, apply or stage event
  B-->>G: Per-event result and signed receipt if applicable
  D->>B: Fetch incident inbox
  B-->>D: Authorized case details
  D->>B: Triage / assignment / progress
  G->>B: Poll eligible mesh updates
  B-->>G: Signed encrypted status events
  G->>R: Disseminate status events
  R->>V: Verified update via any path
```

- Room keeps a persistent gateway queue with `event_id`, original bytes, local attempt state, attempts, next retry, and result. Queueing is automatic for eligible packets; mobile UI shows synchronization state separately from destination/operational status.
- Use an OS-supported background scheduling mechanism, e.g. WorkManager for retryable connected work if compatible with the app. A live foreground mesh service can trigger immediate sync while running. Do not promise instant execution under Android battery restrictions. On foreground/resume, retry promptly; do not hold network calls on the UI thread.
- Send bounded batches (proposed 32 events, maximum body 128 KiB; individual event limit remains the negotiated mesh limit, previously 2 KiB). Priority: cancellation/receipt/status control and urgent SOS before routine aid, with bounded fairness to avoid starvation. Configurable per-event and gateway rate limits, retry with exponential backoff and jitter (e.g. 2 s to 5 min, respect Retry-After); retain until authoritative receipt or expiry according to mesh policy. Persist attempt state; app death mid-upload is harmless.
- A gateway upload success is not synonymous with SOS delivery. Only a signed, authorized destination receipt for the exact event changes `destination_confirmed`. Upload failures or staged events retain queue eligibility; transport/storage acknowledgements remain distinct. Treat an authenticated permanent rejection as a local failure record and stop automatic retry of that exact packet, but never show a relay's claim as authoritative victim status.

### 4.2 Proposed HTTPS REST interface (adapt to actual SRS)

Base `/api/v1`. Existing mobile paths such as `/mesh/ingest` and `/mesh/updates` may be mounted compatibly; choose one canonical route and document aliases. Mesh gateway endpoints do not require human login. Protect them with TLS, payload limits, schema/crypto validation, quotas and rate limiting. Optional device proof-of-possession/challenge can improve abuse accounting; it is not proof of a real person and must not require pre-registration. Do not embed a shared app-wide secret.

| Method/path | Auth | Request and behavior |
|---|---|---|
| GET `/health/live` | public | Process health only, no internals. |
| GET `/health/ready` | public/minimal | Backend/database readiness; no secrets. |
| POST `/mesh/ingest` | accountless | Batch of original wire events, per-event outcome, signed receipt when appropriate. |
| POST `/mesh/updates/query` | accountless | Bounded inventory of carried request IDs (and optional owner key proof for direct queries), opaque per-query cursor, returns relevant encrypted/signed return packets. |
| GET `/mesh/keys` | public | Root-signed versioned public key directory, no private material. |

`/mesh/updates/query` is a proposed privacy/bounding improvement on the earlier GET `/mesh/updates` mock contract. If retaining GET, use equivalent scoped pagination and avoid logging query IDs; do not expose a global feed of SOS metadata. Gateways may know request IDs they carry; public IDs do not confer access to plaintext or privileged operations. For direct victim access, require challenge/proof of owner key possession if returning anything beyond encrypted mesh packets. For independent return paths, allow devices carrying a legitimate matching request ID to fetch its opaque updates, then disseminate return packets through normal mesh inventory; no requirement to revisit original gateway. Never require the victim to be online. If no gateway/relay with matching knowledge exists, updates cannot return until a suitable encounter occurs. A gateway that has no request IDs cannot enumerate all incidents. Include locally originated pending IDs and unexpired known IDs/tombstones in bounded polls. Signed receipt/status events have their own IDs and expiry; persist them before returning. Per-query cursor must be bound to the query set; on changing set start a new query. Repeated polls are safe; never mark a return event globally consumed when one gateway receives it. Retain per configured dissemination period, e.g. at least 48 hours where compatible with the mesh SRS. Do not stop other eligible packets merely because a gateway downloaded a receipt.

Illustrative request (JSON wrapping base64 wire bytes; this is not a new CBOR schema):

```json
{"protocol_version":1,"events":[{"event_id":"<original-id>","wire_b64":"<base64-of-original-signed-CBOR>"}]}
```

Illustrative response:

```json
{"results":[{"event_id":"<original-id>","outcome":"accepted","destination_receipt_b64":"<signed-mesh-event>"},{"event_id":"<another-id>","outcome":"staged","code":"MISSING_CREATE"}]}
```

Each outcome: `accepted` (committed/applied, receipt where authorized), `duplicate` (identical original bytes already known; return existing receipt if applied), `staged` (valid bytes stored but missing prerequisite; no applied delivery claim), `rejected` (permanent invalid event with stable safe code), `retryable` (temporary failure). The same event ID with different immutable bytes/hash is a conflict, not a duplicate. For valid batch with mixed results return HTTP 200; 400 malformed envelope, 413 too large, 429 rate limited, 503 unavailable. Avoid disclosing existence/contents of protected cases through errors. Validate response size and IDs, verify returned signatures; never trust HTTP 200 as proof of delivery. Use stable codes, no raw exception stacks.

### 4.3 Ingestion processing and idempotency (INT-02)

For each event independently:

1. Check bounded encoding, version, IDs, type, size and immutable canonical signed bytes using the exact mobile contract. Reject malformed/unsupported encodings safely. Verify signature and event identity binding; verify authority/credential for responder events and reject unauthorized actors. Do not treat anonymous signatures as verified claims.
2. For create/update, decrypt only using backend's addressed HPKE envelope and AES-GCM; authenticate associated data and validate plaintext schema. For cancellations, verify origin owner signature and exact request identity. If backend is not an addressed destination, follow existing protocol (return a documented not-addressed result, never claim delivery); test backend key provisioning. Treat missing/expired keys distinctly from invalid ciphertext. Do not log plaintext, keys, tokens or raw packets.
3. In a PostgreSQL transaction, lock/request-serialize the relevant incident or use equivalent unique-index transaction handling. Persist immutable event with unique event ID and content hash. Enforce unique request ID. If existing hash matches return prior outcome/receipt; conflict rolls back. Enforce request ownership and victim revision rules. An anonymous owner cannot send staff-only status updates. Use a unique owner revision constraint and explicit collision handling.
4. Apply valid create/update/cancellation to the incident projection; if prerequisites missing, store staged event or cancellation tombstone, no false delivery. Replay eligible staged events after CREATE, ordered by victim revision and authorization. Retain a cancellation marker scoped to the claimed owner; a malicious pre-create cancellation cannot suppress a different owner's request. Do not assume client wall-clock times are trustworthy. Record original created time and server receipt time separately. Use bounded skew/expiry policy documented in actual protocol; flag delayed/clock-suspect reports for manual review rather than silently losing emergencies. Expired forwarding does not imply resolved; if an expired original is already received, show stale/expired flag per protocol, no automatic operational closure. Do not accept updates that extend expiry beyond configured policy.
5. Create or reference the signed destination receipt/outbox in the same durable transaction as application (or create an outbox job atomically, sign later and return pending until signed). Receipt identifies exact request/event and confirmed state. Only return receipt after commit. Duplicate uploads return the same persisted receipt, not new incidents or new revisions. If signing or network fails, retry from durable outbox; if DB fails, no receipt. The backend stores arrival provenance only as necessary, not a tracking history of relay locations.
6. Refresh dashboard data through database-backed API. Do not create a second need or incident because two gateways uploaded it. Different request IDs may describe same physical emergency: flag for authorized human review, never merge automatically based solely on nearby GPS or text. Preserve all original IDs and owners when linking related cases.

### 4.4 Cryptographic interoperability and trust

Retain previously agreed AES-256-GCM content encryption, HPKE recipient envelopes and Ed25519 signatures, with deterministic CBOR signing bytes, separate encryption/signing keys and authenticated immutable headers. Exact suite IDs, key encoding, nonce length, associated data, signature coverage and ID derivation MUST come from actual mobile implementation/SRS; document in `docs/mesh-wire-contract.md`, then use byte-for-byte test vectors on Kotlin and backend. Use audited libraries, not custom cryptography. Never reuse a GCM nonce with the same key. Do not put backend private keys or responder signing private keys in mobile builds.

For a fresh offline install, ship authenticated backend public encryption key(s) and a trust root in app assets; mobile generates own signing and return-encryption key pair locally, using platform secure storage as supported. Return-encryption public key must be bound to the signed CREATE/owner identity. Validate signed directory/key ID/validity/rotation. New addressed offline responders need pre-provisioned or authenticated distributed public keys; unknown or unaddressed responders cannot decrypt. Keep old backend decryption keys securely available for valid in-flight packets over bounded migration windows, with revocation/compromise procedures. Offline revocation is delayed; document limitation. Verify backend status signing key via trust root/key directory; status recipient envelope targets owner where sensitive. A clear signed receipt/tombstone may expose minimal routing metadata; never expose medical content/location or raw credentials in public routing fields. If the current mesh format lacks victim return key support, add a versioned compatible contract and test it before claiming confidential return updates. Distinguish gateway TLS from end-to-end encryption; both are needed. Backend may decrypt authorized incident contents for staff, but DB access and UI require permission, and encryption at rest is separate.

## 5. Incident workflow and SOS lifecycle (INC-01)

A request is the original case; an event is a signed change to that case. Store distinct victim, operational and transport dimensions. Use original request ID end-to-end; no new ID on retry or handoff.

```mermaid
stateDiagram-v2
  [*] --> RECEIVED
  RECEIVED --> TRIAGED
  TRIAGED --> ASSIGNED
  ASSIGNED --> ACCEPTED
  ASSIGNED --> TRIAGED: Declined or reassigned
  ACCEPTED --> IN_PROGRESS
  ACCEPTED --> TRIAGED: Released before work
  IN_PROGRESS --> RESOLVED: Outcome recorded
  IN_PROGRESS --> TRIAGED: Authorized reassessment
  RECEIVED --> CLOSED_CANCELLED: Confirm safe closure
  TRIAGED --> CLOSED_CANCELLED: Confirm safe closure
  ASSIGNED --> CLOSED_CANCELLED: Confirm safe closure
  IN_PROGRESS --> CLOSED_CANCELLED: Authorized safe withdrawal
```

`RECEIVED` means backend durably accepted the case, not rescue dispatched. Only authorized coordinator triages and assigns; volunteer accepts/declines own assignment, field worker reports `IN_PROGRESS` and completion evidence. Coordinator or specifically authorized responder closes case with outcome/reason and records delivery separately. An SOS can be resolved by rescue without inventory movement; aid request may be partly fulfilled and remains open unless authorized closure with documented reason. Reopen with explicit coordinator action/reason, new operational revision; keep history. Allow multiple assignment attempts but one active lead assignment per case for MVP, with optional team members. Concurrent assignments use version/row lock and return 409 on conflict. Never silently reassign someone already in progress; require handoff reason and release/reserve changes.

Victim lifecycle is separate: `ACTIVE`, `CANCEL_REQUESTED`, `CANCEL_CONFIRMED`; `forwarding_expired` is a flag, not resolution. A signed cancel before CREATE creates owner-scoped tombstone; when CREATE arrives apply suppression/cancelled request state without dispatching. If already assigned/in progress, alert responsible staff immediately; do not silently abandon active rescue. Coordinator confirms safe cancellation or records reassessment reason; no new allocation on pending cancellation without documented override. Release unissued reservations when confirmed, leave irreversible deliveries/dispatch history intact. Return signed cancellation confirmation only after backend action. Subsequent stale CREATE/UPDATE cannot reopen a cancelled request. New emergencies receive new IDs.

On every authoritative state change, persist history and create signed return update atomically using outbox. Maintain victim revision and backend status revision independently; don't overwrite one with the other. Offline responder statuses require credential + case scope; if multiple authorities report conflicting states, store provenance and let backend reconcile rather than trusting largest unrelated revision. For online status, backend is authoritative for online coordination; mobile verifies issuer and monotonic revision per authority; display offline reports as such until reconciled. Do not display `help is coming` just because assignment exists. Show last verified status/time, delayed-delivery warning (prior default 5 minutes), local saved/relay receipt/destination confirmed separately. No guaranteed return path.

Dashboard inbox: sortable/paginated by reported and triaged severity, age, type (SOS/AID), area, cancellation, status and assignment. Detail displays origin reported time (untrusted), arrival time, last update, location GPS accuracy/landmark if present, condition/needs, owner pseudonym, request/event history, assignment and shortfalls; no requirement to invent exact coordinates when absent. Triage records independently verified/assessed priority, reason, actor and timestamp. Preserve user-reported severity and flag unverified reports. Use a map or list; authorized scope and redaction mandatory. Link to household/area after human verification; SOS is usable even when no beneficiary record exists.

## 6. Associations, volunteers and field operations

### ORG-01 — organizations and teams

Create pending association; admin approves/rejects/suspends with reason. Store legal/display name, contact (synthetic), coverage areas and status. Coordinator manages organization profile, approved membership roles, teams, warehouse ownership and invitations. Show organization summaries and collaboration directory with limited shared fields. Cross-association case handoff: target coordinator must accept, incident ID stays fixed, previous assignment/history remains, no exposure until permitted scope/share. Admin or authorized dispatcher can assign initially unassigned incidents from shared intake; organization sees own or explicitly shared cases. Do not delete active associations or users; suspend and resolve in-flight assignments/transfers. Audit all permission changes.

### VOL-01 — volunteers and responders

Profile fields: user ID, display name, organization/team, skills (first aid, medical, logistics, transport, distribution, etc.), verification per skill, availability interval/status, optional approximate location/time/accuracy with consent. No live tracking requirement. Coordinator verifies professional qualifications; beginner skills cannot impersonate licensed professionals. UI filters by required verified skill, organization, availability, area and location freshness; show unknown distance if location unavailable. Optional deterministic distance sorting using Haversine distance with clear straight-line label; no AI/resource optimizer. Human coordinator chooses assignee. Prevent unverified medical assignment when verified qualification required. Volunteer can see own assigned tasks, accept/decline with reason, mark progress, add permitted notes and record aid delivery if assigned. Availability and active assignment updates validated on server; no forced allocation. Record accepted/declined/completed timestamps and task history. Field notes contain no unnecessary personal data.

## 7. Beneficiaries and needs

### BEN-01 — unified household record

One canonical record per family/household (or individual treated as a one-person household). Stable generated UUID, non-guessable QR token, household size, approximate area/location, optional necessary vulnerability markers, verification state, timestamps and authorized contact only if justified. Demo data synthetic. QR contains opaque token only, not name, medical data or GPS. Lookup requires authenticated scoped staff; QR is not authorization. QR rotation/revocation supported. Provide manual identifier lookup for devices without camera. No national ID requirement, biometrics or forced account. Household identifier separate from mobile public key and account; one family may submit multiple requests, one device may submit on behalf of multiple households. Link incident manually following verification, not automatically by signer.

Potential duplicate review: search normalized permitted fields, similar household/location and existing aid history; show candidates to authorized staff without automatically blocking help. A manual merge with reason and audit preserves old IDs/QR aliases or revokes old QR, links existing needs and delivery records, does not sum duplicates blindly; use transaction and show conflicts requiring review. An unresolved duplicate candidate remains a candidate, not proof. Allow authorized cross-association read of minimum aid history for shared beneficiaries via explicit access grant/operational scope, not universal PII browse. Household account is optional and separately linked after verification.

### NEED-01 — needs tracking

A need belongs to exactly one household OR an affected area (nullable household on incident until linked). Fields: item/service category, unit, requested quantity, fulfilled quantity (derived from posted deliveries), priority, source incident/assessment, status, assessment revision and timestamps. Multiple needs per incident. Area needs can be aggregate; do not count area aggregate and household allocations twice in same statistics. `need_sources`/link table links multiple related incidents to a single verified need when authorized; initial mesh request can create provisional need lines, not canonical household records automatically. Triage verifies/edits or links existing need, preserving source. Use unique source event/line identity for idempotent import. Service needs (rescue, medical intervention) can use count or explicit service-completion outcome, no forced stock item.

`remaining = max(0, requested - posted_fulfilled)` using compatible units; `reserved` separately shown. `open`, `partial`, `fulfilled`, `cancelled` status derived/validated, no negative values. Do not mark fulfilled when merely allocated or dispatched. Requested quantity change after partial delivery cannot erase history; reducing below delivered requires authorized correction with reason and surplus flag, not deletion. Priorities manually assessed; category conversions explicitly defined (e.g. liters vs bottles) or blocked. Update after every posted delivery. Show unmet, partially met and unreached households (defined as verified households with no recorded posted aid, not necessarily no aid in real life). No automated resource allocation.

## 8. Warehouse and inventory management (INV-01)

Each association owns one or more warehouses. A warehouse holds item batches (food, water, tents/bedding, medicines, other approved categories). Catalogue defines SKU, category, canonical unit, perishable flag. Batch records lot/reference, item, warehouse, expiry date if applicable, quantity received, on-hand and reserved (derived from ledger or transactionally maintained projection), status (usable/quarantined/expired). Require expiry for items flagged as expiry-controlled; treat expiry consistently in warehouse timezone, define date-only behavior. Block expired/quarantined batches from available stock and dispatch. No medication dosing or clinical treatment logic.

Stock receipt: manager records item/batch/quantity/source and reason. Reservation: authorized coordinator selects warehouse/batch, quantity and need/assignment; manager approves or permissions allow explicit direct reserve. No automatic optimizer. Can suggest FEFO sort (first-expire-first-out) as deterministic UI order, human confirms. Reservation decreases available, not on-hand; release or expiry restores available, not physical stock. Dispatch/issue removes on-hand and releases corresponding reservation; physical delivery tracked separately. If issued to field team but not delivered, track custody/in-transit; cannot silently count as fulfilled or return to stock without return record. Manual stock adjustment needs reason, role, ledger entry and audit. Stock count reconciliation records difference, not arbitrary balance edit. Returns enter quarantine or approved usable stock after verification.

```mermaid
flowchart LR
  R[Stock receipt] --> A[Available]
  A --> B[Reserved]
  B --> A
  B --> C[Issued / field custody]
  C --> D[Confirmed delivery]
  C --> E[Recorded return]
  E --> A
  A --> F[Quarantine / expiry]
```

Invariant per usable batch: on_hand >= 0, reserved >= 0, reserved <= on_hand; available = usable on_hand - active reserved (zero for expired/quarantined). Expiry/quarantine of a reserved batch blocks issue, alerts manager and releases or replaces affected reservations by explicit action. Quantity is NUMERIC with unit-defined precision, never float; canonical units and positive transaction quantities. Use DB transaction + row locks (stable lock order) or conditional atomic UPDATE to prevent concurrent overselling. Ledger entries append-only with business operation ID/line unique. Never update inventory directly from frontend or delete movement history. Low stock/surplus use configured item/warehouse min and max thresholds; expiry alert e.g. next 7 days configurable. These are deterministic alerts, not allocation decisions.

## 9. Manual deliveries and inter-association transfers

### DEL-01 — distribution and partial delivery

Coordinator selects verified need/household, item/quantity, warehouse reservation, volunteer/team, due date. Volunteer confirms assignment and pickup; issue records exact batches, custody and quantity. Field worker confirms quantity actually handed over, with timestamp, optional synthetic recipient acknowledgement and reason for shortfall. Verify delivered <= remaining issued custody and validate item/unit match. In one transaction: lock need, custody and delivery records, persist immutable delivery lines, decrement custody, post fulfilment movement, update need projection and incident summary/history; stock was already decremented at issue, do not decrement again. For immediate counter delivery, perform reserve/issue/delivery atomically. A request with no inventory (rescue) records service outcome without fictitious stock. Split delivery allowed across associations; each delivery has unique operation ID, idempotent retries. Keep requested/fulfilled/remaining visible; extra aid above requested is blocked by default or an explicitly authorized separate excess operation with reason and reporting. Same idempotency key with different body is conflict. Correction/reversal requires permission, reason and compensating records; never erase receipt. Physical return and correction of delivery count are distinct. Cancellation releases unissued stock, not delivered stock. No auto allocation or silent reassignment.

### TRF-01 — transfer between associations

Manual workflow: `REQUESTED -> APPROVED -> RESERVED -> DISPATCHED -> RECEIVED` (or `PARTIALLY_RECEIVED`, `DISCREPANCY`, `CANCELLED` before dispatch). Request destination warehouse and quantity; source coordinator/manager approves actual batches and reserves. Dispatch removes source on-hand, records goods in transit; destination manager records actual received quantities/batch expiry, adds destination stock once. Source and destination cannot both claim available inventory simultaneously. Partial receipt leaves remainder in transit/discrepancy; document lost/damaged/returned quantity explicitly with reason, never fabricate destination stock. Cancel before dispatch releases reservation; after dispatch require return/discrepancy workflow. Each party has own permission scope; shared transfer record visible only to participating organizations/authorized administrators. Require idempotency and transactions for each transition. Transfers do not fulfill beneficiary needs until confirmed aid delivery. Use same inventory ledger/reservation services as deliveries.

## 10. Data model and constraints

Adapt names to actual schema, create versioned migrations, and use UUIDs for domain entities unless existing stable IDs differ. All mutable entities have created/updated timestamps, optional actor and optimistic version; all history/events have immutable ID and UTC time. Use foreign keys and explicit delete restrictions. Store timestamps as timestamptz; present local time in UI. Use indexed queries and pagination; no full-table load. Entity table below is a contract inventory, not final SQL DDL; Codex must create migration definitions with FK, nullability, uniqueness, check constraints and indexes. Never store raw passwords/private keys in these tables.

| Entity/table | Minimum important fields and constraints |
|---|---|
| users | id, normalized unique login/email, password hash, status, created_at; no device identity FK required. |
| sessions / refresh_tokens | user FK, token hash or session ID, expiry, revoked_at; rotate/revoke. |
| organizations | id, name, approval status, coverage, contact; unique stable identifier. |
| organization_memberships | org FK, user FK, role/permission, approval status; unique org+user+role (or equivalent role model). |
| teams / team_members | org FK, team name, membership FK, role; same org constraints. |
| volunteer_profiles | user FK unique, availability, optional consented position/time, status. |
| skills / volunteer_skills | catalogue; unique volunteer+skill, verification status, verifier/time; no self-verification. |
| responder_credentials | subject public signing/encryption key IDs, issuer, scope, validity, revocation status; signed public credential only. |
| device_identities | owner public key fingerprint unique, public key, first/last seen; pseudonymous and minimal. |
| public_key_directory | key_id, purpose, public key, validity, issuer signature/version; private material outside DB in protected key storage. |
| mesh_events | original event_id unique, request_id, owner/issuer fingerprint, type, victim or issuer revision, immutable bytes/hash, received_at, outcome, expiry; immutable after ingestion apart from processing projection. |
| pending_events / tombstones | request_id, claimed owner fingerprint, event FK unique, revision, expires_at, state; never suppress different owner. |
| incidents | unique original request_id, owner fingerprint, type, reported/triaged priority, reported_at, received_at, last revision, operational status/revision, cancellation state, location/accuracy/landmark, condition, optional beneficiary/area FK, scoped org FK; sensitive fields protected. |
| incident_history | incident FK, event or actor FK, action, revision, time, redacted metadata; append-only. |
| incident_links / case_shares | incident IDs or org scope grant, reason, granted_by, expiry/revocation; unique active grant. |
| assignments | incident FK, org FK, assignee user/team FK, required skill, status, timestamps, reason; partial unique active lead assignment per incident. |
| mesh_outbox | event_id unique, request_id, destination owner key, type, issuer revision, signed bytes (nullable while pending signing), expiry, status; retry job state and unique semantic receipt key. |
| affected_areas | id, name, optional polygon/centroid or locality, severity; scope. |
| households | id, household_size > 0, area FK, verification, minimal necessary details, canonical/merged_into FK. |
| beneficiary_accounts / access_grants | household FK, authorized user/org FK, scope, approved_by, validity; uniqueness and audit. |
| beneficiary_qr_tokens | household FK, opaque token digest unique, revoked_at; no PII in QR. |
| needs | household FK XOR area FK, category, unit, requested_qty >=0, priority/status, source, assessment revision; fulfillment from posted delivery lines. |
| need_sources | need FK, incident/event/line reference unique per canonical import, link reason. |
| warehouses | org FK, name, area, status; unique org+warehouse code. |
| items | SKU unique, name/category, canonical unit, expiry-controlled, quantity precision. |
| inventory_thresholds | warehouse/item unique, min/max (max >= min). |
| stock_batches | warehouse/item FK, lot, expiry, status, on_hand/reserved projection with nonnegative checks; unique batch identity. |
| stock_movements | batch FK, operation ID + line unique, movement type, signed quantity delta, actor, occurred_at, related reservation/transfer/delivery; immutable ledger. |
| reservations / reservation_lines | need/assignment or transfer FK, batch FK, positive qty, outstanding qty, status, expiry; one business purpose, no double release. |
| field_custody | issue line FK unique, assignee/team, batch/item, issued, delivered, returned/discrepancy quantities; conservation check. |
| deliveries / delivery_lines | household/area, incident/assignment optional, org/actor, status, operation ID unique; lines need/custody/item/unit, positive delivered qty, correction reference. |
| transfers / transfer_lines | source/destination warehouses (distinct), participating orgs, status, operation ID; lines batch/item, requested/approved/dispatched/received/returned/lost quantities with checks. |
| idempotency_records | actor/scope + route + key unique, normalized request hash, outcome resource, expiry; actor-safe replay. |
| audit_logs | actor/scope, action, resource id, time, safe metadata, correlation id; append-only, no sensitive payload. |

Indexes: mesh event ID/request+revision/expiry; incident scope+status+priority+received_at; assignments assignee+status; household area/normalized search; needs subject+status; stock warehouse/item/expiry; movement operation/batch; outbox request/expiry; audit actor/time. Use partial unique indexes where active-only uniqueness matters. Enforce incident owner invariance; use scoped FKs or validated cross-entity service checks for warehouse/organization and role boundaries. Separate server event revisions from victim revisions. A pending event must not require an already existing incident FK; use original request ID until applied. Define data deletion/retention policy explicitly; mesh relay expiry, event/tombstone retention and backend case retention are distinct. Keep only minimal records required for demo and dedup; do not delete active clinical or operational cases merely on mesh expiry. Admin-controlled synthetic demo reset, not a public API.

```mermaid
erDiagram
  ORGANIZATION ||--o{ MEMBERSHIP : has
  USER ||--o{ MEMBERSHIP : joins
  ORGANIZATION ||--o{ WAREHOUSE : owns
  WAREHOUSE ||--o{ STOCK_BATCH : contains
  ITEM ||--o{ STOCK_BATCH : describes
  STOCK_BATCH ||--o{ STOCK_MOVEMENT : records
  USER ||--o| VOLUNTEER_PROFILE : has
  VOLUNTEER_PROFILE ||--o{ ASSIGNMENT : receives
  ORGANIZATION o|--o{ INCIDENT : handles
  INCIDENT ||--o{ ASSIGNMENT : has
  INCIDENT o|--o{ MESH_EVENT : projects
  INCIDENT ||--o{ INCIDENT_HISTORY : records
  HOUSEHOLD o|--o{ INCIDENT : linked
  HOUSEHOLD o|--o{ NEED : has
  AFFECTED_AREA o|--o{ NEED : has
  NEED ||--o{ DELIVERY_LINE : fulfilled_by
  DELIVERY ||--|{ DELIVERY_LINE : contains
  STOCK_BATCH ||--o{ RESERVATION_LINE : reserves
  TRANSFER ||--|{ TRANSFER_LINE : contains
```

Diagram omits supporting tables and optional team assignments for readability; actual constraints above govern. `HOUSEHOLD XOR AFFECTED_AREA` for needs is mandatory, and staged mesh events can exist without incident.

## 11. Web API surface

All staff operations authenticated and server-authorized per §3. Routes below are logical contracts, adapt existing routes and publish exact OpenAPI. List responses use bounded page size (default 25, max 100), stable order, cursor/page metadata and filters. Mutations validate input, use `expected_version` or If-Match for concurrency, and require Idempotency-Key for retryable creates/actions affecting stock, delivery or assignment. Replays scoped to caller and route, body hash match, never bypass current authorization. Common safe error object `{code,message,field_errors,correlation_id}`; 401 unauthenticated, 403 forbidden, 404 for inaccessible resources if needed, 409 stale version/invalid transition or idempotency conflict, 422 invalid fields, 429 throttled, 503 temporarily unavailable. No raw PII in logs or error traces.

| Module | Routes/actions | Rules |
|---|---|---|
| Auth | POST `/auth/register`, `/auth/login`, `/auth/refresh`, `/auth/logout`; GET `/auth/me` | Password hashing, pending roles, rate limits, revocable sessions. |
| Organizations | GET/POST `/organizations`; GET/PATCH `/organizations/{id}`; POST `/{id}/approve`, `/{id}/suspend`; memberships and teams subroutes | Admin approval, scoped coordinator edits. |
| Volunteers | GET `/volunteers`; GET/PATCH `/volunteers/{id}`; POST `/{id}/skills`, `/{id}/skills/{skill}/verify`, `/{id}/availability` | Profile owner/authorized coordinator, verification separately restricted. |
| Incidents | GET `/incidents`, `/incidents/{id}`, `/{id}/history`; POST `/{id}/triage`, `/{id}/assign`, `/{id}/link-household`, `/{id}/share`, `/{id}/reassess`, `/{id}/resolve`, `/{id}/confirm-cancellation`, `/{id}/reopen` | Valid transitions, scopes, audit, outbox; no staff editing signed victim bytes. |
| Assignments | GET `/assignments`, `/assignments/{id}`; POST `/{id}/accept`, `/{id}/decline`, `/{id}/start`, `/{id}/complete`, `/{id}/release` | Assigned actor/coordinator; reason and version. |
| Households | GET/POST `/households`; GET/PATCH `/households/{id}`; POST `/{id}/qr/rotate`, `/households/qr/lookup`, `/{id}/merge`, `/{id}/share`; GET `/{id}/aid-history` | Scoped access; opaque QR token in body; merge audit. |
| Areas/needs | GET/POST `/areas`, `/needs`; GET/PATCH `/needs/{id}`; POST `/{id}/verify`, `/{id}/link-source`, `/{id}/cancel` | Exactly one subject, unit validation, fulfilment from posted deliveries only. |
| Warehouse/catalogue | GET/POST `/warehouses`, `/items`; GET/PATCH `/{id}` under corresponding collection; GET `/warehouses/{id}/stock`, `/warehouses/{id}/movements`; POST `/stock/receive`, `/stock/adjust`, `/stock/quarantine` | Own warehouse, ledger, reason, transaction. |
| Reservations | GET/POST `/reservations`; POST `/{id}/approve`, `/{id}/release`, `/{id}/issue` | Check need/transfer scope, stock and expiry; immutable issue. |
| Deliveries | GET/POST `/deliveries`; GET `/{id}`; POST `/{id}/confirm`, `/{id}/correct`, `/{id}/return` | Actual quantity, custody, actor, idempotent transaction. |
| Transfers | GET/POST `/transfers`; GET `/{id}`; POST `/{id}/approve`, `/{id}/reserve`, `/{id}/dispatch`, `/{id}/receive`, `/{id}/cancel`, `/{id}/reconcile` | Two-party permissions and conservation. |
| Dashboard | GET `/dashboard/summary`, `/dashboard/incidents`, `/dashboard/needs`, `/dashboard/inventory`, `/dashboard/volunteers` | Authorized aggregates, filters/time window, no duplicate counts. |
| Audit | GET `/audit` | Explicit privileged scope, redacted, paginated. |

Example triage body: `{"expected_version":3,"assessed_priority":"HIGH","reason":"Field review","required_skills":["FIRST_AID"]}`. Example assignment: `{"expected_version":4,"volunteer_id":"<uuid>","organization_id":"<uuid>","reason":"Available verified skill"}`. Example delivery confirmation: `{"expected_version":1,"lines":[{"custody_id":"<uuid>","need_id":"<uuid>","quantity":"4","unit":"L"}],"occurred_at":"<ISO8601>"}`. Validate decimal quantities, enum values, IDs, string sizes and timestamps server-side. Every write must produce the corresponding persisted state and audit evidence; no button that only changes local frontend state. Publish actual response schemas, permission matrix, idempotency behavior and examples in OpenAPI/README.

## 12. Dashboard and statistics UX

| Screen | What users can do |
|---|---|
| Login/signup | Sign in, see pending membership, sign out; demo credentials for every supported online role. |
| Overview | Incoming SOS count, urgent/open cases, unmet needs, available stock/alerts, volunteers by availability; scope/time filters. |
| Relief inbox | Search/filter, map/list, detail, triage, assign, status history, cancellation warning; no fake live location. |
| Associations | View own profile/teams, membership approval, scoped directory; admin approval/suspension; manual case handoff. |
| Volunteers | Skills and verification, availability, assignments, accept/decline/start/complete, reasoned filters. |
| Beneficiaries | Register/lookup QR or ID, review duplicates, aid history, linked incidents, needs, access scope. |
| Needs | Per household/area, requested/delivered/remaining, priority, source and review. |
| Inventory | Warehouse selector, item/batch/unit, on-hand/reserved/available, expiry, receipts/adjustments and movement history. |
| Distribution | Reserve, issue, record partial delivery, confirm, correct/return, remaining need. |
| Transfers | Requests, approvals, dispatch, partial receipt and discrepancies for both parties. |
| Administration | Users/roles/organization approval, configuration and audit, no uncontrolled access to personal details. |

Statistics must come from actual authorized database records, not static demo charts. Define denominators and time windows. Distinct request IDs count incidents, distinct canonical household IDs count households, posted delivery lines count delivered quantity per item/unit, verified households without posted delivery count unreached; don't add area aggregate and household breakdowns as if independent. Report unverified incoming reports separately. Count active available volunteers based on availability and assignments; stale location flagged. Stock totals group compatible units and separate in-transit/quarantine/expiry. Useful metrics: incoming cases, time from server receipt to triage/assignment, reported-to-received delay with clock caveat, remaining need, household coverage, duplicate event uploads suppressed, stock expiry risk and transfer discrepancies. Never claim actual lives saved from synthetic demo. Show data timestamp and last refresh, loading/empty/error/offline states, stale data warnings. Refresh inbox via polling; optional notifications inside dashboard for new urgent SOS and cancellation. No required cloud messaging. Arabic RTL mandatory and tested, English optional existing language, simple labels, keyboard support, contrast and status not color-only. Keep critical actions explicit and confirm irreversible operations. Responsive layout with list fallback when map unavailable.

### 12.1 Mandatory shared UI/UX system (UX-01)

**Codex MUST treat this as a functional requirement.** The mobile application and the web application are two interfaces for one Connected Relief product. Unification means the same identity, visual grammar, vocabulary and state semantics, not identical layouts or a desktop dashboard squeezed onto a phone. Prioritize usability under stress over visual novelty. Preserve working flows and adapt the existing design rather than creating unrelated new themes.

- M0: audit both existing interfaces and document the current palette, typography, icon set, logo, navigation patterns, reusable components, terminology and inconsistencies. Choose the best existing coherent identity as the baseline; if none exists, propose one minimal, neutral design with a restrained emergency accent. Do not invent a new logo or use another organization's identity without approval. Record design decisions in `docs/design-system.md`.
- Maintain one canonical design-token file (e.g. `design/tokens.json` or the existing equivalent) for semantic colors (surface, text, border, primary, danger, warning, success, info), typography roles, spacing, corner radii, elevation and control sizes. Map to the Android theme and web CSS variables/theme; use generation or a small automated parity check so tokens do not drift. Keep platform-specific fonts and accessibility scaling where appropriate; bundle necessary assets locally.
- Use consistent button hierarchy, labels, icon semantics, form validation, cards, dialogs, status indicators, loading, empty and error states. Reuse components in each platform, not inline per-screen styling. Same action = same label and semantic emphasis; same state = same label/icon/color meaning. Icons accompany text for unfamiliar or high-risk actions.
- Reserve danger styling for emergency/destructive actions, warnings for delay/cancellation review, and success for verified/completed outcomes. Never convey severity, connectivity, delivery or cancellation by color alone. Keep visual severity distinct from transport, operational and cancellation state. Avoid decorative motion, gratuitous gradients, excessive cards, distracting animations and information overload. No decorative feature may block the SOS path.
- Use shared stable domain state IDs and a documented localization glossary (Arabic and any already supported language). Map role-appropriate text to the same underlying state; do not expose cryptographic or network jargon to civilians. Do not conflate a relay receipt with destination delivery, assignment with a responder having started, or expiry with resolution.

| Underlying state | Civilian-facing meaning (example English copy) | Staff view / meaning |
|---|---|---|
| Locally saved | Request saved on your phone | Not visible until backend receives it |
| Relay receipt | Shared with a nearby device; not yet confirmed | Not evidence of backend receipt |
| Backend receipt / RECEIVED | Received by the relief platform | Received; needs triage |
| TRIAGED | Request reviewed | Priority assessed |
| ASSIGNED / ACCEPTED | Team assigned / assignment accepted | Distinct assignment stages |
| IN_PROGRESS | Response underway (last verified update) | Intervention in progress |
| RESOLVED | Request marked resolved | Outcome recorded |
| CANCEL_REQUESTED | Cancellation requested; not yet confirmed | Cancellation requires review |
| CANCEL_CONFIRMED | Cancellation confirmed | Authorized closure |
| Forwarding expired | Delivery window expired; response not confirmed if no receipt | Expiry flag, not a closure status |

### 12.2 Mobile UI — optimized for an affected person (UX-02)

- Home: put **Send SOS** and **Request aid** in prominent, clearly distinguishable locations, with easy access to **My requests** and mesh participation/connectivity. Do not gate these actions behind registration, onboarding tutorials, dashboard menus or online assets. Mesh permissions are explained in plain language with recovery steps; denial must not prevent local request creation and persistence.
- Normal SOS flow from ready home: open SOS, choose essential condition/need (and severity if needed), submit. Aim for no more than three primary actions after required OS setup, excluding optional editing; do not block sending on optional text, a map, account, network availability or a GPS fix. If location is unavailable, allow an optional landmark/manual location and visibly mark accuracy or unknown location. Let the user review essential inputs without a redundant confirmation dialog; prevent double-submission and immediately show whether persistence succeeded.
- My requests: multiple independent requests with last verified status and time, delay/expiry explanations and clear update/cancel actions. Explain what a cancellation can and cannot do, ask for confirmation, show pending until verified, and preserve history. Never use a success animation or wording that implies rescue from a local or relay acknowledgement. Provide a clear next action when no peers are available; retries remain automatic according to the mesh protocol, not a repeated SOS button.
- Relay mode: a simple participation control, permission/radio recovery and understandable indicators of local mesh activity versus backend reachability. Ordinary users must not see decrypted third-party requests. Avoid displaying private information on lock-screen notifications or in unnecessary UI previews.
- Keep technical details under an optional diagnostics screen. Essential flows work with no internet, without cloud fonts/maps/icons, after restart and on modest Android hardware. Use native interaction patterns, screen reader labels and scalable text. Preserve drafts through navigation, permission prompts and recoverable failures.

### 12.3 Web UI — optimized for humanitarian operators (UX-03)

- Use the same branding and state semantics, with role-scoped, task-oriented navigation: overview, incoming requests, assignments, beneficiaries/needs, inventory, distributions, transfers and administration as permitted. Collapse/ adapt navigation at narrow widths. Do not expose unauthorized menu actions as a substitute for backend permission checks.
- Make urgent, untriaged and cancellation-pending requests easy to find in a prioritized inbox. Show a useful list when maps are unavailable, with consistent filters, readable time/age and clear distinction between reported and assessed severity. A case detail has one prominent valid next action (triage, assign, accept, progress or close depending on role/state); do not let secondary charts obscure the workflow.
- Association, volunteer, household, warehouse and transfer screens use a consistent searchable list → detail → action pattern. For stock, distinguish on-hand, reserved and available quantities; for needs, distinguish requested, delivered and remaining with units. Show effects before destructive or irreversible stock, transfer, cancellation or closure operations. Disable duplicate submissions while pending; recover safely from conflicts and refresh stale data rather than silently overwriting it.
- Use actual database-derived data, explicit timestamps, helpful empty states, concise inline validation and understandable retry controls. Preserve filters and context during refresh. Never show fake live activity, fake success or mock charts in a working integration; synthetic demo data must be labeled. Responsive layouts should support both desktop and a phone-width browser without losing essential operations.

### 12.4 Accessibility and field-friendly constraints (UX-04)

These are proposed project acceptance targets, not claims about measured conformance or rules imposed verbatim by the organizers. Arabic RTL is mandatory in the challenge (p. 5); its evaluation table (p. 8) emphasizes a simple experience usable on a weak phone, and pp. 7–9 emphasize thoughtful UI under pressure.

- Arabic RTL applies to all current-phase user-facing screens, dialogs, errors, navigation and labels, including first offline launch. Use locale-aware dates, times, number formatting and layout direction; handle mixed Arabic/Latin IDs and quantities correctly. Mirror directional icons only when appropriate. Use shared translation resources/glossary, never hardcode user-facing English in components.
- Target contrast of at least 4.5:1 for ordinary text, 3:1 for large text and essential non-text controls; do not use color alone. Ensure mobile targets at least 48 × 48 dp and aim for 44 × 44 CSS px for primary web touch controls. Verify readability at large Android font settings and 200% browser zoom; essential content remains usable without clipping. Test keyboard tab order, visible focus, screen reader labels, error announcements and dialog focus restoration. Avoid unnecessary motion and respect reduced-motion settings.
- Test representative narrow mobile layouts (e.g. 360 dp), narrow browser layouts (e.g. 360 CSS px) and desktop (e.g. 1280 CSS px). Use accessible tables with an intentional responsive overflow or alternative list; no page-level horizontal scroll for essential controls. Do not rely on hover-only controls.
- No real affected-person data in screenshots or UI tests. Keep GPS accuracy, offline/online distinction, permissions, failed requests and stale data understandable. Avoid mandatory remote fonts, icons, external map keys or UI dependencies that make emergency use fail offline. Never compromise cryptography or role enforcement for UX convenience.

### 12.5 Continuous design review and definition of done

M0: record screen inventory, existing design audit, tokens and terminology; capture a baseline. M1–M5: build actual end-to-end user flows with the shared components; test success, empty, loading, error, authorization, accessibility and RTL states for each new or modified screen before proceeding. M6: perform cross-platform regression and usability walkthroughs, not the first UX review. Use existing test frameworks (Compose UI/instrumented tests where compatible; browser E2E and accessibility checks for web); snapshot or compare representative screens on both platforms. Document visual differences that are intentional due to device or role, not accidental inconsistencies.

Use synthetic data and ask an available teammate unfamiliar with a flow to attempt: send an offline SOS, distinguish saved/relayed/delivered, cancel a request, triage/assign an SOS, and record a partial delivery or transfer. Target normal SOS submission in 30 seconds after setup without coaching; record actual elapsed time, errors, misunderstandings and corrective actions. This is a proposed usability target, not a claim of validated field usability. If no independent tester/device is available, record NOT RUN and provide a separate developer walkthrough; do not fabricate feedback. Fix critical usability failures (inability to send, misleading status, unreadable or inaccessible controls, unauthorized exposure, accidental destructive actions) before accepting a milestone. Minor cosmetic issues may be tracked explicitly. Update `docs/design-system.md` and `docs/implementation-status.md` with token mappings, screenshots, commands, observed results and limitations. The product must be functional and understandable; attractive screenshots alone never pass acceptance.

## 13. Security, reliability and operational requirements

- Use secure password hashing (Argon2id or existing secure equivalent), short-lived revocable sessions/tokens, secure cookies HttpOnly/SameSite/Secure where applicable with CSRF protection, strict CORS for web origin, TLS, input validation, parameterized SQL/ORM, output encoding and role checks. No access token in URL or logs. Mobile secure storage for private keys; backend secrets injected through protected environment/secret files, not committed. Separate dev/test/prod keys. Do not expose test status endpoints in normal deployment.
- Protect sensitive coordinates, condition and beneficiary records with least privilege, DB encryption at rest where available, application-level encryption for selected fields if threat model requires, encrypted backups and restricted logs. Access to authorized incident view logged with minimal metadata. Rate limit accountless ingestion per IP/device and global budget, cap payload and CBOR nesting, batch counts, query fan-out and storage; allow fair emergency traffic. Signed identities can be generated repeatedly; quotas mitigate but do not eliminate spam. Do not pretend cryptographic authenticity establishes emergency truth.
- All operational writes use transactions, unique constraints, optimistic versions or row locks. Retries safe, outbox survives restarts, no duplicate deliveries/assignments/stock. Health and structured metrics: ingress accepted/duplicate/staged/rejected, processing latency, outbox lag, DB health, failed sync; no raw SOS content, owner keys or exact GPS in logs. Use correlation IDs. Audit actions append-only with controlled access. Backup/restore test; document retention and deletion policy. Prefer small bounded workers in same deployable app (or documented one worker process), safely claim jobs and retry; no new queue infrastructure required.
- Proposed demo targets, not measured promises: dashboard shows committed SOS within 10 seconds on stable local network/polling; API p95 under 1 second for simple reads with seeded data of 1000 incidents/100 households/10 associations and modest concurrent staff; bounded 32-event gateway batches; app remains responsive without internet. Measure environment and results. Network delay, background restrictions, compromised device, offline revocation and absent return path limit real delivery. No production safety claim until security review and field validation.
- Seed fictional associations, volunteers, households, stock, needs and sample incidents; no real affected person data (challenge p. 9). Label demo datasets. README provides dependencies, startup, migrations, seed/reset command, demo accounts per role (dev only), API URL config, trust provisioning, architecture, limitations, third-party libraries/AI tool disclosure. The organizers require a documented repository, short 4–5-page solution document and 3–5-minute video; this technical guide is separate, not the judges' capped document.

## 14. Development milestones and testing

| Milestone | Implement | Exit criterion |
|---|---|---|
| M0 Contract audit | Inspect existing mobile/web code, DB, SRS; record wire schema, routes, auth, key provisioning, migration plan, environment; audit both UIs and establish shared design tokens/glossary. | Baseline tests executed or blocker; exact integration mapping and design-system baseline in docs. |
| M1 Vertical ingest | Backend DB/migrations, event verification/decryption, idempotent ingest, minimal inbox + scoped staff login, gateway queue. | Real signed mobile-compatible fixture creates one visible case; duplicate retry safe. |
| M2 Round trip | Outbox, signed receipts/status, mobile update pull/mesh injection, triage/assignment/cancel. | Fake transport end-to-end and emulator where feasible; original victim verifies receipt and status. |
| M3 Operations | Organizations, memberships, teams, volunteers, role/skill verification, scoped assignments. | Cross-org access denied, assignment state and audit validated. |
| M4 Beneficiary/needs | Household/QR, duplicate review, case linkage, needs/shortfalls. | Household history and partial fulfilment tests pass. |
| M5 Stock/distribution | Warehouse batches/ledger/reservations/custody/delivery/transfers. | Concurrent stock, partial delivery, duplicate retry and transfer conservation tests pass. |
| M6 Dashboard/release | Aggregates, cross-platform UX/RTL/accessibility regression, demo seed, documentation, regression suite and real phones. | Complete integrated demonstration, usability walkthrough evidence and blockers recorded. |

**Mandatory gate for EVERY milestone M0–M6:** run relevant backend/mobile/web functional tests and UI tests for all affected flows, plus regression checks for previous milestones. Check shared tokens, Arabic RTL, status semantics, loading/error/empty states, access scopes and relevant accessibility/layout criteria; attach actual evidence. No milestone is accepted with unresolved critical UX, security or functionality failures. Report any NOT RUN tests explicitly as blockers or limitations; continue only independent work without claiming acceptance.

### 14.1 Automated acceptance tests (minimum)

Use real PostgreSQL integration tests for concurrency and constraints (SQLite substitute cannot prove PostgreSQL behavior); run migrations from clean DB and upgrade representative existing data. Use real crypto and cross-language fixtures, fake transport for deterministic multi-hop simulations, fake clock for expiry, API/client tests and browser E2E for role-specific workflows. Use synthetic fixtures and isolated test keys. No production private keys. Suggested tools pytest, existing Kotlin test framework, frontend test runner and Playwright (if compatible). Every test has stable ID, expected assertions and evidence.

| Test | Scenario | Expected |
|---|---|---|
| T01 | First offline launch without account | Local key and request; no backend requirement. |
| T02 | A→B→C gateway with interrupted link/restart | Stored bytes survive; same ID reaches backend; source offline. |
| T03 | Kotlin event decrypted by backend and Python status verified by Kotlin | Byte-compatible encryption/signing; relay cannot decrypt. |
| T04 | Same event uploaded by 2 gateways concurrently | 1 event, 1 incident, same receipt; no duplicate need. |
| T05 | Same event ID different bytes | Conflict, no mutation. |
| T06 | Invalid signature, modified header/ciphertext, unaddressed event | Rejected or documented not-addressed; no valid delivery receipt. |
| T07 | Server commits then HTTP response lost | Retry returns existing outcome; no duplicate. |
| T08 | DB down or commit fails | No destination receipt; persistent retry. |
| T09 | Batch mixed valid/invalid | Independent outcomes; valid events retained. |
| T10 | UPDATE before CREATE | Staged, applied after matching owner/valid revision; no false delivery. |
| T11 | CANCEL before CREATE; forged foreign-owner cancel | Legitimate tombstone suppresses; foreign owner cannot suppress. |
| T12 | Cancellation during active response | Warning, authorized reassessment/confirmation; issued/delivered history retained. |
| T13 | Long delay, expiry, bad clock, stale revisions | Flag delay; no false resolution or overwrite; documented expiry behavior. |
| T14 | Signed status returns via different relay/gateway | Original owner verifies; unrelated owner cannot decrypt private update. |
| T15 | Forged/replayed status; old signing key rotation | Invalid rejected, stale ignored; legitimate in-flight key policy tested. |
| T16 | Poll query changes / same update fetched by several gateways | Cursor bound to scope; no global consumption; no plaintext leak. |
| T17 | Accountless gateway attempts staff endpoint | Denied. |
| T18 | Pending/suspended account, cross-org ID guessing | Server denies; no protected data. |
| T19 | Volunteer verifies own medical skill | Denied; coordinator verifies with audit. |
| T20 | Two coordinators assign same case concurrently | One active lead, other conflict; consistent outbox. |
| T21 | Volunteer decline/accept/start/complete | Valid transitions only; signed backend progress. |
| T22 | QR scan with wrong scope/rotated token | Denied; valid scoped scan returns canonical record. |
| T23 | Multiple SOS linked to household and duplicate review | No automatic merge or double fulfilment; history preserved. |
| T24 | Need 10 L; deliver 4 L then 6 L | Remaining 6 then 0; partial then fulfilled; quantities correct. |
| T25 | Two reservations of 7 each against 10 | Only feasible quantities approved; never negative. |
| T26 | Expired/quarantined batch | Cannot reserve/issue as usable; alert visible. |
| T27 | Reserve 10, issue 8, deliver 4, release 2, return remaining 4 | Ledger/custody/need consistent; no double decrement. |
| T28 | Delivery confirmation retried or request hash changed | Same operation returns once; conflicting reuse rejected. |
| T29 | Transfer dispatch 10, receive 6 then 4 | Source reduced once; destination +6 then +4; transit 4 then 0. |
| T30 | Transfer discrepancy and cancellation before dispatch | Conservation, documented loss/return; reservation release correct. |
| T31 | Statistics with duplicates/merged households and mixed units | Distinct canonical counts; unit-specific totals; scoped figures. |
| T32 | Arabic RTL, phone-width dashboard, map unavailable | Essential controls usable and list fallback. |
| T33 | Oversized packet, injection, rate-limit, expired session | Safe errors, no unauthorized data or crash. |
| T34 | Outbox worker crashes after signing or before response | Durable retry; no duplicate semantic status. |
| T35 | Backend and mobile restart / reconnect | Persisted queues and state recover. |
| T36 | Direct online victim and anonymous gateway | Same ingest path; no special registration. |
| T37 | Backup restore and migration upgrade | Data constraints intact; no loss of existing valid data. |
| T38 | Cross-platform tokens and status glossary | Canonical tokens mapped in both apps; no contradictory label/icon/severity meaning; representative screenshots reviewed. |
| T39 | First offline mobile launch, permission denied, GPS unavailable | No account/internet required; SOS saves with unknown/optional manual location; recovery explained. |
| T40 | Mobile SOS quick flow, duplicate tap and restart | Essential normal flow at most three primary actions; one persisted request, clear status, draft recovery. |
| T41 | Relay-only, delayed, expired, forged/stale updates and pending cancel | No false delivery/rescue or cancellation confirmation; last verified status/time and next action clear. |
| T42 | Arabic RTL across mobile and web, mixed direction, zoom and large font | All essential labels/controls readable and operable; no clipping or incorrect layout direction. |
| T43 | Accessibility review of critical flows | Contrast/targets meet project targets; keyboard, focus, screen reader labels and non-color indicators verified by appropriate checks. |
| T44 | Narrow web/mobile and desktop layouts; map absent | No essential action lost; responsive list fallback, consistent navigation and controls. |
| T45 | Role-specific workflows, loading/empty/error/conflict states, duplicate submits | Authorized actions understandable; no fake success, no sensitive data exposure; retries safe. |

Manual usability gate U01 (separate from automated tests): conduct the independent walkthrough in §12.5; record real results, fix critical failures, and explicitly mark unperformed device or user tests NOT RUN.

### 14.2 Physical-device demonstration (not replaceable by automation)

Use three Android phones A (victim), B (relay), C (gateway); installed compatible app; synthetic keys/dataset. Verify A and B have no internet, local radios enabled. Ensure no direct A–C contact (sequential encounters or isolation; inspect logs). On A create urgent SOS and a separate aid request. B receives and durably stores; disconnect A/B; restart B, move B to C. C initially offline receives, then enables backend connectivity (local laptop Wi-Fi or deployed HTTPS endpoint). Backend receives original bytes, authorized dashboard shows one case per request, exact original location/priority, no duplicate. Re-upload identical event from C; counts unchanged. Coordinator triages, assigns qualified volunteer; volunteer accepts and starts. C or another eligible gateway polls signed status and carries it through B to A (A still offline), verify receipt and operational status. Test cancellation from A after original upload and safe coordinator handling. Demo inventory: two associations, stock receipt, reserve and partial delivery, remaining need, manual transfer. Measure timestamps, record sanitized event IDs/hop observations and video; do not claim physical test passed until performed. Local test endpoint may use isolated test TLS/trust config; never disable TLS verification globally. Without phones, report physical test pending and demonstrate real backend + deterministic fake transport as separate evidence.

## 15. Definition of done and final instruction

Codex must deliver functioning migrations and services, integrated mobile gateway and web views, a unified accessible cross-platform design system and documented UI/UX acceptance evidence (§12.1–12.5, T38–T45, U01), exact OpenAPI and mesh interoperability docs, role test accounts, synthetic seed data, architecture diagrams, reproducible commands, tests and evidence. For each requirement, document PASS/FAIL/NOT RUN with actual commands and remaining blockers. Do not claim completion based on scaffolding, mocked charts or unexecuted tests. Do not implement the chatbot, LLM service, automatic resource allocation or optimization in this phase. Preserve extensibility through service interfaces and clean data model, not premature abstraction.

Start with M0 and M1 immediately. The first milestone is **one real signed encrypted SOS sent from the mobile protocol, uploaded through an accountless gateway, durably decrypted/verified once by the backend, visible on the authorized dashboard, followed by a signed return receipt verified by the original victim**. Then build management features on the same authoritative database and domain services. If dependencies or source contracts are missing, record the blocker, continue independent tasks with explicit fixtures, and never fabricate an integration result.

### References for implementation

- DevFest 26 Algiers, *Technology in the Service of Humanitarian Relief and Crisis Management — Connected Relief*, challenge supplied by team, pp. 3–9.
- Existing repository `Connected_Relief_SRS.md`, offline mesh README and dashboard README: Codex must inspect actual files; exact content not directly recovered for this guide.
- Existing protocol reference standards: HPKE RFC 9180, Ed25519 RFC 8032, CBOR RFC 8949. These specify primitives/encoding, not our application wire contract.
