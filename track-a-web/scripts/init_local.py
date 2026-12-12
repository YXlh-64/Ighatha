#!/usr/bin/env python3
"""Prepare a local Wabel environment. Safe to run repeatedly.

- Creates .env from .env.example if missing; keeps every value you already set.
- Generates only missing local secrets: POSTGRES_PASSWORD, SESSION_SECRET, WABEL_PASSWORD.
- Never asks for, prints or transmits OPENAI_API_KEY. Uses only the Python standard library.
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
    "WABEL_PASSWORD": lambda: secrets.token_urlsafe(15),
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
    if current.get("APP_MODE") == "demo" and current.get("ASSISTANT_ENABLED") != "true":
        lines = ["APP_MODE=local" if line.startswith("APP_MODE=") else line for line in lines]
    ENV.write_text("\n".join(lines) + "\n", encoding="utf-8")
    try:
        ENV.chmod(0o600)
    except OSError:
        pass

    print(
        f"{'Created' if created else 'Updated'} {ENV.name}"
        + (f" (generated: {', '.join(filled)})" if filled else " (no changes needed)")
    )
    print()
    print("Local accounts: admin, coord, warehouse, field, responder, volunteer, donor, baraka")
    print("The password is stored in .env as WABEL_PASSWORD.")
    print("Start Wabel with .venv/bin/python scripts/run_local.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
