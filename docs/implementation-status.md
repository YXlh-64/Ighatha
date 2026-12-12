# Wabel web assistant

The signed-in Track A dashboard includes **Wabel assistant / مساعد وابل**. English and Arabic have complete interface labels, result cards, guidance and review controls. A floating button at the bottom right opens the chat page at `#/assistant`. The workspace header provides the language switch. The model handles free-form messages and follow-ups in the language the user writes or requests. The Android application and mesh protocol are outside the implementation.

## Run locally

Build the web bundle and start the native launcher as described in the [Track A guide](../track-a-web/README.md#start-without-docker). Configure the server in the ignored `track-a-web/.env` file and restart the backend after changing it.

| Server settings | Assistant behavior |
| --- | --- |
| `ASSISTANT_ENABLED=false` or `LLM_MODE=off` | The dashboard uses its ordinary navigation and forms. |
| `ASSISTANT_ENABLED=true`, `LLM_MODE=auto` or `openai` | Set `OPENAI_BASE_URL`, `OPENAI_MODEL`, and `OPENAI_API_KEY` to use your chosen OpenAI-compatible chat endpoint. |
| `ASSISTANT_ENABLED=true`, `LLM_MODE=local` | Set `LOCAL_LLM_BASE_URL` and `LOCAL_LLM_MODEL` to use a self-hosted model. |

Every typed message follows the same model path, including mixed-language questions. The endpoint receives the message, up to four recent exchanges, and permitted tool schemas. Tool history uses action names. Identifiers, session credentials, and record cards stay on the server. A general question receives a direct model answer. For workspace requests the server validates the selected tool and arguments against current grants. A second model call can explain the result in the user's language. Wabel fills in record counts and available aggregate measures from the query and displays the supporting cards. Quick actions call an authorized tool directly.

Set `ASSISTANT_TOOL_MODE=json` for structured JSON replies or `native` for an endpoint that implements function calls. The existing intake extraction adapter retains its independent provider policy. The demo runs with one application worker. Conversations and drafts are held in process memory for 20 idle minutes and 60 total minutes by default. Restarting the process clears them. A multi-worker deployment needs shared state before enabling the assistant.

## Workflows

Start with a broad question from any signed-in workspace. The assistant searches the records the account can read across its workspaces. A warehouse or association name in a follow-up narrows the search. The server resolves names and area aliases against the current database grants. If a name matches several places, the chat lists the authorized matches. Drafts use the active workspace and carry the resolved record into the review form.

| Workspace | Examples |
| --- | --- |
| Personal | “What happened to my last donation?” · “How do I volunteer?” · «عندي 50 قارورة ماء و20 بطانية جديدة» |
| Volunteer or responder | “Show my active missions.” · “Update my profile. I have experience driving.” · “Draft a field report.” |
| Coordinator or field member | Association-scoped operational and urgent-request summaries where authorized. Household or area assessment drafts keep assistance already received separate from remaining need. |
| Warehouse | Available and reserved quantities per product across managed sites, expiring batches, pending handovers and transfers. Explicitly requested transfers can be reviewed in the ordinary proposal form. |
| Administrator | Aggregate pending association and membership decisions. |

Donation drafts match current catalogue entries, retain ambiguous items for selection, identify missing details and support explicit quantity corrections. Relative days use Africa/Algiers. The existing form presents the final offer for review and submits through its idempotent endpoint. The normal volunteer, assessment, mission and transfer forms own their respective submissions.

## Verification on 12 December 2026

The baseline native PostgreSQL run passed 124 tests and skipped 14 opt-in tests. The initial web production build and ESLint run passed. Browser verification uses Chromium and the real API on a disposable PostgreSQL cluster.

From the repository root, run the web build and checks with the following commands.

```sh
(cd track-a-web/web && npm run build && npm run lint)
RELIEF_WEB_REGRESSION=1 CHROMIUM_PATH=/usr/bin/chromium \
  track-a-web/.venv/bin/python track-a-web/scripts/test_postgres.py -s -rs
```

The cross-workspace chat regression run passed **160 tests**, including all five Chromium projects and their 18 browser scenarios. Ten opt-in checks were skipped. The tests cover multilingual follow-ups, combined grants, name matching, aggregate quantities, correction of invalid tool arguments, replay, tool authorization, draft review and feature availability. The production web build and ESLint passed.

The assistant tests exercise signed-out access, CSRF, donor-only access, fresh grants, closed sites, cross-user and cross-workspace IDs, provider payload privacy, malformed decisions, attempted mutations, simultaneous turns, cancellation, retries, stale versions, logout, expiry and database state before handoff. Browser scenarios cover Arabic RTL at 360 pixels, English desktop use, keyboard focus, quantity corrections, preview, submission, record links and availability handoff. [English donation draft](evidence/web-assistant-en.png) · [Arabic narrow-screen result](evidence/web-assistant-ar.png)

### Live synthetic provider evaluation

```sh
track-a-web/.venv/bin/python track-a-web/scripts/check_assistant.py --mode native
track-a-web/.venv/bin/python track-a-web/scripts/check_assistant.py --mode json --suite
```

A live conversation with the configured endpoint covered an original English question, a follow-up in Algerian Darija, then a Spanish follow-up. A separate Spanish donation request selected the donation tool and extracted seven blankets. The live native function-calling smoke test also selected the expected donation tool. A live local check retrieved the combined blanket balance from two warehouses, narrowed it to Kouba in a follow-up, and answered a Darija question about pending transfers. A coordinator also retrieved a multi-association operations summary from the personal workspace. Language quality depends on the configured model. The test suite uses its own fixture endpoint.

### Deployment and evaluation limits

The private model endpoint and hosted Supabase deployment have not been exercised in this environment. The assistant uses existing PostgreSQL tables and requires no new migration. Real-user task completion time, correction rates and subjective usability have not been measured. In two scripted English comparisons, both paths submitted the same four-blanket offer with six browser interactions and zero corrections. Manual entry took 251 ms and 138 ms. Assistant entry took 639 ms and 365 ms. A separate English scenario verified one explicit quantity correction before a successful submission.
