from .fixtures import did


def test_qr_rotation_scope_and_merge(api):
    coord, restricted = api("coord"), api("coord.atlas")

    def create():
        r = coord.post("/families", json={"org_id": str(did("org.amel")), "household_size": 3})
        assert r.status_code == 201, r.text
        return r.json()["id"]

    fid, canonical = create(), create()
    url = f"/families/{fid}"
    qr = coord.post(url + "/qr/rotate", json={"expected_version": 1}).json()
    assert qr["image"].startswith("data:image/svg+xml;base64,")
    assert restricted.post("/families/qr/lookup", json={"token": qr["token"]}).status_code == 404
    new = coord.post(url + "/qr/rotate", json={"expected_version": qr["version"]}).json()
    assert coord.post("/families/qr/lookup", json={"token": qr["token"]}).status_code == 404
    assert coord.post("/families/qr/lookup", json={"token": new["token"]}).json()["id"] == fid
    share = coord.post(
        url + "/share",
        json={
            "expected_version": new["version"],
            "destination": str(did("org.atlas")),
            "reason": "Shared household response",
        },
    )
    assert share.status_code == 200
    assert restricted.get(url + "/aid-history").json()["delivered"] == []
    assert (
        restricted.post(url + "/qr/rotate", json={"expected_version": share.json()["version"]}).status_code
        == 404
    )
    assert (
        coord.post(
            url + "/merge",
            json={
                "expected_version": share.json()["version"],
                "destination": canonical,
                "reason": "Manual review",
            },
        ).status_code
        == 200
    )
    assert coord.post("/families/qr/lookup", json={"token": new["token"]}).status_code == 404
