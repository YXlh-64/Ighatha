# Ighatha · Connected Relief

Ighatha helps households request relief and helps associations coordinate who responds and what gets delivered. This repository contains both tracks of the DevFest Algiers Connected Relief challenge. Use synthetic data for demonstrations.

| Track | What you can try | Start here |
| --- | --- | --- |
| A · Online web platform | Submit a household’s needs, triage them as a coordinator, reserve stock, assign a volunteer and record deliveries. | [Run the dashboard locally](track-a-web/README.md#start-without-docker) |
| B · Offline Android app | Create an SOS or aid request without internet, carry its encrypted packet between phones and return a signed responder receipt. | [Build and install the Android app](track-b-mobile/README.md#build-and-install) |

## Track A on a laptop

The native launcher uses PostgreSQL, FastAPI and the built React interface. It generates a project-local database, applies migrations and serves the dashboard on loopback. The guide includes first-time setup, demo logins, shutdown and an optional Compose deployment. [Track A guide](track-a-web/README.md)

## Track B on phones

Build one APK for the training group. The sender and relay can participate immediately. Import the generated credential on the designated responder phone. Start with the [one-phone check](track-b-mobile/README.md#one-phone-check), then demonstrate a delayed handoff with the [three-phone drill](track-b-mobile/README.md#three-phone-drill).

## How the tracks fit together

```mermaid
flowchart LR
    S["Android sender"] <-->|"Nearby"| R["Relay phone"]
    R <-->|"Later encounter"| F["Field responder"]
    R <-->|"HTTPS"| G["Track B reference receiver"]
    W["Track A web interface"] <--> A["FastAPI coordination API"]
    A <--> D[("PostgreSQL")]
```

The mobile reference receiver can verify an encrypted upload and return a signed receipt. The dashboard demonstrates its coordination workflow with web submissions and synthetic gateway fixtures. Live delivery from a phone into the dashboard still requires the Track A mesh codec adapter.

The organizer’s brief and the team’s implementation SRS are under `docs/`. Each track contains its own source, fixtures, build files and run instructions. [Challenge PDF](docs/2.%20DevFest%20challenge%20-%20Connected%20Relief.pdf) · [Engineering SRS](docs/Connected_Relief_SRS.md)
