### Table R1 - Overhead of authentication (end-to-end runs)

Messages: no auth 2000 accepted of 2000 sent; HMAC 2000 accepted of 2000 sent.

| Metric | Unit | No auth | HMAC | Difference | Source (no auth / HMAC) |
|---|---|---|---|---|---|
| Payload bytes per message (median) | B | 77 | 164 | +87 (+113%) | `logs/plain/iot-gateway.jsonl` / `logs/hmac/iot-gateway.jsonl` |
| Gateway check time per message (median) | µs | 38.51 | 128.3 | +89.82 (+233%) | `logs/plain/iot-gateway.jsonl` / `logs/hmac/iot-gateway.jsonl` |
| Gateway check time per message (mean) | µs | 45.45 | 153.8 | +108.4 (+238%) | `logs/plain/iot-gateway.jsonl` / `logs/hmac/iot-gateway.jsonl` |
| Gateway check time per message (p95) | µs | 77.55 | 394.3 | +316.8 (+408%) | `logs/plain/iot-gateway.jsonl` / `logs/hmac/iot-gateway.jsonl` |
| Gateway check time per message (p99) | µs | 275 | 582.6 | +307.6 (+112%) | `logs/plain/iot-gateway.jsonl` / `logs/hmac/iot-gateway.jsonl` |
| of which HMAC + compare_digest (median) | µs | 0 | 63.33 | +63.33 (n/a) | `logs/plain/iot-gateway.jsonl` / `logs/hmac/iot-gateway.jsonl` |
| End-to-end latency (median) | ms | 4.893 | 5.142 | +0.2494 (+5%) | `logs/plain/iot-gateway.jsonl + logs/plain/send_sensor-A.csv, logs/plain/send_sensor-B.csv` / `logs/hmac/iot-gateway.jsonl + logs/hmac/send_sensor-A.csv, logs/hmac/send_sensor-B.csv` |
| End-to-end latency (mean) | ms | 6.502 | 5.908 | -0.5945 (-9%) | `logs/plain/iot-gateway.jsonl + logs/plain/send_sensor-A.csv, logs/plain/send_sensor-B.csv` / `logs/hmac/iot-gateway.jsonl + logs/hmac/send_sensor-A.csv, logs/hmac/send_sensor-B.csv` |
| End-to-end latency (p95) | ms | 16.19 | 11.69 | -4.503 (-28%) | `logs/plain/iot-gateway.jsonl + logs/plain/send_sensor-A.csv, logs/plain/send_sensor-B.csv` / `logs/hmac/iot-gateway.jsonl + logs/hmac/send_sensor-A.csv, logs/hmac/send_sensor-B.csv` |
| End-to-end latency (p99) | ms | 44.99 | 24.86 | -20.13 (-45%) | `logs/plain/iot-gateway.jsonl + logs/plain/send_sensor-A.csv, logs/plain/send_sensor-B.csv` / `logs/hmac/iot-gateway.jsonl + logs/hmac/send_sensor-A.csv, logs/hmac/send_sensor-B.csv` |

### Table R2 - Gateway check time, isolated micro-benchmark (no network)

| Mode | n | median µs | mean µs | p95 µs | p99 µs | Source |
|---|---|---|---|---|---|---|
| plain | 20000 | 1.78 | 1.89 | 1.88 | 3.24 | `results/bench_verify.csv` |
| hmac | 20000 | 9.31 | 10.19 | 12.05 | 24.50 | `results/bench_verify.csv` |

Added cost of authentication (median): 7.54 µs per message -> at most ~107,354 msg/s on one core for the HMAC check (source: `results/bench_verify.csv`).

### Table R3 - Reboot test verdicts (source: `results/reboot_test_output.csv`)

| Phase | Case | Expected | Observed | Result |
|---|---|---|---|---|
| A | boot1 epoch=0 seq=1 | accepted | accepted | PASS |
| A | boot1 epoch=0 seq=2 | accepted | accepted | PASS |
| A | boot1 epoch=0 seq=3 | accepted | accepted | PASS |
| A | boot1 epoch=0 seq=4 | accepted | accepted | PASS |
| A | boot1 epoch=0 seq=5 | accepted | accepted | PASS |
| A | boot2 epoch=0 seq=1 | old_seq | old_seq | PASS |
| A | boot2 epoch=0 seq=2 | old_seq | old_seq | PASS |
| A | boot2 epoch=0 seq=3 | old_seq | old_seq | PASS |
| A | boot2 epoch=0 seq=4 | old_seq | old_seq | PASS |
| A | boot2 epoch=0 seq=5 | replayed_seq | replayed_seq | PASS |
| A | boot2 epoch=0 seq=6 | accepted | accepted | PASS |
| B | epoch=1 seq=1 | accepted | accepted | PASS |
| B | epoch=1 seq=2 | accepted | accepted | PASS |
| B | epoch=1 seq=3 | accepted | accepted | PASS |
| B | epoch=1 seq=4 | accepted | accepted | PASS |
| B | epoch=1 seq=5 | accepted | accepted | PASS |
| B | epoch=2 seq=1 | accepted | accepted | PASS |
| B | epoch=2 seq=2 | accepted | accepted | PASS |
| B | epoch=2 seq=3 | accepted | accepted | PASS |
| C | replay captured epoch=1 seq=3 | old_epoch | old_epoch | PASS |
| C | captured msg with epoch changed to 12 | bad_tag | bad_tag | PASS |
| C | duplicate epoch=2 seq=3 | replayed_seq | replayed_seq | PASS |
| D | epoch=1 seq=1 after wipe | old_epoch | old_epoch | PASS |
