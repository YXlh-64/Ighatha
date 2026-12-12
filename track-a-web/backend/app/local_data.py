"""Algerian scenarios confined to a fresh local database. No real affiliations or contact data."""

from datetime import timedelta
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models as m
from .config import get_settings
from .schemas import AssignIn, DeliveryIn, ResolveIn, TaskTransitionIn
from .security import hash_password
from .services.auth import load_principal
from .services.incidents import location_quality, resolve
from .services.inventory import confirm_delivery, manual_reserve
from .services.people import assign, transition

AREAS = [
    ("Bab El Oued", "باب الوادي"),
    ("El Harrach", "الحراش"),
    ("Baraki", "براقي"),
    ("Bordj El Kiffan", "برج الكيفان"),
    ("Birkhadem", "بئر خادم"),
    ("Kouba", "القبة"),
    ("Dar El Beïda", "الدار البيضاء"),
    ("Hussein Dey", "حسين داي"),
]
PRODUCTS = [
    ("food_basket", "Food basket", "قفة مواد غذائية", "food", "kit"),
    ("blanket", "Blanket", "بطانية", "shelter", "piece"),
    ("water_bottle", "Water bottle", "قارورة ماء", "water", "bottle"),
    ("coat", "Winter coat", "معطف شتوي", "clothing", "piece"),
    ("soap", "Soap", "صابون", "hygiene", "bar"),
    ("infant_milk", "Infant formula", "حليب الرضع", "food", "can"),
    ("tent", "Family tent", "خيمة عائلية", "shelter", "piece"),
    ("water_kit", "Drinking water pack", "حزمة مياه للشرب", "water", "kit"),
    ("dressing", "Sealed dressing", "ضماد معقم", "health", "pack"),
]
# The first seven accounts cover each workspace. Privileges come only from memberships and grants.
ACCOUNTS = {
    "admin": "سليم بن يوسف",
    "coord": "مريم بوشارب",
    "warehouse": "ياسين عيساوي",
    "field": "خديجة عمار",
    "responder": "عبد الرحمن شريف",
    "volunteer": "سارة بوعلام",
    "donor": "فاطمة زهراء منصوري",
    "ilyes": "إلياس قاسمي",
    "meriem": "مريم زروقي",
    "rania": "رانيا سعدي",
    "sofiane": "سفيان رحماني",
    "amina": "أمينة حاج علي",
    "baraka": "أحمد بن عيسى",
    "nour": "نور الهدى صالحي",
}


