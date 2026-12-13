#!/usr/bin/env python3
"""Reference sender: Session 3 iot_sender.py + HMAC, used to TEST the gateway
and to run the overhead measurements. The teammate's iot_sender_auth.py must
produce the same wire format (common/telemetry_auth.py, docs/PROTOCOL_pentru_sender.md).

--mode plain sends exactly the original object {device, seq, temp_c, sent_at}.
--send-log writes one CSV row per message (device,epoch,seq,send_ns,bytes) so the
analysis can compute end-to-end latency; inside Mininet all stations share one
kernel clock, so time.time_ns() is comparable on both sides.

Bounds as in the original, except --count, raised to 1000 for measurement runs
(1000 x 0.05 s = 50 s, still a bounded classroom run).
"""
import argparse
import json
import os
import socket
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'common'))
from telemetry_auth import build_message, encode_message, load_epoch, load_key  # noqa: E402


def main():
    p = argparse.ArgumentParser(description='Simulated IoT sensor traffic (authenticated reference sender)')
    p.add_argument('--device', required=True)
    p.add_argument('--target', default='10.0.0.2')
    p.add_argument('--port', type=int, default=56830)
    p.add_argument('--count', type=int, default=5)
    p.add_argument('--interval', type=float, default=0.4)
    p.add_argument('--temp', type=float, default=23.0)
    p.add_argument('--mode', choices=('hmac', 'plain'), default='hmac')
    p.add_argument('--key-file', help="this sensor's own key (hmac mode)")
    p.add_argument('--epoch-file', help='persistent boot counter; omit for a naive sensor (epoch 0)')
    p.add_argument('--start-seq', type=int, default=1)
    p.add_argument('--send-log', help='CSV: device,epoch,seq,send_ns,bytes')
    a = p.parse_args()
    if a.target not in ('10.0.0.2', '127.0.0.1'):
        p.error('only the lab gateway 10.0.0.2 (or local test 127.0.0.1) is allowed')
    if not 1 <= a.count <= 1000 or not 0.01 <= a.interval <= 5:
        p.error('count must be 1..1000 and interval 0.01..5 seconds')
    if not (0 < a.port < 65536):
        p.error('invalid UDP port')
    if a.mode == 'hmac' and not a.key_file:
        p.error('--key-file is required in hmac mode')
    key = load_key(a.key_file) if a.mode == 'hmac' else None
    epoch = load_epoch(a.epoch_file) if (a.mode == 'hmac' and a.epoch_file) else 0

    log = None
    if a.send_log:
        os.makedirs(os.path.dirname(os.path.abspath(a.send_log)), exist_ok=True)
        new = not os.path.exists(a.send_log)
        log = open(a.send_log, 'a', encoding='utf-8')
        if new:
            log.write('device,epoch,seq,send_ns,bytes\n')

    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        for seq in range(a.start_seq, a.start_seq + a.count):
            if a.mode == 'hmac':
                data = encode_message(build_message(key, a.device[:40], epoch, seq, a.temp))
            else:
                obj = {'device': a.device[:40], 'seq': seq,
                       'temp_c': a.temp, 'sent_at': round(time.time(), 3)}
                data = json.dumps(obj).encode('utf-8')
            send_ns = time.time_ns()
            sock.sendto(data, (a.target, a.port))
            if log:
                log.write(f'{a.device[:40]},{epoch},{seq},{send_ns},{len(data)}\n')
            time.sleep(a.interval)
    if log:
        log.close()
    print(f'SENT {a.count} UDP telemetry packets from {a.device} to {a.target}:{a.port} '
          f'mode={a.mode} epoch={epoch}', flush=True)


if __name__ == '__main__':
    main()
