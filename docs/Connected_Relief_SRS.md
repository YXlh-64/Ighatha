# Connected Relief — Software Requirements Specification

**Version:** 1.1 • Hackathon MVP • Implementation input for Codex

## 0. Instructions to the implementation agent

Implement a working integrated product, not a UI mockup. This document is the proposed implementation baseline. The original DevFest challenge remains authoritative; the stack, thresholds and detailed workflows below are design decisions, not organizer mandates. Prioritize the offline vertical slice first, then the online coordination features. Inspect the repository before changing it; preserve compatible existing work. Do not overwrite unrelated files. Keep a task checklist in `docs/implementation-status.md`, update it after each milestone, and record actual test results and known limitations. Never claim physical-device tests passed unless performed on physical devices. Use only synthetic beneficiary data. No hardcoded private keys, production secrets, default production passwords or fabricated integrations. Disclose dependencies and AI assistance. Implement core code during the hackathon. Keep the design simple; do not add ML, blockchain, microservices or predictive routing.

Priority convention: **P0** = indispensable integrated vertical slice; **P1** = complete coordination MVP after P0 works; **P2** = optional enhancements only after tests pass. SHALL means required within the indicated priority. All timestamps are UTC; UI may render local time. All IDs are random UUIDs unless specified. Requirements are testable; do not substitute screenshots for working behavior.

## 1. Purpose and scope

Connected Relief helps affected populations request assistance without internet or cellular service, and helps associations coordinate delivery without duplication, exclusion or waste. Two components form one system:

- Android application: offline SOS/aid requests, encrypted opportunistic relay network, status tracking, authorized offline responder inbox, gateway sync.
- Online web platform: request triage, beneficiary and needs records, stock, volunteers, task assignment, delivery records, statistics and cross-association coordination.

Original challenge mapping: pp. 3–4 coordination and statistics; pp. 4–5 phone-to-phone, store-and-forward, location, priority and security; p. 5 authentication, RBAC, coherent data model, Arabic RTL, low-end phones; pp. 6–7 deliverables and Algeria pilot; pp. 8–9 evaluation, integration, privacy and authenticity. QR, inventory, skill matching and three-device demonstration are suggested features adopted in this specification, not universally mandatory features of the challenge.

Out of scope: real emergency-service dispatch integration, guaranteed delivery, universal phone compatibility, satellite/LoRa hardware, public victim maps, medical diagnosis, payments, tracking civilian movements, production accreditation and automatic rescue decisions. The demo must explicitly indicate that it is not a live emergency service.

## 2. Architecture and implementation stack

Proposed defaults if the repository does not already contain a compatible stack:

| Component | Technology |
|---|---|
| Android | Kotlin, Jetpack Compose, coroutines/Flow, Room, Android Keystore, minSdk 26; target current supported SDK and pin versions |
| P2P | Google Nearby Connections, `P2P_CLUSTER`, byte payloads |
| Crypto | Tink or audited interoperable libraries; Ed25519, AES-256-GCM, HPKE X25519/HKDF-SHA256/AES-256-GCM |
| Backend | Python FastAPI, SQLAlchemy, Alembic, PostgreSQL, Pydantic |
| Web | React + TypeScript + Vite, i18n, accessible responsive UI |
| Deployment | Docker Compose for API, DB and web; HTTPS in deployed environments |
| Testing | Android JVM/instrumented tests, pytest, web unit and end-to-end tests |

Choose the smallest compatible library versions; record versions and setup commands. Do not make the core protocol depend on Nearby-specific types. Native BLE is a future alternative, not required for the MVP.

```mermaid
flowchart LR
  V[Victim Android] <-->|Nearby| R[Untrusted relay Android]
  R <-->|Nearby later| G[Gateway Android]
  R <-->|Nearby| F[Authorized responder Android]
  G <-->|HTTPS ciphertext and receipts| B[API]
  F <-->|HTTPS when connected| B
  B <--> D[(PostgreSQL)]
  W[Coordination web] <-->|HTTPS authenticated| B
```

Each phone has its own persistent database. No central server is needed for discovery, local initialization, request creation, routing or receipt verification. Backend is required for online coordination, not for a pre-provisioned offline responder to read an addressed request. Gateways are any participating devices with actual API connectivity, not necessarily special hardware. Replies may take a different path.

Repository layout: `mobile/`, `backend/`, `web/`, `protocol/` (wire specification and golden fixtures), `docs/`, `docker-compose.yml`, `.env.example`, `README.md`. Keep transport, codec, cryptography, storage, routing, sync and UI modules separate. Use adapters/fakes for unit tests; production path must use actual Nearby API.

## 3. Actors and permissions

| Actor | Rights |
|---|---|
| Civilian/beneficiary (offline identity) | Create, update, cancel own requests; read own verified statuses; opt into relaying; no account required |
| Anonymous relay/gateway | Exchange bounded encrypted packets and public receipts; upload/download scoped mesh events; no humanitarian plaintext, dashboard or privileged actions |
| Volunteer (online account) | Maintain profile/skills/availability, see own assignments and minimum assigned beneficiary details, accept/decline, report progress |
| Verified field responder | Volunteer rights plus offline decryption only for explicitly addressed packets and signed scoped response events; may act locally |
| Association coordinator | Manage organization members, stocks, beneficiaries/needs in scope, triage accessible requests, assign and monitor tasks, coordinate transfers |
| Platform administrator | Approve organizations and privileged roles, configure trust directory, audit and monitor platform; no automatic unlimited plaintext export |

Civil Protection is represented as a verified organization/responder role in the mock system, not a real government integration. Field team members are volunteers/responders with appropriate permissions; association is an organization, not a shared login. Backend SHALL enforce organization and object-level access checks on every protected endpoint; UI hiding is not authorization. Cross-organization coordination exposes aggregate needs and stock offers by default; identifiable records require explicit authorized scope. No automatic elevation from a claimed skill or self-generated key. Separate account role from device capabilities; a gateway can be an anonymous civilian.

## 4. Offline mobile functional requirements (P0)

### MOB-01 First launch and permissions

