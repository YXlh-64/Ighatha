# How Ighatha protects an offline SOS

The victim’s phone encrypts and signs the SOS before it leaves the device. A nearby phone can verify, store, and forward the SOS while its contents remain unreadable to it. The backend decrypts the SOS, records the case, and signs a receipt that can travel back through the same untrusted phones. A field responder with a separately provisioned credential can also decrypt an SOS addressed to their group.

In a two-phone test, **having internet makes the second phone a carrier. It gives that phone no decryption authority.** The gateway credential belongs to the backend.

## Who holds which keys?

| Actor | Keys they hold | What those keys allow |
| --- | --- | --- |
| Victim’s phone | A new Ed25519 signing key pair and a new X25519 reply key pair for each incident | Sign the original SOS, its updates, and its cancellation. Decrypt private replies for that incident. |
| Ordinary relay phone | The public directory bundled with the app. Its own incident keys belong to its own requests. | Verify the sender’s signature, store the encrypted packet, and pass it on. A relay with internet can also upload it. |
| Backend gateway | Its own X25519 decryption private key and Ed25519 signing private key | Decrypt addressed SOS packets, record cases, and sign platform receipts and status updates. |
| Provisioned field responder | A separate decryption key and signing key recognized by the directory | Read addressed cases offline and sign field observations. The app distinguishes these from platform confirmations. |
| Provisioning authority | The root signing private key | Sign the directory that identifies the gateway and authorized responders. The recipient credentials perform SOS decryption. |

The organizer provisions the group before the phones go offline. The APK carries a **root public key** and a **signed directory**. The phone checks the directory signature and validity period before using its recipients. The default demo group has one gateway and one field responder. Installing the ordinary APK gives everyone the public information needed to send a confidential SOS. Private recipient credentials are distributed separately. [Group provisioning](../../track-b-mobile/tools/provision.py) · [Directory and key verification](../../track-b-mobile/mobile/core/src/main/kotlin/dz/connectedrelief/protocol/Crypto.kt)

## What happens when the victim taps “Send SOS”?

Suppose phone **A** has no internet and creates the report *“Two people trapped near the north entrance.”*

