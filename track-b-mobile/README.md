# وابل · Wabel

**Track B — offline Android relief requests**

When a mobile network goes down, a person can still use Wabel to send an SOS or ask for supplies in English or Arabic. The phone saves the request immediately. A nearby volunteer’s phone can carry an encrypted copy, go out of range, and pass it to a field responder later. A signed receipt can travel back the same way, so the sender can see which version of the request reached a destination.

Wabel does not contact emergency services. Use synthetic incidents and landmarks when checking a deployment. The Android app runs independently of the web dashboard. The existing [Track A dashboard guide](../track-a-web/README.md) covers the web project.

## Build and install

1. Clone this repository using **Code → Local** on GitHub and open a terminal in its root, then run `cd track-b-mobile`. All commands below start in this directory. The commands below use Bash on Linux or macOS.
2. Install Python 3.10 or later and JDK 17 or 21. In Android Studio’s SDK Manager, install **Android SDK Platform 36**, **Build Tools 35.0.0** and **Platform-Tools**. For a terminal build, set `ANDROID_HOME` to your SDK directory and `JAVA_HOME` to the JDK directory. The first build needs internet to download dependencies.
3. Create the device group once, then build the debug APK. Reuse this group when rebuilding for the same phones.

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   python -m pip install -r tools/requirements.txt
   test -f mobile/.demo/public/directory.cbor || python tools/provision.py
   ./mobile/gradlew -p mobile :app:assembleDebug
   ```

4. The installable file is **`mobile/app/build/outputs/apk/debug/app-debug.apk`**. Transfer that same APK to each Android phone, tap the file and choose **Install**. If prompted, allow the file manager or browser you used to install the APK. With an ADB-connected device, you can instead run the command below from `track-b-mobile/`.

   ```bash
   adb install -r mobile/app/build/outputs/apk/debug/app-debug.apk
   ```

5. Open **Wabel**. The app supports Android 8.0 (API 26) or later. Phone-to-phone relay needs Wi-Fi Direct support and Wi-Fi enabled on both phones. Install the Wi-Fi Direct build on every participant. Use **Settings → Language** to switch between English and العربية.

For Android Studio development, provision the group in step 3 first, open the `mobile/` directory in Studio, select JDK 17 or 21 for Gradle, then run the **app** configuration. If a terminal build fails with a bare Java version such as `27.0.1.0.3`, check `./mobile/gradlew -p mobile --version` and point `JAVA_HOME` at JDK 17 or 21.

## Roles and credentials

| Role | How to try it |
| --- | --- |
| Civilian | Open **Send an SOS** or **Request aid** on a fresh install. No account is required. |
| Relay volunteer | Open **Home → Enable relay** and grant the requested permissions. Any participating phone can carry encrypted packets. |
| Field responder | Privately transfer `mobile/.demo/private/responder-1.crkey` to the designated phone. Open **Settings → Import credential**, select that file, then choose **Open responder inbox**. Remove the transfer copy after import. |
| Optional coordination gateway | For the dashboard, start the [native integrated receiver](../track-a-web/README.md#integrated-android-gateway-on-a-private-lan) with the same group as the APK. The standalone reference receiver is also available. |

Provisioning issues one responder credential by default and a signed directory valid for 90 days. For a new group with two responders, use `python tools/provision.py --responders 2` at the provisioning step. The APK packages only the public directory and root public key. Keep the private directory on the organizer’s computer and distribute each responder’s credential only to its assigned phone.

## One-phone check

1. Disconnect the phone from the internet. Choose **Send an SOS**, select an emergency priority, then tap **Send SOS → Confirm and save**. The request timeline should show **Saved locally**.
2. Close and reopen the app. Open **Requests**, select the incident, then **Update request**. Change the count to **2**, review, and save. Reopen the incident to check the updated count. Choose **Request cancellation** and confirm. The history should show **Cancellation requested**.
3. With internet still disconnected, enable Wi-Fi. Choose **Enable relay** on Home or the saved request and grant the requested permissions. With one phone, expect a waiting message on Home and zero connections in **Settings → Relay status**. Use a fresh request for the delivery drill below.

## Three-phone drill

Install the same APK on A (sender), B (relay) and C (responder). Provision C using the table above. Keep mobile data and internet access off, and Wi-Fi on.

| Step | What to do | What to check |
| --- | --- | --- |
| 1. A meets B | Leave C’s relay paused. Enable relay on A and B. On A create and confirm a fresh synthetic SOS. | A progresses from **Saved on this phone** to **Stored by a relay**. |
| 2. B carries the request | Pause A’s relay. Close and reopen the app on B, then check **Settings → Relay status**. | B still has the packet in its relay queue. |
| 3. B meets C | With A still paused, enable relay on B and C. On C open **Settings → Open responder inbox**, select the request, accept it, start the intervention and record a synthetic outcome. | C can read the SOS and record its actions. Allow B and C to exchange the signed updates before separating them. |
| 4. B returns to A | Pause C and bring B back to A. Re-enable A’s relay and open the incident under **Requests**. | A shows **Destination confirmed** for the request revision and displays the responder’s actions and outcome. |

**Stored by a relay** means another phone reported saving a copy. **Destination confirmed** means the source verified a signed receipt from an authorized destination for that revision. A field action is provisional. A cancellation reaches other phones on later encounters and cannot recall a copy already read.

### Two-phone test with the web platform

1. Install the same updated APK on both phones. On **Home**, tap **Enable relay** once on each phone and grant the requested permissions. On **B**, the phone with internet, open **Settings → Gateway / Backend address** and check that online sync is enabled. The installed app supplies the platform address. A can stay offline throughout. Keep Wi-Fi enabled for the Wi-Fi Direct encounter on both phones.
2. Place A and B beside each other and enable Android Location for discovery. On **A**, create a synthetic SOS. Accept the Wi-Fi Direct invitation if Android displays one. Wait for **Stored by a relay**. You can now separate the phones. Sign in to the portal as a coordinator and open **Inbox** while B is online. Look for the SOS with source **Phone gateway**.
3. Bring B back near A with relay still enabled. Open the original request on A. It changes to **Destination confirmed** when the signed receipt arrives. With notifications enabled, A also gets a request update. The phones may exchange the receipt immediately if they stayed nearby. While A is out of range, a later meeting with a phone carrying the receipt is necessary.

If A stays at **Saved on this phone**, check the peer count under **Settings → Relay status** on both phones. Zero peers means they have no active relay connection. If A shows **Stored by a relay**, check B’s internet, saved gateway address and **Last gateway sync**. A fresh SOS stays eligible for forwarding for three hours. A sender beyond direct Wi-Fi range needs a participating phone to come into range and carry the request onward.

## Architecture

An online sender can leave **Offline relay** off. Send an SOS with **Online sync** enabled and open its request details. **Destination received** shows the verified receipt from the coordination platform. Allow notifications for a receipt alert even after leaving the request screen.

```mermaid
flowchart LR
    A["Sender · Compose forms and Room"] <-->|"Wi-Fi Direct / TCP"| B["Relay · persistent encrypted queue"]
    A <-->|"Direct HTTPS when online"| G["Coordination platform · PostgreSQL"]
    B <-->|"Later Wi-Fi Direct encounter"| C["Field responder · inbox and signed replies"]
    B <-->|"HTTPS when reachable"| G