App launches without internet, creates local cryptographic keys once, initializes Room, and loads bundled/persisted signed trust directory. No signup, remote config, mandatory internet check or remote map tiles for civilian operation. Offer Arabic RTL and English (French optional). Explain relay consent and battery impact; enable relay service explicitly from foreground. Request only transport permissions appropriate to OS version, notifications where applicable, and location only when creating/updating a location-dependent request. If denied, explain recovery and permit manual location. Detect absent Google Play services/radios/unsupported permissions and show actionable status without crashing. Keep local drafting available.

### MOB-02 SOS and aid request creation

Home: large SOS button, Request Aid, My Requests, Mesh Status, Settings. SOS form: condition (injured/trapped/other), severity (critical/high/normal; default high for SOS), number affected (1–999), needs (rescue/medical/water/food/shelter/other), optional short description (max 240 UTF-8 bytes), location (latitude/longitude, accuracy metres and fix time, or manual landmark/location unknown). Aid form shares fields but uses type AID and normal default. Do not require real name, phone number, online account or GPS fix. Validate coordinate bounds and timestamps; display last known location as such, not as current. GNSS may be slow indoors; allow manual location and later update. A deliberate confirmation prevents accidental SOS; no mandatory long forms. Generate ID and persist encrypted packet and local UI metadata atomically before showing success. Start forwarding immediately if enabled. If storage fails show failure, never 'sent'.

### MOB-03 Multiple incidents and edits

Each independent incident has a request ID. Each event has a separate event ID. Debounce repeated submission (2 seconds initial), disable button during commit; offer Update Existing or New Incident when another request is active. Do not limit lifetime number of genuine SOSs. Retries retain identical bytes and event ID. Updates use same request ID, original signing key, increment source revision atomically and include full current snapshot. Never create a new incident on retry. Local queue reserve protects own requests; if genuinely full report inability to save, never silently drop. User can view history and each request separately.

### MOB-04 Cancel

Confirmation explains that cancellation is a request, not proof rescue has stopped. Create signed CANCEL with higher source revision and same owner identity, persist before updating UI. Stop local forwarding of old CREATE/UPDATE; distribute CANCEL with high priority. Retain tombstone even if CANCEL arrives before CREATE. CANCEL is terminal for that ID; new incident requires new ID. If already dispatched, responder must reassess and explicitly acknowledge cancellation; UI shows cancellation pending until signed authority confirmation. Never silently close a dispatched mission. Cancellation cannot erase data already decrypted by recipients.

### MOB-05 Delay, expiry and isolation

Default 24h incident-event lifetime; configurable. After 5 min without verified destination receipt show 'No confirmed delivery yet' and elapsed time; warn that rescue is not guaranteed and other safe means of contacting responders may be needed. Keep trying until expiry, regardless of whether only one isolated relay holds a copy. Relay stores events on disk and resumes when another peer or internet appears; no route is required in advance. No peers: show waiting; disabled radio/service: show paused. Expiry stops new ordinary forwarding, does not mean safe/resolved or cancel dispatch. If still needed, offer a new linked incident after explicit confirmation (not automatic resubmission). Backend/responder flag expired packets that arrive in flight or via later sync for manual reassessment; do not automatically dispatch them. Source history retained locally until user deletes it under retention rules.

### MOB-06 Progress and receipts

Show separate transport, operational and cancellation dimensions, rather than a single overloaded status:

- Transport: SAVED_LOCAL, RELAY_REPORTED, DESTINATION_CONFIRMED; show age and last verified receipt. Relay ACK is untrusted reported storage, never rescue confirmation.
- Operational: UNKNOWN, RECEIVED, TRIAGED, ASSIGNED, ACCEPTED, IN_PROGRESS, RESOLVED. Backend or authorized scoped responder signs permitted status. RESOLVED requires recorded outcome.
- Cancellation: NONE, REQUESTED, CONFIRMED, REASSESSMENT_REQUIRED. Expiry shown separately as transmission expired.

Display verified status timestamp, last sync and stale warning. Status cannot be inferred from hop count or gateway claim. No real-time progress guarantee. A signed receipt references exact event digest/ID and revision; only stops retransmission of that event, not later edits. Private status details encrypted to source reply key. Display offline responder acceptance with provenance; backend remains authoritative for coordinated dispatch after reconciliation. Older receipts never overwrite newer operational versions; conflicting offline reports are shown as pending reconciliation rather than silently ordered by wall clock.

### MOB-07 Relay UI

Show active/paused relay service, current peer count, aggregate messages carried/forwarded, last sync and errors. No list of other victims, locations, names or conditions. Allow disable/pause and clear expired relay cache; protect own unsent requests. Ongoing foreground service notification, user-controlled stop. On restart restore queue; restart service only when OS permits and user enabled it. Do not promise operation after force-stop. Avoid tracking courier GPS.

### MOB-08 Offline responder

Provision responder keys and authority-signed credentials while online or through a secure demo provisioning process before outage. Inbox shows only decryptable requests within scope; sort urgency then age, highlight cancellation and stale location. Allow acknowledge/accept, start intervention, record outcome, acknowledge cancellation or request reassessment. Sign each action using responder key and persist outbox before showing success. Offline actions provisional until synced; warn about possible concurrent assignments. No offline responder access to full beneficiary database. Credential validity and key-recipient match required; if revocation information stale, flag and restrict privileges according to trust policy. No generic relay may open this screen with privileged data.

## 5. Nearby transport and mesh protocol (P0)

### NET-01 Transport

Service ID `dz.connectedrelief.mesh.v1`, strategy P2P_CLUSTER. Each enabled device advertises ephemeral random discovery ID and scans for same service. Only devices running compatible software with active radio and consent participate; no SIM/internet/account required. Nearby endpoint IDs are transient, not identities. Maintain per-peer states DISCOVERED/CONNECTING/CONNECTED/HANDSHAKING/SYNCING/DISCONNECTED. Resolve simultaneous initiation by comparing advertised random IDs (smaller initiates); still handle collisions and duplicates. Cap connections, time out handshakes (10s initial), retry with randomized exponential backoff (2s–60s). Handle callback races with serialized state and structured concurrency. Detect radio changes. Stop discovery/advertising and close connections when service stops. Do not assume SDK guarantees simultaneous links on every device.

