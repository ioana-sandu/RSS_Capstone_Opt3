#!/usr/bin/env python3
"""Generate one random 256-bit key per device.

Writes
  <out>/devices.json          gateway key table {device: hex}  (chmod 600)
  <out>/<device>.key          one file per sensor with ONLY its own key (chmod 600)

Example:
  python3 make_keys.py --out ../keys sensor-A sensor-B
"""
import argparse
import json
import os
import secrets


def write_private(path, text):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    if os.name == "posix":
        os.chmod(path, 0o600)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="keys")
    ap.add_argument("devices", nargs="+")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    table = {}
    for dev in a.devices:
        k = secrets.token_hex(32)
        table[dev] = k
        write_private(os.path.join(a.out, f"{dev}.key"), k + "\n")
    write_private(os.path.join(a.out, "devices.json"), json.dumps(table, indent=2) + "\n")
    print(f"wrote {len(table)} keys to {a.out}/ (devices.json + one .key per device)")


if __name__ == "__main__":
    main()
