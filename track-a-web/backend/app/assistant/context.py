"""Resolve optional filters against the signed-in user's current database grants."""

from dataclasses import dataclass, field, replace
import re
from uuid import UUID

from sqlalchemy import select

from ..errors import forbidden
from ..models import Area, Organization, Warehouse
from ..services.auth import Principal
from .drafts import norm
from .knowledge import HOME, localized
from .schemas import Result, Scope


@dataclass(frozen=True)
class Resource:
    id: UUID
    name: str
    aliases: tuple = ()
    org_id: UUID | None = None


@dataclass
class Context:
    p: Principal
    scope: Scope
    sites: list
    targets: set[str]
    organizations: list = field(default_factory=list)
    related: list = field(default_factory=list)

    @property
    def managed_sites(self):
        return [site for site in self.sites if site.id in self.p.warehouse_ids]


def workspace_orgs(p):
    own = {p.volunteer_org_id} if p.volunteer_org_id else set()
    return {
        "coordinator": p.coordinator_orgs,
        "field": p.field_orgs,
        "warehouse": p.warehouse_orgs,
        "responder": own if p.responder_skills else set(),
        "personal": own,
        "admin": set(),
    }


def workspace_context(db, p, scope, grants):
    space = scope.workspace
    orgs = grants[space]
    if (
        scope.org_id
        and scope.org_id not in orgs
        or space == "admin"
        and not p.is_admin
        or space not in ("personal", "admin")
        and not orgs
        or scope.site_id
        and space != "warehouse"
    ):
        raise forbidden("Workspace access unavailable.")

    orgs = {scope.org_id} if scope.org_id else orgs
    org = next(iter(orgs)) if len(orgs) == 1 else None
    organizations = []
    if orgs:
        organizations = [
            Resource(row.id, row.name, (row.legal_name,))
            for row in db.execute(
                select(Organization.id, Organization.name, Organization.legal_name)
                .where(Organization.id.in_(orgs), Organization.approved.is_(True))
                .order_by(Organization.name)
            )
        ]
    sites = []
    if space == "warehouse":
        sites = [
            Resource(site_id, name, (area, area_ar), org_id)
            for site_id, name, area, area_ar, org_id in db.execute(
                select(
                    Warehouse.id,
                    Warehouse.name,
                    Area.name,
                    Area.name_ar,
                    Warehouse.org_id,
                )
                .outerjoin(Area, Area.id == Warehouse.area_id)
                .where(
                    Warehouse.id.in_(p.warehouse_ids),
                    Warehouse.org_id.in_(orgs),
                    Warehouse.operational_status != "closed",
                )
                .order_by(Warehouse.name, Warehouse.id)
            )
        ]
    ids = {row.id for row in sites}
    if scope.site_id and scope.site_id not in ids:
        raise forbidden("Workspace access unavailable.")
    site = scope.site_id or (next(iter(ids)) if len(ids) == 1 else None)
    scoped = replace(
        p,
        coordinator_orgs=orgs if space == "coordinator" else set(),
        warehouse_ids={site} if site else ids,
        warehouse_orgs=orgs if space == "warehouse" else set(),
        is_admin=space == "admin" and p.is_admin,
        field_orgs=orgs if space == "field" else set(),
    )
    targets = {HOME[space], "request"}
    if space == "personal":
        targets.add("offer")
        if not p.volunteer_status:
            targets.add("enroll")
        if p.volunteer_profile_id:
            targets.add("tasks")
    elif space == "coordinator":
        targets.update(("incoming", "families", "coverage"))
    elif space == "warehouse" and ids:
        targets.update(("incoming", "transfers"))
    elif space == "field":
        targets.add("families")
    return Context(
        scoped,
        Scope(workspace=space, org_id=org, site_id=site),
        sites,
        targets,
        organizations,
    )


def resolve(db, p, scope):
    grants = workspace_orgs(p)
    c = workspace_context(db, p, scope, grants)
    if scope.include_related_reads and not scope.site_id:
        for space, orgs in grants.items():
            if space == scope.workspace or (
                not orgs
                and space != "personal"
                and not (space == "admin" and p.is_admin)
            ):
                continue
            org = scope.org_id if space not in ("personal", "admin") else None
            if org and org not in orgs:
                continue
            related = workspace_context(
                db, p, Scope(workspace=space, org_id=org), grants
            )
            c.related.append(related)
    return c


def matches(name, resources):
    resources = list(resources)
    query = norm(name)
    exact = [r for r in resources if norm(r.name) == query]
    if exact:
        return exact
    aliases = [r for r in resources if any(a and norm(a) == query for a in r.aliases)]
    if aliases:
        return aliases
    words = set(re.findall(r"[^\W_]+", query))
    return [
        r
        for r in resources
        if words
        and any(
            value and words.issubset(re.findall(r"[^\W_]+", norm(value)))
            for value in (r.name, *r.aliases)
        )
    ]


def clarify(candidates, lang, question=None):
    names = (
        "، ".join(r.name for r in candidates[:8])
        if lang == "ar"
        else ", ".join(r.name for r in candidates[:8])
    )
    message = (
        (question or localized(lang, "Which one did you mean?", "أيّ واحد تقصد؟"))
        if candidates
        else localized(
            lang,
            "I couldn’t match that name within your access. Which name should I look for?",
            "لم أجد اسماً مطابقاً ضمن صلاحياتك. ما الاسم الذي تريد البحث عنه؟",
        )
    )
    return Result(type="clarification", message=f"{message} {names}".strip())


def combined(contexts):
    """Combine only the grants from workspaces that authorize the same read tool."""
    if len(contexts) == 1:
        return contexts[0]
    base = next(
        (ctx for ctx in contexts if ctx.scope.workspace == "personal"), contexts[0]
    )
    sites = {r.id: r for ctx in contexts for r in ctx.managed_sites}
    orgs = {r.id: r for ctx in contexts for r in ctx.organizations}
    principal = replace(
        base.p,
        coordinator_orgs=set.union(*(ctx.p.coordinator_orgs for ctx in contexts)),
        field_orgs=set.union(*(ctx.p.field_orgs for ctx in contexts)),
        warehouse_ids=set(sites),
        warehouse_orgs={r.org_id for r in sites.values()},
    )
    return Context(
        principal,
        Scope(
            workspace=base.scope.workspace,
            org_id=next(iter(orgs)) if len(orgs) == 1 else None,
        ),
        list(sites.values()),
        set.union(*(ctx.targets for ctx in contexts)),
        list(orgs.values()),
    )


def narrow(c, filters, lang):
    """Intersect name filters with current grants. An unmatched name never broadens a query."""
    for key, name in filters.items():
        candidates = c.organizations if key == "association" else c.managed_sites
        found = matches(name, candidates)
        if len(found) != 1:
            return clarify(found, lang)
        record = found[0]
        if key == "association":
            sites = [s for s in c.managed_sites if s.org_id == record.id]
            scope = c.scope.model_copy(update={"org_id": record.id})
            principal = replace(
                c.p,
                coordinator_orgs=c.p.coordinator_orgs & {record.id},
                field_orgs=c.p.field_orgs & {record.id},
                warehouse_orgs=c.p.warehouse_orgs & {record.id},
                warehouse_ids={s.id for s in sites},
            )
            c = Context(principal, scope, sites, c.targets, [record])
        else:
            c = replace(
                c,
                scope=c.scope.model_copy(update={"site_id": record.id}),
                p=replace(c.p, warehouse_ids={record.id}),
                sites=[record],
                organizations=[
                    org for org in c.organizations if org.id == record.org_id
                ],
                related=[],
            )
    return c