def seed_local(db: Session) -> bool:
    settings = get_settings()
    if not settings.local_seed_enabled:
        raise RuntimeError("Local data requires APP_MODE=local or a configured assistant demo.")
    if db.get(m.AppMeta, "wabel_local_v1"):
        return False
    # Never merge synthetic people, grants or transactions into an in-use database.
    if any(
        db.scalar(select(model.id).limit(1))
        for model in (m.User, m.Organization, m.Area, m.Item, m.Incident, m.Warehouse)
    ):
        raise RuntimeError("Use an empty local database for Wabel. Existing records were left intact.")
    password = settings.local_password
    if not password:
        raise RuntimeError("Run scripts/init_local.py to configure local credentials.")
    now = m.utcnow()
    opened = now - timedelta(days=45)
    users = {
        key: m.User(
            login=key,
            display_name=name,
            password_hash=hash_password(password),
            is_admin=key == "admin",
            created_at=opened,
        )
        for key, name in ACCOUNTS.items()
    }
    areas = [m.Area(name=en, name_ar=ar) for en, ar in AREAS]
    products = {
        code: m.Item(code=code, name=en, name_ar=ar, category=category, unit=unit)
        for code, en, ar, category, unit in PRODUCTS
    }
    db.add_all([*users.values(), *areas, *products.values()])
    db.flush()
    orgs = [
        m.Organization(
            name=name,
            approved=i < 4,
            is_default_intake=i == 0,
            created_at=opened,
            approved_at=opened if i < 4 else None,
            approved_by=users["admin"].id if i < 4 else None,
        )
        for i, name in enumerate(
            [
                "وابل · خلية التنسيق",
                "جمعية البركة للتكافل",
                "جمعية سنابل الخير",
                "جمعية كافل اليتيم",
                "جمعية نور الإحسان",
            ]
        )
    ]
    db.add_all(orgs)
    db.flush()

    def membership(login, group, role, *, field=False, responder=False, pending=False):
        member = m.Membership(
            user_id=users[login].id,
            org_id=orgs[group].id,
            role=role,
            field_authorized=field,
            responder_authorized=responder,
            created_at=opened,
            status="pending" if pending else "approved",
            approved_by=None if pending else users["admin"].id,
        )
        db.add(member)
        return member

    coordinators = [membership("coord", i, "coordinator") for i in range(4)]
    membership("baraka", 1, "coordinator")
    membership("nour", 4, "coordinator", pending=True)
    manager = membership("warehouse", 1, "warehouse_manager")
    people = {}
    teams = [
        m.Team(org_id=orgs[i].id, name=name)
        for i, name in enumerate(["تنسيق الطلبات", "قوافل التضامن", "التوزيع الميداني", "رعاية الأسر"])
    ]
    db.add_all(teams)
    db.flush()
    for login, org, area, skills in [
        ("field", 1, 1, ["assessment", "delivery"]),
        ("responder", 1, 0, ["first_aid", "assessment"]),
        ("volunteer", 1, 2, ["delivery", "driving"]),
        ("ilyes", 2, 3, ["driving", "delivery"]),
        ("meriem", 3, 4, ["childcare", "assessment"]),
        ("rania", 1, 5, ["delivery"]),
        ("sofiane", 2, 6, ["delivery"]),
        ("amina", 3, 7, ["assessment"]),
    ]:
        member = membership(login, org, "volunteer", field="assessment" in skills, responder="first_aid" in skills)
        volunteer = m.Volunteer(
            user_id=users[login].id, org_id=orgs[org].id, area_id=areas[area].id, capacity=3, available=True
        )
        db.add(volunteer)
        db.flush()
        people[login] = volunteer
        db.add(m.TeamMember(team_id=teams[org].id, membership_id=member.id))
        db.add(m.OrganizationArea(org_id=orgs[org].id, area_id=areas[area].id))
        for skill in skills:
            db.add(
                m.VolunteerSkill(
                    volunteer_id=volunteer.id,
                    skill=skill,
                    verified=True,
                    verified_by=users["coord"].id,
                    verified_at=opened,
                )
            )
    sites = []
    lots = {}
    for site_index, (name, org, area, lat, lon) in enumerate(
        [
            ("مخزن البركة · الحراش", 1, 1, 36.714, 3.148),
            ("مخزن البركة · القبة", 1, 5, 36.726, 3.081),
            ("مركز سنابل الخير", 2, 3, 36.744, 3.204),
            ("دار الكفالة", 3, 4, 36.711, 3.036),
        ]
    ):
        site = m.Warehouse(
            name=name,
            org_id=orgs[org].id,
            area_id=areas[area].id,
            latitude=lat,
            longitude=lon,
            operational_status="open",
        )
        sites.append(site)
        db.add(site)
        db.flush()
        for owner in [coordinators[org], *([manager] if org == 1 else [])]:
            db.add(m.WarehouseGrant(warehouse_id=site.id, membership_id=owner.id))
        for j, district in enumerate(areas):
            db.add(m.WarehouseArea(warehouse_id=site.id, area_id=district.id, travel_cost=1 + abs(j - area)))
        for (code, item), amount in zip(products.items(), [48, 64, 240, 21, 90, 4, 9, 30, 47]):
            expiry = now + timedelta(days=6 if site_index == 0 else 94) if code == "infant_milk" else None
            qty = amount + site_index * 3
            lot = m.Lot(warehouse_id=site.id, item_id=item.id, on_hand=qty, expires_at=expiry)
            db.add(lot)
            db.flush()
            lots[site_index, code] = lot
            db.add(
                m.StockMovement(
                    lot_id=lot.id,
                    kind="receipt",
                    quantity=qty,
                    actor_id=users["coord"].id,
                    reason="استلام الدفعة من حملة التضامن",
                    created_at=opened,
                )
            )
        db.add(m.StockThreshold(warehouse_id=site.id, item_id=products["infant_milk"].id, minimum=8, maximum=65))
    db.add(
        m.Transfer(source_wh=sites[0].id, destination_wh=sites[1].id, item_id=products["blanket"].id, requested=12)
    )
    db.flush()
    populate_requests(db, users, areas, orgs, products, people, lots, now)
    populate_offers(db, users, sites, products, now)
    db.add(m.AppMeta(key="wabel_local_v1", value=now.isoformat()))
    db.flush()
    return True