1. **A creates an identity for this incident.** It generates a random request ID, a signing key pair, and a reply key pair. If the victim updates or cancels the request, A reuses that incident identity and increments the revision. A separate new SOS gets new keys. This lets the backend recognize continuity of ownership without requiring a civilian account. [Android request creation](../../track-b-mobile/mobile/app/src/main/java/dz/connectedrelief/app/Repository.kt#L124)

2. **A separates private details from public routing information.** The private body contains the description, landmark, number of people, condition, needs, optional GPS fix, and A’s public reply key. The visible header includes SOS or aid type, event and request IDs, revision, timestamps, priority, the owner’s public signing key, and recipient key identifiers. A relay can recognize a high-priority SOS and link revisions of that request. The words “north entrance” and the GPS coordinates stay inside the encrypted body. [Packet format](../../track-b-mobile/protocol/wire.md)

3. **A encrypts the body once.** It generates a fresh random **256-bit content key** and **96-bit nonce** for this event. AES-256-GCM encrypts the body and produces a 128-bit authentication tag. The visible header is supplied as *associated data*, so the recipient must use the same header for the tag check to succeed. Even when updating the same incident, A creates a fresh content key and nonce. [Event construction](../../track-b-mobile/mobile/core/src/main/kotlin/dz/connectedrelief/protocol/Event.kt#L303) · [NIST specification for GCM](https://csrc.nist.gov/pubs/sp/800/38/d/final)

4. **A encrypts the content key separately for each authorized recipient.** This is called *key wrapping*. Using Hybrid Public Key Encryption (HPKE) with X25519, HKDF-SHA256, and AES-256-GCM, A creates one wrapped copy of the same content key for the gateway and another for each listed responder. Each wrap is bound to the header and that recipient’s key identifier. The resulting packet can cross multiple ordinary phones with its contents encrypted the entire way. Each addressed recipient can open its own wrap independently. [Cryptographic implementation](../../track-b-mobile/mobile/core/src/main/kotlin/dz/connectedrelief/protocol/Crypto.kt) · [HPKE standard, RFC 9180](https://www.rfc-editor.org/rfc/rfc9180.html)

5. **A signs the complete envelope.** Its incident-specific Ed25519 private key signs the canonical CBOR encoding of the header, nonce, wrapped keys, and ciphertext, with an application-specific prefix. Canonical encoding gives Android and Python an unambiguous sequence of bytes to verify. Editing the priority, replacing a recipient, or changing the ciphertext invalidates the signature. This is why an ordinary phone can detect tampering without reading private details. [Signature construction and verification](../../track-b-mobile/mobile/core/src/main/kotlin/dz/connectedrelief/protocol/Event.kt#L303) · [Ed25519 standard, RFC 8032](https://www.rfc-editor.org/rfc/rfc8032.html)

## What can an honest or malicious relay do?

An honest relay **B** discovers A over Wi-Fi Direct. They exchange inventories, B requests the missing event, and A sends the original signed bytes. B checks the signature, event structure, expiry, hop bounds, and duplicate state. It commits the packet to its local database and then sends a `STORED_ACK`. If B has internet and a configured gateway, it uploads those same bytes over HTTPS. Another carrier can perform that upload later. No hop needs to decrypt and re-encrypt the SOS. [Peer exchange](../../track-b-mobile/mobile/core/src/main/kotlin/dz/connectedrelief/protocol/Exchange.kt) · [Android receive and storage checks](../../track-b-mobile/mobile/app/src/main/java/dz/connectedrelief/app/Repository.kt#L222)

| If B is malicious | What happens |
| --- | --- |
| B reads or copies the packet. | B can keep the ciphertext and observe timing, priority, size, and request ID. Reading the private body requires an addressed recipient’s private key. |
| B changes “two people” to “five,” raises the priority, or redirects a wrapped key. | The original signature fails verification. Signing the replacement with B’s own key gives it a different owner identity. |
| B uploads the identical SOS several times. | The backend recognizes the exact event and returns the existing receipt. A conflicting packet claiming the same event ID or source revision is rejected. |
| B claims it stored the SOS, then discards it. | A peer acknowledgment is only a report from that hop. B can delay or prevent delivery along its route. Platform confirmation requires a genuine gateway signature. |
| B creates a completely new false SOS. | B can generate its own civilian incident keys and sign its own report. The signature proves control of those keys. The person’s identity, reported location, and truth of the emergency still require operational verification. |

Civilian authentication answers **“Does the same key holder control this request and its revisions?”** For gateway and responder authentication, the app also asks **“Does the root-signed directory authorize this signer to act in this role?”** [Wire trust rules](../../track-b-mobile/protocol/wire.md#trust) · [Backend duplicate and conflict handling](../../track-a-web/backend/app/services/mobile_gateway.py#L133)

## How does the backend decrypt the SOS and authenticate the reply?

The gateway verifies the event signature, checks the source ownership rules, and confirms that its own recipient key ID appears in the signed header. It uses its **X25519 private key** to open its HPKE wrap and recover the content key. It then uses that content key, the nonce, and the original header to decrypt the body and verify the GCM tag. Only after those checks does the platform use the decoded details to create or update a case. The dashboard can show “Two people trapped near the north entrance” because the backend is an intended decryption endpoint. PostgreSQL holds readable operational fields. The mobile encryption protects the journey to the gateway. [Backend decryption](../../track-a-web/backend/app/adapters/wire.py#L76) · [Case ingestion](../../track-a-web/backend/app/services/mobile_gateway.py#L133)

The gateway records the case and its signed receipt in the same database transaction. The receipt identifies the **exact event ID, SHA-256 digest of the original signed bytes, incident owner, and revision**. A receipt for revision 1 cannot confirm revision 2. When a phone brings the receipt back, A verifies the signer against the directory and checks those fields against its saved event. Private status details are encrypted to the **public reply key A placed inside the original SOS**. A opens them with the corresponding private key it kept on the phone. The signed receipt can return through a different carrier while A remains offline. [Receipt matching](../../track-b-mobile/mobile/core/src/main/kotlin/dz/connectedrelief/protocol/Event.kt#L159) · [Android reply processing](../../track-b-mobile/mobile/app/src/main/java/dz/connectedrelief/app/Repository.kt#L356)

| Evidence on A | What it establishes |
| --- | --- |
| **Saved on this phone** | A committed the request locally. A has no acknowledgment from another phone yet. |
| **Stored by a relay** | A peer reported storing this particular packet. Delivery to the web platform is still unconfirmed. |
| **Signed field-responder receipt** | An authorized responder acknowledged the exact request. This can happen entirely offline. |
| **Signed coordination-platform receipt** | The backend accepted the exact request revision. Staff review, assignment, and rescue progress are subsequent actions. |

## Where does this protection end?

**On the phone**, the app uses an Android Keystore AES key to encrypt incident private keys, saved private snapshots, and private response details before storing them in Room. Routing metadata remains available to operate the relay. Losing the incident private keys means losing the ability to sign further updates as that owner or decrypt private replies for that incident. [Android local vault](../../track-b-mobile/mobile/app/src/main/java/dz/connectedrelief/app/Store.kt#L223)

**On the web**, HTTPS authenticates the transport endpoint. The mesh signatures authenticate the SOS and its receipt across the whole route. Dashboard access has separate controls. Staff passwords are verified with Argon2id, and sessions, roles, organization scope, and CSRF checks govern staff actions. Possession of a relayed packet grants no coordinator permissions. A temporary tunnel provider that terminates browser HTTPS is also a trust point for dashboard traffic. [Web authentication](../../track-a-web/backend/app/security.py) · [Staff roles and sessions](../../track-a-web/backend/app/services/auth.py) · [Test tunnel HTTPS behavior](https://pinggy.io/docs/http_tunnels/)

**At an authorized recipient**, someone with access to decrypted case data can retain it. Compromise of a recipient’s long-lived decryption key can also expose previously recorded packets addressed to it. The demo distributes its trusted roster with the app, so offline phones cannot learn about a revoked credential immediately. An ordinary relay can interfere with **delivery** and observe **metadata**. The victim entrusts the **contents** to the gateway and the provisioned responders. [Documented trust limitations](../../track-b-mobile/docs/implementation-status.md#L43)
