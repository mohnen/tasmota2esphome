# /// script
# requires-python = ">=3.10"
# dependencies = ["paho-mqtt>=2.0", "requests>=2.31"]
# ///
"""tasmota2esphome - find Tasmota devices on the LAN and generate ESPHome
YAML configs for them (upload to the ESPHome dashboard manually).

Discovery:
  http  - scan <subnet> port 80, probe http://<ip>/cm?cmnd=Status 0
  mqtt  - connect to <mqtt> broker, publish cmnd/tasmotas/Status 0
          (and cmnd/sonoffs/Status 0), collect stat/<topic>/STATUS* replies
  both  - default; results merged by MAC

Per selected device the tool fetches Status 0, Module, Template and GPIO
via the Tasmota HTTP API and writes <out>/<hostname>.yaml plus a
secrets.yaml stub.

Run:  uv run tasmota2esphome.py --list
      uv run tasmota2esphome.py            # discover + pick + generate
"""
import argparse
import ipaddress
import json
import queue
import socket
import sys
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent))
import esphome_gen


def local_subnet():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("192.168.178.1", 80))
        ip = s.getsockname()[0]
        s.close()
        return str(ipaddress.ip_network(ip + "/24", strict=False))
    except OSError:
        return "192.168.178.0/24"


# ------------------------------------------------------------------ tasmota

def tasmota_cmd(ip, cmd, auth=None, timeout=3.0):
    q = urllib.parse.quote(cmd)
    url = f"http://{ip}/cm?cmnd={q}"
    if auth:
        u, p = auth.split(":", 1)
        url += f"&user={urllib.parse.quote(u)}&password={urllib.parse.quote(p)}"
    import requests
    r = requests.get(url, timeout=timeout)
    return r.json()


def probe_http(ip, auth=None):
    """Return minimal device dict if <ip> runs Tasmota, else None."""
    try:
        d = tasmota_cmd(ip, "Status 0", auth, timeout=1.6)
    except Exception:
        return None
    if not isinstance(d, dict) or "Status" not in d or "StatusNET" not in d:
        return None
    return from_status(d, ip)


def from_status(d, ip=None):
    st, net, fwr = d["Status"], d["StatusNET"], d.get("StatusFWR", {})
    mem = d.get("StatusMEM", {})
    log = d.get("StatusLOG", {})
    return {
        "ip": ip or net.get("IPAddress"),
        "hostname": net.get("Hostname"),
        "mac": net.get("Mac"),
        "module": st.get("Module"),
        "topic": st.get("Topic"),
        "device_name": st.get("DeviceName"),
        "friendly": st.get("FriendlyName") or [],
        "version": fwr.get("Version"),
        "hardware": fwr.get("Hardware"),
        "flash_kb": mem.get("FlashSize"),
        "ssid": (log.get("SSId") or [""])[0],
        "src": set(),
    }


# ------------------------------------------------------------------ discover

def discover_http(subnet, auth):
    ips = [str(ip) for ip in ipaddress.ip_network(subnet).hosts()]
    found = []

    def work(ip):
        d = probe_http(ip, auth)
        if d:
            d["src"] = {"http"}
            found.append(d)
            print(f"  {ip:16} {d['hostname'] or '?':16} "
                  f"{d.get('device_name') or d['topic'] or ''}", flush=True)

    print(f"HTTP scan: {len(ips)} hosts on {subnet} ...")
    with ThreadPoolExecutor(64) as ex:
        list(ex.map(work, ips))
    return found


