#!/usr/bin/env python3
"""Test vectors (Option 3, task 3): 1 changed reading, 2 wrong key, 3 missing tag,
4 repeated message, 5 stale timestamp, plus valid messages from two sensors."""
import json, os, socket, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
sys.path.insert(0, os.path.join(ROOT, "common"))
from telemetry_auth import build_message, encode_message, load_key

GW_LOG = os.path.join(ROOT, "logs", "tv", "iot-gateway.jsonl")
RJ_LOG = os.path.join(ROOT, "logs", "tv", "iot-gateway-rejections.jsonl")
OUT = os.path.join(ROOT, "results", "test_vectors_output.txt")
TARGET = ("10.0.0.2", 56830)

class Tail:
    def __init__(self, p):
        self.p = p
        self.pos = os.path.getsize(p) if os.path.exists(p) else 0
    def new(self):
        if not os.path.exists(self.p):
            return []
        with open(self.p, encoding="utf-8") as f:
            f.seek(self.pos); d = f.read(); self.pos = f.tell()
        return [json.loads(l) for l in d.splitlines() if l.strip()]

kA = load_key(os.path.join(ROOT, "keys", "sensor-A.key"))
kB = load_key(os.path.join(ROOT, "keys", "sensor-B.key"))
wrong = bytes.fromhex("ab" * 32)
acc, rej = Tail(GW_LOG), Tail(RJ_LOG)
sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
lines, bad = [], 0

def send(label, msg, expected):
    global bad
    sock.sendto(encode_message(msg), TARGET)
    verdict, detail = "NO RESPONSE", ""
    end = time.monotonic() + 2
    while time.monotonic() < end:
        time.sleep(0.05)
        a, r = acc.new(), rej.new()
        if a: verdict = "accepted"; break
        if r: verdict, detail = r[-1]["reason"], r[-1]["detail"]; break
    ok = "PASS" if verdict == expected else "FAIL"
    bad += ok == "FAIL"
    s = f"[{ok}] {label:<34} expected={expected:<16} got={verdict:<16} {detail}"
    print(s); lines.append(s)

m1 = build_message(kA, "sensor-A", 1, 1, 22.0)
send("valid sensor-A seq=1", m1, "accepted")
send("valid sensor-B seq=1", build_message(kB, "sensor-B", 1, 1, 24.0), "accepted")
m = build_message(kA, "sensor-A", 1, 2, 22.0); m["temp_c"] = 99.0
send("1 changed reading (22.0 -> 99.0)", m, "bad_tag")
send("2 wrong key", build_message(wrong, "sensor-A", 1, 2, 22.0), "bad_tag")
m = build_message(kA, "sensor-A", 1, 2, 22.0); del m["tag"]
send("3 missing tag", m, "missing_tag")
send("4 repeated message (seq=1 again)", m1, "replayed_seq")
send("5 stale (signed 120 s ago)", build_message(kA, "sensor-A", 1, 2, 22.0, sent_at=round(time.time() - 120, 3)), "stale_timestamp")
send("valid sensor-A seq=2", build_message(kA, "sensor-A", 1, 2, 22.0), "accepted")
send("valid sensor-B seq=2", build_message(kB, "sensor-B", 1, 2, 24.0), "accepted")
s = f"Summary: {9 - bad}/9 verdicts as expected"
print(s); lines.append(s)
os.makedirs(os.path.dirname(OUT), exist_ok=True)
open(OUT, "w", encoding="utf-8").write("\n".join(lines) + "\n")