Anonymous sessions may accept without manual token comparison ONLY for restricted ciphertext/receipt protocol; this is a deliberate MITM/DoS tradeoff contrary to full peer authentication recommendations. Treat channel as hostile. No privileged RPCs or plaintext on it. Privileged responder credentials and signed actions are validated independently. If privileged interactive session introduced, use library-provided authenticated handshake, not this anonymous channel. No permanent pairing/contact relationship required.

### NET-02 Wire format

Use deterministic CBOR (RFC 8949) and strict schema; binary bytes rather than base64 within CBOR. Document exact encoding and crypto library wire formats in `protocol/wire.md`; share golden cross-language fixtures. Frame header: version u8=1, type u8, length u16 big endian; body CBOR. One frame per Nearby BYTES payload. Reject mismatch, unknown version/type, duplicate map keys, unbounded lengths/nesting, noncanonical signed encoding and unsupported algorithms. Nearby limit 32 KiB; our frames max 4 KiB including header; event max 2 KiB. No files/media. If necessary reduce optional description or recipient directory size; never silently truncate critical data.

| Frame code | Name | Body |
|---|---|---|
| 1 | HELLO | version, ephemeral session ID, capabilities, max frame; no persistent personal ID |
| 2 | INVENTORY | page ID, <=32 event IDs/digests, priority, continuation flag |
| 3 | REQUEST | <=32 missing event IDs |
| 4 | DATA | event bytes, remaining hops, transfer ID |
| 5 | STORED_ACK | event ID, digest, transfer ID, accepted/duplicate outcome |
| 6 | ERROR | bounded error code, optional transfer ID; no stack traces |

All events (including signed receipts/status/cancellations) are transferred by DATA. HELLO capability claims are hints only. Frame rate and bytes bounded before expensive decoding. No arbitrary command execution, file reads or inbound privileged operations.

### NET-03 Event envelope

Immutable signed event fields: version, eventId (16 bytes), requestId (16 bytes), eventType CREATE/UPDATE/CANCEL/RECEIPT/STATUS, incidentType SOS/AID, owner signing public key (32 bytes for raw Ed25519), sourceRevision uint (CREATE=1), author signing key, createdAt epoch seconds, expiresAt, priority, maxHops, recipientKeyIds, nonce, wrappedKeys, ciphertext, optional public control metadata, optional authority credential reference, signature. For authority events include target event ID/digest and operational version/actor sequence. `requestId` is bound to the owner key in all local and server records; identity key conflicts rejected. To prevent a forged cancellation arriving first from squatting another ID, use composite identity `(ownerKeyFingerprint, requestId)` as the authoritative incident key everywhere, including foreign keys and tombstones. Event dedup uses event ID + signed content digest; conflicts quarantined/rejected. Owner key signs source events; authority key signs receipts/status. Signature input is domain-separated canonical encoding of immutable fields excluding signature; AAD and HPKE context bind canonical immutable header (exclude ciphertext, nonce, wraps, signature to avoid circularity). Define exact byte layout and algorithm identifiers before implementation. Mutable remaining hops, peer/session and transfer ID are outside origin signature, bounded by signed maxHops and local policy. No relay edits source content.

CREATE/UPDATE encrypted body: location type/coordinates/accuracy/fix timestamp/landmark, condition, needs, people affected, description, reply public encryption key. CANCEL public control fields identify owner/request/revision and cancellation, with no sensitive reason; if optional private reason, encrypt it. RECEIPT public signed fields identify exact acknowledged event/digest, destination class, author credential reference and safe status code; STATUS may contain encrypted additional details. Do not expose private medical data in routing metadata. Public IDs and priority may still reveal traffic patterns. Use per-request source signing and reply keys where practical; retain keys until request retention ends. Key rotation must not break ability to cancel own requests.

### NET-04 Routing and synchronization

Controlled flooding baseline, no Dijkstra/global topology or predictive routing. On connection exchange HELLO, then highest-priority inventory pages (32 items), request missing IDs, transmit DATA one at a time or bounded window, validate and durably commit, then ACK. Repeat bidirectionally and paginate fairly. Re-advertise newly stored events to current peers immediately and future peers upon contact. Handle short contacts by prioritizing cancellations/verified receipts and critical SOS; weighted scheduling prevents starvation. No need for simultaneous path; store, carry, forward. Each honest node forwards only unseen, nonexpired, nonsuperseded events with remaining hops >0, decrement per transfer; hop zero may be processed by destination or uploaded locally but not relayed further. Keep best remaining hop count for identical event when useful; cap at signed maximum, never extend expiry. Limit repeated transfer attempts by peer/session and event; use ACK or inventory evidence as hints, not proof. Do not delete original after relay ACK. Keep local source until expiry/supersession/verified destination delivery; stop normal replication of acknowledged event. Cancellation and receipt tombstones must survive deletion of ciphertext. Maintain latest source revision and terminal cancellation per owner/request; out-of-order full UPDATE can establish incident; stale CREATE suppressed. Same revision different digest is conflict, do not silently choose. Verified cancel dominates any later source update for same incident ID. A verified delivery receipt can arrive before original event: store marker and verify exact digest if event later arrives.

### NET-05 Reliability and resources

| Parameter | Initial configurable default |
|---|---|
| Concurrent connections | 3 |
| Max frame/event | 4096/2048 bytes |
| Inventory page | 32 |
| Relay storage | 8 MiB (separate source reserve) |
| Relay hops | 12 |
| Source event lifetime | 24h |
| Cancellation/receipt dissemination | at least 48h, covering superseded event expiry |
| Tombstone retention | >=48h after latest relevant expiry; backend longer per retention |
| Per-session admission | burst 8; 30 events/min |
| Global admission | 120 events/min; separate bounded source/control reserve |
| ACK timeout | 5s initial, retry same event with jitter/backoff |

These are initial tuning parameters, not measured optimal values. Add limits for raw bytes, connection attempts, malformed frames, queued requests, pending transfers and parsing depth. Do cheap size/schema/rate checks before signature verification; never ACK accepted until DB commit. On lost ACK, retry exact packet, receiver ACKs duplicate if digest matches. On disconnect discard partial frame (Nearby byte payload boundary); no unbounded reassembly. Evict expired/delivered relay data first, then lower priority oldest relay data with logged aggregate reason; never silently evict active own SOS. Preserve tombstones. Persist queue and pending retry state across restart. If clocks unreliable use monotonic elapsed time while running and bounded skew (5 min initial), cap local lifetime from first seen, never rely on peer clock for authorization; warn on clock anomaly. Malicious peers can reset mutable hop counts and create identities; quotas and redundancy mitigate, not eliminate abuse. Do not implement strict copy budget until baseline proven.