def discover_mqtt(host, port, user, pw, seconds=15):
    import paho.mqtt.client as mqtt
    q = queue.Queue()
    done = []

    def on_connect(c, u, f, rc, props=None):
        print(f"MQTT connected to {host}:{port} rc={rc}")
        c.subscribe("stat/#")
        c.subscribe("tele/+/LWT")
        c.publish("cmnd/tasmotas/Status", "0")
        c.publish("cmnd/sonoffs/Status", "0")

    def on_msg(c, u, m):
        q.put((m.topic, m.payload))

    cli = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    if user:
        cli.username_pw_set(user, pw or "")
    cli.on_connect = on_connect
    cli.on_message = on_msg
    cli.connect(host, port)
    cli.loop_start()
    time.sleep(seconds)
    cli.loop_stop()
    cli.disconnect()
    while not q.empty():
        done.append(q.get())

    devs = {}
    for topic, payload in done:
        parts = topic.split("/")
        if len(parts) < 3:
            continue
        kind, ttopic, leaf = parts[0], parts[1], parts[2]
        if kind == "tele":
            devs.setdefault(ttopic, {})
            continue
        try:
            d = json.loads(payload)
        except Exception:
            continue
        ent = devs.setdefault(ttopic, {})
        if leaf == "STATUS":
            st = d.get("Status", {})
            ent.update(module=st.get("Module"), topic=st.get("Topic"),
                       device_name=st.get("DeviceName"),
                       friendly=st.get("FriendlyName") or [])
        elif leaf == "STATUS2":
            f = d.get("StatusFWR", {})
            ent.update(version=f.get("Version"), hardware=f.get("Hardware"))
        elif leaf == "STATUS3":
            lg = d.get("StatusLOG", {})
            ent["ssid"] = (lg.get("SSId") or [""])[0]
        elif leaf == "STATUS4":
            ent["flash_kb"] = d.get("StatusMEM", {}).get("FlashSize")
        elif leaf == "STATUS5":
            n = d.get("StatusNET", {})
            ent.update(ip=n.get("IPAddress"), hostname=n.get("Hostname"),
                       mac=n.get("Mac"))
    out = []
    for t, e in devs.items():
        if e.get("topic"):
            e["src"] = {"mqtt"}
            out.append(e)
    print(f"MQTT: {len(out)} devices replied to group broadcast "
          f"({len(done)} messages in {seconds}s)")
    return out


def merge(http_devs, mqtt_devs):
    by = {}
    for d in http_devs + mqtt_devs:
        key = d.get("mac") or d.get("ip") or d.get("topic")
        if key in by:
            old = by[key]
            old.update({k: v for k, v in d.items() if v})
            old["src"] = (old.get("src") or set()) | (d.get("src") or set())
        else:
            d.setdefault("src", set())
            by[key] = d
    return sorted(by.values(), key=lambda d: d.get("hostname") or d.get("topic") or "")


def table(devs):
    print(f"\n {'#':>2}  {'hostname':<16} {'ip':<16} {'module':<22} "
          f"{'hw':<10} {'version':<14} found")
    for i, d in enumerate(devs):
        mod = f"{d.get('module')}:{d.get('module_name') or ''}"
        src = "+".join(sorted(d.get("src") or []))
        print(f" {i:>2}  {(d.get('hostname') or '?'):<16} "
              f"{(d.get('ip') or '-'):<16} {mod:<22} "
              f"{(d.get('hardware') or '?'):<10} "
              f"{(d.get('version') or '?'):<14} {src}")
    print()


def pick(devs):
    s = input("generate for: numbers/ranges e.g. '0,2,5-7' or 'all': ").strip()
    if s.lower() in ("a", "all", "*"):
        return list(range(len(devs)))
    out = set()
    for tok in s.split(","):
        tok = tok.strip()
        if "-" in tok:
            a, b = tok.split("-", 1)
            out.update(range(int(a), int(b) + 1))
        elif tok:
            out.add(int(tok))
    return sorted(i for i in out if 0 <= i < len(devs))


