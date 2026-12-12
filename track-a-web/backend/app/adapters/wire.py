"""Canonical CR v1 wire primitives shared by the reference and PostgreSQL receivers."""

import hashlib
import io
import secrets
import uuid

import cbor2
from Crypto.Protocol import DH, HPKE
from cryptography.hazmat.primitives.asymmetric import ed25519, x25519
from cryptography.hazmat.primitives.ciphers.aead import AESGCM


def pack(value):
    return cbor2.dumps(value, canonical=True)


def check(predicate):
    if not predicate:
        raise ValueError("invalid mesh data")


def decode(raw, limit):
    check(0 < len(raw) <= limit)
    # Check collection lengths and depth before handing data to the general CBOR decoder.
    view = io.BytesIO(raw)

    def walk(depth=0):
        check(depth <= 7)
        byte = view.read(1)
        check(len(byte) == 1)
        first = byte[0]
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
    pub = x25519.X25519PrivateKey.from_private_bytes(seed).public_key().public_bytes_raw()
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


def snapshot(message, created):
    body = decode(message, 1024)
    check(set(body) in (set(range(7)), set(range(8))) and size(body[6], 32))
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
            and number(loc[3], 1, created + 300)
        )
    return body


GROUP_KEY_FILES = ("public/root.pub", "public/directory.cbor", "private/gateway.crkey")


class WireKeys:
    def __init__(self, root_public: bytes, signed_directory: bytes, gateway_credential: bytes):
        signed = decode(signed_directory, 4096)
        self.public_directory = pack(signed)
        root = ed25519.Ed25519PublicKey.from_public_bytes(root_public)
        root.verify(signed[1], domain("CR-DIRECTORY-v1", signed[0]))
        self.directory = decode(signed[0], 4096)
        key = decode(gateway_credential, 256)
        self.seed = key[1]
        self.signer = ed25519.Ed25519PrivateKey.from_private_bytes(key[0])
        self.member = next(
            r
            for r in self.directory[3]
            if r[2] == 0 and r[0] == self.signer.public_key().public_bytes_raw()
        )
        check(self.signer.public_key().public_bytes_raw() == self.member[0])
        check(
            x25519.X25519PrivateKey.from_private_bytes(self.seed).public_key().public_bytes_raw()
            == self.member[1]
        )

    def verify(self, raw, now):
        check(self.directory[1] <= now < self.directory[2])
        env = decode(raw, 2048)
        check(set(env) == set(range(5)))
        h = env[0]
        check(set(range(13)) <= set(h) <= set(range(15)) and h[0] == 1)
        check(all(size(h[i], n) for i, n in ((1, 16), (2, 16), (5, 32), (7, 32))))
        check(number(h[3], 0, 4) and number(h[4], 0, 1) and number(h[6], 1, 2**31 - 1))
        check(number(h[8], 1, now + 300) and number(h[9], h[8] + 1, h[8] + 172800) and number(h[11], 1, 12))
        check(
            isinstance(h[12], list)
            and len(h[12]) <= 3
            and all(size(k, 16) for k in h[12])
            and len(set(h[12])) == len(h[12])
        )
        check(isinstance(env[2], list) and len(env[2]) == len(h[12]) and all(size(w, 80) for w in env[2]))
        check(
            size(env[1], 12 if h[12] else 0)
            and isinstance(env[3], bytes)
            and (len(env[3]) >= 16 if h[12] else not env[3])
        )
        check(14 not in h or h[3] <= 2 and size(h[14], 16))
        if h[3] <= 2:
            check(h[5] == h[7] and 13 not in h and ((h[3] == 0) == (h[6] == 1)))
            check(h[10] == 7 if h[3] == 2 else number(h[10], 3, 5) if h[4] == 0 else number(h[10], 0, 2))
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
            check(len(h[12]) <= 1 and (c[2] != 3 or len(h[12]) == 1))
            author = next(r for r in self.directory[3] if r[0] == h[7])
            check(c[4] == kid(author[1]) and ((c[2] == 0) == (h[3] == 3)) and h[10] == 6)
            check(c[2] != 5 or author[2] == 0)
            check(self.directory[1] <= h[8] < self.directory[2])
        ed25519.Ed25519PublicKey.from_public_bytes(h[7]).verify(
            env[4], domain("CR-EVENT-v1", pack({k: env[k] for k in range(4)}))
        )
        return env

    def response(self, target, raw, reply, action, seq, now, detail=""):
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
            env[3] = AESGCM(key).encrypt(env[1], pack({0: detail}), domain("CR-PAYLOAD-v1", header))
        env[4] = self.signer.sign(domain("CR-EVENT-v1", pack(env)))
        return pack(env)