### NET-06 Background service

Android user-enabled foreground service with connectedDevice type and required runtime permissions by API level; legacy location requirements handled if applicable. Use scoped coroutines, cancellable callbacks and backoff. Active own SOS can trigger more frequent discovery; ordinary relay uses conservative duty cycle; low battery reduce scanning, keep queued data. No exact radio settings assumed from Nearby SDK. Use Android connectivity callbacks as hints and actual HTTPS health/ingestion success as evidence. Tests include screen locked, permissions revoked, force stop and restart, battery saver. Explicitly disclose Google Play services dependency and SDK usage analytics; no extra app telemetry by default.

## 6. Cryptography and trust requirements (P0)

### SEC-01 Key provisioning and storage

Generate per-request Ed25519 signing and X25519 reply encryption keys locally using a cryptographically secure RNG; persist before request creation. Keep private keys in app-private storage encrypted by a non-exportable Android Keystore wrapping key where hardware/API support permits. Disable Android cloud backup for keys and sensitive databases. Never log private keys, decrypted SOS contents or exact locations. Reinstall/data deletion can destroy ownership: explicitly warn that old incidents cannot then be cancelled or decrypted from that device. No account recovery for anonymous identities in MVP.

Provision a demo root signing public key and signed recipient directory in the APK; root private key remains outside APK/repository. Provide a setup script that generates demo keys locally and configures backend and designated responder devices; document installation. Directory contains version, validity, issuer, recipient key IDs, X25519 public keys, organization scope and responder signing credential references. Verify signature and monotonic version before replacement; persist last valid version. Backend encryption and receipt signing keys are separate. Each responder uses its own encryption/signing keys; never share a nationwide private key. In MVP encrypt to backend and up to two preselected responder recipients from the directory. Unknown responders cannot decrypt earlier packets; they may relay them. If directory is missing/invalid, save draft locally, explicitly report encryption unavailable, and never send plaintext. If directory is expired, use last valid backend encryption key only under configured grace policy and show warning; do not grant new privileged operations on stale credentials.

### SEC-02 Cryptographic contract

Use AES-256-GCM with independently generated 32-byte content key and 12-byte nonce for each encrypted event; 16-byte authentication tag. HPKE RFC 9180 base mode, suite DHKEM(X25519, HKDF-SHA256), HKDF-SHA256, AES-256-GCM; use library-managed encapsulation, no manual implementation. Wrap content key per recipient with header context and recipient key ID bound in HPKE info/AAD. Sign canonical event bytes using Ed25519. Use SHA-256 for event digest and key fingerprint. Distinct domain strings `CR-EVENT-v1`, `CR-PAYLOAD-v1`, `CR-WRAP-v1`, `CR-CHALLENGE-v1`, `CR-DIRECTORY-v1` prevent cross-protocol confusion. Canonical encoding is deterministic CBOR with integer map keys, no floats, no indefinite lengths, shortest integer encodings, sorted keys per RFC 8949 deterministic rules. Encode coordinates as integer microdegrees, accuracy in integer metres. Sign exact canonical bytes; reject noncanonical representations. Document field-number mapping and generate Android/Python interoperability tests before enabling mesh. Do not assume different libraries' proprietary HPKE output formats interoperate; use a documented RFC-compatible wire representation and test vectors.

### SEC-03 Authorization and receipts

Responder credential signed by root or delegated organization issuer contains credential ID, subject signing key, encryption key ID, organization ID, allowed incident scope/actions, issuance/expiry. Verify issuer, signature, validity, trust policy and revocation snapshot. A challenge-response proves live key possession when granting interactive privileges; bind nonce and both session identities. Signed offline events themselves prove signing-key possession. A recipient key match grants cryptographic ability to decrypt; scope checks govern legitimate UI and actions but cannot undo key compromise. Relay ACK is never authoritative. Verify authority receipts independently of the transport and bind them to owner fingerprint, request ID, target event ID/digest and source revision. Encrypt private response detail to the request reply key. Public receipt exposes only minimal control metadata. A responder may acknowledge receipt of its addressed request, but only backend can issue globally authoritative assignment/version and cancellation closure after reconciliation. Offline responder action is a signed provisional record. No automatic trust elevation based on advertising flags, a public key or a claimed job title.

### SEC-04 Abuse and limitations

Apply session/global byte and event quotas, connection backoff, bounded parser, signature verification, expiry, deduplication and storage admission. Rate limits must also protect gateway HTTP ingress; anonymous identity alone is not a reliable quota key. Do not implement mandatory proof of work or CAPTCHA for emergency creation. Treat severity and GPS as user-reported, not verified truth. A compromised relay can drop or duplicate ciphertext; redundant encounters mitigate but do not prevent denial of service or jamming. Metadata (timing, packet size, priority, key IDs) can reveal activity; no anonymity guarantee. Offline revocation and recipient-key rotation have unavoidable delays. Signed cancellation cannot retract already read data. Document these limitations in README and security notes.

## 7. Gateway synchronization and backend event processing (P0)

### GW-01 Upload

Any enabled mobile node can act as gateway, without account or ability to decrypt. Use actual HTTPS API success, not merely Wi-Fi association, as connectivity evidence. Connectivity changes and periodic backoff trigger uploads of pending events in bounded batches; prioritize cancellations and critical events. The server verifies event integrity and expiry, decrypts addressed CREATE/UPDATE, checks ownership and applies changes transactionally. Return a signed receipt only after durable commit. Upload retries reuse exact event bytes and IDs. Do not delete data on HTTP success without validating the signed receipt. Network failure, captive portal, 429 and 5xx trigger backoff; permanent schema/signature failure quarantines event with reason, without leaking details. Expired events arriving in flight are marked stale for human review, not automatically dispatched.

### GW-02 Return path