def enrich(d, auth):
    """Fetch detail commands; add template_name, gpio overrides, module_name."""
    ip = d.get("ip")
    if not ip:
        return
    try:
        m = tasmota_cmd(ip, "Module", auth)
        val = m.get("Module", {})
        if isinstance(val, dict):
            num, d["module_name"] = next(iter(val.items()))
            d["module"] = int(num)
        else:
            d["module_name"] = str(val)
    except Exception:
        pass
    try:
        t = tasmota_cmd(ip, "Template", auth)
        d["template"] = t
        d["template_name"] = t.get("NAME")
    except Exception:
        d["template"] = None
    try:
        g = tasmota_cmd(ip, "GPIO", auth)
        ov = {}
        for k, v in g.items():
            pin = int(k.replace("GPIO", ""))
            for _num, name in v.items():
                if str(name).lower() != "none":
                    ov[pin] = esphome_gen.norm_display(str(name))
        d["gpio_overrides"] = ov
    except Exception:
        d["gpio_overrides"] = {}


def write_secrets(outdir, ssid):
    import os
    p = outdir / "secrets.yaml"
    if p.exists():
        return None
    p.write_text(
        "# ESPHome secrets - fill in the real passwords\n"
        f"wifi_ssid: \"{ssid or 'YOUR_SSID'}\"\n"
        "wifi_password: \"TODO\"\n"
        "# api_key: \"\"\n", encoding="utf8")
    return p


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--discover", choices=["http", "mqtt", "both"], default="both")
    ap.add_argument("--subnet", default=local_subnet())
    ap.add_argument("--mqtt", default="192.168.178.3:1883",
                    help="host[:port] of the MQTT broker")
    ap.add_argument("--mqtt-user")
    ap.add_argument("--mqtt-pass")
    ap.add_argument("--mqtt-time", type=float, default=15,
                    help="seconds to listen for stat/ replies")
    ap.add_argument("--tasmota-auth", help="user:pass for devices with web password")
    ap.add_argument("--out", default="esphome-yaml")
    ap.add_argument("--all", action="store_true", help="generate for all found")
    ap.add_argument("--list", action="store_true", help="discover only")
    args = ap.parse_args()

    host, _, port = args.mqtt.partition(":")
    port = int(port or 1883)

    http_devs = []
    if args.discover in ("http", "both"):
        try:
            http_devs = discover_http(args.subnet, args.tasmota_auth)
            print(f"HTTP: {len(http_devs)} Tasmota devices")
        except Exception as e:
            print(f"HTTP scan failed: {e}")
    mqtt_devs = []
    if args.discover in ("mqtt", "both"):
        try:
            mqtt_devs = discover_mqtt(host, port, args.mqtt_user,
                                      args.mqtt_pass, args.mqtt_time)
        except Exception as e:
            print(f"MQTT discovery failed: {e}")

    devs = merge(http_devs, mqtt_devs)
    if not devs:
        print("no Tasmota devices found")
        return 1
    table(devs)
    if args.list:
        return 0

    sel = list(range(len(devs))) if args.all else pick(devs)
    if not sel:
        print("nothing selected")
        return 0

    from pathlib import Path
    outdir = Path(args.out)
    outdir.mkdir(parents=True, exist_ok=True)

    ssid = None
    for i in sel:
        d = devs[i]
        label = d.get("hostname") or d.get("topic") or d.get("ip")
        print(f"\n[{i}] {label} ...", flush=True)
        enrich(d, args.tasmota_auth)
        pins = esphome_gen.effective_pins(
            d.get("module"),
            (d.get("template") or {}).get("GPIO"),
            d.get("gpio_overrides") or {})
        d["module_name"] = d.get("module_name") or (
            esphome_gen.MODULES.get(d["module"], {}).get("name")
            if d.get("module") else None)
        if d.get("ssid"):
            ssid = ssid or d["ssid"]
        fn, text, warns = esphome_gen.generate(d, pins, d.get("friendly") or [])
        path = outdir / fn
        path.write_text(text, encoding="utf8")
        used = len(pins)
        print(f"    {used} pins mapped -> {path}")
        for w in warns:
            print(f"    warning: {w}")

    sp = write_secrets(outdir, ssid or "mohnen.net")
    if sp:
        print(f"\nwrote {sp} - edit wifi_password before compiling")
    print("done")
    return 0


if __name__ == "__main__":
    sys.exit(main())