def populate_requests(db, users, areas, orgs, products, people, lots, now):
    coord = load_principal(db, users["coord"])
    # Coordinates are approximate district locations, never addresses of actual families.
    cases = [
        (
            0,
            1,
            "critical",
            36.797,
            3.049,
            "ساحة السوق",
            "تحتاج سيدة مسنّة إلى مسعف في مركز الإيواء.",
            "first_aid",
            1,
            "responder",
        ),
        (
            1,
            1,
            "high",
            36.721,
            3.142,
            "قرب محطة الحافلات",
            "نحتاج إلى حصر احتياجات الأسر بعد تسرّب المياه.",
            "assessment",
            1,
            "field",
        ),
        (
            2,
            1,
            "normal",
            36.669,
            3.097,
            "حي النخيل",
            "نحتاج إلى قفتين من المواد الأساسية لأسرتين.",
            "food_basket",
            2,
            "volunteer",
        ),
        (
            3,
            2,
            "critical",
            36.753,
            3.189,
            "القاعة الرياضية",
            "دخلت المياه إلى بيوتنا ونحتاج إلى خيام تؤوي ثلاث أسر.",
            "tent",
            3,
            None,
        ),
        (
            3,
            2,
            "high",
            36.754,
            3.19,
            "الساحة المقابلة للقاعة",
            "انتقلت أربع عائلات إلى القاعة وتحتاج إلى مياه للشرب.",
            "water_bottle",
            32,
            None,
        ),
        (4, 3, "high", 36.718, 3.047, "حي الإخوة", "نحتاج إلى معاطف شتوية لثلاثة أطفال.", "coat", 3, None),
        (
            5,
            1,
            "normal",
            None,
            None,
            "دار الشباب",
            "تنقصنا مواد النظافة في فضاء استقبال العائلات.",
            "soap",
            15,
            None,
        ),
        (6, 2, "high", 36.71, 3.217, "مركز الاستقبال", "نحتاج إلى بطانيات قبل حلول الليل.", "blanket", 9, None),
        (7, 3, "normal", 36.74, 3.098, "المكتبة البلدية", "تحتاج أسرتنا إلى حليب للرضّع.", "infant_milk", 2, None),
        (2, 1, "normal", 36.675, 3.11, "حي الربيع", "نحتاج إلى أربع بطانيات لأطفالنا.", "blanket", 4, "volunteer"),
        (
            3,
            2,
            "normal",
            36.748,
            3.201,
            "حي الساحل",
            "تحتاج أسرتنا إلى قفة من المواد الغذائية.",
            "food_basket",
            1,
            "ilyes",
        ),
    ]
    for i, (area, org, priority, lat, lon, landmark, message, code, qty, worker) in enumerate(cases):
        at = now - timedelta(minutes=12 + 29 * i)
        item = products.get(code)
        family = None
        if worker and code != "assessment":
            family = m.Family(
                org_id=orgs[org].id,
                opaque_ref=f"HH-DZ-{1307 + i}",
                household_size=3 + i % 5,
                area_id=areas[area].id,
                created_at=at,
                verified_at=at,
            )
            db.add(family)
            db.flush()
            db.add(
                m.HouseholdMember(
                    family_id=family.id,
                    label=["أمينة", "أيوب", "يقين", "محمّد"][i % 4],
                    registered_by=users["coord"].id,
                )
            )
        accuracy = 200 if lat is not None else None
        case = m.Incident(
            public_ref=f"CR-DZ{410 + i}-B{2054 + i}",
            intake_org_id=orgs[org].id,
            family_id=family.id if family else None,
            area_id=areas[area].id,
            source="FIELD" if code == "assessment" else "WEB",
            type="ASSESSMENT" if code == "assessment" else "AID" if priority == "normal" else "SOS",
            lat=lat,
            lon=lon,
            accuracy_m=accuracy,
            fix_at=at if lat is not None else None,
            location_quality=location_quality(lat, accuracy, areas[area].id, landmark),
            landmark=landmark,
            original_text=message,
            reported_severity=priority,
            needs_review=not worker,
            reviewed_severity=priority if worker else None,
            state="TRIAGED" if worker else "RECEIVED",
            arrived_at=at,
            source_created_at=at,
            updated_at=at,
        )
        db.add(case)
        db.flush()
        line = m.Need(
            incident_id=case.id,
            category=item.category if item else "health" if code == "first_aid" else "other",
            kind="goods" if item else "service",
            item_id=item.id if item else None,
            original_label=item.name_ar if item else "إسعافات أولية" if code == "first_aid" else "تقييم ميداني",
            quantity=qty,
            unit=item.unit if item else None,
            created_at=at,
            review_status="confirmed" if worker else "reported",
            reviewer_id=coord.user_id if worker else None,
            reviewed_at=at if worker else None,
        )
        db.add(line)
        db.flush()
        if not worker:
            continue
        if item:
            reservation = manual_reserve(
                db, coord, line.id, lots[0 if org == 1 else 2, code].id, qty, "تجهيز الطرد للتسليم"
            )
        task = assign(
            db,
            coord,
            case.id,
            AssignIn(
                expected_version=case.version,
                volunteer_id=people[worker].id,
                need_id=line.id,
                skill="delivery" if item else code,
            ),
        )
        db.flush()
        if i < 9:
            continue
        assignee = load_principal(db, users[worker])
        transition(db, assignee, task.id, TaskTransitionIn(expected_version=task.version, action="accept"))
        confirm_delivery(
            db,
            assignee,
            DeliveryIn(task_id=task.id, reservation_id=reservation["reservation_id"], quantity=qty),
            str(uuid4()),
        )
        outcome = "تم تسليم الطرد إلى الأسرة."
        transition(
            db,
            assignee,
            task.id,
            TaskTransitionIn(expected_version=task.version, action="complete", outcome=outcome),
        )
        db.flush()
        resolve(db, coord, case.id, ResolveIn(expected_version=case.version, outcome=outcome))
        db.flush()


