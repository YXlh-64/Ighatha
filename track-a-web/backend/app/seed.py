"""Deterministic synthetic demo data (fictional places, people and stock). Runs once."""
from __future__ import annotations

import logging
import secrets
import uuid
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .models import (
    AppMeta,
    Area,
    Family,
    Item,
    Lot,
    Membership,
    Organization,
    StockMovement,
    User,
    Volunteer,
    VolunteerSkill,
    Warehouse, WarehouseGrant,
    WarehouseArea,
    utcnow,
)
from .security import hash_password

log = logging.getLogger("relief.seed")
NS = uuid.UUID("6f1c1d1e-8f3a-4c55-9a43-2f6d3c1b0a00")


def did(name: str) -> uuid.UUID:
    """Stable IDs so fixtures, tests and the UI developer share the same references."""
    return uuid.uuid5(NS, name)


ORGS = [
    ("org.intake", "Relief Coordination Cell (demo)", True, True),
    ("org.atlas", "Atlas Association (demo)", True, False),
    ("org.amel", "Amel Association (demo)", True, False),
    ("org.pending", "Sunrise Association (demo, pending)", False, False),
]
AREAS = [
    ("area.school", "School Quarter", "حي المدرسة"),
    ("area.hall", "Hall Quarter", "حي القاعة"),
    ("area.river", "Riverside", "حي الوادي"),
]
ITEMS = [
    ("water_kit", "Water kit", "عدة ماء", "water", "kit"),
    ("blanket", "Blanket", "بطانية", "shelter", "piece"),
    ("dressing", "Sealed dressing", "ضماد مغلف", "health", "pack"),
    ("coat", "Coat", "معطف", "clothing", "piece"),
    ("soap", "Soap", "صابون", "hygiene", "bar"),
    ("infant_milk", "Infant milk", "حليب الرضع", "food", "can"),
    ("water_bottle", "Water bottle", "قارورة ماء", "water", "bottle"),
    ("tent", "Tent", "خيمة", "shelter", "piece"),
]
# login, display name, admin, [(org, role)], volunteer (org, area, skills verified, unverified)
USERS = [
    ("admin", "Demo Administrator", True, [], None),
    ("coord", "Samira (coordinator)", False,
     [("org.intake", "coordinator"), ("org.atlas", "coordinator"), ("org.amel", "coordinator")], None),
    ("store.atlas", "Atlas stock manager (demo)", False, [("org.atlas","warehouse_manager")], None),
    ("coord.atlas", "Karim (Atlas coordinator)", False, [("org.atlas", "coordinator")], None),
    ("vol.atlas", "Yacine (Atlas volunteer)", False, [("org.atlas", "volunteer")],
     ("org.atlas", "area.hall", ["delivery", "driving"], [])),
    ("vol.amel", "Nadia (Amel volunteer)", False, [("org.amel", "volunteer")],
     ("org.amel", "area.school", ["delivery"], ["first_aid"])),
    ("vol.new", "Omar (unverified volunteer)", False, [("org.atlas", "volunteer")],
     ("org.atlas", "area.hall", [], ["delivery"])),
]
DEMO_LOGINS = [u[0] for u in USERS]


