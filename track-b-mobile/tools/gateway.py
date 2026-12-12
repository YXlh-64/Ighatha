#!/usr/bin/env python3
"""Local Part B gateway. Only the TLS mesh routes are exposed to phones."""

import argparse
import hmac
import os
import secrets
import sqlite3
import ssl
import struct
import time
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from provision import DEFAULT, pack


# Import the same wire implementation used by the coordination platform.
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "track-a-web/backend"))
from app.adapters.wire import GROUP_KEY_FILES, WireKeys, check, decode, digest, open_body, size, snapshot


class Gateway(WireKeys):
    def __init__(self, group, db_path):
        super().__init__(*((group / name).read_bytes() for name in GROUP_KEY_FILES))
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
                    body = snapshot(message, h[8])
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
