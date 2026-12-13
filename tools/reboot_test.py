#!/usr/bin/env python3
"""Reboot test (Option 3, Task 5): what happens when a sensor reboots and its
sequence counter restarts, with and without a persisted boot counter (epoch).

It plays the sensor (it holds that sensor's key), sends crafted datagrams to the
RUNNING gateway, and after each one reads the gateway's verdict from its logs.

Start the gateway fresh first (no --state-file, or a new one), so it has no
prior state for the test device, then run on a sensor station:

  python3 reboot_test.py --target 10.0.0.2 --device sensor-A \
      --key-file ../keys/sensor-A.key --gw-log ../logs/reboot/iot-gateway.jsonl \
      --work-dir ../state/reboot --out ../results/reboot_test_output.txt

Mininet stations share the VM file system, so the script can read the gateway
logs directly.

Phases
  A  naive sensor: sequence counter only in RAM, epoch always 0
  B  sensor with persisted epoch (incremented and fsynced at every boot)
  C  attacks across a reboot: replay of a pre-reboot message, forged epoch
  D  epoch file lost (flash wiped): shows the re-enrolment case
"""
import argparse
import json
import os
import socket
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "common"))
from telemetry_auth import build_message, encode_message, load_epoch  # noqa: E402


class LogTail:
    """Reads only lines appended after construction."""

    def __init__(self, path):
        self.path = path
        self.pos = os.path.getsize(path) if os.path.exists(path) else 0

    def new_lines(self):
        if not os.path.exists(self.path):
            return []
        with open(self.path, "r", encoding="utf-8") as f:
            f.seek(self.pos)
            data = f.read()
            self.pos = f.tell()
        return [json.loads(l) for l in data.splitlines() if l.strip()]


class Runner:
    def __init__(self, a):
        self.a = a
        with open(a.key_file, encoding="utf-8") as f:
            self.key = bytes.fromhex(f.read().strip())
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.acc = LogTail(a.gw_log)
        self.rej = LogTail(a.gw_reject_log or os.path.join(os.path.dirname(os.path.abspath(a.gw_log)), "iot-gateway-rejections.jsonl"))
        self.rows = []
        self.out_lines = []

    def say(self, text=""):
        print(text)
        self.out_lines.append(text)

    def send_raw(self, payload: bytes, phase, label, expected):
        self.sock.sendto(payload, (self.a.target, self.a.port))
        verdict, detail = "NO RESPONSE", ""
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            time.sleep(0.05)
            acc, rej = self.acc.new_lines(), self.rej.new_lines()
            if acc:
                verdict, detail = "accepted", ""
                break
            if rej:
                verdict, detail = rej[-1]["reason"], rej[-1]["detail"]
                break
        ok = "PASS" if verdict == expected else "FAIL"
        self.rows.append((phase, label, expected, verdict, ok))
        self.say(f"  [{ok}] {label:<44} expected={expected:<13} got={verdict:<13} {detail}")
        return verdict

    def send(self, epoch, seq, phase, label, expected, temp_c=23.0):
        msg = build_message(self.key, self.a.device, epoch, seq, temp_c)
        self.send_raw(encode_message(msg), phase, label, expected)
        return msg


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", default="10.0.0.2")
    ap.add_argument("--port", type=int, default=56830)
    ap.add_argument("--device", default="sensor-A")
    ap.add_argument("--key-file", required=True)
    ap.add_argument("--gw-log", required=True, help="the gateway --log file (accepted readings)")
    ap.add_argument("--gw-reject-log", help="default: iot-gateway-rejections.jsonl next to --gw-log")
    ap.add_argument("--work-dir", default="state/reboot", help="holds the test's epoch file")
    ap.add_argument("--out", default="results/reboot_test_output.txt")
    a = ap.parse_args()

    os.makedirs(a.work_dir, exist_ok=True)
    epoch_file = os.path.join(a.work_dir, f"{a.device}.epoch")
    if os.path.exists(epoch_file):
        os.remove(epoch_file)
    r = Runner(a)
    r.say(f"Reboot test  device={a.device}  gateway={a.target}:{a.port}  "
          f"start={time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}")

    # ---------------------------------------------------------------- A ----
    r.say("\nPhase A - naive sensor: counter in RAM, epoch fixed at 0")
    r.say(" boot 1:")
    for s in range(1, 6):
        r.send(0, s, "A", f"boot1 epoch=0 seq={s}", "accepted")
    r.say(" reboot -> counter restarts at 1:")
    for s in range(1, 7):
        exp = "old_seq" if s < 5 else ("replayed_seq" if s == 5 else "accepted")
        r.send(0, s, "A", f"boot2 epoch=0 seq={s}", exp)
    lost = sum(1 for row in r.rows if row[0] == "A" and row[1].startswith("boot2") and row[3] != "accepted")
    r.say(f" => {lost} genuine readings dropped after the reboot until the counter passed the old value")

    # ---------------------------------------------------------------- B ----
    r.say("\nPhase B - sensor persists its boot counter (epoch) and fsyncs it at boot")
    e1 = load_epoch(epoch_file)          # 1
    r.say(f" boot (epoch file -> {e1}):")
    captured = None
    for s in range(1, 6):
        m = r.send(e1, s, "B", f"epoch={e1} seq={s}", "accepted")
        if s == 3:
            captured = m
    e2 = load_epoch(epoch_file)          # 2
    r.say(f" reboot (epoch file -> {e2}), counter restarts at 1:")
    for s in range(1, 4):
        r.send(e2, s, "B", f"epoch={e2} seq={s}", "accepted")

    # ---------------------------------------------------------------- C ----
    r.say("\nPhase C - attacks across the reboot")
    r.send_raw(encode_message(captured), "C", f"replay captured epoch={e1} seq=3", "old_epoch")
    forged = dict(captured)
    forged["epoch"] = e2 + 10            # try to jump ahead without the key
    r.send_raw(encode_message(forged), "C", f"captured msg with epoch changed to {e2 + 10}", "bad_tag")
    r.send(e2, 3, "C", f"duplicate epoch={e2} seq=3", "replayed_seq")

    # ---------------------------------------------------------------- D ----
    r.say("\nPhase D - epoch file lost (flash wiped); counter state is gone")
    os.remove(epoch_file)
    e_lost = load_epoch(epoch_file)      # back to 1
    r.send(e_lost, 1, "D", f"epoch={e_lost} seq=1 after wipe", "old_epoch")
    r.say(" => the gateway refuses the device until it is re-enrolled (new key or reset of its gateway state)")

    # ------------------------------------------------------------ summary ---
    n = len(r.rows)
    n_pass = sum(1 for row in r.rows if row[4] == "PASS")
    r.say(f"\nSummary: {n_pass}/{n} verdicts as expected")
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        f.write("\n".join(r.out_lines) + "\n")
    csv_path = os.path.splitext(a.out)[0] + ".csv"
    with open(csv_path, "w", encoding="utf-8") as f:
        f.write("phase,case,expected,observed,result\n")
        for row in r.rows:
            f.write(",".join(row) + "\n")
    print(f"\nwritten: {a.out} and {csv_path}")
    sys.exit(0 if n_pass == n else 1)


if __name__ == "__main__":
    main()
