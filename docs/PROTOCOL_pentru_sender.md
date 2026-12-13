# Contract sender ↔ gateway (Opțiunea 3)

Gateway-ul (`gateway/iot_gateway_auth.py`, copie a `iot_gateway.py` din Session 3) acceptă un mesaj doar dacă respectă exact formatul de mai jos.
Cel mai simplu e ca sender-ul să importe `common/telemetry_auth.py`, ca să nu construim forma canonică diferit pe cele două părți.

**Destinație:** UDP `10.0.0.2:56830`, ca în original.

## 1. Mesajul (o datagramă UDP, `json.dumps(obj)` ca în original)

```json
{"device": "sensor-A", "epoch": 3, "seq": 17, "temp_c": 23.0, "sent_at": 1765620000.123, "tag": "<64 hex>"}
```

| Câmp | Tip | Regulă |
|---|---|---|
| `device` | str ≤ 40 | id-ul înrolat (`sensor-A`, `sensor-B`); alege cheia pe gateway |
| `epoch` | int ≥ 0 | **nou.** Contor de boot: se citește, se incrementează și se salvează (fsync) **la pornire, înainte de primul mesaj** |
| `seq` | int ≥ 1 | ca în original: pornește de la 1 la fiecare rulare (boot) |
| `temp_c` | număr | ca în original; gateway-ul respinge valorile din afara [-50, 150] (`out_of_range`) |
| `sent_at` | float | ca în original: `round(time.time(), 3)` |
| `tag` | str | **nou.** HMAC-SHA256 în hex peste forma canonică, cu cheia **proprie** dispozitivului |

## 2. Forma canonică (exact acești octeți intră în HMAC)

```
b"v1|" + json.dumps({"device","epoch","sent_at","seq","temp_c"}, sort_keys=True, separators=(",", ":"))
```

## 3. Ce schimbi în `iot_sender.py`

```python
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'common'))
from telemetry_auth import build_message, encode_message, load_epoch, load_key

key   = load_key(a.key_file)              # ex: keys/sensor-A.key
epoch = load_epoch(a.epoch_file)          # o singură dată, la pornire
for seq in range(1, a.count + 1):
    msg = build_message(key, a.device[:40], epoch, seq, a.temp)   # pune sent_at și tag
    sock.sendto(encode_message(msg), (a.target, a.port))
    time.sleep(a.interval)
```

## 4. Opțiuni de care am nevoie pentru măsurători

1. `--mode plain`: trimite **exact obiectul original** `{'device','seq','temp_c','sent_at'}`, fără `epoch` și `tag`. E baza comparației „fără autentificare”.
2. `--send-log FILE.csv`: o linie per mesaj, `device,epoch,seq,send_ns,bytes`, cu `send_ns = time.time_ns()` **imediat înainte de `sendto`**. În modul plain, `epoch` se scrie 0. Din fișierul ăsta calculez latența end-to-end.
3. `--count` până la 1000: originalul permite maximum 100, iar măsurătorile au nevoie de mai multe mostre. Trece în raport ca abatere justificată.

`tools/ref_sender.py` face deja toate astea, cu aceleași argumente ca originalul (`--device --target --port --count --interval --temp`) plus `--mode`, `--key-file`, `--epoch-file`, `--send-log`. Îl poți folosi ca model.

## 5. Chei

`python3 tools/make_keys.py --out keys sensor-A sensor-B` generează:
- `keys/devices.json`, pentru gateway (toate cheile);
- `keys/sensor-A.key` și `keys/sensor-B.key`, câte unul pentru fiecare senzor.

Toate au `chmod 600`. Pe VM generăm **un singur set**, folosit de amândoi. Cheile nu intră în ZIP-ul de evidență și nici pe GitHub.

## 6. Pornirea gateway-ului (în Mininet, pe stația cu 10.0.0.2)

```
python3 /home/<user>/opt3/gateway/iot_gateway_auth.py --keys /home/<user>/opt3/keys/devices.json \
    --log /home/<user>/opt3/logs/hmac/iot-gateway.jsonl
```
- Implicit ascultă pe `--bind 10.0.0.2` și `--port 56830`.
- Respingerile ajung în `iot-gateway-rejections.jsonl`, în același folder cu `--log`.
- Test local pe Windows sau Linux, fără Mininet: adaugi `--bind 127.0.0.1`, iar la sender `--target 127.0.0.1`.

## 7. Motivele de respingere (`iot-gateway-rejections.jsonl`)

`oversize`, `malformed`, `missing_tag`, `unknown_device`, `bad_tag`, `stale_timestamp`, `future_timestamp`, `old_epoch`, `replayed_seq`, `old_seq`, `out_of_range`.

Ce vector de test îi corespunde fiecăruia (verificat local):

| Vector de test | Motiv |
|---|---|
| citire modificată | `bad_tag` |
| cheie greșită | `bad_tag` |
| fără tag | `missing_tag` |
| mesaj repetat | `replayed_seq` |
| mesaj mai vechi de 30 s | `stale_timestamp` |
| dispozitiv neînrolat | `unknown_device` |
