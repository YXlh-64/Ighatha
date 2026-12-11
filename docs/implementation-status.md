# Integrated platform verification

## M0 · Contract and baseline

The published Android v1 client sends one canonical CBOR event to POST /api/v1/mesh/events and binary inventory queries to POST /api/v1/mesh/updates. It verifies the exact target digest, signer membership, revision and recipient before accepting a receipt. Its identity key is (SHA-256 of owner signing public key, 16-byte request ID). CREATE and UPDATE carry complete snapshots. A disconnected relay can have only the latest revision. New wire uploads stage orphan UPDATEs until the matching CREATE arrives. An UPDATE-only carrier may therefore wait for another carrier. Legacy already-verified fixture imports retain their full-snapshot behavior. CANCEL is terminal in its owner's namespace. The existing Android action codes distinguish acceptance, progress and resolution but lack triage and assignment codes.

Before integration the web API required an injected codec, returned JSON and placed every mesh snapshot in the AID inbox. The separate Python receiver understood Android envelopes but persisted them in SQLite. Reuse its crypto implementation and the web platform’s scoped PostgreSQL incident, need, audit and outbox services. Keep existing manual workflows and prior optional features intact. Synthetic web fixtures alone cannot establish interoperability. Database migrations must accept existing fixture rows without inventing original bytes for them.

Baseline commands: `track-a-web/.venv/bin/python track-a-web/scripts/test_postgres.py` (95 passed, 1 isolation-profile skip), `npm run build && npm run lint` from web (passed), and `./mobile/gradlew -p mobile --offline :app:testDebugUnitTest :core:test :core:interopTest` (passed with cached host suites and a fresh HTTPS exchange).

## M1 · Vertical ingestion

INT-01, INT-02, INC-01: `app/adapters/wire.py`, `app/services/mobile_gateway.py`, Alembic 0002 and the existing incident service. Preserves original bytes and source identity, maps SOS/AID, coordinates, people, severity and stable need bits. Unknown requested quantities stay unknown. Staff operations use existing scopes. Signed wire cancellation requires staff review. Pending UPDATE rows have no incident until CREATE or terminal cancellation arrives. SQLite remains an independent protocol reference only.

`:core:platformInteropTest :core:interopTest` passed. Two clients concurrently uploaded the same Kotlin SOS to the real FastAPI handler with PostgreSQL. Exactly one incident and two distinct need lines were visible to a coordinator, both clients obtained the same receipt, and Kotlin verified and decrypted it. Staging, wrong-scope cursor, modified bytes, oversized input and anonymous staff access were exercised. Full native backend regression passed 95 tests; the two Kotlin-dependent cases ran separately and one container isolation case was skipped.

## M2 · Bidirectional synchronization

INT-03: pending operational updates use the persisted outbox and are signed on a scoped gateway poll. Independent carriers can read the same packet; the cursor authenticates both owner and request. Source receipts bind a specific digest. Android stores transient retry attempts and deadlines in Room v2 (additive automatic migration from v1), distinguishes permanent rejection and maps encrypted platform stages into Arabic/English. The foreground relay probes local-network HTTPS as well as internet-capable networks. Native HTTPS mode reuses the training CA and provisions a short-lived leaf for the chosen private interface.

M2 validation: `:core:platformInteropTest :app:testDebugUnitTest :core:test :app:assembleDebug` passed. Four Kotlin/platform cases include concurrent upload, encrypted triage return via independent queries, cancellation-first closure and a real TLS socket with the generated local CA. Desktop frontend build and lint passed. Device radios and hardware-backed Keystore remain pending.

## M3 · Operations

Migration 0003 and `api/teams.py` add organization suspension, scoped team rosters, membership approval and idempotent team enrollment. Assignment checks active approved membership and verified skills. Suspended organizations lose privileges on the next authenticated request. React Teams uses the scoped API and both locales. Full disposable PostgreSQL suite: 96 passed, five environment-specific skips (four Kotlin cases covered separately). Web build and lint passed.

