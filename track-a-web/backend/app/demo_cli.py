"""Demo helpers (CLI only; never exposed over HTTP).

  python -m app.demo_cli mesh-fixture --gateway gw-A [--fixture mesh_school_water.json] [--age-minutes 20]
  python -m app.demo_cli accounts
  python -m app.demo_cli export-openapi [path]

`mesh-fixture` feeds a synthetic, already-verified gateway event into the same application
service the real gateway route uses. It does not prove radio delivery or signature checks.
"""
from __future__ import annotations

import argparse
import json
import os
from datetime import timedelta

from .adapters.mesh_codec import event_from_fixture
from .db import transaction
from .models import utcnow


def fixtures_dir() -> str:
    for cand in (os.environ.get("PROTOCOL_DIR", ""), "/app/protocol/fixtures",
                 os.path.join(os.path.dirname(__file__), "..", "..", "protocol", "fixtures")):
        if cand and os.path.isdir(cand):
            return os.path.abspath(cand)
    raise SystemExit("protocol/fixtures not found")


def load_fixture(name: str) -> dict:
    with open(os.path.join(fixtures_dir(), name), encoding="utf-8") as f:
        return json.load(f)


def main() -> None:
    ap = argparse.ArgumentParser(prog="app.demo_cli")
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("mesh-fixture")
    m.add_argument("--gateway", default="gw-A")
    m.add_argument("--fixture", default="mesh_school_water.json")
    m.add_argument("--age-minutes", type=int, default=20,
                   help="set the event's creation time this many minutes ago (first ingestion wins)")
    sub.add_parser("accounts")
    o = sub.add_parser("export-openapi")
    o.add_argument("path", nargs="?", default="-")
    args = ap.parse_args()

    if args.cmd == "mesh-fixture":
        from .services.mesh import ingest_verified_event

        data = load_fixture(args.fixture)
        data["created_at"] = (utcnow() - timedelta(minutes=args.age_minutes)).isoformat()
        event = event_from_fixture(data, gateway_id=args.gateway)
        with transaction() as db:
            result = ingest_verified_event(db, event)
        print(json.dumps({"gateway": args.gateway, **result}, ensure_ascii=False, indent=2))
    elif args.cmd == "accounts":
        from .seed import demo_accounts

        for a in demo_accounts():
            print(f"{a['login']:<12} {a['role']}")
        print("Password: the DEMO_PASSWORD value in your local .env")
    elif args.cmd == "export-openapi":
        from .main import app

        doc = json.dumps(app.openapi(), indent=2, ensure_ascii=False)
        if args.path == "-":
            print(doc)
        else:
            with open(args.path, "w", encoding="utf-8") as f:
                f.write(doc)


if __name__ == "__main__":
    main()