Gateways retain a bounded list of incident keys they carry or have uploaded. Query for newer signed public receipts and encrypted status events by those incident keys; use opaque cursors, limits and expiry. Endpoint returns only signed relay-safe events, never plaintext beneficiary details. The gateway inserts them into its local queue and advertises to peers. A source or relay may request updates from any connected gateway during inventory sync using bounded incident subscriptions; gateway may also fetch updates for incidents learned from peers. Requests do not need to follow original path. Direct online source uses the same signed update protocol. Do not claim live tracking. Avoid broad public incident enumeration; random incident identifiers are not treated as authorization for plaintext access.

### GW-03 Reconciliation

In one transaction insert event, lock incident aggregate, compare source revision, update state if permitted, record audit entry, enqueue receipt/status signing work with durable outbox. Return stable signed receipt for duplicate valid event. A receipt must reflect committed result (accepted, superseded, cancelled, stale or conflict), not falsely report receipt of a newer revision. Owner key + UUID identifies incident; event ID collision with different bytes is rejected. UPDATE can precede CREATE because it is a complete snapshot; CANCEL before CREATE creates terminal tombstone. Cancellation dominates all source events for that incident, but does not erase operational history or automatically stop dispatched teams. Backend assigns monotonically increasing operational version for authoritative status updates; offline responder events have per-actor sequence and event ID, are checked for credential/scope and merged only if legal, otherwise held for manual review. No last-write-wins based on device clock.

## 8. Online coordination platform (P0/P1)

### WEB-01 Authentication and organization management (P0)

Allow account signup for volunteers; association signup requests are pending until admin approves. Admin is provisioned by setup script; no self-granted admin role. Use Argon2id password hashing, short-lived access tokens or secure server sessions, logout/revocation, rate-limited login, server-side validation. If cookie sessions use HttpOnly/Secure/SameSite and CSRF protection; if bearer tokens use safe storage and avoid long-lived tokens in browser localStorage. Enforce organization membership, role and object scope on server. Organization coordinator may invite/disable members; verified skill/role approved by authorized coordinator, never self-approved. Account disabled/revoked blocks online access. Provide seeded synthetic test accounts for each role with documented local-only credentials.

### WEB-02 Emergency inbox and triage (P0)

Dashboard lists incident ID, type, declared severity, received/created time, age, current state, location accuracy/staleness, assigned team and remaining need. Filters: area, type, priority, age, status, organization, assigned/unassigned. Map shows authorized incidents only; list and coordinate/landmark view remain usable without map tiles. New arrivals visible via polling (5–15s configurable); manual refresh supported. Details show latest source snapshot, update/cancel history, delivery confirmations and operational audit. Coordinator confirms/adjusts triage severity with reason, flags duplicate/suspected false reports for review (never automatically discard based on similarity), assigns organization/team or authorized volunteer. Preserve original reported severity. Expired incidents shown separately as stale/unconfirmed; manually reassess before dispatch. Alert when new revision or cancellation affects assigned work.

### WEB-03 Assignments and response (P0)

Create task linked to incident and optionally beneficiary/need. Specify required skills, location, urgency, quantity/resources, assignee and deadline if relevant. Suggest candidates by verified required skill, availability, area/distance when explicitly provided, workload and stock fit; deterministic ranking, no ML, coordinator confirms. No continuous volunteer tracking. Volunteer sees only own tasks and minimum information needed. Accept/decline with reason, start, report outcome, request reassignment; coordinator may reassign or cancel with reason. Enforce legal state transitions and optimistic concurrency version. One active primary dispatch per incident for MVP; extra support tasks may be created explicitly after P0. Offline responder conflicts require reconciliation. On every meaningful incident status change create signed mesh status event and enqueue return delivery. Resolution requires outcome, timestamp and responsible actor; never infer completion from relay or GPS proximity.

### WEB-04 Unified beneficiary records (P1)

Coordinator/authorized field worker creates family record: random family ID, optional synthetic display name, household size, area, vulnerability categories, minimal contact if needed, created/updated time and owner organization. QR contains only opaque random family identifier, not medical or personal information; lookup requires authenticated authorization. Search by ID/QR and authorized fields. Maintain history of needs, deliveries and corrections. Potential duplicate families flagged by normalized permitted fields; authorized manual merge preserves both original IDs as aliases, history and audit. Never merge automatically. Anonymous SOS can remain standalone; coordinator links it to verified family record after assessment. No forced account/identity for requesting emergency help.

### WEB-05 Needs monitoring (P1)

Create needs by family or area, category, item/unit, requested quantity, urgency, assessment date, assessor and optional notes. Record fulfilled quantity from confirmed deliveries; remaining = max(requested - fulfilled, 0). Corrections explicit and audited; do not use negative quantities to bypass validation. Show unserved families, partially fulfilled needs, aging backlog and critical shortfalls. Permit repeated periodic needs with separate assessment periods. Avoid claiming that two reports of similar needs are duplicate deliveries without human confirmation.

### WEB-06 Inventory (P1)

Catalog items with unit/category; warehouse belongs to organization. Track lots with quantity, expiry date (nullable), received date, location and status. Stock movements append-only: receipt, reserve, release, distribute, transfer out/in, adjustment and discard with reason. Maintain available = on-hand - reserved; nonnegative balances enforced transactionally. Expired lots cannot be reserved/distributed. Suggest FEFO (first expiry first out) among usable lots; show near-expiry (7 days configurable), shortage (threshold per item/warehouse) and surplus indicators. Record units consistently; no automatic unit conversion without configured mapping. Reserve stock when coordinator confirms allocation, release on cancellation, deduct only when confirmed distribution; prevent double decrement on retries. Dashboard totals by item/unit and lot; no fabricated stock data.

### WEB-07 Cross-association coordination (P1)

Show aggregate area needs and organization stock offers/shortfalls to authorized coordinators, not beneficiary identities. Organization may propose stock transfer specifying item, lot, quantity, sender/receiver and reason. Receiver accepts/rejects, sender reserves and dispatches, receiver confirms receipt; use states PROPOSED/ACCEPTED/IN_TRANSIT/RECEIVED/CANCELLED. Atomic reserve and movement records prevent duplicate accounting. In transit stock belongs to transfer ledger, not available at either warehouse. Discrepancies or loss require explicit adjustment and audit. Share incident or beneficiary detail with another organization only by authorized explicit assignment/access grant, revoke when no longer needed. No global unrestricted beneficiary search.

### WEB-08 Volunteers (P1)

