#!/usr/bin/env python3
"""Isolated Wi-Fi IoT exercise: bounded UDP telemetry gateway, not a CoAP/MQTT broker.

Option 3 copy of iot_gateway.py: accepts a reading only if it comes from an
enrolled sensor, carries a valid HMAC-SHA256 tag, is fresh and is not a replay.
Every rejection is logged with its reason (one JSON line, Wazuh-ready).

  --mode hmac   full checks (default)
  --mode plain  original behaviour without authentication (overhead baseline)

Rejection reasons: oversize, malformed, missing_tag, unknown_device, bad_tag,
stale_timestamp, future_timestamp, old_epoch, replayed_seq, old_seq, out_of_range
"""
import argparse
import hashlib
import hmac
import json
import math
import os
import signal
import socket
import sys
import time
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'common'))
from telemetry_auth import canonical, load_keys  # noqa: E402

RUNNING = True
MAX_DATAGRAM = 1024
REQUIRED = ('device', 'epoch', 'seq', 'sent_at', 'temp_c')


def shutdown(_signal, _frame):
    global RUNNING
    RUNNING = False


def is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def is_number(v):
    return (is_int(v) or isinstance(v, float)) and math.isfinite(v)


class Verifier:
    """All checks of one datagram; keeps the per-device replay state."""

    def __init__(self, keys, mode='hmac', window_ms=30_000, skew_ms=5_000, state_file=None):
        self.keys, self.mode = keys, mode
        self.window_ms, self.skew_ms = window_ms, skew_ms
        self.state_file = state_file
        self.state = {}  # device -> [epoch, seq] of the last ACCEPTED message
        if state_file and os.path.exists(state_file):
            with open(state_file, encoding='utf-8') as f:
                self.state = json.load(f)
            print(f'loaded replay state for {len(self.state)} device(s) from {state_file}', flush=True)

    def check(self, data):
        """Return (payload, None, hmac_ns) if accepted, (payload_or_None, (reason, detail), hmac_ns) if not."""
        if len(data) > MAX_DATAGRAM:
            return None, ('oversize', f'{len(data)} bytes > {MAX_DATAGRAM}'), 0
        try:
            payload = json.loads(data.decode('utf-8'))
        except (UnicodeError, json.JSONDecodeError) as exc:
            return None, ('malformed', f'invalid telemetry: {type(exc).__name__}'), 0
        if not isinstance(payload, dict):
            return None, ('malformed', 'JSON is not an object'), 0

        if self.mode == 'plain':  # the original checks, nothing more
            try:
                str(payload['device']); temp = float(payload['temp_c']); int(payload['seq'])
            except (KeyError, ValueError, TypeError) as exc:
                return payload, ('malformed', f'invalid telemetry: {type(exc).__name__}'), 0
            if not (-50 <= temp <= 150):
                return payload, ('out_of_range', 'temperature outside accepted input range'), 0
            return payload, None, 0

        missing = [k for k in REQUIRED if k not in payload]
        if missing:
            return payload, ('malformed', 'missing field(s): ' + ','.join(missing)), 0
        if payload.get('tag') in (None, ''):
            return payload, ('missing_tag', 'no tag field'), 0
        dev, epoch, seq, sent_at, temp, tag = (payload[k] for k in
                                               ('device', 'epoch', 'seq', 'sent_at', 'temp_c', 'tag'))
        if not (isinstance(dev, str) and len(dev) <= 40 and is_int(epoch) and is_int(seq)
                and is_number(sent_at) and is_number(temp) and isinstance(tag, str)):
            return payload, ('malformed', 'wrong field type'), 0
        if epoch < 0 or seq < 1:
            return payload, ('malformed', 'epoch < 0 or seq < 1'), 0

        key = self.keys.get(dev)
        if key is None:
            return payload, ('unknown_device', f'device {dev!r} not enrolled'), 0

        # Origin and integrity first: nothing below trusts an unauthenticated field.
        t0 = time.perf_counter_ns()
        expected = hmac.new(key, canonical(dev, epoch, seq, sent_at, temp), hashlib.sha256).hexdigest()
        ok = hmac.compare_digest(expected, tag.lower()) if len(tag) == 64 else False
        hmac_ns = time.perf_counter_ns() - t0
        if not ok:
            return payload, ('bad_tag', 'HMAC mismatch (altered message or wrong key)'), hmac_ns

        # Freshness
        age_ms = round(time.time() * 1000 - sent_at * 1000)
        if age_ms > self.window_ms:
            return payload, ('stale_timestamp', f'age {age_ms} ms > window {self.window_ms} ms'), hmac_ns
        if -age_ms > self.skew_ms:
            return payload, ('future_timestamp', f'{-age_ms} ms in the future > skew {self.skew_ms} ms'), hmac_ns

        # Replay / ordering: (epoch, seq) must strictly increase per device
        last = self.state.get(dev)
        if last is not None:
            l_epoch, l_seq = last
            if epoch < l_epoch:
                return payload, ('old_epoch', f'epoch {epoch} < last accepted epoch {l_epoch}'), hmac_ns
            if epoch == l_epoch and seq == l_seq:
                return payload, ('replayed_seq', f'seq {seq} already accepted in epoch {epoch}'), hmac_ns
            if epoch == l_epoch and seq < l_seq:
                return payload, ('old_seq', f'seq {seq} < last accepted {l_seq} in epoch {epoch}'), hmac_ns

        # Original input range check (authentic but implausible reading)
        if not (-50 <= temp <= 150):
            return payload, ('out_of_range', 'temperature outside accepted input range'), hmac_ns
        self.state[dev] = [epoch, seq]
        return payload, None, hmac_ns

    def save_state(self):
        if self.state_file:
            tmp = self.state_file + '.tmp'
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump(self.state, f)
            os.replace(tmp, self.state_file)


