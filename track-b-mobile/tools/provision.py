#!/usr/bin/env python3
"""Create an isolated device group. Only public/ is packaged in the application."""

import argparse
import os
from pathlib import Path
import tempfile
import time
import cbor2
from cryptography.hazmat.primitives.asymmetric import ed25519, x25519

DEFAULT = Path(__file__).resolve().parents[1] / "mobile" / ".demo"


def pack(value):
    return cbor2.dumps(value, canonical=True)


def generate(dest, days, responders):
    if dest.exists():
        raise SystemExit(
            f"Directory already exists: {dest}. Keep the group or select a new destination."
        )
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        stage = Path(tmp) / "group"
        public = stage / "public"
        private = stage / "private"
        public.mkdir(parents=True)
        private.mkdir(mode=0o700)
        root = ed25519.Ed25519PrivateKey.generate()
        (private / "root.seed").write_bytes(root.private_bytes_raw())
        (public / "root.pub").write_bytes(root.public_key().public_bytes_raw())
        members = []
        for i in range(responders + 1):
            sign = ed25519.Ed25519PrivateKey.generate()
            box = x25519.X25519PrivateKey.generate()
            members.append(
                {
                    0: sign.public_key().public_bytes_raw(),
                    1: box.public_key().public_bytes_raw(),
                    2: int(i != 0),
                }
            )
            name = "gateway" if i == 0 else f"responder-{i}"
            (private / f"{name}.crkey").write_bytes(
                pack({0: sign.private_bytes_raw(), 1: box.private_bytes_raw()})
            )
        now = int(time.time())
        body = pack({0: 1, 1: now - 300, 2: now + days * 86400, 3: members})
        (public / "directory.cbor").write_bytes(
            pack({0: body, 1: root.sign(b"CR-DIRECTORY-v1\0" + body)})
        )
        for file in private.iterdir():
            file.chmod(0o600)
        stage.rename(dest)
    print(
        f"Public APK assets: {dest / 'public'}\nPrivate offline provisioning files: {dest / 'private'}"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=DEFAULT)
    parser.add_argument(
        "--days", type=int, choices=range(1, 366), default=90, metavar="1..365"
    )
    parser.add_argument("--responders", type=int, choices=(1, 2), default=1)
    args = parser.parse_args()
    os.umask(0o077)
    generate(args.out, args.days, args.responders)