Volunteer profile: display name, skills, verification state, service area, availability, current workload and organization membership. Verification evidence is synthetic in demo and access restricted; coordinator records approval/rejection, verifier and time. Distinguish self-reported skills from verified medical/professional credentials. Only verified appropriate roles may accept restricted tasks. Public civilian relay is not automatically a registered volunteer. Online signup and offline responder provisioning are separate steps; account login alone does not grant offline decryption keys.

### WEB-09 Statistics and audit (P1)

Calculate from persisted events and transactions: total distinct incidents by state/type/area; verified delivery latency where timestamps trustworthy; number of families reached/unserved; needs requested/fulfilled/remaining by item and unit; stock near expiry/shortages; assignments accepted/completed; volunteer availability; exact duplicate events suppressed. Avoid counting retransmissions as beneficiaries or aid deliveries. Explain denominators, time filters and unknown values. Export aggregate CSV only by authorized users; no raw beneficiary export in MVP. Audit privileged state changes, scope grants, stock movement, credential changes and resolution with actor/time/action/object/version; never log sensitive payload or keys. Admin monitors aggregate errors and abuse limits; cannot silently edit audit history.

### WEB-10 UI and language (P0/P1)

Arabic RTL is mandatory across core mobile and web flows; English also provided. Use translation keys, not hardcoded English; mirror directional layout where appropriate, preserve coordinate/ID readability. Large emergency controls, plain wording, accessible labels, no color-only status, confirmation for cancellation and destructive changes. Show loading/error/empty/offline states and recoverable retry. Web nav by role: Inbox, Assignments, Beneficiaries, Needs, Inventory, Transfers, Volunteers, Analytics, Admin as authorized. Mobile nav: Home, My Requests, Mesh Status, Settings, optional Responder Inbox. Do not require map download to send SOS. Optional P2: bundled reviewed survival guidance, offline maps, French, native BLE transport; no unreviewed medical advice.

## 9. Data model and invariants

Use migrations and foreign keys. Sensitive fields at rest protected by storage controls/encryption where appropriate; backend plaintext is available only through authorized services. All write operations use transactions and server timestamps; client timestamps are evidence, not authority. The following tables are the minimum logical model; split as needed without weakening invariants.

| Entity | Essential fields / constraints |
|---|---|
| users | id, email unique, password_hash, status, created_at |
| organizations | id, name, area, status, type |
| memberships | user_id, organization_id, role, status; unique pair |
| volunteers | user_id, availability, service_area, workload; skill records separate |
| volunteer_skills | user_id, skill, verification_status, verified_by, verified_at |
| responder_credentials | credential_id, user_id/org, signing_key, encryption_key_id, scope, validity, revoked_at |
| trust_directory | version unique, signed_bytes, valid_from/until |
| mesh_events | event_id unique, digest, owner_fingerprint, request_id, source_revision, type, signed_bytes, received_at, expiry, processing_result |
| incidents | owner_fingerprint + request_id composite PK, latest_source_revision, type, reported/triage severity, latest snapshot, operational_state/version, cancellation_state, expired flag, assigned_org, optional family_id |
| incident_access | incident composite FK, organization_id, scope, granted_by, revoked_at |
| incident_actions | event/action_id, incident FK, actor, action, actor_sequence, operational_version, outcome, time, reconciliation_state |
| mesh_outbox | event_id, incident FK, signed_bytes, status, retries, next_attempt |
| families | id, organization_id, household_size, area, minimal permitted data, status |
| family_aliases | alias_id unique, canonical_family_id |
| needs | id, family_id nullable, area, item_id, unit, requested_qty, urgency, assessment_period, version |
| warehouses | id, organization_id, location |
| items | id, category, name, unit |
| lots | id, warehouse_id, item_id, expiry, on_hand, reserved, version |
| stock_movements | id, lot_id, type, qty positive, actor, idempotency_key, linked_task/transfer, timestamp |
| tasks | id, incident/need FK, assigned_user/org, required_skill, status, version, outcome |
| deliveries | id, task_id, family/need FK, lot_id, qty, confirmed_by, idempotency_key unique, time |
| transfers | id, source/destination warehouse, source lot, qty, status, version, tracking references |
| audit_log | id, actor, action, object_type/id, safe metadata, server time |

Android Room tables: `local_identities` (wrapped key handles), `own_requests` (incident key, source revision, local draft/status metadata), `mesh_events` (exact bytes, digest, hop count, expiry, state), `incident_markers` (latest source revision, cancellation tombstone), `peer_transfers` (event/transfer/session, attempt count, acknowledgement), `receipts` (target digest, signer, revision/version), `gateway_subscriptions` (incident key, cursor, next poll), `trust_store`, `responder_outbox`, `settings`. Index active priority/expiry, incident key and event ID. Persist own plaintext only encrypted with local storage key. Room migrations must preserve queued emergencies; destructive migrations prohibited outside explicit reset of demo data.

## 10. API contract (implementation baseline)

Base `/api/v1`. JSON for ordinary web API, CBOR for mesh event upload/return. Document OpenAPI and request/response examples. Error envelope `{code, message, correlation_id, field_errors?}`; no stack traces. Use 400/422 invalid schema, 401 unauthenticated, 403 unauthorized, 404 inaccessible/not found, 409 version/idempotency conflict, 429 rate limited, 503 transient unavailable. Paginate lists (default 25, max 100); whitelist filters/sort. All mutations enforce server-side access, transaction and idempotency where retries possible. Use `expected_version` for concurrent edits; return current safe state on 409 only to authorized caller.