def main():
    p = argparse.ArgumentParser(description='Classroom UDP telemetry receiver (authenticated copy)')
    p.add_argument('--bind', default='10.0.0.2')
    p.add_argument('--port', type=int, default=56830)
    p.add_argument('--log', default='/opt/sdwn-lab/state/iot-gateway.jsonl')
    p.add_argument('--reject-log', help='default: iot-gateway-rejections.jsonl next to --log')
    p.add_argument('--mode', choices=('hmac', 'plain'), default='hmac')
    p.add_argument('--keys', help='JSON file {device: hex key}; required in hmac mode')
    p.add_argument('--window-ms', type=int, default=30_000, help='max message age (default 30 s)')
    p.add_argument('--skew-ms', type=int, default=5_000, help='max clock skew into the future (default 5 s)')
    p.add_argument('--state-file', help='persist the replay state here across gateway restarts')
    a = p.parse_args()
    if a.mode == 'hmac' and not a.keys:
        p.error('--keys is required in hmac mode')
    keys = load_keys(a.keys) if a.mode == 'hmac' else {}
    reject_log = a.reject_log or str(Path(a.log).parent / 'iot-gateway-rejections.jsonl')
    verifier = Verifier(keys, a.mode, a.window_ms, a.skew_ms, a.state_file)

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)
    Path(a.log).parent.mkdir(parents=True, exist_ok=True)
    Path(reject_log).parent.mkdir(parents=True, exist_ok=True)
    count = n_acc = n_rej = 0
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock, \
            open(a.log, 'a', encoding='utf-8', buffering=1) as log, \
            open(reject_log, 'a', encoding='utf-8', buffering=1) as rlog:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((a.bind, a.port))
        sock.settimeout(1.0)
        print(f'GATEWAY READY on {a.bind}:{a.port} mode={a.mode} enrolled={sorted(keys)} '
              f'window={a.window_ms}ms', flush=True)
        while RUNNING:
            try:
                data, source = sock.recvfrom(4096)
            except socket.timeout:
                continue
            except OSError:
                break
            recv_ns = time.time_ns()
            t0 = time.perf_counter_ns()
            payload, rej, hmac_ns = verifier.check(data)
            verify_ns = time.perf_counter_ns() - t0
            done_ns = time.time_ns()
            pl = payload if isinstance(payload, dict) else {}
            timing = {'mode': a.mode, 'bytes': len(data), 'recv_ns': recv_ns, 'done_ns': done_ns,
                      'verify_ns': verify_ns, 'hmac_ns': hmac_ns}
            count += 1
            if rej is None:
                n_acc += 1
                temp = float(pl['temp_c'])
                record = {'ts': round(time.time(), 3), 'src_ip': source[0],
                          'device': str(pl['device'])[:40], 'seq': int(pl['seq']), 'temp_c': temp,
                          'application_anomaly': bool(temp >= 70),
                          'epoch': pl.get('epoch'), 'sent_at': pl.get('sent_at'), **timing}
                log.write(json.dumps(record, sort_keys=True) + '\n')
                if count <= 6 or count % 20 == 0:
                    print(json.dumps(record, sort_keys=True), flush=True)
            else:
                n_rej += 1
                reason, detail = rej
                record = {'ts': round(time.time(), 3), 'event': 'telemetry_reject',
                          'time': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
                          'src_ip': source[0], 'device': pl.get('device'), 'epoch': pl.get('epoch'),
                          'seq': pl.get('seq'), 'reason': reason, 'detail': detail, **timing}
                rlog.write(json.dumps(record, sort_keys=True) + '\n')
                print(f'REJECT {source[0]} device={pl.get("device")} seq={pl.get("seq")} '
                      f'reason={reason}: {detail}', flush=True)
    verifier.save_state()
    print(f'GATEWAY STOPPED accepted={n_acc} rejected={n_rej}', flush=True)


if __name__ == '__main__':
    main()
