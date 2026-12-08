"""Fleet audit: which non-pin Tasmota features are actually in use?"""
import sys
import json
import time
sys.path.insert(0, ".")
import tasmota2esphome as t
from concurrent.futures import ThreadPoolExecutor

BROKER = "192.168.178.3"

CMDS = ["Status 0", "PulseTime", "Timers", "Interlock", "ShutterMode",
        "Rule1", "Rule2", "Rule3", "Dimmer", "Fade", "Speed",
        "Emulation", "LedState", "BlinkTime", "BlinkCount",
        "PowerDelta", "PowerRetain",
        "SetOption1", "SetOption13", "SetOption15", "SetOption16",
        "SetOption19", "SetOption65", "SetOption73", "SetOption114",
        "SetOption116", "SetOption117", "Template", "Module"]

devs = t.discover_mqtt(BROKER, 1883, None, None, seconds=12)
print(f"{len(devs)} devices\n")

results = {}   # hostname -> {cmd: json}


def probe_http(d):
    host = d.get("hostname") or d.get("topic") or d.get("ip")
    out = {}
    skip_rules = (d.get("hostname") or "").lower() == "flur2og"
    for c in CMDS:
        if skip_rules and c.startswith("Rule"):
            continue
        try:
            out[c] = t.tasmota_cmd(d["ip"], c, timeout=2.5)
        except Exception as e:
            out[c] = {"_err": type(e).__name__}
    return host, out


http_devs = [d for d in devs if d.get("ip") and
             (d.get("hostname") or "").lower() != "dose6"]
rest = [d for d in devs if d not in http_devs]

with ThreadPoolExecutor(12) as ex:
    for host, out in ex.map(probe_http, http_devs):
        results[host] = out

# MQTT fallback for HTTP-unreachable devices
mq = t.MqttDetail(BROKER, 1883, None, None)
for d in rest:
    host = d.get("hostname") or d.get("topic") or d.get("ip")
    topic = d.get("topic") or host
    out = {}
    skip_rules = (d.get("hostname") or "").lower() == "flur2og"
    cmds = [c for c in CMDS if not (skip_rules and c.startswith("Rule"))]
    for r in mq.fetch(topic, cmds, wait=6):
        key = next(iter(r), None)
        if key:
            out.setdefault(key, r)
    results[host] = out
mq.close()

json.dump(results, open("_audit_out.json", "w"), indent=1, default=str)
print("wrote _audit_out.json")
