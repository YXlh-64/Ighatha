from uuid import uuid4
from .fixtures import did


def stock_water(api, *, stop_after="stock", expires_at=None):
    donor, coord, manager = api("vol.atlas"), api("coord.atlas"), api("store.atlas")

    def post(client, path, body):
        response = client.post(
            path, json=body, headers={"Idempotency-Key": str(uuid4())}
        )
        assert response.is_success, response.text
        return response.json()

    row = post(
        donor,
        "/donations",
        {
            "org_id": str(did("org.atlas")),
            "method": "pickup",
            "location": "Synthetic desk",
            "availability": "Morning",
            "items": [
                {
                    "item_id": str(did("item.water_bottle")),
                    "quantity": 5,
                    "condition": "new",
                    "expires_at": expires_at,
                }
            ],
        },
    )
    item = donor.get("/donations").json()["items"][0]["items"][0]["id"]
    for client, action, fields in [
        (coord, "review", {}),
        (coord, "accept", {"warehouse_id": str(did("wh.atlas"))}),
        (coord, "arrange", {"note": "Morning pickup"}),
        (manager, "receive", {"quantities": {item: 5}}),
        (manager, "inspect", {"quantities": {item: 5}}),
        (manager, "stock", {}),
    ]:
        row = post(
            client,
            "/donations/" + row["id"] + "/" + action,
            {"expected_version": row["version"], **fields},
        )
        if action == stop_after:
            break
    return row
