"""Archive application-owned PostgreSQL objects and verify a restored database before cutover."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess

import psycopg
from psycopg import sql
from .models import Base

# Historical application schema lives in public. Never include unrelated provider objects.
OWNED = set(Base.metadata.tables) | {
    "alembic_version",
    "assessed_need_subjects",
    "outbox_seq_seq",
}


def objects(db):
    return dict(
        db.execute(
            """SELECT relname,relkind::text FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
                               WHERE n.nspname='public' AND relname=ANY(%s)""",
            (sorted(OWNED),),
        )
    )


def manifest(db, relations):
    db.execute("SET LOCAL TIME ZONE 'UTC'")
    result = {}
    for name, kind in sorted(relations.items()):
        table = sql.Identifier("public", name)
        if kind == "S":
            result[name] = list(
                db.execute(
                    sql.SQL("SELECT last_value,is_called FROM {}").format(table)
                ).fetchone()
            )
            continue
        # Sort row hashes, including duplicates, so database page order does not affect verification.
        digest, count = hashlib.sha256(), 0
        with db.cursor(name="verify_rows") as cursor:
            query = sql.SQL(
                'SELECT h FROM (SELECT md5(to_jsonb(r)::text) AS h FROM {} r) hashes ORDER BY h COLLATE "C"'
            )
            cursor.execute(query.format(table))
            for (row_hash,) in cursor:
                digest.update(row_hash.encode("ascii"))
                count += 1
        result[name] = {"rows": count, "digest": digest.hexdigest()}
    return result


def run_tool(tool, service, *args):
    subprocess.run([tool, *args], check=True, env=dict(os.environ, PGSERVICE=service))


def backup(service, directory):
    directory.mkdir(mode=0o700, parents=False, exist_ok=False)
    with psycopg.connect(service=service) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        relations = objects(db)
        if "alembic_version" not in relations:
            raise ValueError("Expected a migrated application database.")
        snapshot = db.execute("SELECT pg_export_snapshot()").fetchone()[0]
        selection = [f"--table=public.{name}" for name in sorted(relations)]
        run_tool(
            "pg_dump",
            service,
            "-Fc",
            "--no-owner",
            "--no-acl",
            "--strict-names",
            f"--snapshot={snapshot}",
            *selection,
            "-f",
            directory / "application.dump",
        )
        result = {
            "server_version": db.info.server_version,
            "revision": db.execute(
                "SELECT version_num FROM public.alembic_version"
            ).fetchone()[0],
            "relations": relations,
            "contents": manifest(db, relations),
        }
        (directory / "manifest.json").write_text(
            json.dumps(result, sort_keys=True, indent=2) + "\n"
        )
        return result


def restore(service, directory):
    expected = json.loads((directory / "manifest.json").read_text())
    if not set(expected["relations"]) <= OWNED:
        raise ValueError("Unrecognized application relation in manifest.")
    with psycopg.connect(service=service) as db:
        if objects(db):
            raise ValueError(
                "Destination already contains application objects. Use an empty destination."
            )
    run_tool(
        "pg_restore",
        service,
        "--dbname",
        "service=" + service,
        "--single-transaction",
        "--exit-on-error",
        "--no-owner",
        "--no-acl",
        directory / "application.dump",
    )
    with psycopg.connect(service=service) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        actual = objects(db)
        if (
            actual != expected["relations"]
            or manifest(db, actual) != expected["contents"]
        ):
            raise ValueError(
                "Restore comparison failed. Keep the source authoritative."
            )
    return expected


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("backup", "restore"))
    parser.add_argument(
        "--service", required=True, help="libpq service name from PGSERVICEFILE"
    )
    parser.add_argument("--directory", required=True, type=Path)
    args = parser.parse_args()
    result = (backup if args.action == "backup" else restore)(
        args.service, args.directory
    )
    print(
        f"{args.action} completed for {len(result['relations'])} application objects at revision {result['revision']}"
    )
