"""Translate authenticated Android snapshots into domain inputs without inventing quantities."""

from base64 import b64decode
from datetime import datetime, timezone
from functools import lru_cache
import os
from pathlib import Path
import time

from .mesh_codec import MeshNeedLine, MeshSnapshot, VerifiedMeshEvent
from .wire import WireKeys, check, decode, digest, open_body, snapshot
from ..errors import AppError

NEEDS = (
    ("service", "other", "rescue"),
    ("service", "health", "medical"),
    ("goods", "water", "water"),
    ("goods", "food", "food"),
    ("goods", "shelter", "shelter"),
    ("other", "other", "other"),
)


@lru_cache(maxsize=1)
def load_keys(files: tuple[Path, ...], stamp: tuple) -> WireKeys:
    return WireKeys(*(file.read_bytes() for file in files))


@lru_cache(maxsize=1)
def load_bundle(encoded: str) -> WireKeys:
    check(len(encoded) <= 8192)
    parts = decode(b64decode(encoded, validate=True), 6144)
    check(set(parts) == {0, 1, 2} and all(isinstance(value, bytes) for value in parts.values()))
    return WireKeys(parts[0], parts[1], parts[2])


def configured_keys():
    path = os.environ.get("RELIEF_MESH_GROUP")
    bundle = os.environ.get("RELIEF_MESH_BUNDLE")
    if not path and not bundle:
        return None
    try:
        if path:
            group = Path(path)
            files = (group / "public/root.pub", group / "public/directory.cbor", group / "private/gateway.crkey")
            stamp = tuple((s.st_ino, s.st_mtime_ns) for s in (f.stat() for f in files))
            keys = load_keys(files, stamp)
        else:
            keys = load_bundle(bundle)
        check(keys.directory[1] <= time.time() < keys.directory[2])
        return keys
    except Exception:
        raise AppError(
            503, "mesh_keys_unavailable", "The gateway trust directory is unavailable."
        ) from None


def source_event(raw, envelope, keys):
    h = envelope[0]
    message = open_body(envelope, keys.seed)
    snap = reply = condition = fix = None
    if h[3] == 2:
        check(message == b"")
    else:
        body = snapshot(message, h[8])
        fix = body.get(7)
        reply = body[6]
        condition = ("injured", "trapped", "other")[body[0]]
        needs = tuple(
            MeshNeedLine(str(index), kind, category, label, None, None)
            for index, (kind, category, label) in enumerate(NEEDS)
            if body[3] & (1 << index)
        )
        snap = MeshSnapshot(
            text=body[4],
            landmark=body[5],
            people=body[2],
            needs=needs,
            severity=("normal", "high", "critical")[body[1]],
            lat=fix[0] / 1e6 if fix else None,
            lon=fix[1] / 1e6 if fix else None,
            accuracy_m=fix[2] if fix else None,
        )
    return VerifiedMeshEvent(
        h[1].hex(),
        digest(raw).hex(),
        digest(h[5]).hex(),
        h[2].hex(),
        h[6],
        "cancel" if h[3] == 2 else "snapshot",
        datetime.fromtimestamp(h[8], timezone.utc),
        snapshot=snap,
        raw=raw,
        reply_key=reply,
        incident_type=("SOS", "AID")[h[4]],
        condition=condition,
        expires_at=datetime.fromtimestamp(h[9], timezone.utc),
        fix_at=datetime.fromtimestamp(fix[3], timezone.utc) if fix else None,
    )
