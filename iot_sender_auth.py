#!/usr/bin/env python3
"""Sends bounded classroom UDP sensor readings inside the 10.0.0.0/24 lab.

Option 3 copy of iot_sender.py (protocol v1, see common/telemetry_auth.py):
each message carries the device's boot counter (epoch) and an HMAC-SHA256 tag
made with the device's own key.
  --mode hmac   authenticated message (default)
  --mode plain  exactly the original message, the baseline for the overhead runs
  --send-log    CSV device,epoch,seq,send_ns,bytes for the end-to-end latency
"""
import argparse
import json
import socket
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / 'common'))
from telemetry_auth import build_message, encode_message, load_epoch, load_key  # noqa: E402


def main():
    p = argparse.ArgumentParser(description='Simulated IoT sensor traffic (authenticated)')
    p.add_argument('--device', required=True)
    p.add_argument('--target', default='10.0.0.2')
    p.add_argument('--port', type=int, default=56830)
    p.add_argument('--count', type=int, default=5)
    p.add_argument('--interval', type=float, default=0.4)
    p.add_argument('--temp', type=float, default=23.0)
    p.add_argument('--mode', choices=['hmac', 'plain'], default='hmac')
    p.add_argument('--key-file', help="default: keys/<device>.key next to this script")
    p.add_argument('--epoch-file', help="default: state/<device>.epoch next to this script")
    p.add_argument('--send-log', help='CSV: device,epoch,seq,send_ns,bytes')
    a = p.parse_args()
    if a.target not in ('10.0.0.2', '127.0.0.1'):
        p.error('only the lab gateway 10.0.0.2 (or local test 127.0.0.1) is allowed')
    # count raised from 100 to 1000 for the measurement runs (1000 x 0.05 s = 50 s, still bounded)
    if not 1 <= a.count <= 1000 or not 0.01 <= a.interval <= 5:
        p.error('count must be 1..1000 and interval 0.01..5 seconds')
    if not (0 < a.port < 65536):
        p.error('invalid UDP port')
    device = a.device[:40]

    key, epoch = None, 0
    if a.mode == 'hmac':
        key = load_key(a.key_file or str(HERE / 'keys' / f'{device}.key'))
        epoch = load_epoch(a.epoch_file or str(HERE / 'state' / f'{device}.epoch'))  # once per boot

    csv = None
    if a.send_log:
        Path(a.send_log).parent.mkdir(parents=True, exist_ok=True)
        csv = open(a.send_log, 'w', encoding='utf-8', buffering=1)
        csv.write('device,epoch,seq,send_ns,bytes\n')
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        for seq in range(1, a.count + 1):
            if a.mode == 'hmac':
                data = encode_message(build_message(key, device, epoch, seq, a.temp))
            else:  # the original Session 3 object, unchanged
                obj = {'device': device, 'seq': seq,
                       'temp_c': a.temp, 'sent_at': round(time.time(), 3)}
                data = json.dumps(obj).encode('utf-8')
            t = time.time_ns()
            sock.sendto(data, (a.target, a.port))
            if csv:
                csv.write(f'{device},{epoch},{seq},{t},{len(data)}\n')
            time.sleep(a.interval)
    if csv:
        csv.close()
    print(f'SENT {a.count} UDP telemetry packets from {device} to {a.target}:{a.port} '
          f'mode={a.mode} epoch={epoch}', flush=True)


if __name__ == '__main__':
    main()
