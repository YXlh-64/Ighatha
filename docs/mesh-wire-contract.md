# Android ↔ platform wire contract

The canonical v1 header, signature coverage, size bounds, key encodings, AEAD and HPKE domains, Nearby frames and HTTP CBOR fields are in the [mobile wire specification](../track-b-mobile/protocol/wire.md). The platform consumes those same original bytes. `track-a-web/backend/app/adapters/wire.py` is also used by the standalone reference receiver.

Use HTTPS and `application/cbor`. POST one immutable event to `/api/v1/mesh/events` (2048 bytes maximum). Duplicate applied events return the existing receipt. A staged UPDATE or provisional field response missing its source returns 425 for retry. Malformed packets return 422, distinct packets under an existing ID/revision return 409, oversized bodies return 413 and quotas return 429. A request cannot authorize privileged staff access. The signed public roster is available from GET `/api/v1/mesh/trust-directory`.

POST `/api/v1/mesh/updates` with up to 32 carried identities, an 8192-byte request maximum and separate authenticated cursors bound to owner and request ID. Only signed event bytes leave the incident scope. Pages contain at most 32 returns. Several carriers can fetch the same page. The native launcher uses the training group's public root, directory and matching gateway credential. Private material stays on the organizer’s computer.

The immutable request addresses its owner’s reply public key in the encrypted snapshot. Gateway responses bind the exact source ID, digest, revision and recipient. Existing Android v1 has no public TRIAGED/ASSIGNED action codes. Those stages travel as exact receipts with an owner-encrypted `CR_STATE/TRIAGED` or `CR_STATE/ASSIGNED` message. ACCEPTED, IN_PROGRESS, RESOLVED, reassessment and confirmed cancellation use the existing action codes. Carrier HTTP success, destination receipt and rescue progress are separate. Signing is transactional for receipts and performed on bounded scoped reads for queued status changes.

## Lifecycle and operation

The per-event success map is `{0: result, 1: event_id, 2: digest, 3: receipt_bytes}`. Result 0 means newly applied and 1 means duplicate. Control uploads can return empty receipt bytes. A source upload requires the gateway-signed receipt for that exact source. HTTPS and signature validation use different trust roots. The HTTPS training CA authenticates the server connection. The signed mesh roster authenticates the destination and field signers. Directory replacement is loaded on file change. Publish file changes atomically. Keep the originally addressed decryption key available through the dissemination window when planning key rotation.

A field response is an authenticated provisional observation. It adds an encrypted return and an audit entry, and grants no staff privilege. Staff transitions use the separate operational version. New uploads from a retired signer fail. Previously accepted bytes remain in the audit database and returns from an unlisted signer are filtered from polling.

Android forwarding ends at the signed deadline. The backend accepts an otherwise valid delayed source as a stale report requiring review. Receipt does not reopen a cancelled case. A signed return is eligible for up to 48 hours. Polling uses at most 32 returns across the supplied request identities. The source identity, accepted bytes, tombstone and ledger are retained for operational review. Mesh expiry never deletes a case, delivery, or movement. No public API resets the database. The prototype has no automatic archival purge.

```mermaid
sequenceDiagram
    participant A as Offline sender
    participant B as Relay
    participant C as Connected carrier
    participant P as Platform and PostgreSQL
    participant S as Coordinator
    A->>B: Signed encrypted source
    B->>C: Original bytes after durable storage
    C->>P: HTTPS upload
    P-->>C: Committed exact destination receipt
    S->>P: Review, assign and record progress
    C->>P: Poll carried owner and request IDs
    P-->>C: Signed encrypted status
    C-->>B: Receipt and status
    B-->>A: Verify exact target and decrypt locally
```
