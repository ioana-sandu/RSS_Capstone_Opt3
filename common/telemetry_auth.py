"""Shared message-authentication helpers for Option 3 (Authenticated IoT telemetry).

Both the sender and the gateway import this module, so the canonical form is
defined in exactly one place. If the two sides built it differently, every
valid message would fail verification.

The field names are those of the Session 3 originals (iot_sender.py /
iot_gateway.py): device, seq, temp_c, sent_at. Two fields are added: epoch and tag.

Wire format (one UDP datagram to 10.0.0.2:56830, UTF-8 JSON):

    {"device": "sensor-A", "epoch": 3, "seq": 17, "sent_at": 1765620000.123,
     "temp_c": 22.5, "tag": "<64 hex chars>"}

    device  : enrolled device id (str, <= 40 chars); selects the key on the gateway
    epoch   : boot counter (int >= 0), persisted by the sensor and incremented on
              every boot; lets the sequence counter restart after a reboot
    seq     : sequence number (int >= 1), restarts at 1 on every boot
    sent_at : sender wall-clock time, Unix seconds rounded to 3 decimals
              (exactly as in the original: round(time.time(), 3))
    temp_c  : reading in degrees C (number)
    tag     : HMAC-SHA256 over canonical(...) with the device's own key, hex

Canonical form (the bytes that are MACed):

    b"v1|" + json.dumps({"device","epoch","sent_at","seq","temp_c"},
                        sort_keys=True, separators=(",", ":")).encode()

The "v1|" prefix binds the tag to this protocol version, so a tag can not be
reused in another message format that happens to share a key. The floats are
serialised by Python's json (shortest repr), which survives the JSON round trip
unchanged, so sender and gateway produce identical bytes.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import stat
import time

PROTO_VERSION = b"v1|"
TAG_HEX_LEN = 64  # SHA-256 -> 32 bytes -> 64 hex chars
SIGNED_FIELDS = ("device", "epoch", "seq", "sent_at", "temp_c")


def now_sent_at() -> float:
    return round(time.time(), 3)


def canonical(device: str, epoch: int, seq: int, sent_at, temp_c) -> bytes:
    body = {"device": device, "epoch": epoch, "seq": seq, "sent_at": sent_at, "temp_c": temp_c}
    return PROTO_VERSION + json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")


def compute_tag(key: bytes, device: str, epoch: int, seq: int, sent_at, temp_c) -> str:
    return hmac.new(key, canonical(device, epoch, seq, sent_at, temp_c), hashlib.sha256).hexdigest()


def build_message(key: bytes, device: str, epoch: int, seq: int, temp_c, sent_at: float | None = None) -> dict:
    """Return the signed message as a dict (serialise with encode_message)."""
    if sent_at is None:
        sent_at = now_sent_at()
    msg = {"device": device, "epoch": epoch, "seq": seq, "temp_c": temp_c, "sent_at": sent_at}
    msg["tag"] = compute_tag(key, device, epoch, seq, sent_at, temp_c)
    return msg


def encode_message(msg: dict) -> bytes:
    return json.dumps(msg).encode("utf-8")


def verify_tag(key: bytes, msg: dict) -> bool:
    """Constant-time comparison of the received tag with the expected one."""
    expected = compute_tag(key, msg["device"], msg["epoch"], msg["seq"], msg["sent_at"], msg["temp_c"])
    return hmac.compare_digest(expected, msg["tag"])


# ---------------------------------------------------------------- key files ---

def load_keys(path: str) -> dict[str, bytes]:
    """Load {"device-id": "<hex key>", ...}. Warns if the file is group/world readable."""
    st = os.stat(path)
    if os.name == "posix" and st.st_mode & (stat.S_IRWXG | stat.S_IRWXO):
        print(f"[warn] key file {path} is accessible by group/others; run: chmod 600 {path}")
    with open(path, "r", encoding="utf-8") as f:
        raw = json.load(f)
    keys = {dev: bytes.fromhex(hexkey) for dev, hexkey in raw.items()}
    for dev, k in keys.items():
        if len(k) < 32:
            raise ValueError(f"key for {dev} is {len(k)} bytes; use at least 32 (256 bits)")
    return keys


def load_key(path: str) -> bytes:
    """Load one sensor's own key (a single hex line)."""
    with open(path, "r", encoding="utf-8") as f:
        return bytes.fromhex(f.read().strip())


def load_epoch(path: str) -> int:
    """Boot counter on the sensor: read, increment, persist (fsync) BEFORE sending.

    Called once at sender start-up. Writing before the first message guarantees
    that a crash can never reuse an epoch that was already used on the air.
    """
    try:
        with open(path, "r", encoding="utf-8") as f:
            epoch = int(f.read().strip() or 0)
    except FileNotFoundError:
        epoch = 0
    epoch += 1
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(str(epoch))
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    return epoch
