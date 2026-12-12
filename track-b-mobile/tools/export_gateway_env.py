"""Export the existing Android group's gateway credential for a hosted backend."""
import argparse
import base64
import os
from pathlib import Path

import cbor2


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new private .env file")
    parser.add_argument("--group", type=Path, default=Path(__file__).resolve().parents[1] / "mobile/.demo")
    args = parser.parse_args()
    names = ("public/root.pub", "public/directory.cbor", "private/gateway.crkey")
    bundle = {i: (args.group / name).read_bytes() for i, name in enumerate(names)}
    encoded = base64.b64encode(cbor2.dumps(bundle, canonical=True))
    fd = os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as output:
        output.write(b"RELIEF_MESH_BUNDLE=" + encoded + b"\n")


if __name__ == "__main__":
    main()
