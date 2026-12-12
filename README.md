# وابل · Wabel

Wabel helps households request relief and helps associations coordinate who responds and what gets delivered. This repository contains both tracks of the DevFest Algiers Connected Relief challenge. Use synthetic data for demonstrations.

| Track | What you can try | Start here |
| --- | --- | --- |
| A · Online web platform | Submit a household’s needs, triage them as a coordinator, reserve stock, assign a volunteer and record deliveries. | [Run the dashboard locally](track-a-web/README.md#start-without-docker) |
| B · Offline Android app | Create an SOS or aid request without internet, carry its encrypted packet between phones and return a signed responder receipt. | [Build and install the Android app](track-b-mobile/README.md#build-and-install) |

## Track A on a laptop

The native launcher uses PostgreSQL, FastAPI and the built React interface. It generates a project-local database, applies migrations and serves the dashboard on loopback. The guide includes first-time setup, demo logins, shutdown and an optional Compose deployment. [Track A guide](track-a-web/README.md)

## Track B on phones

Build one APK for the training group. The sender and relay can participate immediately. Import the generated credential on the designated responder phone. Start with the [one-phone check](track-b-mobile/README.md#one-phone-check), then demonstrate a delayed handoff with the [three-phone drill](track-b-mobile/README.md#three-phone-drill).

See the [Wabel design notes](design/README.md) for the supplied logos, shared tokens, typography, illustration and map data.

## How the tracks fit together

```mermaid
flowchart LR
    S["Android sender"] <-->|"Wi-Fi Direct"| R["Relay phone"]
    R <-->|"Later encounter"| F["Field responder"]
    R <-->|"Encrypted CBOR over HTTPS"| A["FastAPI coordination API"]
    W["Track A web interface"] <--> A
    A <--> D[("PostgreSQL")]
```

The Android app and web dashboard share a PostgreSQL-backed coordination gateway. An offline phone creates a signed SOS or aid request. A carrier with network access uploads the original encrypted packet over HTTPS. A coordinator reviews and assigns the case, and the phone can receive a signed receipt and subsequent status through a different carrier. Opening the dashboard, registering a household and recording a stock movement each use the same database.

For a walkthrough of who can read an SOS, what a relay can verify, and how the sender recognizes a genuine receipt, see [How Ighatha protects an offline SOS](docs/security/README.md).

Start with the [native HTTPS setup](track-a-web/README.md#integrated-android-gateway-on-a-private-lan). See the [wire contract](docs/mesh-wire-contract.md), [verification results and remaining gates](docs/implementation-status.md) and [shared interface guide](docs/design-system.md).

The organizer’s brief and the team’s implementation SRS are under `docs/`. Each track contains its own source, fixtures, build files and run instructions. [Challenge PDF](docs/2.%20DevFest%20challenge%20-%20Connected%20Relief.pdf) · [Engineering SRS](docs/Connected_Relief_SRS.md)

## Relief operations and deployment

One contributor account can offer goods, join an association and take on approved field or warehouse duties. The operating guide describes who can review an offer, post inspected goods, assign a mission and confirm delivery. [Roles and permissions](docs/roles-and-permissions.md)

The requirements matrix links the challenge and SRS to screens, API routes and tests. The deployment runbook covers a populated PostgreSQL migration, verification and rollback. [Requirements traceability](docs/requirements-traceability.md) · [Supabase deployment](docs/supabase-deployment.md)