def populate_offers(db, users, sites, products, now):
    stages = ["SUBMITTED", "UNDER_REVIEW", "ACCEPTED", "AWAITING_HANDOVER", "RECEIVED", "INSPECTED", "STOCKED"]
    for i, (login, code, qty, stage) in enumerate(
        [
            ("donor", "blanket", 18, 0),
            ("volunteer", "water_bottle", 96, 1),
            ("meriem", "coat", 12, 3),
            ("donor", "food_basket", 24, 4),
            ("volunteer", "soap", 42, 6),
        ]
    ):
        at = now - timedelta(days=i + 1)
        site = sites[0]
        row = m.Donation(
            donor_id=users[login].id,
            org_id=site.org_id,
            method="dropoff",
            warehouse_id=site.id if stage >= 2 else None,
            status=stages[stage],
            version=stage + 1,
            location=site.name,
            availability="السبت بعد صلاة الظهر",
            created_at=at,
        )
        db.add(row)
        db.flush()
        line = m.DonationItem(
            donation_id=row.id,
            item_id=products[code].id,
            offered=qty,
            condition="new",
            received=qty if stage >= 4 else 0,
            accepted=qty if stage >= 5 else 0,
        )
        if stage == 6:
            lot = m.Lot(warehouse_id=site.id, item_id=products[code].id, on_hand=qty)
            db.add(lot)
            db.flush()
            line.lot_id = lot.id
            db.add(
                m.StockMovement(
                    lot_id=lot.id,
                    kind="receipt",
                    quantity=qty,
                    actor_id=users["warehouse"].id,
                    reason="تبرع عيني",
                    created_at=at + timedelta(hours=stage),
                )
            )
        db.add(line)
        db.flush()
        for index, status in enumerate(stages[: stage + 1]):
            actor = login if not index else "coord" if index < 4 else "warehouse"
            db.add(
                m.DonationEvent(
                    donation_id=row.id,
                    actor_id=users[actor].id,
                    status=status,
                    quantities={str(line.id): qty} if index >= 4 else {},
                    created_at=at + timedelta(hours=index),
                )
            )