## M4 · Households and needs

Migration 0004 and `api/households.py` implement scoped identity and history. Only the digest of a random QR token is stored. Rotation revokes older printouts. Staff may share minimum item/unit totals or explicitly merge records with a reason. Merging preserves original incidents and posted deliveries and flags linked cases for review. The React Households page provides search, registration, read-back, QR and merge controls. Existing need lines retain stable incident and source-line IDs. Revised mobile snapshots with unknown quantities preserve assessed quantities. Full database suite: 97 passed, five environment-specific skips. Web build/lint passed.

## M5 · Stock, deliveries and transfers

Migration 0005 adds warehouse-only membership, quarantined batches, field custody, participating warehouse IDs and transfer balances. A transfer has one catalogue item in canonical integer units. Each separate item is a separate transfer. Receiving never counts as household aid. Authorization is checked before idempotent replay. Source approval reserves a selected batch, dispatch reduces on-hand, partial receipt increases destination on-hand and a reasoned loss reduces transit. A physical custody return creates quarantined stock. Existing immediate delivery remains an atomic counter/pickup workflow.

M5 verification passed 99 backend tests at the milestone checkpoint. The web bundle built and passed lint. Subsequent regression cases cover partial pickup and delivery, release, return to quarantine, delivery correction, competing reservations, cross-association transfer receipt, cancellation and recorded loss. A correction writes a negative delivery linked to the original and places the undelivered quantity in field custody. Returning it to a warehouse requires a separate physical check-in.

## M6 · Dashboard and release verification

The coordinator’s Coverage page reads `GET /api/v1/dashboard/summary`. The time selector filters cases by server arrival and reports delivery and need figures for that cohort. Inventory, verified households and volunteer capacity are current balances in the coordinator’s scope. Available stock excludes quarantined and expired batches. Stock and deliveries have separate totals per catalogue item and unit. A household is unreached when it is verified, canonical and has no positive net posted aid. Mesh retries create no additional households or cases.

Migrations 0006–0010 add directory profiles, service areas, account-bound team invitations, explicit household verification, two-party case handoff, attributable need subjects, source links, delivery corrections, GPS fix time, envelope expiry and volunteer availability. A newly reported line can wait for a household or area. The SQL view `assessed_need_subjects` assigns each verified attributable line one household or one area, with household precedence when both are known. Receiving a mesh request never creates a household. Volunteer positions are optional manual inputs, rounded to 0.01 degrees and withheld from coordinator responses after four hours. Withdrawal clears the coordinates. Case handoff requires target acceptance before ownership changes. An invitation exposes only the public reference and participating organizations.

### Reproduction from the repository root