```

The Kotlin protocol module signs each revision and encrypts its contents for the device group’s addressed recipients. Relays exchange packet inventories, prioritize SOS traffic and suppress duplicates. They can see routing metadata such as priority and timing. A relay can delay or drop traffic. Delivery depends on participating phones meeting before expiry. Clearing app data removes the sender’s ownership keys. Offline phones learn about roster changes when they receive an updated build. See the [wire format and trust model](protocol/wire.md).

### Optional HTTPS gateway

The APK uses `https://ighatha.pages.dev` by default, including upgrades from a manually entered address. To target another deployment, set the Gradle property `reliefGatewayUrl` when building the APK. Run this from `track-b-mobile/` after replacing the example host with the real one. Use the same property when assembling the signed release. A CI build can supply it through `ORG_GRADLE_PROJECT_reliefGatewayUrl`.

```bash
./mobile/gradlew -p mobile -PreliefGatewayUrl=https://gateway.example.org :app:assembleDebug
```

With that APK, a relay uses the embedded address on first launch and after upgrades from a manually configured address. Users still choose whether to enable relay and can pause online sync separately in Settings. An explicitly cleared gateway in an older build stays paused until online sync is enabled. For a LAN exercise that needs manual address entry, build with `-PreliefGatewayUrl=`. The server needs a TLS certificate trusted by the installed app and the credentials for the APK’s signed device group.

