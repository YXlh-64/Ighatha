# Connected Relief interface contract

The Android home, SOS/aid forms, requests, network, responder inbox and settings use a pine and paper palette, system fonts, a plus mark, labeled line icons and large primary actions. React uses system fonts, a plus mark, Arabic-first logical layouts, role navigation, cards, severity badges and inline validation. Align the web palette with Android and retain the domain-specific navigation on each platform.

| State | English | العربية |
|---|---|---|
| Local save | Saved on this phone | محفوظ على هذا الهاتف |
| Relay storage | Stored by a relay | أبلغ جهاز وسيط عن الحفظ |
| Verified receipt | Destination confirmed | تأكد الاستلام لدى الوجهة |
| TRIAGED | Request reviewed | تمت مراجعة الطلب |
| ASSIGNED | Team assigned | تم تعيين فريق |
| ACCEPTED | Assignment accepted | تم قبول المهمة |
| IN_PROGRESS | Intervention started | بدأ التدخل |
| RESOLVED | Outcome recorded | تم تسجيل النتيجة |
| CANCEL_REQUESTED | Cancellation requested | طُلب الإلغاء |
| CANCEL_CONFIRMED | Cancellation confirmed | تأكد الإلغاء |

Danger denotes urgent or destructive action. Show verified operational progress independently of the local copy, confirmed receipt, expiry and cancellation. A queued request has no guaranteed arrival time. Use text for each meaning, visible keyboard focus, labeled controls and RTL-aware layouts.

The canonical palette and control targets live in `design/tokens.json`. Run `python3 design/generate.py --check` for Android/web palette parity. The web uses an accessible data table and optional list filters without sending coordinates to a map provider. The desktop incident detail now presents reported people and condition alongside the original description.

## Evidence from the integrated build

| Platform and task | Capture |
|---|---|
| Android ready home, English and Arabic | [English home](evidence/android-home-en.png) · [Arabic home](evidence/android-home-ar.png) · [Arabic large text](evidence/android-large-ar.png) |
| Android confirmation before writing the SOS | [Review dialog](evidence/android-confirm-en.png) · [Saved locally](evidence/android-saved-en.png) |
| Desktop coordinator, actual Kotlin SOS and detail | [Inbox](evidence/web-inbox-en.png) · [Incident detail](evidence/web-case-en.png) |
| Arabic coordinator on a narrow viewport | [RTL inbox](evidence/web-inbox-ar.png) |
| Scoped current stock, teams and coverage | [Warehouse](evidence/web-warehouse-en.png) · [Teams](evidence/web-teams-en.png) · [Coverage](evidence/web-coverage-en.png) |

Robolectric rendered the Android views. Chromium used the local HTTPS web application and synthetic PostgreSQL data. The narrow inbox uses a label/value grid to keep the reference, description and flags readable. Browser keyboard activation opened the same case as a pointer. Shared tokens cover colors, type roles, spacing, radius, touch targets and elevation. On the paper surface, measured contrast ratios were 11.55 for body text, 5.93 for muted text, 9.10 for primary, 6.04 for danger, 6.72 for warning, 6.64 for success and 7.47 for information. These measurements cover the listed foreground/background combinations. TalkBack, human readability under stress and physical outdoor use remain untested.

## Contributor, field and warehouse screens

Use the same labelled inputs, primary action and confirmation dialog for mission, handover and inventory decisions. Keep contact details, site observations and coordinates behind expandable sections. Show the household reference or receipt after the server accepts the record. An offer shows quantities promised, physically received and accepted for each product in its catalogue unit. The donor can read the decision history in either language. [Arabic donor view](evidence/web-donation-ar.png) · [Field assessment receipt](evidence/web-field-assessment.png)

Coordinate diagrams use numbered points with a matching text list. Missing observations stay visible in the list. Distances are straight-line kilometres within the current results. Location timestamps refer to the observation. A delivery receipt, operational mission update and confirmed goods delivery each retain a separate label. [Coverage implementation](../track-a-web/web/src/pages/Geography.tsx)
