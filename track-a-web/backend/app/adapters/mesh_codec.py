"""Boundary to the mobile team's signed CBOR codec and trust material.

The phone transport and wire format belong to the mobile team. This module only defines the
shape the backend needs *after* verification/decryption, plus the signer interface used for
receipts. Until the team's codec, signed test vectors and keys are present, `get_codec()`
returns None, the network routes answer 503 `mesh_codec_unavailable`, and tests/demo feed an
already-verified fixture directly into `services.mesh.ingest_verified_event`.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol


@dataclass(frozen=True)
class MeshNeedLine:
    line_ref: str
    kind: str
    category: str
    label: str
    quantity: int | None = None
    unit: str | None = None


@dataclass(frozen=True)
class MeshSnapshot:
    text: str = ""
    landmark: str | None = None
    area_hint: str | None = None
    lat: float | None = None
    lon: float | None = None
    accuracy_m: float | None = None
    severity: str | None = None
    households: int | None = None
    people: int | None = None
    needs: tuple[MeshNeedLine, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class VerifiedMeshEvent:
    """A mesh event whose signature, recipient and ownership the codec has already verified."""

    event_id: str
    event_digest: str
    owner_fingerprint: str
    request_id: str
    source_revision: int
    kind: str  # "snapshot" | "cancel"
    created_at: datetime
    gateway_id: str | None = None
    snapshot: MeshSnapshot | None = None


class MeshCodec(Protocol):
    def decode_and_verify(self, body: bytes) -> VerifiedMeshEvent: ...

    def sign_receipt(self, payload: dict[str, Any]) -> bytes: ...

    def sign_status(self, payload: dict[str, Any]) -> bytes: ...

    def trust_directory(self) -> bytes: ...


MAX_EVENT_BYTES = 16 * 1024

_codec: MeshCodec | None = None


def get_codec() -> MeshCodec | None:
    return _codec


def set_codec(codec: MeshCodec | None) -> None:
    """Install the team codec (or a test double)."""
    global _codec
    _codec = codec


def event_from_fixture(data: dict[str, Any], gateway_id: str | None = None) -> VerifiedMeshEvent:
    """Build an already-verified event from protocol/fixtures JSON (tests and demo seeding only)."""
    snap = data.get("snapshot")
    snapshot = None
    if snap is not None:
        snapshot = MeshSnapshot(
            text=snap.get("text", ""),
            landmark=snap.get("landmark"),
            area_hint=snap.get("area_hint"),
            lat=snap.get("lat"),
            lon=snap.get("lon"),
            accuracy_m=snap.get("accuracy_m"),
            severity=snap.get("severity"),
            households=snap.get("households"),
            people=snap.get("people"),
            needs=tuple(MeshNeedLine(**n) for n in snap.get("needs", [])),
        )
    return VerifiedMeshEvent(
        event_id=data["event_id"],
        event_digest=data["event_digest"],
        owner_fingerprint=data["owner_fingerprint"],
        request_id=data["request_id"],
        source_revision=int(data["source_revision"]),
        kind=data["kind"],
        created_at=datetime.fromisoformat(data["created_at"]),
        gateway_id=gateway_id or data.get("gateway_id"),
        snapshot=snapshot,
    )
