# Option 3 - gateway, reboot test and measurements: commands in run order

Run on the Ubuntu lab VM, inside the Session 3 Mininet-WiFi topology.
- The gateway station is the one with 10.0.0.2. Find the station names with `net` in the Mininet CLI.
- Replace `<gw>`, `<s1>`, `<s2>` with them, and `O=/home/<user>/opt3` with the real path.
- Use full paths: Mininet stations start in the folder where the topology was launched.

```bash
# 0. once, in a normal VM terminal
sudo apt install -y python3-matplotlib
cd ~/opt3
python3 tools/make_keys.py --out keys sensor-A sensor-B
```

In the Mininet CLI (after starting the Session 3 topology):

```bash
# 1. baseline WITHOUT authentication (original message), 1000 msgs per sensor every 0.05 s
<gw> python3 O/gateway/iot_gateway_auth.py --mode plain --log O/logs/plain/iot-gateway.jsonl > O/logs/gw_plain.out 2>&1 &
<s1> python3 O/iot_sender_auth.py --mode plain --device sensor-A --count 1000 --interval 0.05 --send-log O/logs/plain/send_sensor-A.csv &
<s2> python3 O/iot_sender_auth.py --mode plain --device sensor-B --count 1000 --interval 0.05 --send-log O/logs/plain/send_sensor-B.csv
<gw> pkill -f iot_gateway_auth.py

# 2. the same run WITH HMAC
<gw> python3 O/gateway/iot_gateway_auth.py --keys O/keys/devices.json --log O/logs/hmac/iot-gateway.jsonl > O/logs/gw_hmac.out 2>&1 &
<s1> python3 O/iot_sender_auth.py --device sensor-A --key-file O/keys/sensor-A.key --epoch-file O/state/sensor-A.epoch --count 1000 --interval 0.05 --send-log O/logs/hmac/send_sensor-A.csv &
<s2> python3 O/iot_sender_auth.py --device sensor-B --key-file O/keys/sensor-B.key --epoch-file O/state/sensor-B.epoch --count 1000 --interval 0.05 --send-log O/logs/hmac/send_sensor-B.csv
<gw> pkill -f iot_gateway_auth.py

# 3. reboot test (fresh gateway, new log folder)
<gw> python3 O/gateway/iot_gateway_auth.py --keys O/keys/devices.json --log O/logs/reboot/iot-gateway.jsonl > O/logs/gw_reboot.out 2>&1 &
<s1> python3 O/tools/reboot_test.py --device sensor-A --key-file O/keys/sensor-A.key --gw-log O/logs/reboot/iot-gateway.jsonl --work-dir O/state/reboot --out O/results/reboot_test_output.txt
<gw> pkill -f iot_gateway_auth.py
```

Back in a normal VM terminal:

```bash
# 4. CPU micro-benchmark
python3 tools/bench_verify.py --n 20000 --out results/bench_verify.csv

# 5. tables + plots
python3 tools/analyze.py --plain-dir logs/plain --hmac-dir logs/hmac \
    --bench results/bench_verify.csv --reboot results/reboot_test_output.csv --out results

# 6. diff against the original (required hand-in)
diff -u iot_gateway_orig.py gateway/iot_gateway_auth.py > results/gateway.diff
```

Steps 1-2 use the teammate's `iot_sender_auth.py` (copy of the Session 3 `iot_sender.py`).
`tools/ref_sender.py` is kept only as a test harness with the same arguments.
Diff of the sender copy (required hand-in):
```bash
diff -u iot_sender_orig.py iot_sender_auth.py > results/sender.diff
```

Outputs used in the report:
- `results/results_tables.md` and `results/overhead_summary.csv`
- `results/fig_bytes.png`, `results/fig_verify_time.png`, `results/fig_latency.png`
- `results/reboot_test_output.txt`
- `logs/*/iot-gateway-rejections.jsonl`