| Method and path | Access / behavior |
|---|---|
| GET /health | minimal readiness, no secret/config disclosure |
| POST /auth/signup, /auth/login, /auth/logout | account flows; rate limited |
| GET /auth/me | authenticated identity/permissions |
| POST /mesh/events | anonymous bounded single signed CBOR event; durable processing result + signed receipt; no plaintext response |
| POST /mesh/updates | anonymous bounded list of incident keys and cursor; relay-safe signed events only, max 32 per page |
| GET /mesh/trust-directory | signed public trust directory, versioned |
| GET /incidents, GET /incidents/{owner}/{id} | scoped coordinator/responder read |
| POST /incidents/{owner}/{id}/triage | coordinator, severity/reason/version |
| POST /incidents/{owner}/{id}/assign | coordinator, assignee/skill/version |
| POST /incidents/{owner}/{id}/reconcile | authorized coordinator, conflict resolution/reason |
| POST /incidents/{owner}/{id}/cancel-confirm | coordinator after safe assessment, signed status |
| GET /tasks, GET /tasks/{id} | scoped list/detail |
| POST /tasks/{id}/transition | authorized actor, target state, expected version, reason/outcome |
| GET/POST /families, GET/PATCH /families/{id} | authorized scoped family records |
| POST /families/{id}/merge | coordinator, target ID/reason |
| GET/POST /needs, PATCH /needs/{id} | scope, quantity validation/version |
| GET/POST /warehouses, GET/POST /items, GET/POST /lots | organization scope; catalog control |
| POST /stock/movements | authorized, positive qty/type/reason/idempotency key |
| POST /deliveries | authorized task worker/coordinator, atomic need/stock/outcome update |
| GET/POST /transfers, POST /transfers/{id}/transition | sender/receiver permissions per state |
| GET/PATCH /volunteers/me, GET /volunteers | own profile or coordinator scope |
| POST /volunteers/{id}/skills/{skill}/verify | authorized verifier only |
| GET /analytics | authorized aggregate filters |
| GET /admin/organizations, POST /admin/organizations/{id}/approve | admin |
| POST /admin/credentials/issue, POST /admin/credentials/{id}/revoke | authorized provisioning; private keys never returned to unrelated users |
| GET /admin/audit | scoped safe audit |

Mesh upload response logical fields: `result`, `event_id`, `event_digest`, `receipt_event_bytes`; return original receipt on idempotent retry. Mesh update request: up to 32 `{owner_fingerprint, request_id, cursor}` entries; return bounded list of signed event bytes and cursor(s). Use HTTPS outside localhost development; certificate validation never disabled. Do not expose unauthenticated plaintext SOS endpoint. API credentials for web and offline cryptographic device keys are separate.

## 11. State transitions and conflict policy

| Dimension | Legal transitions / rules |
|---|---|
| Source revision | CREATE=1; UPDATE increments, full snapshot; CANCEL terminal for owner/request; duplicates no-op; conflicts retained for review |
| Transport | SAVED_LOCAL → RELAY_REPORTED or DESTINATION_CONFIRMED; direct destination can skip relay; status tied to exact event revision |
| Operational | UNKNOWN → RECEIVED → TRIAGED → ASSIGNED → ACCEPTED → IN_PROGRESS → RESOLVED; coordinator may skip TRIAGED only with recorded triage at assignment; reassignment/decline returns to triaged with history; no automatic resolution |
| Cancellation | NONE → REQUESTED → CONFIRMED or REASSESSMENT_REQUIRED → CONFIRMED; cannot undo CANCEL, new incident needed; active intervention requires human review |
| Expiry | Independent flag, stops ordinary forwarding, not proof of cancellation or resolution; no silent incident deletion |
| Task | CREATED → ASSIGNED → ACCEPTED → IN_PROGRESS → COMPLETED; DECLINED/REASSIGNED/CANCELLED branches require reason and appropriate authority |
| Transfer | PROPOSED → ACCEPTED → IN_TRANSIT → RECEIVED; cancel before dispatch with release; after dispatch discrepancy resolution instead of silent cancellation |

Backend operational version increments per accepted action. Signed status references source revision observed by actor; cancellation status never overwritten by a late operational status. Source UI shows newer own update pending even if an older revision was delivered. Multiple offline responders can act independently; backend flags conflicting acceptance/outcome, coordinator reconciles explicitly. No guarantee of exactly-once real-world intervention while disconnected.

## 12. Nonfunctional requirements and privacy

- Reliability: process restart preserves pending packets, source ownership and cancellation state; API retries do not duplicate incident, delivery or stock movement. No crash on malformed packets, permission denial or network loss.
- Performance targets (unvalidated engineering targets): typical SOS <=1 KiB, hard cap 2 KiB; local save <1 second on test phones under normal load; controlled lab P2P transfer latency measured from successful connection, separately report discovery latency and end-to-end delay. Never impose guaranteed delivery time. Report p50/p95 only with sufficient samples and describe conditions.
- Resource bounds: 8 MiB relay quota plus separate own/control reserve; bounded tombstone retention and quotas; no unbounded queues or threads. Measure battery over a defined test interval and report device/OS/radio mode; no unsupported battery claims.
- Privacy: only synthetic personal data during hackathon. No public maps, tracking relay locations, analytics SDK added by team or sensitive logs. Document Nearby SDK dependency/usage analytics. Least privilege, data minimization, private app storage, encrypted transit, no secrets in Git. Demo backups synthetic only.
- Retention proposed: purge expired relay ciphertext after retention policy permits; retain compact tombstones >=48h after latest applicable expiry; source history user-deletable with warning about ownership; server demo records retained for demonstration and reset via documented admin-only local script. Production retention requires legal/field review, not assumed here.
- Availability: offline mobile core must work with cellular/Wi-Fi internet unavailable, while local radios enabled. Unsupported GMS/permissions/force-stop/empty battery can prevent delivery. UI explicitly reflects paused/unconfirmed states.
- Accessibility: Arabic RTL, readable contrast, screen-reader labels, large touch controls; critical flow usable without images/map tiles and on low-end test Android phones.
- Maintainability: replaceable transport, typed protocol, shared fixtures, migrations, configuration, automated checks and dependency lockfiles. No production use or real rescue promises without field validation and security audit.

## 13. Acceptance tests (mandatory release gates)

