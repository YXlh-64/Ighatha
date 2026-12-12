#!/usr/bin/env python3
"""Exercise Kotlin -> Python gateway -> Kotlin using the ordinary protocol and fresh test keys."""

import datetime
import ipaddress
import os
import ssl
import sys
import urllib.request
import urllib.error
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from pathlib import Path
import subprocess
import tempfile
from gateway import Gateway, decode, digest, pack
from provision import generate


def https_round_trip(group, raw, sub):
    # The client trusts precisely this temporary certificate and checks the loopback IP SAN.
    sk = ec.generate_private_key(ec.SECP256R1())
    now = datetime.datetime.now(datetime.timezone.utc)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Loopback exercise")])
    certificate = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(sk.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=1))
        .not_valid_after(now + datetime.timedelta(hours=1))
        .add_extension(
            x509.SubjectAlternativeName(
                [x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]
            ),
            False,
        )
        .sign(sk, hashes.SHA256())
    )
    crt, key = group / "test.pem", group / "test.key"
    crt.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
    key.write_bytes(
        sk.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    context = ssl.create_default_context(cafile=str(crt))
    args = [
        sys.executable,
        str(Path(__file__).with_name("gateway.py")),
        "--group",
        str(group),
        "--port",
        "0",
        "--cert",
        str(crt),
        "--key",
        str(key),
    ]
    with subprocess.Popen(args, stdout=subprocess.PIPE, text=True) as server:
        try:
            address = server.stdout.readline().strip().split()[-1]

            def post(route, data):
                request = urllib.request.Request(
                    "https://" + address + "/api/v1/mesh/" + route,
                    data=data,
                    headers={"Content-Type": "application/cbor"},
                )
                with urllib.request.urlopen(
                    request, context=context, timeout=10
                ) as response:
                    return decode(response.read(), 70000)

            first = post("events", raw)
            assert first[0] == 0 and post("events", raw) == {**first, 0: 1}
            assert post("updates", pack({0: [sub]}))[0] == [first[3]]
            try:
                post("events", b"invalid")
            except urllib.error.HTTPError as error:
                assert error.code == 422
            else:
                raise AssertionError("Malformed event accepted")
            return first[3]
        finally:
            server.terminate()


def main():
    cp = os.environ["RELIEF_TEST_CLASSPATH"]
    java = os.environ.get("JAVA", "java")

    def exchange(mode, dest):
        subprocess.run(
            [java, "-cp", cp, "dz.connectedrelief.protocol.InteropKt", mode, str(dest)],
            check=True,
        )

    with tempfile.TemporaryDirectory() as scratch:
        group = Path(scratch) / "group"
        generate(group, 7, 1)
        exchange("create", group)
        gateway = Gateway(group, group / "db.sqlite")
        raw = (group / "source.cbor").read_bytes()
        cancel = (group / "cancel.cbor").read_bytes()
        receipt = gateway.ingest(raw)
        assert receipt[0] == 0 and receipt[2] == digest(raw)
        assert gateway.ingest(raw) == {**receipt, 0: 1}
        (group / "receipt.cbor").write_bytes(receipt[3])
        assert gateway.ingest(cancel)[0] == 0
        header = decode(raw, 2048)[0]
        sub = {0: digest(header[5]), 1: header[2], 2: b""}
        changes = gateway.updates(pack({0: [sub]}))
        assert len(changes[0]) == 2
        assert gateway.updates(pack({0: changes[1]}))[0] == []
        with gateway.db:
            assert gateway.db.execute("SELECT COUNT(*) FROM cases").fetchone()[0] == 1
            assert gateway.db.execute("SELECT kind FROM cases").fetchone()[0] == 2
        gateway2 = Gateway(group, group / "reverse.sqlite")
        gateway2.ingest(cancel)
        gateway2.ingest(raw)
        assert gateway2.db.execute("SELECT kind FROM cases").fetchone()[0] == 2
        try:
            gateway.ingest(raw[:-1] + bytes([raw[-1] ^ 1]))
        except Exception:
            pass
        else:
            raise AssertionError("tampering accepted")
        (group / "receipt.cbor").write_bytes(https_round_trip(group, raw, sub))
        exchange("verify", group)
        print(
            "PASS: independent HPKE/CBOR/Ed25519 interoperability, verified HTTPS round trip, idempotent gateway, cancellation, scoped return cursor"
        )


if __name__ == "__main__":
    main()
