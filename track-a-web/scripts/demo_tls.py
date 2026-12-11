"""Issue a short-lived LAN server certificate for a local demo. Only ca.crt goes to phones."""

import datetime as dt
import ipaddress
import os
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID


def certificates(directory: Path, host: str):
    address = ipaddress.ip_address(host)
    if address.version != 4 or address.is_unspecified or address.is_multicast or not address.is_private:
        raise ValueError("Choose a private IPv4 address assigned to this computer.")
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    now = dt.datetime.now(dt.timezone.utc)
    ca_file, key_file = directory / "ca.crt", directory / "ca.key"

    def key_bytes(key):
        return key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )

    def builder(subject, issuer, key, days):
        return (
            x509.CertificateBuilder()
            .subject_name(subject)
            .issuer_name(issuer)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - dt.timedelta(minutes=5))
            .not_valid_after(now + dt.timedelta(days=days))
        )

    if not ca_file.exists() and not key_file.exists():
        ca = ec.generate_private_key(ec.SECP256R1())
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Ighatha local exercise CA")])
        cert = (
            builder(name, name, ca, 90)
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), True)
            .add_extension(x509.KeyUsage(False, False, False, False, False, True, True, False, False), True)
            .sign(ca, hashes.SHA256())
        )
        with key_file.open("xb") as key:
            os.fchmod(key.fileno(), 0o600)
            key.write(key_bytes(ca))
        ca_file.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    ca = serialization.load_pem_private_key(key_file.read_bytes(), None)
    cert = x509.load_pem_x509_certificate(ca_file.read_bytes())
    if cert.not_valid_after_utc <= now or cert.public_key() != ca.public_key():
        raise ValueError("Demo CA expired or mismatched. Provision a new demo CA and update phone trust.")
    server_key = ec.generate_private_key(ec.SECP256R1())
    leaf = (
        builder(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, host)]), cert.subject, server_key, 7)
        .add_extension(x509.SubjectAlternativeName([x509.IPAddress(address)]), False)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), True)
        .sign(ca, hashes.SHA256())
    )
    (directory / "server.crt").write_bytes(leaf.public_bytes(serialization.Encoding.PEM))
    (directory / "server.key").write_bytes(key_bytes(server_key))
    (directory / "server.key").chmod(0o600)
    return str(directory / "server.crt"), str(directory / "server.key")
