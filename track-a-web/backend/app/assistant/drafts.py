"""Ground each donation line in its own clause and resolve products against today's catalogue."""

import re
import unicodedata
from datetime import date
from uuid import uuid4
from zoneinfo import ZoneInfo

from ..services.inventory import list_items
from .provider import Unavailable
from .schemas import Choice, Draft, Line, Proposal

ZONE = ZoneInfo("Africa/Algiers")
DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")


def norm(text):
    return " ".join(
        "".join(
            c
            for c in unicodedata.normalize("NFKD", text.casefold().replace("’", "'"))
            if not unicodedata.combining(c)
        )
        .translate(DIGITS)
        .split()
    )


def has(text, phrase):
    return (
        re.search(r"(?<!\w)" + re.escape(norm(phrase)) + r"(?!\w)", norm(text))
        is not None
    )


def verbatim(value, text):
    if value is not None and value not in text:
        raise Unavailable("ungrounded_field")
    return value


def prepare(db, text, proposal: Proposal, lang):
    items = []
    for line in proposal.items:
        verbatim(line.evidence, text)
        candidates = list_items(db, line.evidence) or list_items(db, line.label)
        options = [
            Choice(
                id=item["id"],
                label=f"{item['name_ar'] if lang == 'ar' else item['name']} · {item['unit']}",
            )
            for item in candidates[:20]
        ]
        expiry = None
        if line.expiry_date:
            try:
                expiry = date.fromisoformat(line.expiry_date).isoformat()
            except ValueError as exc:
                raise Unavailable("invalid_expiry") from exc
        items.append(
            Line(
                evidence=line.evidence,
                label=line.label,
                candidates=options,
                item_id=options[0].id if len(candidates) == 1 else None,
                quantity=line.quantity,
                condition=line.condition,
                batch=verbatim(line.batch, text) or "",
                expires_at=expiry,
            )
        )
    return validate(
        db,
        Draft(
            id=uuid4(),
            version=1,
            items=items,
            method=proposal.method,
            location=verbatim(proposal.location, text),
            availability=verbatim(proposal.availability, text),
        ),
    )


def validate(db, draft):
    catalogue = {i["id"]: i for i in list_items(db)}
    missing = [
        k
        for k in ("items", "method", "location", "availability")
        if not getattr(draft, k)
    ]
    for index, line in enumerate(draft.items, 1):
        line.candidates = [c for c in line.candidates if c.id in catalogue]
        item = catalogue.get(line.item_id)
        if not item:
            line.item_id = None
        fields = ["item_id", "quantity", "condition"]
        if item and item["category"] == "health":
            fields.extend(("batch", "expires_at"))
        missing.extend(f"{index}.{k}" for k in fields if not getattr(line, k))
    draft.missing = missing
    return draft


def update(db, draft, edits, text):
    updated = draft.model_copy(deep=True)
    if edits.line is not None or edits.quantity is not None:
        if not edits.line or edits.line > len(updated.items) or edits.quantity is None:
            raise Unavailable("invalid_draft_line")
        line = updated.items[edits.line - 1]
        line.quantity = edits.quantity
    for key in ("location", "availability", "method"):
        value = getattr(edits, key)
        if value is not None:
            if key != "method" and value not in text:
                raise Unavailable("ungrounded_handover")
            setattr(updated, key, value)
    updated.version += 1
    return validate(db, updated)
