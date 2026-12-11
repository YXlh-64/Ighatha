#!/usr/bin/env python3
"""Prepare a local demo environment. Safe to run repeatedly.

- Creates .env from .env.example if missing; keeps every value you already set.
- Generates only missing local secrets: POSTGRES_PASSWORD, SESSION_SECRET, DEMO_PASSWORD.
- Never asks for, prints or transmits AIGRID_API_KEY. Uses only the Python standard library.
"""
from __future__ import annotations

import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENV = ROOT / ".env"
EXAMPLE = ROOT / ".env.example"
GENERATED = {
    "POSTGRES_PASSWORD": lambda: secrets.token_urlsafe(24),
    "SESSION_SECRET": lambda: secrets.token_urlsafe(48),
    "DEMO_PASSWORD": lambda: "demo-" + secrets.token_urlsafe(9),
}


def parse(lines: list[str]) -> dict[str, str]:
    out = {}
    for line in lines:
        s = line.strip()
        if s and not s.startswith("#") and "=" in s:
            k, v = s.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def main() -> int:
    if not EXAMPLE.exists():
        print("missing .env.example", file=sys.stderr)
        return 1
    created = not ENV.exists()
    lines = (ENV if ENV.exists() else EXAMPLE).read_text(encoding="utf-8").splitlines()
    current = parse(lines)
    # Add keys that exist in the template but not yet in .env (keeps user edits untouched).
    for line in EXAMPLE.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if s and not s.startswith("#") and "=" in s:
            k = s.split("=", 1)[0].strip()
            if k not in current:
                lines.append(line)
                current[k] = s.split("=", 1)[1].strip()
    filled = []
    for key, make in GENERATED.items():
        if not current.get(key):
            value = make()
            for i, line in enumerate(lines):
                if line.strip().startswith(f"{key}="):
                    lines[i] = f"{key}={value}"
                    break
            else:
                lines.append(f"{key}={value}")
            current[key] = value
            filled.append(key)
    ENV.write_text("\n".join(lines) + "\n", encoding="utf-8")
    try:
        ENV.chmod(0o600)
    except OSError:
        pass

    print(f"{'Created' if created else 'Updated'} {ENV.name}" + (f" (generated: {', '.join(filled)})" if filled else " (no changes needed)"))
    print()
    print("Demo accounts (local only): admin, coord, coord.atlas, vol.atlas, vol.amel, vol.new")
    print(f"Demo password: {current['DEMO_PASSWORD']}")
    print("  (it is stored in .env as DEMO_PASSWORD; the database is seeded with it on first start)")
    print()
    key_set = bool(current.get("AIGRID_API_KEY"))
    print(f"AI Grid preview: {'key present' if key_set else 'no key, manual entry only'} (LLM_MODE={current.get('LLM_MODE', 'auto')})")
    if not key_set:
        print("  Optional: open .env in an editor and set AIGRID_API_KEY=... yourself, then run")
        print("  docker compose up -d --force-recreate app")
    print()
    print("Native demo: .venv/bin/python scripts/local_demo.py")
    print("Compose demo: docker compose up --build")
    return 0


if __name__ == "__main__":
    sys.exit(main())
