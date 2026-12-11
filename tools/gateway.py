#!/usr/bin/env python3
"""Local demo Part B gateway. Only the TLS mesh routes are exposed to phones."""

import argparse
import hashlib
import hmac
import io
import os
import secrets
import sqlite3
import ssl
import struct
import time
import uuid
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from Crypto.Protocol import HPKE, DH
from cryptography.hazmat.primitives.asymmetric import ed25519, x25519
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import cbor2
from provision import DEFAULT, pack


def check(predicate):
    if not predicate:
        raise ValueError("invalid mesh data")


def decode(raw, limit):
    check(0 < len(raw) <= limit)
    # Check collection lengths and depth before handing data to the general CBOR decoder.
    view = io.BytesIO(raw)

    def walk(depth=0):
        check(depth <= 7)
        first = view.read(1)[0]
        major, info = first >> 5, first & 31
        check(info < 28 and major <= 5)
        if info < 24:
            value = info
        else:
            n = 1 << (info - 24)
            size = view.read(n)
            check(len(size) == n)
            value = int.from_bytes(size, "big")
        if major in (2, 3):
            check(value <= limit and len(view.read(value)) == value)
        elif major in (4, 5):
            check(value <= (64 if major == 4 else 32))
            for _ in range(value * (2 if major == 5 else 1)):
                walk(depth + 1)

    walk()
    check(view.tell() == len(raw))
    value = cbor2.loads(raw)
    check(isinstance(value, dict) and pack(value) == raw)
    return value


def digest(b):
    return hashlib.sha256(b).digest()


def domain(label, b):
    return label.encode("ascii") + b"\0" + b


def kid(pub):
    return digest(pub)[:16]


def size(value, n):
    return isinstance(value, bytes) and len(value) == n


def number(value, low, high):
    return type(value) is int and low <= value <= high


def open_body(event, seed):
    h = event[0]
    pub = (
        x25519.X25519PrivateKey.from_private_bytes(seed).public_key().public_bytes_raw()
    )
    index = h[12].index(kid(pub))
    context = domain("CR-WRAP-v1", pack(h) + kid(pub))
    wrapped = event[2][index]
    ctx = HPKE.new(
        receiver_key=DH.import_x25519_private_key(seed),
        aead_id=HPKE.AEAD.AES256_GCM,
        enc=wrapped[:32],
        info=context,
    )
    key = ctx.unseal(wrapped[32:], context)
    return AESGCM(key).decrypt(event[1], event[3], domain("CR-PAYLOAD-v1", pack(h)))


