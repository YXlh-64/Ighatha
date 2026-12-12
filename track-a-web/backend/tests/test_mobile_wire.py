"""Real Kotlin sender/recipient, FastAPI and disposable PostgreSQL (Gradle :core:platformInteropTest)."""

from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.adapters.wire import decode, digest, pack
from app.db import transaction
from app.models import Incident, MeshEvent, Need
from .helpers import accept_task, add_need, assign, deliver, incident, triage
from .fixtures import did

CP = os.environ.get("RELIEF_TEST_CLASSPATH")
pytestmark = pytest.mark.skipif(not CP, reason="use :core:platformInteropTest for the Kotlin test driver")


def mobile(mode, group):
    subprocess.run(
        ["java", "-cp", CP, "dz.connectedrelief.protocol.InteropKt", mode, str(group)], check=True
    )


@pytest.fixture
def group(tmp_path, monkeypatch):
    path = tmp_path / "group"
    import sys

    script = Path(__file__).resolve().parents[3] / "track-b-mobile/tools/provision.py"
    subprocess.run([sys.executable, script, "--out", path], check=True)
    mobile("create", path)
    monkeypatch.setenv("RELIEF_MESH_GROUP", str(path))
    return path


def post(app, route, raw):
    with TestClient(app, base_url="https://testserver") as c:
        return c.post("/api/v1/mesh/" + route, content=raw, headers={"Content-Type": "application/cbor"})


def test_kotlin_roundtrip(group, app, api):
    source = (group / "source.cbor").read_bytes()
    h = decode(source, 2048)[0]
    with ThreadPoolExecutor(max_workers=2) as pool:
        replies = list(pool.map(lambda _: post(app, "events", source), range(2)))
    assert all(r.status_code == 200 for r in replies), [r.content for r in replies]
    first, second = [decode(r.content, 70000) for r in replies]
    assert sorted([first[0], second[0]]) == [0, 1] and first[3] == second[3]
    assert first[1] == h[1] and first[2] == digest(source)
    (group / "receipt.cbor").write_bytes(first[3])
    with transaction() as db:
        inc = db.scalars(select(Incident).where(Incident.source == "MESH")).one()
        assert inc.type == "SOS" and inc.landmark == "Training tent" and inc.reported_severity == "high"
        assert db.scalar(select(func.count(Need.id)).where(Need.incident_id == inc.id)) == 2
        assert db.scalars(select(MeshEvent.wire_bytes)).one() == source
        iid = str(inc.id)
    coord = api("coord")
    assert iid in coord.get("/incidents").text
    assert api().get("/incidents").status_code == 401
    mobile("verify", group)
    triage(coord, iid, area_id=str(did("area.hall")))
    query = {0: digest(h[5]), 1: h[2], 2: b""}
    page = decode(post(app, "updates", pack({0: [query]})).content, 70000)
    assert len(page[0]) == 2
    (group / "status.cbor").write_bytes(page[0][-1])
    mobile("verify-status", group)
    assert decode(post(app, "updates", pack({0: page[1]})).content, 70000)[0] == []
    assert decode(post(app, "updates", pack({0: [query]})).content, 70000)[0] == page[0]
    assert post(app, "updates", pack({0: [{**page[1][0], 1: bytes(16)}]})).status_code == 422
    assert post(app, "events", source[:-1] + bytes([source[-1] ^ 1])).status_code == 422
    assert post(app, "events", bytes(2049)).status_code == 413
    vol = api("vol.atlas")
    org = str(did("org.atlas"))
    assert vol.post("/volunteers/me/skills/rescue", json={"qualification_ref": "TRAINING-RESCUE"}).is_success
    assert coord.post(f"/volunteers/{vol.me['volunteer_id']}/skills/rescue/verify").is_success
    member = next(m for m in coord.get(f"/organizations/{org}/roster").json()["members"]
                  if m["user_id"] == vol.me["user_id"])
    authorization = coord.c.put(f"/api/v1/organizations/{org}/members/{member['id']}/responsibilities",
        headers=coord._h(), json={"field_authorized": False, "responder_authorized": True, "warehouse_ids": []})
    assert authorization.is_success
    response = assign(coord, iid, "vol.atlas", skill="rescue")
    assert response.status_code == 200, response.text
    task = accept_task(vol, iid)
    assert (
        vol.post(
            f"/tasks/{task['id']}/transition", json={"action": "start", "expected_version": task["version"]}
        ).status_code
        == 200
    )
    progress = decode(post(app, "updates", pack({0: page[1]})).content, 70000)
    for label, packet in zip(("ASSIGNED", "ACCEPTED", "IN_PROGRESS"), progress[0], strict=True):
        (group / (label + ".cbor")).write_bytes(packet)
    mobile("verify-progress", group)

    # A cancellation after intervention starts requires an explicit case decision.
    assert post(app, "events", (group / "cancel.cbor").read_bytes()).is_success
    case = incident(coord, iid)
    assert case["state"] == "IN_PROGRESS" and case["cancellation_status"] == "requested"
    decision = coord.post(f"/incidents/{iid}/cancel-confirm", json={
        "expected_version": case["version"], "reason": "Synthetic field team confirmed cancellation"})
    assert decision.is_success, decision.text
    page = decode(post(app, "updates", pack({0: [query]})).content, 70000)
    confirmation = next(raw for raw in page[0] if decode(raw, 2048)[0][13][2] == 5)
    (group / "cancel-confirmed.cbor").write_bytes(confirmation)
    mobile("verify-cancel", group)



