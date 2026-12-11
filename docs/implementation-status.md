# Part B implementation status

## Build checklist

- [x] Read the original challenge and SRS. Start from the two supplied documents and implement the Android track.
- [x] Build the Android app, transport-independent Kotlin protocol and local demo provisioning.
- [x] Implement encrypted drafts, per-incident ownership, SOS/aid forms, GPS and landmarks, updates, cancellation, expiry and revision history.
- [x] Implement a consent-based Nearby foreground service, durable Room spool, bounded frame exchange, duplicate handling, hop limits, retries and scoped signed responses.
- [x] Implement the offline responder inbox and optional HTTPS bridge. Include the wire fields, threat model, setup and three-phone drill in the repository.
- [x] Build a debug application APK and device test APK for API 26+.
- [x] Run the host protocol, storage, UI and HTTPS tests and inspect the signed APK.
- [ ] Complete the physical three-phone drill.

## Verification record

Checks below use synthetic data. The Android build targets API 36 using Gradle 8.13. The standalone protocol uses Bouncy Castle 1.84. The public sample SOS is 514 bytes and its signed gateway receipt is 415 bytes.

| Check | Result |
| --- | --- |
| Gradle application and instrumented-test APK assembly | Passed |
| APK signing and manifest | Android signature verified, application ID `dz.connectedrelief.app`, minimum SDK 26, target SDK 36, launcher activity present |
| APK trust assets | Bundled public root and signed directory matched the local provisioning group. A scan of the expanded APK entries also found none of the generated private seed bytes |
| Kotlin protocol suite | 8 tests passed. Covered addressed decryption, integrity and authority checks, exact-revision receipts, private outcomes, invalid input, distinct incidents, golden fixture and admission bounds |
| Simulated delayed relay | Passed inside the Kotlin suite. A sent to B, the first ACK was dropped, B's spool was reopened from disk, B met C later, and a signed response returned to A via B |
| Python/Kotlin interoperability and HTTPS | Passed with a newly generated group. Python decrypted Kotlin's HPKE envelope, rejected a modified packet, handled duplicate upload and cancellation before CREATE, and returned a signed receipt Kotlin decrypted. The ordinary TLS routes and per-incident cursor were exercised |
| Android Room persistence and state transitions | 2 Robolectric tests passed on API 28 with native SQLite and a test wrapping key. Covered a reopened relay database, idempotent source commit, responder provision and acknowledgment, reverse receipts, edits, terminal cancellation, expiry and unrelated incidents. The same cases compiled for Android Keystore on a real device |
| Compose screens | 2 Robolectric tests passed. The English SOS flow required confirmation, saved one request and displayed its local status. The Arabic aid form opened in RTL and exposed its review control |
| Physical phones | ADB listed zero attached devices. The instrumented suite and live Nearby radio drill have not been run |

The application verification run assembled both APKs, ran 12 tests with zero failures, errors or skips, and passed the separate HTTPS interoperability test. The documented Python dependencies installed into a clean virtual environment.

The subsequent terminal build selected Android Studio’s JDK 21.0.5 on a machine with Java 27 on its system path. Both `./gradlew :app:assembleDebug` and `./gradlew --offline --rerun-tasks :app:assembleDebug` succeeded using the installed SDK and the user’s normal Gradle cache. The forced rebuild executed all 38 tasks. The rebuilt debug APK retained the earlier signing certificate and has SHA-256 `21963f250cfd4447c15d3fd491406aca530dcf0a40ff4f5f1e940e5ff8345bf3`.

On 11 December 2026 the Track B sources prepared for the combined Ighatha repository built with a freshly provisioned demo group and cached Android dependencies. The eight protocol tests, four Android host tests and separate Kotlin/Python HTTPS exchange passed. Both generated public trust assets matched the copies packaged in that APK.

## Physical release gates

Use the [three-phone drill](../README.md#three-phone-drill). Record the phone models, Android and Play services versions, clock settings and radio conditions. Verify a fresh offline launch, English and Arabic layouts, location permission denial, screen lock, battery saver, pause/resume, process restart, out-of-range carry and the verified return receipt. Repeat with an update and cancellation, and confirm that an ordinary relay cannot read the incident. Record measured discovery time, end-to-end delivery time, retries and packet counts.

## Scope and limitations

- The implemented destination is the offline responder inbox or the optional Part B reference gateway. Full Part A coordination, assignments and reconciliation remain integration work.
- The demo uses one signed roster and a small, preselected recipient group. Changing or revoking the roster requires a newly distributed build. New encrypted transmissions require a current directory. An unavailable directory permits local drafts.
- Replies are signed, scoped reports. An offline responder can flag a cancellation for reassessment. Coordinated cancellation closure and dispatch require an authoritative platform workflow.
- The gateway supports local TLS demonstrations and stores encrypted envelopes with SQLite indexes. A deployment must supply its own reachable HTTPS origin and certificate. No live relief service is connected.
- Real radio range, power consumption, delivery ratio, latency under load and field usability have not been measured. A source retry after a new session reuses the stored bytes. In-flight session identifiers and retry timers restart on reconnect.
- The test group is for one exercise. Reinstallation loses incident ownership keys. A compromised recipient can retain previously decrypted data, and offline devices cannot receive immediate revocation updates.
