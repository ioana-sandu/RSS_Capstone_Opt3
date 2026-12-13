# Opt 3 - Authenticated IoT telemetry (HMAC-SHA256): commands in run order
Lab VM: Ubuntu 26.04.1, Mininet-WiFi 2.3.1b4, OVS 3.7.1, Suricata 8.0.3 (versions: results/versions.txt).
Keys (keys/) and epoch state (state/) are NOT in this archive; step 1 regenerates them.
O=$HOME/opt3

1. cd $O && python3 tools/make_keys.py --out keys sensor-A sensor-B ; mkdir -p logs/plain logs/hmac logs/reboot logs/tv results state
2. Terminal D: sudo install -m 644 /opt/sdwn-lab/scripts/sdwn_learning.py /opt/pox/ext/ ; sudo systemctl start openvswitch-switch ; sudo mn -c ; bash /opt/sdwn-lab/scripts/preflight.sh
3. Terminal A: cd /opt/pox && python3 pox.py openflow.of_01 --address=127.0.0.1 --port=6633 sdwn_learning
4. Terminal B: sudo env PYTHONPATH=/opt/mininet-wifi "$HOME/mininet-wifi-venv/bin/python" /opt/sdwn-lab/topology.py
   then: sta1 ping -c 4 sta2 ; sta3 ping -c 4 sta2   (gateway = sta2, sensor-A = sta1, sensor-B = sta3)
   All commands below are typed at the mininet-wifi> prompt.
5. Baseline without auth (logs/plain):
   sta2 sh -c 'python3 $O/gateway/iot_gateway_auth.py --mode plain --log $O/logs/plain/iot-gateway.jsonl > $O/logs/gw_plain.out 2>&1 &'
   sta1 python3 $O/iot_sender_auth.py --mode plain --device sensor-A --count 1000 --interval 0.05 --send-log $O/logs/plain/send_sensor-A.csv &
   sta3 python3 $O/iot_sender_auth.py --mode plain --device sensor-B --count 1000 --interval 0.05 --send-log $O/logs/plain/send_sensor-B.csv
   sta2 pkill -f iot_gateway_auth.py
6. Same run with HMAC (logs/hmac):
   sta2 sh -c 'python3 $O/gateway/iot_gateway_auth.py --keys $O/keys/devices.json --log $O/logs/hmac/iot-gateway.jsonl > $O/logs/gw_hmac.out 2>&1 &'
   sta1 python3 $O/iot_sender_auth.py --device sensor-A --key-file $O/keys/sensor-A.key --epoch-file $O/state/sensor-A.epoch --count 1000 --interval 0.05 --send-log $O/logs/hmac/send_sensor-A.csv &
   sta3 python3 $O/iot_sender_auth.py --device sensor-B --key-file $O/keys/sensor-B.key --epoch-file $O/state/sensor-B.epoch --count 1000 --interval 0.05 --send-log $O/logs/hmac/send_sensor-B.csv
   sta2 pkill -f iot_gateway_auth.py
7. Reboot test (fresh gateway, logs/reboot):
   sta2 sh -c 'python3 $O/gateway/iot_gateway_auth.py --keys $O/keys/devices.json --log $O/logs/reboot/iot-gateway.jsonl > $O/logs/gw_reboot.out 2>&1 &'
   sta1 python3 $O/tools/reboot_test.py --device sensor-A --key-file $O/keys/sensor-A.key --gw-log $O/logs/reboot/iot-gateway.jsonl --work-dir $O/state/reboot --out $O/results/reboot_test_output.txt
   sta2 pkill -f iot_gateway_auth.py
8. Test vectors (fresh gateway, logs/tv):
   sta2 sh -c 'python3 $O/gateway/iot_gateway_auth.py --keys $O/keys/devices.json --log $O/logs/tv/iot-gateway.jsonl > $O/logs/gw_tv.out 2>&1 &'
   sta1 python3 $O/tools/test_vectors.py        (writes results/test_vectors_output.txt)
   sta2 pkill -f iot_gateway_auth.py
9. Leave Mininet (exit), Ctrl+C in Terminal A, then: sudo mn -c ; sudo ovs-vsctl show | tee results/cleanup_proof.txt
10. Tables and plots (normal terminal):
   python3 tools/bench_verify.py --n 20000 --out results/bench_verify.csv
   python3 tools/analyze.py --plain-dir logs/plain --hmac-dir logs/hmac --bench results/bench_verify.csv --reboot results/reboot_test_output.csv --out results
11. Diffs against the Session 3 originals:
   diff -u iot_sender_orig.py iot_sender_auth.py > results/sender.diff
   diff -u iot_gateway_orig.py gateway/iot_gateway_auth.py > results/gateway.diff
Outputs: results/results_tables.md, overhead_summary.csv, fig_*.png, reboot_test_output.*, test_vectors_output.txt, *.diff, cleanup_proof.txt
Rejection logs: logs/tv/iot-gateway-rejections.jsonl (test vectors), logs/*/iot-gateway-rejections.jsonl
