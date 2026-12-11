# Connected Relief wire protocol, version 1

The JVM protocol module is shared by the Android app and host tests. The independent Python gateway verifies the same bytes. Public fixtures in `fixtures/` include a signed directory, a synthetic Kotlin CREATE, a Python RECEIPT and the verification time. They contain no private keys. Run `:core:interopTest` to exercise encryption and decryption with fresh temporary keys.

## Encoding and signatures

Use RFC 8949 deterministic CBOR. Maps use ascending unsigned integer keys. Scalars are signed integers, byte strings and UTF-8 strings. Arrays and maps have definite lengths. Reject duplicate keys, trailing bytes, malformed UTF-8, non-minimal integers, tags, floats, nesting beyond seven and arrays above 64 items. All times are UTC epoch seconds. IDs are 16-byte UUIDs. Raw Ed25519 and X25519 public keys are 32 bytes. An incident is identified by the pair `SHA256(owner public key), request ID`.

A domain prefix is its ASCII name followed by one zero byte. Concatenation below means raw byte concatenation.

| Envelope key | Value |
| --- | --- |
| 0 | Header map |
| 1 | 12-byte AES-GCM nonce, or empty for a public-only response |
| 2 | Array of 80-byte HPKE wraps, in recipient order |
| 3 | AES-256-GCM ciphertext followed by its 16-byte tag, or empty |
| 4 | 64-byte Ed25519 signature over prefix `CR-EVENT-v1` and canonical map with keys 0 through 3 |

| Header key | Value |
| --- | --- |
| 0, 1, 2 | Version 1, event ID, request ID |
| 3 | CREATE 0, UPDATE 1, CANCEL 2, RECEIPT 3, STATUS 4 |
| 4, 5, 6, 7 | Incident SOS 0 or AID 1, owner signing public key, source revision starting at 1, author signing public key |
| 8, 9, 10, 11 | Creation, expiry, routing priority, signed hop ceiling (12) |
| 12 | Zero to three recipient key IDs, each the first 16 bytes of SHA-256 of the X25519 public key |
| 13 | Required on responses. Map with target event ID (0), SHA-256 of its exact signed bytes (1), action (2), per-actor sequence (3), issuer encryption key ID (4) |
| 14 | Optional previous request ID when an owner deliberately renews an expired incident |

Each encrypted event uses a fresh 32-byte content key and random nonce. GCM associated data is `CR-PAYLOAD-v1` prefix plus the canonical header. Each HPKE wrap uses RFC 9180 base mode, X25519/HKDF-SHA256 (KEM 0x0020), HKDF-SHA256 (KDF 0x0001), AES-256-GCM (AEAD 0x0002). Both HPKE info and associated data are the `CR-WRAP-v1` prefix, header bytes and that recipient key ID. Store the 32-byte encapsulated key followed by 48 bytes of wrapped content key and tag.

A source snapshot uses condition (0, injured/trapped/other), severity (1, normal/high/critical), people (2), needs bitmask (3, rescue/medical/water/food/shelter/other from bit 0), description (4), landmark (5), request-specific reply public key (6), optional fix (7). A fix has latitude and longitude in microdegrees (0, 1), accuracy in metres (2), UTC fix time (3). CANCEL encrypts an empty byte string to the same directory scope. A response can encrypt a map with outcome text at key 0 to the owner's reply key.

Action codes 0–5 mean received, accepted, intervention started, outcome recorded, reassessment required and cancellation confirmed. Field responses are provisional. Only the gateway role may sign cancellation closure. The reference gateway issues received receipts. An exact receipt stops peer replication of its target revision and leaves other revisions eligible.

## Trust

The separately pinned root signs the `CR-DIRECTORY-v1` prefix and canonical directory bytes. The bundle is a map of bytes (0) and signature (1). Directory keys are version (0), valid-from (1), exclusive valid-until (2), recipient list (3). Each member contains a signing public key (0), encryption public key (1) and role (2, gateway 0 or field responder 1). Membership in the signed roster grants the demo group's incident scope. The matching private keys must be present on a phone to open addressed cases and issue actions. Revocation and roster updates require distributing a new signed build in this demo.

## Wi-Fi Direct frames

Phones advertise the DNS-SD service `_connectedrelief._tcp` and form a Wi-Fi Direct group. The group owner listens on its Wi-Fi Direct address (default TCP port 41957). Each TCP message starts with a four-byte, big-endian frame length. The enclosed frame consists of version byte 1, a type byte, a two-byte big-endian body length and a canonical CBOR map. Receivers accept frames of 5–4096 bytes and signed events up to 2048 bytes. Group-owner and client roles both send and receive. Both phones need the Wi-Fi Direct version of the app.

| Code | Body keys |
| --- | --- |
| 1 HELLO | Version (0), random session ID (1), capability hint (2), frame limit (3) |
| 2 INVENTORY | Page offset (0), up to 32 arrays of event ID, digest and priority (1), continuation 0/1 (2) |
| 3 REQUEST | Up to 32 event IDs at key 0 |
| 4 DATA | Exact signed event bytes (0), remaining hops after this transfer (1), 16-byte transfer ID (2) |
| 5 STORED_ACK | Event ID (0), digest (1), transfer ID (2), inserted 0 or duplicate 1 (3) |
| 6 ERROR | Bounded code at key 0 (1 for admission throttling, 2 for a superseded revision), optional transfer ID at key 1 |

Both ends exchange HELLO, inventory, missing IDs and DATA. Each direction has one DATA awaiting ACK. A lost ACK retries identical bytes and transfer ID. A valid ACK after durable storage is a transport hint. The receiving store checks signature, revision, terminal cancellation, duplicate digest, expiry and quotas. Packets survive service and process restarts. A new encounter negotiates a fresh session from persisted inventory.

## HTTPS bridge

POST `/api/v1/mesh/events` with one signed CBOR event. Response keys are inserted 0 / duplicate 1 (0), event ID (1), digest (2), signed receipt bytes (3). Uploads of response events return empty receipt bytes. The client checks a source receipt before marking the source upload complete.

POST `/api/v1/mesh/updates` with key 0 containing up to 32 entries. Each entry is owner fingerprint (0), request ID (1), opaque cursor (2, empty initially). Response key 0 contains up to 32 signed response events. Key 1 contains advanced per-incident cursor entries. Cursors are integrity-protected and bound to the incident. All sensitive response text remains encrypted.