def test_household_merge_preserves_two_signed_sos_and_one_delivery(group, app, api):
    coord = api("coord")
    cases = []
    families = []
    for _ in range(2):
        mobile("create", group)
        reply = post(app, "events", (group / "source.cbor").read_bytes())
        assert reply.status_code == 200
        inbox = coord.get("/incidents").json()["items"]
        case = next(row["id"] for row in inbox if row["id"] not in cases)
        family = coord.post("/families", json={"org_id": str(did("org.atlas")), "household_size": 3})
        assert family.status_code == 201
        fid = family.json()["id"]
        triage(coord, case, family_id=fid, area_id=str(did("area.hall")))
        assert incident(coord, case)["type"] == "SOS"
        cases.append(case)
        families.append(fid)

    alias, canonical = families
    assert coord.get("/analytics").json()["linked_households"] == 2
    need = add_need(coord, cases[0], "blanket", 2, "Blankets", "shelter")
    reservation = coord.post("/stock/movements", json={
        "kind": "reserve", "need_id": need["id"], "lot_id": str(did("lot.atlas.blanket")), "quantity": 2,
    })
    assert reservation.status_code == 200
    assert assign(coord, cases[0], "vol.atlas").status_code == 200
    volunteer = api("vol.atlas")
    task = accept_task(volunteer, cases[0])
    assert deliver(volunteer, task, reservation.json()["reservation_id"], 2).status_code == 201
    history = coord.get(f"/families/{alias}/aid-history").json()
    assert [row["quantity"] for row in history["delivered"]] == [2]
    assert coord.get(f"/families/{canonical}/aid-history").json()["delivered"] == []

    result = coord.post(f"/families/{alias}/merge", json={
        "destination": canonical, "expected_version": history["version"], "reason": "Household confirmed both records",
    })
    assert result.status_code == 200, result.text
    for index, case in enumerate(cases):
        detail = incident(coord, case)
        assert detail["family"]["id"] == canonical
        assert [previous["id"] for previous in detail["family_history"]] == [cases[1 - index]]
    assert incident(coord, cases[0])["needs_review"]
    assert coord.get(f"/families/{canonical}/aid-history").json()["delivered"] == history["delivered"]
    counts = coord.get("/analytics").json()
    assert (counts["distinct_incidents"], counts["linked_households"], counts["confirmed_deliveries"]) == (2, 1, 1)


def test_staging_and_cancellation(group, app):
    def send(name):
        return post(app, "events", (group / (name + ".cbor")).read_bytes())

    assert send("update").status_code == 425
    with transaction() as db:
        assert db.scalar(select(func.count(Incident.id)).where(Incident.source == "MESH")) == 0
    assert send("source").status_code == 200
    assert decode(send("update").content, 2048)[0] == 1
    assert send("cancel").status_code == 200
    with transaction() as db:
        inc = db.scalars(select(Incident).where(Incident.source == "MESH")).one()
        assert inc.people == 3 and inc.source_revision == 3 and inc.cancellation_status == "requested"


