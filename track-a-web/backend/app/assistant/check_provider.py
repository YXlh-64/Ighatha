"""Evaluate the deployed selector with fixed synthetic text and workspace manifests."""

import argparse
import json
from pathlib import Path
import asyncio
from dataclasses import replace
from math import ceil
from statistics import median
from time import monotonic
from uuid import UUID

from ..config import get_settings
from ..services.auth import Principal
from .context import Context
from .provider import Unavailable, select_tool
from .registry import available
from .schemas import Answer, Scope


def synthetic_manifest(workspace):
    ident = UUID(int=1)
    p = Principal(ident, "fixture", "Fixture", is_admin=False)
    scope = Scope(workspace=workspace)
    if workspace == "coordinator":
        p.coordinator_orgs = {ident}
        scope.org_id = ident
    elif workspace == "responder":
        p.volunteer_id = ident
        p.responder_skills = {"rescue"}
        scope.org_id = ident
    elif workspace == "warehouse":
        p.warehouse_ids = {ident}
        scope.site_id = scope.org_id = ident
    return available(Context(p, scope, [], set()))


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["json", "native"], required=True)
    parser.add_argument("--suite", action="store_true")
    options = parser.parse_args()
    settings = replace(get_settings(), assistant_tool_mode=options.mode)
    samples = [
        json.loads(line)
        for line in Path(__file__).with_name("examples.jsonl").read_text().splitlines()
    ]
    rows = (
        samples
        if options.suite
        else [next(row for row in samples if row["id"] == "donations-en")]
    )
    passed = valid = intents = quantities = exact = 0
    durations = []
    for row in rows:
        start = monotonic()
        allowed = synthetic_manifest(row["workspace"])
        failures = []
        try:
            choice = await select_tool(
                settings,
                [s.manifest(n) for n, s in allowed.items() if n != "unsupported"],
                text=row["text"],
                workspace=row["workspace"],
            )
            if isinstance(choice, Answer):
                selected, args = "answer", None
            else:
                selected = choice.name
                args = allowed[selected].schema.model_validate(choice.arguments)
            valid += 1
            intents += int(selected == row["tool"])
            if selected != row["tool"]:
                failures.append("tool=" + selected)
            failures.extend(
                k
                for k, v in row.get("arguments", {}).items()
                if getattr(args, k, None) != v
            )
            if row.get("quantities"):
                actual = [line.quantity for line in getattr(args, "items", [])]
                expected = row["quantities"]
                quantities += len(expected)
                exact += sum(a == b for a, b in zip(actual, expected))
                if actual != expected:
                    failures.append("quantities")
            passed += not failures
        except (Unavailable, ValueError, KeyError, AttributeError) as exc:
            failures.append(exc.args[0] if isinstance(exc, Unavailable) else "invalid")
        durations.append(round(monotonic() - start, 2))
        print(
            row["id"],
            options.mode,
            ",".join(failures) or "pass",
            durations[-1],
            flush=True,
        )
        if any(f in {"http_401", "http_403", "unreachable"} for f in failures):
            break
    n = len(durations)
    print(
        f"passed={passed}/{n} valid={valid}/{n} tool={intents}/{n} exact_quantities={exact}/{quantities} "
        f"p50={median(durations):.2f}s p95={sorted(durations)[ceil(0.95 * n) - 1]:.2f}s"
    )
    return int(passed != len(rows))


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
