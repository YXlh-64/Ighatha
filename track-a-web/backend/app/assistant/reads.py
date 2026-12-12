"""Read projections contain only fields needed by result cards. They never enter model context."""

from datetime import date, datetime, time, timedelta
from sqlalchemy import func, select
from ..models import (
    ACTIVE_TASK_STATES,
    Donation,
    Item,
    Membership,
    Organization,
    Task,
    Transfer,
    Volunteer,
    utcnow,
)
from ..services import incidents, inventory, reports
from ..services.donation_reads import donation_scope, lines
from ..services.logistics import transfer_query
from ..services.people import own_task_query
from .drafts import ZONE
from .knowledge import localized
from .schemas import Card, Fact, Result


def information(lang, title, cards, target, count=None, metrics=None):
    if count == 0:
        title += localized(
            lang,
            " · No matches in your current scope.",
            " · لا توجد نتائج مطابقة في نطاقك الحالي.",
        )
    result = Result(
        type="information",
        message=title,
        count=count,
        as_of=utcnow(),
        cards=cards,
        actions=[target],
    )
    result._metrics = metrics or {}
    return result


def page(db, query, args, order, dates=None):
    if dates is not None:
        for name in ("start", "end"):
            value = getattr(args, name)
            if value:
                day = date.fromisoformat(value) + timedelta(days=int(name == "end"))
                bound = datetime.combine(day, time.min, ZONE)
                query = query.where(
                    dates >= bound if name == "start" else dates < bound
                )
    count = db.scalar(select(func.count()).select_from(query.subquery()))
    return count, db.scalars(query.order_by(*order).limit(args.limit)).all()


def period(args):
    if args.start or args.end:
        return f" · {args.start or '…'} — {args.end or '…'} (Africa/Algiers)"
    return ""


def donations(db, c, args, lang, text):
    own = c.scope.workspace == "personal"
    target = "donations" if own else "incoming"
    query = select(Donation).where(
        donation_scope(c.p, "mine" if own else "incoming", warehouse_id=c.scope.site_id)
    )
    closed = ("STOCKED", "CANCELLED", "REJECTED")
    status = args.status if own else "pending"
    if status == "pending":
        query = query.where(Donation.status.not_in(closed))
    elif status != "all":
        query = query.where(
            Donation.status
            == {
                "completed": "STOCKED",
                "cancelled": "CANCELLED",
                "rejected": "REJECTED",
            }[status]
        )
    total, rows = page(
        db, query, args, [Donation.created_at.desc(), Donation.id], Donation.created_at
    )
    cards = []
    for i, row in enumerate(rows):
        facts = [
            Fact(
                label=product.name_ar if lang == "ar" else product.name,
                value=line.offered,
                unit=product.unit,
            )
            for line, product in lines(db, row)
        ]
        cards.append(
            Card(
                evidence_id=f"D{i + 1}",
                label="con.title",
                value="con." + row.status,
                facts=facts,
                record_id=row.id,
                target=target,
            )
        )
    title = (
        localized(lang, "Your donation offers", "عروض تبرعك")
        if own
        else localized(lang, "Pending offers", "العروض قيد المتابعة")
    )
    return information(lang, title + period(args), cards, target, total)


def missions(db, c, args, lang, text):
    q = own_task_query(c.p)
    space = c.scope.workspace
    if space in ("responder", "field"):
        specialist = Task.skill.in_(("medical", "rescue", "first_aid"))
        q = q.where(
            Task.skill.in_(c.p.responder_skills)
            if space == "responder"
            else ~specialist
        )
    if args.status == "active":
        q = q.where(Task.state.in_(ACTIVE_TASK_STATES))
    elif args.status == "completed":
        q = q.where(Task.state == "done")
    count, rows = page(db, q, args, [Task.created_at.desc(), Task.id], Task.created_at)
    target = {"personal": "tasks", "field": "field", "responder": "emergency"}[space]
    cards = [
        Card(
            evidence_id=f"M{i + 1}",
            label="skill." + r.skill,
            value="task." + r.state,
            record_id=r.id,
            target=target,
        )
        for i, r in enumerate(rows)
    ]
    return information(
        lang,
        localized(lang, "Your assigned missions", "المهام المسندة إليك") + period(args),
        cards,
        target,
        count,
    )


def urgent(db, c, args, lang, text):
    result = incidents.list_incidents(
        db, c.p, view=args.assignment + "_urgent", limit=args.limit
    )
    cards = [
        Card(
            evidence_id=f"R{i + 1}",
            label=r["public_ref"],
            value="state." + r["state"],
            record_id=r["id"],
            target="inbox",
        )
        for i, r in enumerate(result["items"])
    ]
    return information(
        lang,
        localized(lang, "Urgent requests", "الطلبات العاجلة"),
        cards,
        "inbox",
        result["total"],
    )


def operations(db, c, args, lang, text):
    r = reports.analytics(db, c.p, args.hours)
    labels = [
        ("open_incidents", "Open cases", "الحالات المفتوحة"),
        ("unassigned_urgent", "Unassigned urgent cases", "حالات عاجلة غير مسندة"),
        ("confirmed_deliveries", "Confirmed deliveries", "التسليمات المؤكدة"),
    ]
    cards = [
        Card(evidence_id=f"O{i + 1}", label=localized(lang, en, ar), value=str(r[key]))
        for i, (key, en, ar) in enumerate(labels)
    ]
    title = localized(lang, "Operations summary", "ملخص العمليات")
    if args.hours:
        title += f" · {(r['generated_at'] - timedelta(hours=args.hours)).isoformat(timespec='minutes')} — {r['generated_at'].isoformat(timespec='minutes')}"
    return information(
        lang, title, cards, "coverage", metrics={key: r[key] for key, _, _ in labels}
    )