def test_tls_gateway(group, app, api, tmp_path):
    import ssl
    import sys
    from threading import Thread
    import socket
    import time
    import uvicorn
    import httpx

    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
    from local_tls import certificates

    tls = tmp_path / "tls"
    cert, key = certificates(tls, "127.0.0.1")
    # A second start reuses the CA trusted by the phone.
    original_ca = (tls / "ca.crt").read_bytes()
    cert, key = certificates(tls, "127.0.0.1")
    assert original_ca == (tls / "ca.crt").read_bytes()
    config = uvicorn.Config(app, ssl_certfile=cert, ssl_keyfile=key, access_log=False, log_level="error")
    server = uvicorn.Server(config)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        endpoint = f"https://127.0.0.1:{sock.getsockname()[1]}/api/v1"
        thread = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.02)
            with httpx.Client(
                verify=ssl.create_default_context(cafile=tls / "ca.crt"), trust_env=False
            ) as client:
                raw = (group / "source.cbor").read_bytes()
                response = client.post(
                    endpoint + "/mesh/events", content=raw, headers={"Content-Type": "application/cbor"}
                )
                response.raise_for_status()
                (group / "receipt.cbor").write_bytes(decode(response.content, 2048)[3])
                mobile("verify", group)
                assert client.get(endpoint + "/incidents").status_code == 401
        finally:
            server.should_exit = True
            thread.join(5)


def test_owner_scoped_cancellation_first(group, app, api):
    source = (group / "source.cbor").read_bytes()
    cancel = (group / "cancel.cbor").read_bytes()
    assert post(app, "events", cancel).status_code == 200
    assert post(app, "events", source).status_code == 200
    with transaction() as db:
        inc = db.scalars(select(Incident).where(Incident.source == "MESH")).one()
        assert inc.cancellation_status == "requested" and inc.state == "RECEIVED"
        iid = str(inc.id)
        version = inc.version
    answer = api("coord").post(
        f"/incidents/{iid}/cancel-confirm",
        json={"expected_version": version, "reason": "Training cancellation verified"},
    )
    assert answer.status_code == 200, answer.text
    h = decode(cancel, 2048)[0]
    query = pack({0: [{0: digest(h[5]), 1: h[2], 2: b""}]})
    page = decode(post(app, "updates", query).content, 70000)
    assert any(decode(raw, 2048)[0][13][2] == 5 for raw in page[0])


def test_real_mesh_case_in_browser(group, monkeypatch, tmp_path):
    import base64
    import hashlib
    import socket
    import sys
    import time
    from threading import Thread
    from cryptography import x509
    from cryptography.hazmat.primitives import serialization
    import uvicorn
    from app.config import reset_settings
    from app.main import create_app

    if not os.getenv("CHROMIUM_PATH"):
        pytest.skip("Set CHROMIUM_PATH to run the real Chromium RTL and keyboard workflow")
    web = Path(__file__).resolve().parents[2] / "web"
    assert (web / "dist/index.html").is_file(), "Run npm run build before the browser test"
    sys.path.insert(0, str(web.parent / "scripts"))
    from local_tls import certificates

    monkeypatch.setenv("STATIC_DIR", str(web / "dist"))
    reset_settings()
    app = create_app()
    response = post(app, "events", (group / "source.cbor").read_bytes())
    assert response.status_code == 200
    with transaction() as db:
        ref = db.scalar(select(Incident.public_ref).where(Incident.source == "MESH"))
    cert, key = certificates(tmp_path / "tls", "127.0.0.1")
    public_key = x509.load_pem_x509_certificate(Path(cert).read_bytes()).public_key()
    spki = public_key.public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    pin = base64.b64encode(hashlib.sha256(spki).digest()).decode()
    server = uvicorn.Server(
        uvicorn.Config(app, ssl_certfile=cert, ssl_keyfile=key, access_log=False, log_level="error")
    )
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        origin = f"https://127.0.0.1:{sock.getsockname()[1]}"
        thread = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.02)
            subprocess.run(
                ["node", web / "e2e/mesh-browser.mjs", origin, pin, ref], check=True, timeout=100
            )
        finally:
            server.should_exit = True
            thread.join(5)
            reset_settings()


