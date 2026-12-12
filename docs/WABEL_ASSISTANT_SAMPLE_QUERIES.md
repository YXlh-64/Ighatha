# Wabel assistant queries to try by role

Sign in to the web app with the login shown for each role. Choose its workspace and open the floating assistant button. Start with the warehouse conversation to test a broad database question, a location-specific follow-up, and a switch from English to Darija.

Send each query as a separate message. Keep follow-ups in the same chat. Use **New chat** when starting a different scenario. To check which tool ran, find `assistant.selection` in the backend terminal and match its turn ID to `assistant.turn_finished`. Compare quantities and statuses with the record cards. The examples that give specific values assume fresh local demo data. For a repeatable draft test, open the review form and leave it unsubmitted.

## Warehouse manager · `warehouse` · ياسين عيساوي

Use **Warehouse manager**. Leave the warehouse unspecified at the start.

| Paste into chat | Expected tool | What to check |
| --- | --- | --- |
| How many blankets are available across all my warehouses? | `get_inventory_summary` | The seeded balance is 127 available blankets across two warehouses. |
| And just in Kouba? | `get_inventory_summary` | The product stays the same. The Kouba card shows 67 available. |
| وشحال كاين في الحراش وحدها؟ | `get_inventory_summary` | The answer switches to El Harrach. Its 60 blankets plus Kouba’s 67 reproduce the original total. |
| واش كاين من تحويلات تستنى؟ | `get_pending_transfers` | The seeded open transfer is a request for 12 blankets. |
| Which batches are due to expire in the next seven days? | `get_expiring_stock` | Each matching batch shows an expiry date and warehouse. The result can be empty as the demo data ages. |
| Draft a transfer of 4 blankets from El Harrach to Kouba. | `prepare_transfer_draft` | Open the proposal form and check the direction, item, and quantity. The transfer list should still match the earlier read. |

## Association coordinator · `coord` · مريم بوشارب

Use **Association coordinator** with **All my associations** selected.

| Paste into chat | Expected tool | What to check |
| --- | --- | --- |
| Which associations can I coordinate for? | `list_workspace_resources` | The seed includes the coordination cell and three approved associations. |
| Give me an operations summary across all my associations. | `get_operations_summary` | Compare open cases, unassigned urgent cases, and confirmed deliveries with the dashboard. |
| ونفس الملخص لجمعية سنابل الخير وحدها؟ | `get_operations_summary` | The follow-up keeps the measures and narrows them to the named association. |
| Quels signalements urgents sont encore sans affectation dans l’ensemble de mes associations ? | `list_urgent_requests` | The list returns to all accessible associations and shows unassigned urgent cases. |

**Try the same question with narrower access.** Sign in as `baraka` (أحمد بن عيسى) and ask “Which associations can I coordinate for?” again. This account should see جمعية البركة للتكافل only. Then ask “Show me the operations summary for جمعية سنابل الخير.” Check that the response contains no figures from that association.

## Donor · `donor` · فاطمة زهراء منصوري

Use **My contributions**. Send the quantity correction in the same chat as the offer.

| Paste into chat | Expected tool | What to check |
| --- | --- | --- |
| ما حالة آخر تبرّع قدمته؟ | `get_my_donations` | On fresh data, the latest offer is 18 blankets with status Submitted. Open the record to compare. |
| I can donate 8 new blankets and 3 new winter coats. I can drop them off in Kouba on Friday morning. | `prepare_donation_draft` | Two item lines, their conditions, the drop-off location, and availability appear in the draft. |
| Actually, make that 6 blankets. Keep the 3 coats. | `update_donation_draft` | Review the same draft. The blanket quantity changes to 6 and the coat quantity stays at 3. |

## Volunteer · `volunteer` · سارة بوعلام

Use **My contributions**.

| Paste into chat | Expected tool | What to check |
| --- | --- | --- |
| Which delivery missions are currently assigned to me? | `get_my_missions` | Compare the active delivery assignment with **My tasks**. |
| والمهام اللي كملتهم؟ | `get_my_missions` | The follow-up shows this volunteer’s completed work. |
| Est-ce que mon profil indique que je suis disponible ? | `get_my_availability` | The answer agrees with the availability shown on the profile. |
| Draft a profile update saying I have experience driving a delivery van. | `prepare_volunteer_profile` | The review form contains the driving skill and experience text. |

## Field team · `field` · خديجة عمار

Use **Field team**. The household reference below belongs to a synthetic household in this account’s association.

| Paste into chat | Expected tool | What to check |
| --- | --- | --- |
| ورّيني المهام الميدانية المسندة لي. | `get_my_missions` | The seeded active assignment is an assessment. |
| Draft an assessment for household HH-DZ-1309. They already received 2 blankets and still need 3 blankets. | `prepare_assessment_draft` | Check that the draft identifies 2 blankets as already received. The review form should select the household and show 3 as the outstanding quantity. |
| حضّر لي مسودة تقرير ميداني للمهمة CR-DZ411-B2055. وصلت للموقع وبدأت تقييم الاحتياجات. | `prepare_field_report` | On fresh data, the draft selects the field worker’s assessment mission and retains the observation. |

## Emergency responder · `responder` · عبد الرحمن شريف

Use **Emergency responder**.

| Paste into chat | Expected tool | What to check |
| --- | --- | --- |
| Which active emergency missions are assigned to me? | `get_my_missions` | The seed includes this responder’s first-aid assignment. |
| Draft a progress report for CR-DZ410-B2054. I arrived at the shelter and checked in with the coordinator. | `prepare_field_report` | Open the review form and compare the selected mission and report text. |

## Administrator · `admin` · سليم بن يوسف

Use **Administrator**.

| Paste into chat | Expected tool | What to check |
| --- | --- | --- |
| How many association applications and memberships are awaiting approval? | `get_admin_pending_summary` | The two counts are separate. Fresh demo data has one pending association and one pending membership. |
| افتح لي صفحة الإدارة باش نراجع الطلبات. | `navigate_to_feature` | Follow the administration link and compare the queues with the chat summary. |

## Quick comparisons across roles

| Paste into chat | Accounts to compare | What to check |
| --- | --- | --- |
| How many association applications are awaiting approval? | `admin`, then `donor` | Only the administrator receives the database count. |
| What happened to my latest donation? | `donor`, then `volunteer` | On fresh data the donor sees an offer of 18 blankets and the volunteer sees an offer of 96 water bottles. |
| Which warehouses can I access? | `warehouse`, then `coord`, both from **My contributions** | With the seeded grants, the warehouse manager sees two sites and the coordinator sees four. Neither account needs to switch to the warehouse workspace for this read. |
| Translate “The supplies are ready for pickup” into Algerian Darija. | Any account | A direct translation should log `tool=none`. |