Use the native environment in the [web setup guide](../track-a-web/README.md#integrated-android-gateway-on-a-private-lan) and a configured Android SDK and compatible Gradle JVM. The browser exercises use a built frontend, the installed Playwright package and a local Chromium executable. The tests generate isolated credentials and start private PostgreSQL clusters. They do not use the operational demo database.

```bash
(cd track-a-web/web && npm ci && npm run build && npm run lint)
python3 design/generate.py --check
CHROMIUM_PATH=/usr/bin/chromium RELIEF_WEB_REGRESSION=1 \
  track-a-web/.venv/bin/python track-a-web/scripts/test_postgres.py
RELIEF_ANDROID_LOOP=1 track-a-web/.venv/bin/python track-a-web/scripts/test_postgres.py tests/test_device_gateway.py
(cd track-b-mobile && CHROMIUM_PATH=/usr/bin/chromium RELIEF_EVIDENCE="$PWD/../docs/evidence" \
  ./mobile/gradlew -p mobile --offline -PcaptureEvidence :core:platformInteropTest :app:testDebugUnitTest :core:test :app:assembleDebug)
# The reference-gateway test also needs the Track B Python dependencies on PATH.
(cd track-b-mobile && ./mobile/gradlew -p mobile --offline :core:interopTest)
(cd track-a-web/backend && ../.venv/bin/python -m app.demo_cli export-openapi ../protocol/openapi.json)
```

| Verification on 11 December 2026 | Actual result |
|---|---|
| Native PostgreSQL suite with original browser workflows enabled | 110 passed, 10 skipped. Eight skips use the Kotlin driver, one uses the live Android harness, and one requires the isolated Docker network profile. The first nine passed separately. One Starlette test-client deprecation warning. |
| Kotlin protocol → FastAPI → PostgreSQL → Kotlin, including Chromium | 8 passed. Covered trusted TLS, concurrent carriers, signed field observations, key retirement, rollback after signing, triage, assignment, acceptance, progress and merging household records with separate SOS cases and a posted delivery. |
| Android Room and HTTPS round trip | Passed. A created a request offline. B stored the original and reopened its database. C received those bytes, called the real Android `Gateway.sync` with a test CA, and carried the receipt and staff triage update back through B to A. Only C contacted the server. A verified and decrypted the result. The encounters were deterministic. |
| Original browser regression | All three Playwright scenarios passed on the disposable native server, including the prior coordination and volunteer delivery flow. |
| Android build and host tests | Version 1.1 debug APK built with versionCode 2. Core has eight tests. The regular app run passed the v1-to-v2 live Room migration, two durable-storage tests and three Compose tests, including an Arabic 360-dp configuration at 150% font scale. The opt-in Android network test ran separately. Independent Python-receiver interoperability passed. |
| Schema and recovery | Clean migration to head passed. A disposable database created at 0001 with an existing organization and household was upgraded, archived using pg_dump and restored into another database. Existing data and a database constraint were checked after restore. Separately, the Android migration opened a v1 database containing a queued golden packet, preserved its original bytes and initialized its retry fields. |
| Build, interface and evidence | Web production build, ESLint and token parity passed. Chromium tested English desktop, Arabic narrow layout, keyboard navigation and page width. Real screenshots are linked in the [interface report](design-system.md). |
| Physical and independent checks | `adb devices -l` listed zero devices. Physical Nearby exchange, device TLS setup, hardware Keystore, TalkBack and U01 independent walkthrough are NOT RUN. |

### Acceptance evidence

**PASS** refers to the stated environment. **PARTIAL** identifies the part exercised and what remains. **NOT RUN** identifies an unperformed gate. Automated evidence lives in [backend tests](../track-a-web/backend/tests), the [Kotlin protocol driver](../track-b-mobile/mobile/core/src/test/kotlin/dz/connectedrelief/protocol/Interop.kt), [Android UI and network tests](../track-b-mobile/mobile/app/src/test/java/dz/connectedrelief/app) and the [browser exercise](../track-a-web/web/e2e/mesh-browser.mjs).

| ID | Result | Evidence |
|---|---|---|
| T01 | PASS | Compose first launch and offline save without account. Room persisted the case. |
| T02 | PASS, deterministic transport | Android A–B–C test restarts B and uses C’s real HTTPS client. |
| T03 | PASS | Real Kotlin SOS decrypted by the Python adapter. Owner opened signed encrypted returns. |
| T04 | PASS | Concurrent duplicate POSTs produced one case, one event, two need lines and identical receipt bytes. |
| T05 | PASS | Two valid signed field envelopes with the same ID and different bytes produced a conflict. |
| T06 | PASS | Altered envelopes and invalid recipients/signatures rejected in protocol and platform suites. |
| T07 | PASS | Reposting committed original bytes returned the stored complete outcome. |
| T08 | PASS | Injected database interruption after signing caused a rollback and 503. Retrying committed once. |
| T09 | PASS, v1 contract | Consecutive valid, invalid and valid packets had independent outcomes. V1 uploads one event per HTTP request. |
| T10 | PASS | UPDATE returned 425 before CREATE and then applied to the same incident. |
| T11 | PASS | Cancellation before CREATE plus an unrelated owner using the same request identifier never suppressed the legitimate case. |
| T12 | PASS | Coordinator confirmation required. Unissued reservations released and completed delivery history preserved. |
| T13 | PARTIAL | Stale and out-of-order backend snapshots, wire time bounds, local expiry rules and location timestamp covered. Extreme physical clock drift remains unmeasured. |
| T14 | PASS | Independent polling carrier and return through B to original owner. An unrelated owner could not decrypt. |
| T15 | PASS, configured roster | Altered and duplicate returns covered. Removing the field signer from the root-signed directory rejected its next upload and removed it from dissemination. Offline devices need the updated roster. |
| T16 | PASS | Per-request authenticated cursor, changed scope rejected, replay yields identical ciphertext. |
| T17 | PASS | Anonymous TLS client received 401 for staff inbox. |
| T18 | PASS | Pending membership, live-session suspension and foreign organization, incident and household lookups covered. |
| T19 | PASS | A coordinator with the volunteer’s own user ID could not verify that user’s declared medical skill. Another authorized coordinator could. |
| T20 | PASS | Two concurrent assignment attempts with the same case version yielded one lead and one 409. Winning operation replayed. |
| T21 | PARTIAL | Signed assignment, acceptance and start verified by Kotlin. Existing task workflow tests exercise completion. Physical volunteer operation remains pending. |
| T22 | PASS, token lookup | Scoped lookup, rotation and obsolete-token rejection. Camera scanning a printed code remains a device check. |
| T23 | PASS | Two independently signed SOS requests stayed separate. A coordinator merged their household records after one posted delivery. Both cases and their shared history remained visible, the moved case required review, and the database reported two cases, one linked household and one delivery. |
| T24 | PASS | Ten litres requested, four delivered, remaining six. Delivered the remaining six across two reservations, leaving zero. |
| T25 | PASS | Two requests for seven against ten produced one success and one conflict. |
| T26 | PASS | Expired and quarantined batches excluded from usable stock and dispatch. Warehouse and coverage read back actual balances. |
| T27 | PASS | Reserve ten, issue eight, deliver four, release two, return four to quarantine. |
| T28 | PASS | Concurrent duplicate deliveries, repeated custody-delivery confirmation, changed transfer-receipt payload and compensating delivery correction covered by logistics/concurrency suites. |
| T29 | PASS | Dispatch ten, receive six and four. No beneficiary delivery was created by transfer receipt. |
| T30 | PASS | Cancel before dispatch and close a partially received shipment with documented loss. |
| T31 | PASS | Distinct incident/household counts, unit-specific quantities, verified/unreached, scope and capacity checks. |
| T32 | PASS, Chromium | Arabic narrow inbox, usable list without a map or external service. |
| T33 | PARTIAL | Size bounds, strict CBOR, quota with Retry-After, expired session and CSRF exercised. Independent security assessment remains pending. |
| T34 | PASS | Simulated interruption after status signing retained pending work and produced identical subsequent pages. |
| T35 | PASS, host | Reopened Room relay, persisted cases, and repeatable post-commit polls tested. |
| T36 | PASS at protocol boundary | Direct accountless upload and anonymous Android carrier use identical bytes and endpoint. |
| T37 | PASS | Native upgrade, dump and restore into a fresh database with identity and constraints checked. |
| T38 | PASS, automated and visual | Token generation, status mapping and actual Android/web captures. |
| T39 | PARTIAL | First-launch local save without location passed. Physical permission-denial dialog and device GPS recovery NOT RUN. |
| T40 | PASS, host | Three primary actions from home, explicit local save and idempotent repeated submission. Restart behavior covered by Room tests. |
| T41 | PARTIAL | Relay storage differs from destination receipt, stale revisions ignored, cancellation waits for review. Full physical delayed/expired screen sequence NOT RUN. |
| T42 | PARTIAL | Arabic Android at 150% text size and narrow RTL Chromium exercised. Full OS magnification and mixed-direction screen-reader review NOT RUN. |
| T43 | PARTIAL | Keyboard navigation, labeled controls, automated contrast comparisons and focusable case link exercised. Human assistive-technology evaluation NOT RUN. |
| T44 | PASS for exercised layouts | Desktop and narrow RTL browser inbox and case reading without a map, narrow Android essential action navigation. |
| T45 | PARTIAL | Browser staff login, teams, household verification, stock history and prior volunteer flow, plus API denial/retry/conflict checks. Exhaustive per-role failure-state walkthrough NOT RUN. |
| U01 | NOT RUN | Requires an independent participant. No timings, participant observations or radio results have been inferred from automation. |

### Android 1.2 offline receipt follow-up

The phone that carries a new SOS now wakes its HTTPS gateway worker as soon as the local transaction commits. Nearby buffers early frames from accepted connections, and the exchange retains a pending inventory change across its advertisement throttle. The source verifies each return against the exact request revision. It shows a local notification on first confirmation and identifies the platform when its signed confirmation follows a field responder’s. Opening the notification leads to the original request. A peer’s storage acknowledgment alone leaves the request waiting for its destination.

The Android debug build and host suites passed with nine protocol tests and seven app tests. The notification regression covers a storage acknowledgment, an earlier revision, a carrier, the first field receipt, the subsequent platform receipt, and repeated confirmations. The network-enabled test runs separately against FastAPI and disposable PostgreSQL. It uses the production Room spool and HELLO, INVENTORY, WANT, DATA and ACK frames in both directions. In the two-phone scenario only the carrier contacts the backend. The sender remains unconfirmed during separation and changes to confirmed on re-encounter. The three-phone scenario also reopens the intermediate carrier’s database before returning the receipt and checks the signed triage update.

The encounters were simulated. No physical phones were attached for a radio or lock-screen test. The [two-phone walkthrough](../track-b-mobile/README.md#two-phone-test-with-the-web-platform) covers the gateway address, radio settings and expected on-device states.

### Android 1.4 Wi-Fi Direct integration

Both phones need version 1.4 for this test. The redesigned Android app discovers peers with Wi-Fi Direct and exchanges the existing encrypted messages over TCP. The gateway still submits requests over HTTPS. The sender shows destination confirmation after it receives and verifies a signed receipt.

The debug APK built successfully. All 9 core tests and 21 Android tests passed in the ordinary run. The remaining Android test requires a live gateway and passed in a separate run against HTTPS and PostgreSQL. That test exercised a simulated multi-hop exchange, a carrier restart and the return of a signed update. The independent protocol interoperability check and all 8 platform interoperability cases also passed. Wi-Fi Direct group formation and delivery on physical phones remain unverified. See the [two-phone walkthrough](../track-b-mobile/README.md#two-phone-test-with-the-web-platform).

### Android 1.4.1 automatic SOS relay

The sender and carrier can enable relay from Home. A sender can also enable it immediately after saving a request. Once enabled, the foreground service discovers compatible peers and exchanges stored requests automatically. A fresh DNS-SD advertisement remains eligible for a connection for 90 seconds even if Android supplies an empty or delayed peer list. The service checks for an existing Wi-Fi Direct group when its channel opens. Pausing the service releases its network callback and leaves the repository’s upload wake-up channel available for the next service instance.

The discovery regression exercised an unidentified peer, an expired advertisement and a fresh compatible advertisement with an empty peer list. Only the fresh advertisement triggered an invitation. A separate HTTPS/PostgreSQL regression paused and restarted the Android gateway loop, delivered a new synthetic SOS to that carrier in a simulated encounter and observed an automatic upload. The coordinator inbox API returned exactly one matching SOS, and the offline sender verified the receipt on encounter. The public test portal also accepted an empty CBOR update poll using an Android user agent.

The debug APK built successfully. All 9 core tests and 22 Android tests passed, and the opt-in Android gateway test passed separately against PostgreSQL. The independent wire check and all 8 platform interoperability cases passed. The APK’s public trust assets matched the group configured on the test portal. No physical phones were attached during verification. Device pairing, Android invitation prompts and radio range remain for the [two-phone walkthrough](../track-b-mobile/README.md#two-phone-test-with-the-web-platform).

### Operational boundaries

Android 1.3 adds a build-time HTTPS gateway origin. The live Android/PostgreSQL test passed with the test server’s origin embedded in the APK configuration and no address entered on the carrier. Compose tests passed for automatic selection over a previous trial URL, opting out, re-enabling sync, and manual entry on an unconfigured build. The build rejected a plain HTTP origin. The ordinary debug APK was rebuilt without a permanent address. Deployment is pending selection of that address and a build for the matching mesh group.

- The integration uses manual triage, assignment, stock and transfer operations. Existing optional planning and language-preview code from Track A remains separate. The native launcher runs with inference off.
- The local implementation serves one organization group per gateway deployment. Distribute matching public Android assets and protect the gateway credential. Staff access is session-based, revocable and scoped on each request. See [wire and retention details](mesh-wire-contract.md).
- Each transfer and receipt line uses the catalogue’s integer canonical unit. A multi-item shipment uses one transfer per item. There is no fractional-unit conversion. At that milestone stock alerts used recorded expiry and quarantine. Revision 0014 subsequently added site-defined minimum and maximum levels. An opaque QR can be exported or externally scanned and pasted. Association invitations are account-bound, one-use private codes that expire after 24 hours. Built-in camera scanning and multi-item shipment grouping are outstanding.
- The demo retains identifiable operational data in PostgreSQL and backup archives. Limit it to synthetic records. A deployment needs a chosen case/backup retention period, managed key custody and a human access review before holding real records. Retiring a signing key on the server does not revoke it on phones that still have an older signed directory.
- Historical per-milestone browser screenshots were not recorded at M0–M5. The M6 evidence was captured after the cumulative changes. The unperformed physical, accessibility and independent walkthrough gates remain open.

## Contributor and permission milestones

On 11 December 2026 the running native PostgreSQL database reported PostgreSQL 18.7, Alembic 0010 and 35 application tables before the upgrade. The baseline disposable-cluster suite passed 109 tests and skipped 11. The host had zero attached devices in `adb devices -l`.

Revisions 0011 and 0012 add individual warehouse delegations, field and responder permissions and volunteer declarations. Existing approved warehouse responsibilities migrate into individual site grants. Each newly created warehouse needs delegation. The incremental access, teams, workflow, logistics and historical database restore tests passed 23 tests. Revision 0013 adds donor offers, physical quantities, inspection and an event history. Two additional real-PostgreSQL/API tests passed for partial receipt, duplicate confirmation, adding volunteering later, same-association site isolation and revocation. The contributor frontend built and passed ESLint. The native test command is `track-a-web/.venv/bin/python track-a-web/scripts/test_postgres.py tests/test_contributions.py`.

## Final operational integration, 11 December 2026

| Milestone | Database and workflow changes | Executed evidence |
|---|---|---|
| Authentication and duties, 0011–0012 | Separate donor-only signup, optional later volunteer enrollment, pending declarations and current session grants. Individual warehouse, field and responder grants support overlapping responsibilities. Account suspension invalidates sessions. | Baseline 109 passed and 11 skipped. The first access, teams, logistics and historical-upgrade subset passed 23 tests. Direct API checks covered forged site IDs, revoked duties, self-verification and suspended accounts. |
| Physical contributions, 0013 | Multi-line offers, pickup or drop-off, receiving site, cumulative receipt, inspection, reinspection and transactional lot posting. The donor can follow each decision. | Incremental PostgreSQL receipt and site-delegation cases passed. A six-unit posting retried with the same key produced one batch and one movement. The browser follows donor, coordinator and warehouse sessions through partial receipt. |
| Households, assessments, custody and alerts, 0014 | Local field registration, individual household members, scoped shared deliveries and balances, QR and manual merge, loss accounting, per-site stock limits and notification reads. | Field and cross-association API tests checked registration without an SOS, six of ten delivered, remaining four, correction and shared-data redaction. The browser registered a household, recorded a member and submitted its assessment. |
| Missions and warehouse approval, 0015–0016 | Proposed lead or supporting missions, verified nomination, progress, failure and cancellation. An independent warehouse decision can reserve stock for an authorized coordinator. Source-originated transfers require destination endorsement. | Six focused operational tests passed before the full 117-pass regression. Concurrent last-unit reservations and retried delivery, transfer and stock decisions were exercised with real database transactions. |
| Operational details, 0017 | Stored site status and reported capacity, private contact and support details, dated field fixes and accessibility observations. Household fixes and collective area fixes use separate scopes. Audited sensitive reads retain the actor and object reference. | Eleven focused database and migration cases passed. Further cases checked two-owner merge authorization, expiry between inspection and posting, sensitive-read redaction, and independent medical inspection. |
| PostgreSQL deployment | Separate runtime/migration connections, hosted cookie configuration, scoped snapshot archive, row and sequence verification, conflict refusal and restored-API smoke tests. | Historical 0001 upgrade and populated cross-database rehearsal passed. A Kotlin recipient verified restored signed bytes. The existing PostgreSQL 18.7 project database was backed up at 0010, upgraded to 0017 and served on loopback. |
| Web and mobile integration | Shared components and language tokens, catalogued units, Arabic RTL, coordinated role screens, locally rendered geography and list alternatives. Android uses its existing wire format. | Chromium exercised the real API and database. Kotlin wire cases, Android simulated encounters, HTTPS gateway, return traffic and APK build ran separately from physical radio verification. |

### Humanitarian acceptance scenarios

| Scenario | Result and boundary |
|---|---|
| A · Offline emergency | Passed in simulation. The Android gateway test used persisted encounters and a real HTTPS backend. The Kotlin platform case verified receipt, assignment to an independently verified and explicitly authorized rescue volunteer, acceptance, start and signed return updates. Chromium opened a Kotlin-originated SOS. |
| B · Household without a phone | Passed through browser registration and field assessment and through an API distribution to the registered household. The household needed no account. |
| C · Contribute skills and goods | Passed through the API. One user declared a medical qualification, obtained verification and responder authorization, accepted a mission and offered dressings. An independently verified warehouse inspector accepted the dated batch. |
| D · Donation only | Passed through the browser and API. Ten bottles were offered, eight received and six accepted. The API also rejected a damaged line and prevented duplicate stock posting. |
| E · Duplicate distribution | Scoped history showed the second authorized association the product-specific delivered and remaining amounts. It withheld contact, members and private observations. Separate recurring need records remain eligible. Duplicate confirmation and merge tests preserved the net totals. |
| F · Partial fulfillment | Passed. A ten-blanket need had six confirmed units and four outstanding after delivery. |
| G · Warehouse transfer | Source and destination permission checks, source reservation, physical dispatch and destination receipt passed in PostgreSQL. Chromium also followed administrator delegation of one site, the manager’s transfer proposal, destination endorsement, reservation, dispatch and confirmed receipt. Partial receipt and documented loss were covered separately. |
| H · Qualified responder | Passed. A declaration alone and subsequent verification alone were each insufficient. An explicit grant allowed acceptance. Revocation blocked further intervention. |
| I · Cancellation | Passed with Kotlin and PostgreSQL. Cancellation-first delivery left a single case requiring review. A cancellation after an intervention started preserved the active case until the coordinator confirmed it. The Kotlin owner verified and decrypted the signed cancellation confirmation. |
| J · Concurrent reservations | Passed. Two separate transactions competing for the last unit produced one successful reservation. |
| K · Association isolation | Passed through direct API calls. An unrelated warehouse and an undelegated site within the same association denied changes. A warehouse-only actor could review a stock request while case access remained restricted. |
| L · Migration rehearsal | Passed between two standard PostgreSQL databases. Reconciliation compared application rows, relationships and sequence state, preserved signed receipts, excluded an unrelated table and refused a second restore into the populated target. Hosted Supabase remains **NOT VERIFIED**. |
| M · Three physical phones | **NOT VERIFIED**. `adb devices -l` reported zero connected devices. Simulated encounters do not establish radio range, Wi-Fi Direct pairing or isolation of the endpoints. |

### Reproduction

From the repository root, the commands below use disposable databases. Set `JAVA_HOME` and `ANDROID_HOME` to installed tools. Set `CHROMIUM_PATH` to the local Chromium executable.

```sh
track-a-web/.venv/bin/python track-a-web/scripts/test_postgres.py tests/test_contributions.py tests/test_backup.py tests/test_database_archive.py
RELIEF_WEB_REGRESSION=1 RELIEF_ANDROID_LOOP=1 RELIEF_EVIDENCE="$PWD/docs/evidence" track-a-web/.venv/bin/python track-a-web/scripts/test_postgres.py -s -ra
(cd track-b-mobile && ./mobile/gradlew -p mobile --offline :core:test :core:interopTest :core:platformInteropTest :app:testDebugUnitTest :app:assembleDebug)
(cd track-a-web/web && npm run build && npm run lint)
(cd track-a-web/backend && ../.venv/bin/python -m app.demo_cli export-openapi ../protocol/openapi.json)
python3 design/generate.py --check
git diff --check
```

The native launcher applies `alembic upgrade head` under the shared advisory lock. The existing project demo used `pg_dump` through the application archive command before migration. Start a dashboard attached to that already-running project database using `track-a-web/.venv/bin/python track-a-web/scripts/local_demo.py --reuse-database`. Its shutdown leaves the database process running. [Deployment and recovery procedure](supabase-deployment.md)

The browser work exposed two test dependencies. Reading a handover form before the preceding server decision had rendered discarded the test's next selection. A new field assessment also changed the seeded inbox count expected by a separate regression. Tests now wait for the persisted status and run the browser projects with fresh fixtures. The operating-details form uses distinct section and address labels. A smoke check against the existing demo also found that the API response schema omitted two computed household counts. The schema and an authenticated route assertion now cover both counts. The live admin, Atlas coordinator, site manager and volunteer accounts each signed in, read their allowed screen data and signed out. The site manager received HTTP 403 from the incident inbox.

Physical phones, human TalkBack testing, an independent operator walkthrough, hosted Supabase and the Docker-specific network-isolation configuration remain unverified. This host has no Docker executable. The map currently sorts each page of 100 authorized records, and time-based stock alerts materialize on a warehouse or notification poll. The printed QR workflow uses an external scanner and authenticated lookup. Transfer records each track one product and source lot. [Requirements matrix](requirements-traceability.md) · [Metric definitions and access rules](roles-and-permissions.md)

### Final verification results

The combined pytest run with the Kotlin test driver, Android HTTPS loop and Chromium enabled passed **132 tests** in 72.76 seconds. The single skip was the Docker network-isolation test. The run emitted one Starlette/AnyIO deprecation warning. The six browser scenarios passed across desktop, operations and mobile projects and are included in that total. Kotlin also ran the strengthened rescue-assignment and signed cancellation case separately and passed. The independent protocol driver passed its cryptographic interoperability and HTTPS checks. The React production build, ESLint, design-token parity and Git whitespace checks passed.

On the existing demo, the administrator overview, coordinator coverage, warehouse inventory and volunteer task APIs each returned HTTP 200 after authentication. The coordinator response included both registered and reached household counts. The warehouse account was refused the incident inbox. The dashboard homepage and database readiness endpoint both returned HTTP 200. Data counts at revision 0017 included seven demo accounts, one household, two warehouses and eight catalogue products. These counts are fixture inventory, not operational impact statistics.

The final offline Gradle rebuild executed all 51 tasks. All nine Kotlin core tests passed. The ordinary Android app unit run passed 22 tests and skipped its live-gateway case, which passed against HTTPS and PostgreSQL in the combined integration run. The debug APK was produced at `track-b-mobile/mobile/app/build/outputs/apk/debug/app-debug.apk`.