def test_retry_after_ingress_and_egress_rollback(group, app, api, monkeypatch):
    from sqlalchemy.exc import OperationalError
    from app.services import mobile_gateway

    source = (group / "source.cbor").read_bytes()
    header = decode(source, 2048)[0]
    query = pack({0: [{0: digest(header[5]), 1: header[2], 2: b""}]})
    sign = mobile_gateway.sign_work

    def interrupt_after_signing(*args):
        sign(*args)
        raise OperationalError("simulated database interruption", {}, OSError("test"))

    with monkeypatch.context() as m:
        m.setattr(mobile_gateway, "sign_work", interrupt_after_signing)
        assert post(app, "events", source).status_code == 503
    with transaction() as db:
        assert db.scalar(select(func.count(MeshEvent.id))) == 0
    assert post(app, "events", source).status_code == 200
    with transaction() as db:
        iid = str(db.scalar(select(Incident.id).where(Incident.source == "MESH")))
    triage(api("coord"), iid)
    with monkeypatch.context() as m:

        def interrupt_status(db, work, inc, keys):
            return (
                interrupt_after_signing(db, work, inc, keys)
                if work.kind == "status"
                else sign(db, work, inc, keys)
            )

        m.setattr(mobile_gateway, "sign_work", interrupt_status)
        assert post(app, "updates", query).status_code == 503
    page = decode(post(app, "updates", query).content, 70000)
    assert len(page[0]) == 2 and decode(post(app, "updates", query).content, 70000) == page


def test_wire_scope_and_field_key_retirement(group, app):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from app.adapters.wire import domain

    send = lambda name: post(app, "events", (group / (name + ".cbor")).read_bytes())
    # Each v1 request is its own transactional batch item.
    assert send("source").status_code == 200
    assert post(app, "events", b"").status_code == 422
    assert send("aid").status_code == 200
    assert send("other-cancel").status_code == 200
    with transaction() as db:
        cases = db.scalars(select(Incident).where(Incident.source == "MESH")).all()
        assert len(cases) == 3
        original = next(c for c in cases if c.type == "SOS" and c.source_revision == 1)
        aid = next(c for c in cases if c.type == "AID")
        assert original.cancellation_status == "none"
        assert (aid.lat, aid.lon, aid.accuracy_m) == (
            36.75,
            3.05,
            25,
        ) and aid.fix_at < aid.source_created_at
    assert send("field").status_code == 200
    envelope = decode((group / "field.cbor").read_bytes(), 2048)
    responder = Ed25519PrivateKey.from_private_bytes(
        decode((group / "private/responder-1.crkey").read_bytes(), 256)[0]
    )
    envelope[0][13][3] += 1
    envelope[4] = responder.sign(domain("CR-EVENT-v1", pack({i: envelope[i] for i in range(4)})))
    assert post(app, "events", pack(envelope)).status_code == 409
    assert decode(send("field").content, 2048)[0] == 1
    # The pinned organizer retires the responder. In-flight uploads signed by that key stop verifying.
    roster_path = group / "public/directory.cbor"
    directory = decode(decode(roster_path.read_bytes(), 4096)[0], 4096)
    directory[0] += 1
    directory[3] = [r for r in directory[3] if r[2] == 0]
    body = pack(directory)
    root = Ed25519PrivateKey.from_private_bytes((group / "private/root.seed").read_bytes())
    roster_path.write_bytes(pack({0: body, 1: root.sign(domain("CR-DIRECTORY-v1", body))}))
    assert send("field").status_code == 422
    h = decode((group / "source.cbor").read_bytes(), 2048)[0]
    packets = decode(post(app, "updates", pack({0: [{0: digest(h[5]), 1: h[2], 2: b""}]})).content, 70000)[
        0
    ]
    assert (group / "field.cbor").read_bytes() not in packets
