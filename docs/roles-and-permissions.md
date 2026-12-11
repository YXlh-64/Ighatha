# Roles, scopes and screens

Sessions identify people. An approved membership in an approved association enables organizational duties. Each authenticated request reloads its current grants from PostgreSQL. A volunteer profile, a verified qualification and a warehouse delegation can belong to the same member. An active account can donate before joining an organization.

| Actor or capability | Scope and actions | Web or mobile entry point |
|---|---|---|
| Civilian device | Local request identity, new SOS and aid requests, revisions, cancellation, signed delivery and intervention status | Android Home and My requests |
| Relay or gateway | Encrypted store-and-forward, bounded public upload and synchronization. Device keys determine which payloads can be opened | Android mesh and gateway settings |
| Contributor | Own offers, items, collection arrangements and status history. May cancel an unreceived offer, apply for a volunteer profile or submit an association application | Create an account and Contributions |
| Platform administrator | Association decisions, role assignment, account suspension and reactivation, membership approval, aggregate counts and sanitized audit metadata. Case narratives require an operational grant | Administration |
| Coordinator | Approved association membership or an explicit case grant controls triage. Membership, verification, field authorization and warehouse delegation are restricted to the owning organization. Submission to a receiving warehouse requires association review | Inbox, case details, Teams, Households, Contributions and Coverage |
| Delegated warehouse member | Approved membership plus an individual warehouse grant. Inspect and post donations at the assigned site, record stock, set limits, manage transfers and view ledger entries. The transfer directory discloses participating site names | Warehouse, Transfers and incoming Contributions |
| Volunteer | Own approved operational profile, availability, service area and declarations. Only the assigned person can accept, start, decline or report on their task. Custody and deliveries reference its case and need | My tasks |
| Authorized field member | Explicit field permission on an approved membership. Register households and people, look up local records and submit area or household assessments. Case triage, QR rotation, merge and new sharing grants remain coordinator decisions | Households and Field assessments |
| Specialized responder | Approved volunteer profile, independently verified specialty and association responder authorization. Assignment, acceptance and execution check the relevant specialty. Only an active authorized task receives the reported condition in the mission feed | My tasks and provisioned offline responder screen |
| Shared-history reader | A coordinator in an explicitly granted organization can retrieve a household’s net deliveries and remaining confirmed product quantities. Grant does not reveal member details or free-text case reports | Households, opaque QR lookup and aid history |
| Notification recipient | Current subject access is checked on both listing and acknowledgment. Each acknowledgment belongs to one account | Notifications |

A coordinator can delegate site rights to another approved member. A second coordinator or administrator must approve changes to one's own operational duties. Existing approved warehouse access was converted to site-specific grants in revision 0011. Subsequent warehouse creation grants no automatic inventory rights. The account that created a pending association needs administrator approval of the association and its pending coordinator membership.

For inter-warehouse transfers, a destination-originated proposal records the destination's agreement. Source authorization is required to reserve and dispatch a specific usable lot. A source-originated proposal requires destination endorsement first. Each side sees the proposal and can reject it before reservation. A destination manager records actual quantities received or discrepancies. Only physical receipt increases destination stock.

Medical supplies use the health catalogue category. A warehouse inspector accepting such an item needs an independently verified medical skill on an active volunteer profile. The inspector must differ from the donor. Acceptance requires new condition, an unexpired dated batch and a batch reference. This prototype check does not establish jurisdiction-specific pharmaceutical approval.

Offline responder access depends on current provisioned credentials and the intended recipients embedded in the encrypted packet. Offline peers can learn a revocation only after receiving a newer trusted directory or reaching the credential expiry. Previously decrypted information cannot be withdrawn. [Offline trust model](security/README.md) · [Wire contract](mesh-wire-contract.md)

An applicant with a pending volunteer membership may fill out their own profile and submit qualification references. After approval, the volunteer can accept and act on eligible assignments. A warehouse manager can also enroll as a volunteer. Administration and Teams both support site delegation. The operational volunteer profile currently belongs to one association. Other memberships and scoped duties can coexist.

A coordinator can submit a proposed reservation without warehouse privileges. The site manager receives the product, quantity and source site. Approval rechecks the originating coordinator’s case authority, available stock and remaining demand, then creates one reservation. A manager denied case access can still make that decision. A coordinator with explicit authority over both the case and the site may reserve directly. [Reservation review](../track-a-web/backend/app/api/operations.py)

Sharing a household reveals product-specific net distributions and remaining need. Owning field teams can see contact information, relevant support, members and their permitted assessment history. Merging requires write authority over both records and a reason. Collective area coordinates come only from collective assessments. A household fix stays restricted to the authorized household or case view.

## Coverage metric definitions

| Indicator | Count or quantity |
|---|---|
| Open SOS, critical and awaiting assignment | Distinct visible incidents still open. SOS uses the request type. Critical uses reviewed severity when present, otherwise reported severity. Awaiting assignment counts open cases without an active lead. |
| Active and completed missions | Task rows in assigned, accepted, in-progress or reassignment-requested state, and task rows marked done, respectively. Assigned volunteers counts distinct assignees on active tasks. |
| Available volunteers | Active accounts with approved local membership, current availability inside declared time windows, and spare task capacity. |
| Registered, verified, reached and unreached households | Registered counts canonical local household records. Verified requires human verification. Reached requires a positive net delivery of at least one product to a canonical household. The verified-unreached indicator counts verified households still awaiting their first net delivery. Linked households counts distinct household IDs on visible incidents in the selected cohort. |
| Affected population estimate | People reported in a field observation. Different observations may concern the same people. Estimates stay on those assessments, separate from registered or reached household counts. |
| Outstanding and partial needs | Requested quantity less net confirmed deliveries for an assessed product. Partial means some confirmed delivery and a positive remaining need. An outstanding reservation reduces the unallocated amount. It leaves the unmet quantity intact. |
| Confirmed distributions | Positive delivery records counted separately from correction records. Product totals include signed corrections and group by catalogue product and unit. |
| Confirmed donations and received items | Stocked offers counts donations posted to inventory. Item-level physical receipt and inspection acceptance are separate cumulative quantities per product and unit. |
| Inventory and limits | Available is usable on-hand less reserved. Expiring covers dated stock within seven days. Quarantined and expired balances are excluded from available. Below-minimum or above-maximum available stock triggers the site’s configured product alert. |
| Transfers | Pending includes proposals awaiting agreement or reservation, reserved and dispatched transfers, partial receipts and open discrepancies. In transit is dispatched minus received and recorded losses. |
| Humanitarian response and delivery time | Mean minutes per qualifying case from backend arrival to its first assignment acceptance or its first positive physical delivery. Cases without the relevant event contribute no duration. Signed packet receipt measures transport separately. |

Time filters on incident reports use the original arrival cohort. The operations report also filters cases by intake organization, area and needs category. Donation time filters use offer creation and donation area uses the receiving site. Warehouse balances and pending transfers describe current stock and commitments. [Reports](../track-a-web/backend/app/services/reports.py) · [Operations queries](../track-a-web/backend/app/api/operations.py)

Access to a household history, detailed cases containing medical needs or coordinates, and clinical information in an assigned responder’s task feed is audited. The access event contains the actor, resource and timestamp. Concurrent and repeated polling writes one access record per person and resource per fifteen-minute interval. The access entry omits the narrative, coordinates and contact details. [Read audit implementation](../track-a-web/backend/app/services/common.py)