def seed_demo(db: Session, password: str | None = None) -> bool:
    if db.get(AppMeta, "demo_seeded") is not None:
        uid = did("user.store.atlas")
        if db.get(User,uid) is None:
            account = db.get(User,did("user.coord"))
            if account:
                db.add(User(id=uid,login="store.atlas",display_name="Atlas stock manager (demo)",
                            password_hash=hash_password(password or get_settings().demo_password or secrets.token_urlsafe(32))))
                db.flush()
                member = Membership(user_id=uid, org_id=did("org.atlas"), role="warehouse_manager", status="approved")
                db.add(member)
                db.flush()
                if db.get(Warehouse, did("wh.atlas")):
                    db.add(WarehouseGrant(membership_id=member.id, warehouse_id=did("wh.atlas")))
        from sqlalchemy.dialects.postgresql import insert
        for code, name, name_ar, category, unit in ITEMS:
            db.execute(insert(Item).values(id=did(f"item.{code}"), code=code, name=name, name_ar=name_ar,
                                           category=category, unit=unit).on_conflict_do_nothing())
        return False
    password = password or get_settings().demo_password
    if not password:
        password = secrets.token_urlsafe(12)
        log.warning("DEMO_PASSWORD absent; generated ephemeral demo credentials")
    now = utcnow()
    pw_hash = hash_password(password)

    for key, name, approved, default in ORGS:
        db.add(Organization(id=did(key), name=name, approved=approved, approved_at=now if approved else None,
                            is_default_intake=default))
    for key, name, name_ar in AREAS:
        db.add(Area(id=did(key), name=name, name_ar=name_ar))
    for code, name, name_ar, cat, unit in ITEMS:
        db.add(Item(id=did(f"item.{code}"), code=code, name=name, name_ar=name_ar, category=cat, unit=unit))
    db.flush()

    for login, display, admin, memberships, vol in USERS:
        uid = did(f"user.{login}")
        db.add(User(id=uid, login=login, display_name=display, password_hash=pw_hash, is_admin=admin))
        db.flush()
        for org_key, role in memberships:
            db.add(Membership(user_id=uid, org_id=did(org_key), role=role, status="approved"))
        if vol:
            org_key, area_key, verified, unverified = vol
            vid = did(f"volunteer.{login}")
            db.add(Volunteer(id=vid, user_id=uid, org_id=did(org_key), area_id=did(area_key), capacity=2,
                             available=True))
            db.flush()
            for s in verified:
                db.add(VolunteerSkill(volunteer_id=vid, skill=s, verified=True, verified_by=did("user.coord"),
                                      verified_at=now))
            for s in unverified:
                db.add(VolunteerSkill(volunteer_id=vid, skill=s, verified=False))
    db.flush()

    # Warehouses, explicit coverage (synthetic cost units) and stock — README §8 and §9.
    atlas, amel = did("wh.atlas"), did("wh.amel")
    db.add(Warehouse(id=atlas, org_id=did("org.atlas"), name="Atlas depot", area_id=did("area.hall")))
    db.add(Warehouse(id=amel, org_id=did("org.amel"), name="Amel depot", area_id=did("area.school")))
    db.flush()
    for warehouse in db.scalars(select(Warehouse)):
        for member in db.scalars(select(Membership).where(Membership.org_id == warehouse.org_id,
                                                          Membership.role.in_(["coordinator", "warehouse_manager"]))):
            db.add(WarehouseGrant(warehouse_id=warehouse.id, membership_id=member.id))
    db.add_all([
        WarehouseArea(warehouse_id=atlas, area_id=did("area.school"), travel_cost=1, reachable=True),
        WarehouseArea(warehouse_id=atlas, area_id=did("area.hall"), travel_cost=2, reachable=True),
        WarehouseArea(warehouse_id=amel, area_id=did("area.school"), travel_cost=3, reachable=True),
        WarehouseArea(warehouse_id=amel, area_id=did("area.hall"), travel_cost=0, reachable=False),
    ])
    lots = [
        Lot(id=did("lot.atlas.kit"), warehouse_id=atlas, item_id=did("item.water_kit"),
            expires_at=now + timedelta(days=60), on_hand=1),
        Lot(id=did("lot.atlas.blanket"), warehouse_id=atlas, item_id=did("item.blanket"), on_hand=6),
        Lot(id=did("lot.amel.kit"), warehouse_id=amel, item_id=did("item.water_kit"),
            expires_at=now + timedelta(days=30), on_hand=1),
    ]
    db.add_all(lots)
    db.flush()
    for lot in lots:
        db.add(StockMovement(lot_id=lot.id, kind="receipt", quantity=lot.on_hand, reason="demo seed"))
    db.add(Family(id=did("family.1"), opaque_ref="FAM-0001", household_size=5, area_id=did("area.hall"),
                  org_id=did("org.intake")))
    db.add(AppMeta(key="demo_seeded", value=now.isoformat()))
    db.flush()
    return True


def demo_accounts() -> list[dict[str, str]]:
    roles = {"store.atlas": "warehouse manager (Atlas)", "admin": "admin", "coord": "coordinator (intake, Atlas, Amel)",
             "coord.atlas": "coordinator (Atlas only)", "vol.atlas": "volunteer (Hall Quarter)",
             "vol.amel": "volunteer (School Quarter)", "vol.new": "volunteer (unverified skill)"}
    return [{"login": k, "role": v} for k, v in roles.items()]


def is_seeded(db: Session) -> bool:
    return db.execute(select(AppMeta.key).where(AppMeta.key == "demo_seeded")).first() is not None