def directory(db, c, args, lang, text):
    resources = c.managed_sites if args.resource == "warehouse" else c.organizations
    names = sorted(r.name for r in resources)
    title = (
        localized(lang, "Your warehouses", "مخازنك")
        if args.resource == "warehouse"
        else localized(lang, "Your associations", "جمعياتك")
    )
    return Result(
        type="information",
        message=title,
        as_of=utcnow(),
        count=len(names),
        cards=[
            Card(
                evidence_id=f"E{i}",
                label="stock.site" if args.resource == "warehouse" else "space.org",
                value=name,
            )
            for i, name in enumerate(names[: args.limit], 1)
        ],
    )


def stock(db, c, args, lang, text, *, expiring=False):
    sites = inventory.list_warehouses(db, c.p)
    by_product = {}
    batches = []
    now = utcnow()
    product_ids = None
    if args.product:
        product_ids = {item["id"] for item in inventory.list_items(db, args.product)}
    for site in sites:
        rows = site["stock"]
        if product_ids is not None:
            rows = [row for row in rows if row["item_id"] in product_ids]
        items = {row["item_id"]: row for row in rows}
        for row in rows:
            if row["item_id"] not in by_product:
                by_product[row["item_id"]] = dict(row)
            else:
                total = by_product[row["item_id"]]
                total["available"] += row["available"]
                total["reserved"] += row["reserved"]
        if expiring:
            batches.extend(
                (lot, items[lot["item_id"]], site["name"])
                for lot in site["lots"]
                if lot["item_id"] in items
                and lot["available"] > 0
                and lot["expires_at"]
                and now < lot["expires_at"] <= now + timedelta(days=7)
            )

    name = "name_ar" if lang == "ar" else "name"
    if expiring:
        batches.sort(key=lambda entry: (entry[0]["expires_at"], entry[0]["id"]))
        cards = [
            Card(
                evidence_id=f"B{i}",
                label=item[name],
                value=lot["expires_at"].date().isoformat(),
                facts=[
                    Fact(label="stock.site", value=site),
                    Fact(
                        label="res.available", value=lot["available"], unit=item["unit"]
                    ),
                ],
            )
            for i, (lot, item, site) in enumerate(batches[: args.limit], 1)
        ]
        return information(
            lang,
            localized(
                lang,
                "Usable batches expiring within seven days",
                "دفعات متاحة تنتهي خلال سبعة أيام",
            ),
            cards,
            "warehouse",
            len(batches),
        )

    coverage = (
        sites[0]["name"]
        if len(sites) == 1
        else localized(
            lang, f"Across {len(sites)} warehouses", f"إجمالي {len(sites)} مخازن"
        )
    )
    ordered = sorted(by_product.values(), key=lambda row: (row[name], row["code"]))
    cards = [
        Card(
            evidence_id=f"S{i}",
            label=item[name],
            value=coverage,
            facts=[
                Fact(label="res." + key, value=item[key], unit=item["unit"])
                for key in ("available", "reserved")
            ],
        )
        for i, item in enumerate(ordered[: args.limit], 1)
    ]
    return information(
        lang,
        localized(lang, "Warehouse inventory", "مخزون المستودع") + " · " + coverage,
        cards,
        "warehouse",
        len(ordered),
        metrics={key: ordered[0][key] for key in ("available", "reserved")}
        if len(ordered) == 1
        else {},
    )


def transfers(db, c, args, lang, text):
    q = transfer_query(c.p).where(
        Transfer.state.in_(
            (
                "requested",
                "awaiting_destination",
                "reserved",
                "dispatched",
                "partially_received",
                "discrepancy",
            )
        )
    )
    count, rows = page(db, q, args, [Transfer.created_at.desc(), Transfer.id])
    cards = []
    for i, row in enumerate(rows):
        item = db.get(Item, row.item_id)
        cards.append(
            Card(
                evidence_id=f"T{i + 1}",
                label=item.name_ar if lang == "ar" else item.name,
                value="tr." + row.state,
                facts=[Fact(label="req.qty", value=row.requested, unit=item.unit)],
                target="transfers",
            )
        )
    return information(
        lang,
        localized(lang, "Pending transfers", "التحويلات المعلقة"),
        cards,
        "transfers",
        count,
        metrics={"requested_quantity": rows[0].requested} if count == 1 else {},
    )


def availability(db, c, args, lang, text):
    v = db.get(Volunteer, c.p.volunteer_profile_id)
    card = Card(
        evidence_id="V1",
        label="tasks.available",
        value=localized(lang, "Yes", "نعم")
        if v.available
        else localized(lang, "No", "لا"),
        facts=[
            Fact(label=localized(lang, en, ar), value=d.isoformat(timespec="minutes"))
            for en, ar, d in (
                ("From", "من", v.available_from),
                ("Until", "إلى", v.available_until),
            )
            if d
        ],
    )
    return information(
        lang,
        localized(lang, "Your declared availability", "فترة توفرك المصرّح بها"),
        [card],
        "tasks",
    )


def admin(db, c, args, lang, text):
    c.p.require_admin()
    rows = [
        (
            localized(lang, "Association applications", "طلبات الجمعيات"),
            select(func.count(Organization.id)).where(
                ~Organization.approved, Organization.suspension_reason.is_(None)
            ),
        ),
        (
            localized(lang, "Pending memberships", "العضويات المعلقة"),
            select(func.count(Membership.id)).where(Membership.status == "pending"),
        ),
    ]
    return information(
        lang,
        localized(lang, "Pending decisions", "القرارات المعلقة"),
        [
            Card(evidence_id=f"A{i + 1}", label=label, value=str(db.scalar(q)))
            for i, (label, q) in enumerate(rows)
        ],
        "admin",
    )