| ID | Scenario | Expected observable result |
|---|---|---|
| AT-01 | Fresh installed app, airplane mode then local radios enabled, no account | local keys generated, SOS created and saved without login/network |
| AT-02 | Anonymous A/B on compatible phones | real Nearby discovery/transfer, no personal trust or registration |
| AT-03 | A→B→C, A and C cannot connect | C receives same signed event; logs show two distinct transfers |
| AT-04 | A disconnects; B restarts then meets C | B resumes stored event and delivers; no continuous path |
| AT-05 | No peer for prolonged interval | saved/unconfirmed displayed; no false delivery; resume on encounter |
| AT-06 | Repeated taps and retry after lost ACK | one event per intentional submission, same ID on retry, duplicate acknowledged after commit |
| AT-07 | Multiple independent requests | independent history, IDs, cancellation and status |
| AT-08 | UPDATE before CREATE and later stale CREATE | full latest snapshot retained, no rollback |
| AT-09 | CANCEL before CREATE | terminal tombstone suppresses older event, no dispatch |
| AT-10 | CANCEL after dispatch | reassessment required, signed closure only after confirmation |
| AT-11 | Expiry/clock skew | forwarding stops appropriately, unconfirmed/stale not resolved |
| AT-12 | Relay inspects packet | no victim location/condition plaintext; authorized recipient decrypts |
| AT-13 | Tamper, forged cancellation, false responder/receipt | rejected; no privileged state change |
| AT-14 | Malformed/oversized/flooded frames | bounded memory/queue, valid local SOS still accepted |
| AT-15 | Gateway gains actual internet; duplicate uploads | one incident, signed receipt, dashboard updated |
| AT-16 | Backend assigns/updates task; alternate path back | victim verifies newer status, rejects stale/forged updates |
| AT-17 | Authorized addressed responder offline | decrypts and signs provisional action; later reconciles |
| AT-18 | Valid but unaddressed responder | cannot decrypt; can relay |
| AT-19 | Cross-org access and role spoof | forbidden on API, not merely UI hidden |
| AT-20 | QR lookup, family merge, delivery retry | scoped access, audit, no double count |
| AT-21 | Inventory reserve, cancellation, expiry, transfer | no negative/double stock; correct movement balances |
| AT-22 | Two coordinators edit same version | one succeeds, other gets conflict, no overwrite |
| AT-23 | Arabic locale and permissions denied | RTL core flow works; actionable degraded state |
| AT-24 | Screen lock, force-stop, battery saver | record actual device behavior; persisted queue survives, no false active indicator |
| AT-25 | Android/Python wire golden fixtures | signatures verify and payload decrypts across implementations; malformed cases rejected |
| AT-26 | Online and offline responder conflict | explicit reconciliation, no last-clock-wins |

Use unit tests with fake transport and deterministic clocks for edge cases; integration tests with PostgreSQL and actual crypto; web end-to-end tests for main roles; physical-device tests for discovery/range/background/multi-hop. A simulated test is not physical validation. Record logs with random IDs only. Demonstration requires at least three compatible phones, with actual A–C isolation or explicit reproducible link restriction disclosed; do not fake a network path. Test both simultaneous forwarding and delayed store/carry/forward. Compare delivery ratio, latency, bytes/transfers and duplicate counts under documented conditions; no claim of optimality without comparison.

## 14. Implementation order for Codex

1. Inspect repository and existing dependencies. Create implementation-status checklist, architecture diagram, threat model and protocol wire field-number mapping. Scaffold backend/web/mobile only where absent. Build and run minimal projects.
2. Implement cross-language crypto/codec fixtures, local key initialization, Room storage, source event creation/update/cancel and tests. Use fake transport for deterministic tests first. No plaintext fallback.
3. Implement Nearby transport, service lifecycle, peer state machine, bounded inventory/request/data/ACK sync, deduplication, expiry and controlled forwarding. Test two and three real phones when available.
4. Implement backend migrations, mesh ingestion/outbox, signed receipts, return polling and gateway upload. Verify complete offline→online→offline flow. Build basic web inbox and auth/RBAC.
5. Implement responder provisioning/inbox and signed offline action reconciliation; web triage, assignment, status and cancellation workflow. Complete Arabic RTL P0 and security tests.
6. Implement P1 beneficiary/QR, needs, stock, volunteers, cross-organization transfer, analytics and audit. Test transactional invariants and role scopes.
7. Run automated tests, document failures, run physical demo when devices available, produce README and deployment instructions, seed synthetic accounts and data. Only then consider P2 improvements.

Do not stop after generating a skeleton. For each phase implement actual behavior, run relevant available tests and record unresolved blockers. Do not require the user to approve routine implementation choices already specified; if existing repository constraints conflict, document the decision and preserve compatible work. Do not fabricate SDK API behavior or dependency versions; check official docs/build output during implementation. Never commit secrets. Use mock integrations explicitly labeled. No real emergency calls or real beneficiary data.

## 15. Deliverables and definition of done

Original challenge requires GitHub repository with README, installation/run steps, dependencies, test accounts and architecture diagram; solution document max 4–5 pages covering existing solutions/gaps, differentiation, architecture/justifications, impact and Algeria launch plan; 3–5 minute working-product video. Optional Figma bonus. This engineering SRS is intentionally longer and is **not** the competition's short solution document. Prepare that separately from actual implementation evidence. Pilot plan must be grounded in interviews with relief associations/Civil Protection; do not fabricate interviews or claim a partnership. Candidate pilot: consenting volunteers and powered relay phones at a mock shelter, synthetic incidents, controlled outage drill; verify adoption, delivery latency, false confirmations, fairness and stock waste. Record outstanding field research.

P0 done only when a real offline SOS crosses participating devices, persists, reaches backend or addressed responder, appears in authorized coordination view, and a verified update can return; cancellation, duplicate handling, expiry, accountless operation, security and RTL are demonstrated or explicitly marked unverified. P1 done only when coordination workflows persist correct records and enforce role/organization scopes. No feature counted complete solely because UI exists.

References: supplied DevFest Connected Relief challenge (9 pages); [Nearby Connections overview](https://developers.google.com/nearby/connections/overview); [Nearby strategies](https://developers.google.com/nearby/connections/strategies); [Nearby authentication](https://developers.google.com/nearby/connections/android/manage-connections); [Android BLE background](https://developer.android.com/develop/connectivity/bluetooth/ble/background); [RFC 9171](https://www.rfc-editor.org/rfc/rfc9171), [RFC 9172](https://www.rfc-editor.org/rfc/rfc9172), [RFC 9180](https://www.rfc-editor.org/rfc/rfc9180), [RFC 8949](https://www.rfc-editor.org/rfc/rfc8949), [RFC 8032](https://www.rfc-editor.org/rfc/rfc8032). Separate Hacker Guideline not supplied; verify its detailed enablement criteria when available. All stack choices, numeric defaults and proposed online workflows are implementation decisions, not claims of organizer mandates or measured optimality.