For the hosted gateway, run `python tools/export_gateway_env.py mobile/.demo/.env.render` from this directory. Import the resulting private file into the Render backend environment and deploy. It contains the gateway credential for this APK’s group. Keep it on the backend. Check that `/api/v1/mesh/trust-directory` returns the same bytes as `mobile/.demo/public/directory.cbor`. Self-hosted installations can continue to use the `RELIEF_MESH_GROUP` directory.

The three-phone drill works entirely offline. To test a phone handing an incident to a server, use the Track B reference receiver. From `track-b-mobile/`, activate the Python environment and run the command below with your LAN interface address and TLS files. The certificate must match the hostname or IP the phone uses and chain to a CA it trusts. The debug build also trusts a local CA installed on the phone.

```bash
source .venv/bin/activate
python tools/gateway.py --host YOUR_LAN_IP --port 8443 \
  --cert /path/to/fullchain.pem --key /path/to/tls-key.pem
```

On a phone with relay enabled, enter the matching HTTPS origin under **Settings → Gateway / Backend address**. Check **Settings → Relay status** for the last successful sync and the source incident for its signed receipt. The reference receiver stores its own SQLite database. To see the same request in the web dashboard and send signed staff updates, point the phone at the [integrated PostgreSQL gateway](../track-a-web/README.md#integrated-android-gateway-on-a-private-lan).

## Libraries and tools

| Component | Libraries and tools used |
| --- | --- |
| Android app | Kotlin 2.1.21, Jetpack Compose and Material 3 for English and Arabic RTL screens, coroutines for asynchronous work, Room 2.7.2 with KSP for persistent queues, Android Keystore for device-local keys. |
| Offline transport | Android Wi-Fi Direct (`WifiP2pManager`), DNS-SD service discovery and length-framed TCP. A foreground service exchanges encrypted packets while relay is enabled. |
| Wire protocol | Kotlin/JVM, Bouncy Castle 1.84, bounded canonical CBOR, Ed25519 signatures, AES-256-GCM encryption and RFC 9180 HPKE for recipient key wrapping. |
| Provisioning and reference receiver | Python, cbor2, cryptography and PyCryptodome, plus standard-library HTTPS and SQLite. |
| Build and verification | Gradle wrapper 8.13, Android Gradle Plugin 8.10.1, Android SDK, ADB, JUnit 4, Robolectric, Compose UI tests and AndroidX Test. OpenAI Codex assisted with Track B implementation, testing and documentation. |

Version pins are in the [Android build](mobile/app/build.gradle.kts), [protocol build](mobile/core/build.gradle.kts), [Gradle plugins](mobile/build.gradle.kts) and [Python requirements](tools/requirements.txt).

## Automated verification

Run from `track-b-mobile/` with the Python environment active. The first command covers the Kotlin protocol, Kotlin/Python HTTPS exchange, Android storage and Compose UI. The second runs the repository tests with Android Keystore on an attached device or running emulator.

```bash
source .venv/bin/activate
./mobile/gradlew -p mobile :core:test :core:interopTest :app:testDebugUnitTest
./mobile/gradlew -p mobile :app:connectedDebugAndroidTest
```

The host tests include a dropped relay acknowledgment, a restarted relay queue and a signed reply returning through the relay. Physical radio range, power use and the live three-phone drill still need device measurements. See the [verification record](docs/implementation-status.md) and the [offline synchronization guide](../docs/backend-and-database-architecture.md#offline).