class Gateway:
    def __init__(self, group, db_path):
        signed = decode((group / "public/directory.cbor").read_bytes(), 4096)
        root = ed25519.Ed25519PublicKey.from_public_bytes(
            (group / "public/root.pub").read_bytes()
        )
        root.verify(signed[1], domain("CR-DIRECTORY-v1", signed[0]))
        self.directory = decode(signed[0], 4096)
        key = decode((group / "private/gateway.crkey").read_bytes(), 256)
        self.seed = key[1]
        self.signer = ed25519.Ed25519PrivateKey.from_private_bytes(key[0])
        self.member = next(r for r in self.directory[3] if r[2] == 0)
        check(self.signer.public_key().public_bytes_raw() == self.member[0])
        check(
            x25519.X25519PrivateKey.from_private_bytes(self.seed)
            .public_key()
            .public_bytes_raw()
            == self.member[1]
        )
        self.db = sqlite3.connect(db_path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
          PRAGMA journal_mode=WAL;
          CREATE TABLE IF NOT EXISTS events(id BLOB PRIMARY KEY, hash BLOB NOT NULL, incident BLOB NOT NULL, raw BLOB NOT NULL, receipt BLOB NOT NULL);
          CREATE TABLE IF NOT EXISTS cases(id BLOB PRIMARY KEY, rev INTEGER NOT NULL, kind INTEGER NOT NULL, type INTEGER NOT NULL, event BLOB NOT NULL, reply BLOB, stale INTEGER NOT NULL);
          CREATE TABLE IF NOT EXISTS updates(seq INTEGER PRIMARY KEY, incident BLOB NOT NULL, raw BLOB NOT NULL, expires INTEGER NOT NULL);
          CREATE INDEX IF NOT EXISTS update_incident ON updates(incident,seq);
          CREATE TABLE IF NOT EXISTS config(id INTEGER PRIMARY KEY, cursor_key BLOB NOT NULL);
        """)
        with self.db:
            self.db.execute(
                "INSERT OR IGNORE INTO config VALUES(1,?)", (secrets.token_bytes(32),)
            )
        self.cursor_key = self.db.execute("SELECT cursor_key FROM config").fetchone()[0]

    def verify(self, raw, now):
        env = decode(raw, 2048)
        check(set(env) == set(range(5)))
        h = env[0]
        check(set(range(13)) <= set(h) <= set(range(15)) and h[0] == 1)
        check(all(size(h[i], n) for i, n in ((1, 16), (2, 16), (5, 32), (7, 32))))
        check(number(h[3], 0, 4) and number(h[4], 0, 1) and number(h[6], 1, 2**31 - 1))
        check(
            number(h[8], 1, now + 300)
            and number(h[9], h[8] + 1, h[8] + 172800)
            and number(h[11], 1, 12)
        )
        check(
            isinstance(h[12], list)
            and len(h[12]) <= 3
            and all(size(k, 16) for k in h[12])
            and len(set(h[12])) == len(h[12])
        )
        check(
            isinstance(env[2], list)
            and len(env[2]) == len(h[12])
            and all(size(w, 80) for w in env[2])
        )
        check(
            size(env[1], 12 if h[12] else 0)
            and isinstance(env[3], bytes)
            and (len(env[3]) >= 16 if h[12] else not env[3])
        )
        check(14 not in h or h[3] <= 2 and size(h[14], 16))
        if h[3] <= 2:
            check(h[5] == h[7] and 13 not in h and ((h[3] == 0) == (h[6] == 1)))
            check(
                h[10] == 7
                if h[3] == 2
                else number(h[10], 3, 5)
                if h[4] == 0
                else number(h[10], 0, 2)
            )
            check(kid(self.member[1]) in h[12])
        else:
            c = h[13]
            check(
                set(c) == set(range(5))
                and size(c[0], 16)
                and size(c[1], 32)
                and number(c[2], 0, 5)
                and number(c[3], 1, 2**31 - 1)
            )
            author = next(r for r in self.directory[3] if r[0] == h[7])
            check(
                c[4] == kid(author[1]) and ((c[2] == 0) == (h[3] == 3)) and h[10] == 6
            )
            check(c[2] != 5 or author[2] == 0)
            check(self.directory[1] <= h[8] < self.directory[2])
        ed25519.Ed25519PublicKey.from_public_bytes(h[7]).verify(
            env[4], domain("CR-EVENT-v1", pack({k: env[k] for k in range(4)}))
        )
        return env

    def response(self, target, raw, reply, action, seq, now):
        check(self.directory[1] <= now < self.directory[2])
        h = {
            0: 1,
            1: uuid.uuid4().bytes,
            2: target[2],
            3: 3 if action == 0 else 4,
            4: target[4],
            5: target[5],
            6: target[6],
            7: self.member[0],
            8: now,
            9: now + 172800,
            10: 6,
            11: 12,
            12: [kid(reply)] if reply else [],
            13: {
                0: target[1],
                1: digest(raw),
                2: action,
                3: seq,
                4: kid(self.member[1]),
            },
        }
        env = {0: h, 1: b"", 2: [], 3: b""}
        if reply:
            header = pack(h)
            context = domain("CR-WRAP-v1", header + kid(reply))
            ctx = HPKE.new(
                receiver_key=DH.import_x25519_public_key(reply),
                aead_id=HPKE.AEAD.AES256_GCM,
                info=context,
            )
            key = secrets.token_bytes(32)
            env[1] = secrets.token_bytes(12)
            env[2] = [ctx.enc + ctx.seal(key, context)]
            env[3] = AESGCM(key).encrypt(
                env[1], pack({0: ""}), domain("CR-PAYLOAD-v1", header)
            )
        env[4] = self.signer.sign(domain("CR-EVENT-v1", pack(env)))
        return pack(env)

    def ingest(self, raw):
        now = int(time.time())
        env = self.verify(raw, now)
        h = env[0]
        key = digest(h[5]) + h[2]
        d = digest(raw)
        with self.db:
            prev = self.db.execute(
                "SELECT hash,receipt FROM events WHERE id=?", (h[1],)
            ).fetchone()
            if prev:
                check(prev["hash"] == d)
                return {0: 1, 1: h[1], 2: d, 3: prev["receipt"]}
            receipt = b""
            if h[3] <= 2:
                message = open_body(env, self.seed)
                old = self.db.execute(
                    "SELECT * FROM cases WHERE id=?", (key,)
                ).fetchone()
                reply = old["reply"] if old else None
                if h[3] != 2:
                    body = decode(message, 1024)
                    check(
                        set(body) in (set(range(7)), set(range(8)))
                        and size(body[6], 32)
                    )
                    check(
                        number(body[0], 0, 2)
                        and number(body[1], 0, 2)
                        and number(body[2], 1, 999)
                        and number(body[3], 1, 63)
                    )
                    check(
                        isinstance(body[4], str)
                        and len(body[4].encode()) <= 240
                        and isinstance(body[5], str)
                        and len(body[5].encode()) <= 160
                    )
                    if 7 in body:
                        loc = body[7]
                        check(
                            set(loc) == set(range(4))
                            and number(loc[0], -90000000, 90000000)
                            and number(loc[1], -180000000, 180000000)
                            and number(loc[2], 0, 100000)
                            and number(loc[3], 1, h[8] + 300)
                        )
                    reply = body[6]
                else:
                    check(message == b"")
                check(not old or h[4] == old["type"] and h[6] != old["rev"])
                if not old or ((h[6] > old["rev"] or h[3] == 2) and old["kind"] != 2):
                    self.db.execute(
                        "INSERT OR REPLACE INTO cases VALUES(?,?,?,?,?,?,?)",
                        (key, h[6], h[3], h[4], h[1], reply, int(h[9] <= now)),
                    )
                receipt = self.response(h, raw, reply, 0, 1, now)
                self.db.execute(
                    "INSERT INTO updates(incident,raw,expires) VALUES(?,?,?)",
                    (key, receipt, now + 172800),
                )
            else:
                c = h[13]
                target = self.db.execute(
                    "SELECT * FROM events WHERE id=?", (c[0],)
                ).fetchone()
                if not target:
                    # Retry when the target has arrived via another gateway.
                    raise LookupError("target pending")
                th = decode(target["raw"], 2048)[0]
                check(
                    target["hash"] == c[1]
                    and target["incident"] == key
                    and th[3] <= 2
                    and th[6] == h[6]
                    and th[4] == h[4]
                    and c[4] in th[12]
                )
                check(c[2] == 0 or ((c[2] in (4, 5)) == (th[3] == 2)))
                self.db.execute(
                    "INSERT INTO updates(incident,raw,expires) VALUES(?,?,?)",
                    (key, raw, h[9]),
                )
            self.db.execute(
                "INSERT INTO events VALUES(?,?,?,?,?)", (h[1], d, key, raw, receipt)
            )
        return {0: 0, 1: h[1], 2: d, 3: receipt}

    def token(self, key, seq):
        b = struct.pack(">Q", seq)
        return b + hmac.digest(self.cursor_key, key + b, "sha256")[:16]

    def updates(self, raw):
        req = decode(raw, 8192)
        check(set(req) == {0} and isinstance(req[0], list) and len(req[0]) <= 32)
        updates = []
        cursors = []
        for item in req[0]:
            check(set(item) == {0, 1, 2} and size(item[0], 32) and size(item[1], 16))
            key = item[0] + item[1]
            token = item[2]
            seq = 0
            if token:
                check(size(token, 24))
                seq = struct.unpack(">Q", token[:8])[0]
                check(hmac.compare_digest(self.token(key, seq), token))
            for row in self.db.execute(
                "SELECT * FROM updates WHERE incident=? AND seq>? AND expires>? ORDER BY seq LIMIT ?",
                (key, seq, int(time.time()), 32 - len(updates)),
            ):
                seq = row["seq"]
                updates.append(row["raw"])
            cursors.append({0: item[0], 1: item[1], 2: self.token(key, seq)})
        return {0: updates, 1: cursors}


def serve(gateway, host, port, cert, key):
    rates = OrderedDict()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            try:
                peer = self.client_address[0]
                now = time.monotonic()
                left, seen = rates.pop(peer, (30, now))
                left = min(30, left + (now - seen) * 2)
                rates[peer] = (max(0, left - 1), now)
                if len(rates) > 512:
                    rates.popitem(last=False)
                if left < 1:
                    self.send_error(429)
                    return
                check(self.headers.get_content_type() == "application/cbor")
                length = int(self.headers["Content-Length"])
                check(0 < length <= (2048 if self.path.endswith("/events") else 8192))
                self.connection.settimeout(5)
                raw = self.rfile.read(length)
                check(len(raw) == length)
                if self.path == "/api/v1/mesh/events":
                    result = gateway.ingest(raw)
                elif self.path == "/api/v1/mesh/updates":
                    result = gateway.updates(raw)
                else:
                    self.send_error(404)
                    return
                data = pack(result)
                self.send_response(200)
                self.send_header("Content-Type", "application/cbor")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            except LookupError as e:
                self.send_error(425 if str(e) == "target pending" else 422)
            except sqlite3.Error:
                self.send_error(503)
            except Exception:
                self.send_error(422)

    server = HTTPServer((host, port), Handler)
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.minimum_version = ssl.TLSVersion.TLSv1_2
    tls.load_cert_chain(cert, key)
    server.socket = tls.wrap_socket(server.socket, server_side=True)
    print(
        f"HTTPS gateway listening on {server.server_address[0]}:{server.server_port}",
        flush=True,
    )
    server.serve_forever()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--group", type=Path, default=DEFAULT)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8443)
    parser.add_argument("--cert", required=True)
    parser.add_argument("--key", required=True)
    args = parser.parse_args()
    os.umask(0o077)
    serve(
        Gateway(args.group, args.group / "private/gateway.sqlite"),
        args.host,
        args.port,
        args.cert,
        args.key,
    )
