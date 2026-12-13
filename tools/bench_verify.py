#!/usr/bin/env python3
"""Micro-benchmark of the gateway's per-message check, without the network.

Runs the real Gateway.check() on N pre-built datagrams in plain and in hmac
mode, so the difference is only the authentication work (parse + field checks
+ HMAC + compare_digest + freshness + replay state). This isolates CPU cost
from UDP/scheduling noise in the end-to-end runs.

  python3 bench_verify.py --n 20000 --out ../results/bench_verify.csv
"""
import argparse
import os
import secrets
import statistics
import sys

import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "common"))
sys.path.insert(0, os.path.join(HERE, "..", "gateway"))
from telemetry_auth import build_message, encode_message, now_sent_at  # noqa: E402
from iot_gateway_auth import Verifier  # noqa: E402
import json  # noqa: E402


def run(mode, n, key):
    v = Verifier({"sensor-A": key}, mode, 30_000, 5_000)
    t0 = now_sent_at()
    if mode == "hmac":
        data = [encode_message(build_message(key, "sensor-A", 1, i + 1, 23.0, sent_at=t0)) for i in range(n)]
    else:  # the original Session 3 message
        data = [json.dumps({"device": "sensor-A", "seq": i + 1, "temp_c": 23.0, "sent_at": t0}).encode()
                for i in range(n)]
    out = []
    for d in data:
        s = time.perf_counter_ns()
        _, rej, hmac_ns = v.check(d)
        out.append((time.perf_counter_ns() - s, hmac_ns))
        assert rej is None, rej
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=20000)
    ap.add_argument("--warmup", type=int, default=2000)
    ap.add_argument("--out", default="results/bench_verify.csv")
    a = ap.parse_args()
    key = secrets.token_bytes(32)
    run("plain", a.warmup, key)
    run("hmac", a.warmup, key)
    res = {m: run(m, a.n, key) for m in ("plain", "hmac")}
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        f.write("mode,check_ns,hmac_ns\n")
        for m, rows in res.items():
            for c, h in rows:
                f.write(f"{m},{c},{h}\n")
    for m, rows in res.items():
        c = [r[0] for r in rows]
        print(f"{m:5}: n={len(c)} median={statistics.median(c)/1000:.2f} us  mean={statistics.fmean(c)/1000:.2f} us")
    print(f"written: {a.out}")


if __name__ == "__main__":
    main()
