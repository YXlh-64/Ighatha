# وابل · Wabel

Wabel helps relief associations in Algeria find out **who needs help, who can respond, and what aid has actually arrived**. A family can request help on the web or send an SOS from an Android phone with no internet. Both routes can reach the same coordinator inbox. The web and Android interfaces support English and right-to-left Arabic.

[Open the web demo](https://ighatha.pages.dev/) · [Run it locally](#run-the-web-platform) · [Build the Android app](#build-the-android-app) · [View screenshots](docs/evidence/)

## Follow one request

1. **Ask for help.** Use **Request assistance** on the website without signing in, or **Send an SOS** on Android. A phone can include the person's condition, priority and GPS position when available.
2. **Get it to a destination.** An online phone sends directly to the platform over HTTPS. Offline, it saves the encrypted request. With **Offline relay** enabled, nearby phones can store it and pass it on over Wi-Fi Direct. A provisioned field responder can receive it offline, or a relay can upload it when it regains internet.
3. **Check the receipt.** **Stored by a relay** means another phone has a copy. **The coordination platform received your request** means the backend recorded it and signed a receipt. An offline sender can receive that receipt during a later encounter.
4. **Coordinate the response.** The coordinator opens the case in **Inbox**, checks the urgency and needs, assigns an eligible volunteer or responder, and reserves supplies. Recording a physical delivery updates the household's history and the quantity still needed. The coordinator can then close the case with an outcome.

## Web workspaces and local test accounts

| Workspace | Local login | What you can do |
| --- | --- | --- |
| Coordinator | `coord` | Review SOS requests on the map or in the inbox, including cases without coordinates. Match volunteers by availability and verified skills, approve stock allocations, and track households reached, unmet needs and response times. |
| Single-association coordinator | `baraka` | Try the same workflow with access limited to one association. |
| Field team | `field` | Register households, look them up by reference or QR token, assess an area, and review past distributions and remaining needs. |
| Warehouse manager | `warehouse` | Inspect donations, track available and reserved stock by batch, check shortage and expiry alerts, and transfer supplies between sites. |
| Volunteer | `volunteer` | Set skills and availability, accept an assignment and record delivery. |
| Emergency responder | `responder` | Review assigned interventions that require verified specialist skills. |
| Donor | `donor` | Offer goods and follow the donation through review and physical receipt. |
| Administrator | `admin` | Review associations, approve memberships and check audit history. |

The optional **web assistant** opens from the floating chat button in a signed-in workspace. Ask in any language, for example, “Which warehouses I manage are running low?” It searches across the records your account can access. You can name a warehouse or association to narrow the result. Suggested changes open in the relevant form for review. Connect an OpenAI-compatible endpoint or a local model to enable chat. [Assistant setup](docs/implementation-status.md) · [Example questions by role](docs/WABEL_ASSISTANT_SAMPLE_QUERIES.md)

## Run the web platform

From the repository root, with **Python 3** and **Docker Compose v2** installed, run the following commands.

```bash
cd track-a-web
python3 scripts/init_local.py
docker compose up --build
```

Open [Wabel on localhost](http://localhost:8000). The first start seeds synthetic households, associations and requests. The local accounts above share the password generated in `track-a-web/.env` under `WABEL_PASSWORD`.

To try it, submit a sample request, copy its reference, then sign in as `coord` and find it in **Inbox**. Press Ctrl+C in the terminal to stop the stack. For the foreground launcher using Python, Node.js and PostgreSQL directly, follow the [setup without Docker](track-a-web/README.md#start-without-docker).

## Build the Android app

Use Python 3.10+, JDK 17 or 21, and the Android SDK with Platform 36, Build Tools 35.0.0 and Platform-Tools. Set `JAVA_HOME` and `ANDROID_HOME` for your installation. From the repository root on Linux or macOS, run the following commands.

```bash
cd track-b-mobile
python3 -m venv .venv
.venv/bin/python -m pip install -r tools/requirements.txt
test -f mobile/.demo/public/directory.cbor || .venv/bin/python tools/provision.py
./mobile/gradlew -p mobile :app:assembleDebug
```

Install `track-b-mobile/mobile/app/build/outputs/apk/debug/app-debug.apk` on each participating phone (Android 8.0 or later). Use the **same APK** for all phones in a drill. Senders and relays need no account. A designated offline responder imports a separate private credential.

The app targets the hosted Wabel gateway by default. **A newly generated device group needs a gateway configured with that group's matching credential.** For your own group, start with the [local HTTPS gateway setup](track-a-web/README.md#integrated-android-gateway-on-a-private-lan) or the [hosted gateway instructions](track-b-mobile/README.md#optional-https-gateway). To test entirely offline, keep Wi-Fi on, enable relay and follow the [three-phone drill](track-b-mobile/README.md#three-phone-drill).

## How the parts connect

```mermaid
flowchart LR
    Sender["Android sender"] <-->|Wi-Fi Direct| Relay["Relay phone"]
    Relay <-->|Wi-Fi Direct| Responder["Offline field responder"]
    Sender <-->|HTTPS when online| API["FastAPI gateway and coordination API"]
    Relay <-->|HTTPS when online| API
    Web["Web app on Cloudflare Pages"] <-->|HTTPS| API
    API <--> DB[("PostgreSQL on Supabase")]
```

In the hosted demo, Cloudflare Pages serves the React and TypeScript interface and forwards API requests to FastAPI on Render. PostgreSQL stores cases, stock, assignments and delivery history together. The supply planner uses SciPy/HiGHS to propose allocations for human approval.

The Android app uses Kotlin, Jetpack Compose and Room so a queued request survives a restart. Each request is encrypted for its intended recipients and signed. Relays can carry it without reading its contents. Priority queues, expiry, hop limits and duplicate checks bound forwarding. The backend recognizes repeat uploads of the same signed event and returns its receipt without creating another case. Web access uses hashed passwords, sessions and server-enforced roles. [Roles and permissions](docs/roles-and-permissions.md) · [How an SOS is protected](docs/security/README.md) · [Architecture and data model](docs/backend-and-database-architecture.md)

## Verification and challenge scope

The web workflows have PostgreSQL and browser tests. Android tests cover offline storage, interrupted relay encounters and signed receipts. An Android emulator verified direct delivery to a local gateway and a simulated relay exchange through the hosted platform using one labelled test SOS. The physical three-phone drill and field measurements for range, battery use and delivery time remain open. Use synthetic cases for demonstrations. [Web tests](track-a-web/README.md#5-tests) · [Android tests](track-b-mobile/README.md#automated-verification)

Wabel implements both parts of the DevFest Algiers Connected Relief brief. The submission also calls for a 4–5 page solution document covering comparable tools, architecture, impact and an Algeria pilot, plus a 3–5 minute demonstration video. The team tracks those deliverables separately. The track guides list dependencies and acknowledge development assistance from Claude Code and OpenAI Codex. [Original challenge](docs/2.%20DevFest%20challenge%20-%20Connected%20Relief.pdf) · [Dashboard requirements](track-a-web/docs/dashboard/README.md) · [Submission checklist](track-a-web/README.md#team-submission-checklist-the-team-owns-the-final-submission) · [Design assets](design/README.md)
