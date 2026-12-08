# /// script
# requires-python = ">=3.10"
# dependencies = ["pyyaml"]
# ///
"""Offline fixture test - replays captured Tasmota data through the
generator and validates the YAML output."""
import sys
sys.path.insert(0, __file__.rsplit("\\", 1)[0])
import esphome_gen as g

FIXTURES = [
    # 192.168.178.84 stehlampe - module 45 BlitzWolf SHP + Ablue template
    {
        "hostname": "stehlampe", "ip": "192.168.178.84",
        "mac": "68:C6:3A:B2:2E:98", "version": "13.1.0(tasmota)",
        "hardware": "ESP8266EX", "module": 45,
        "module_name": "BlitzWolf SHP", "ssid": "mohnen.net",
        "topic": "stehlampe", "device_name": "Stehlampe",
        "flash_kb": 1024, "template_name": "Ablue",
        "template": {"NAME": "Ablue",
                     "GPIO": [321, 0, 320, 0, 0, 0, 0, 0, 0, 32, 0, 224, 0, 0],
                     "FLAG": 0, "BASE": 18},
        "friendly": ["Stehlampe"],
        # PulseTime1=400 -> relay auto-off after 300s (treppenhaus-style)
        "pulsetime": [400] + [0] * 31,
    },
    # 192.168.178.101 HWR2 - module 39 Sonoff Dual R2, all-User template
    {
        "hostname": "HWR2", "ip": "192.168.178.101",
        "mac": "60:01:94:9F:33:5C", "version": "11.1.0(tasmota)",
        "hardware": "ESP8285", "module": 39,
        "module_name": "Sonoff Dual R2", "ssid": "mohnen.net",
        "topic": "HWR2", "device_name": "HWR2",
        "flash_kb": 1024,
        "template": {"NAME": "Generic",
                     "GPIO": [1] * 14, "FLAG": 0, "BASE": 18},
        "friendly": ["Mülltonnen", "Schuppen"],
        "gpio_overrides": {9: g.norm_display("Switch3")},
        # detached input + enabled (dead) rules as found on the real device
        "switchmode": [0, 0, 15] + [0] * 5,
        "so114": True,
        "rules": [
            {"name": "Rule1", "state": "ON",
             "text": "on Switch1#state do Power1 %value% endon"},
            {"name": "Rule2", "state": "ON",
             "text": "on Switch2#state do Power2 %value% endon"},
        ],
    },
    # 192.168.178.99 trockner - module 0 (custom SHP5 template, CSE7766
    # energy metering over UART) - exercises the device GPIOs decode table
    {
        "hostname": "trockner", "ip": "192.168.178.99",
        "mac": "DC:4F:22:9D:25:40", "version": "14.4.1(release-tasmota)",
        "hardware": "ESP8285N08", "module": 0,
        "module_name": "Sonoff S26R2", "ssid": "mohnen.net",
        "topic": "trockner", "device_name": "Trockner",
        "flash_kb": 1024, "template_name": "SHP5",
        "template": {"NAME": "SHP5",
                     "GPIO": [321, 3072, 320, 3104, 1, 225, 0, 0,
                              1, 1, 224, 1, 32, 0],
                     "FLAG": 0, "BASE": 18},
        # excerpt of the device's own `GPIOs 1` reply
        "gpios": {0: "None", 32: "Button", 160: "Switch", 224: "Relay",
                  256: "Relay_i", 320: "Led_i", 5728: "Option A",
                  3072: "CSE7766 Tx", 3104: "CSE7766 Rx"},
        "friendly": ["Trocker-Main", "Relay 2"],
        "teleperiod": 30,
    },
    # 192.168.178.85 wohnzimmer - module 0 Milfra TB41 wall dimmer:
    # mains relay + relay2 + PWM dimmer + 2 pushbutton wall inputs
    {
        "hostname": "wohnzimmer", "ip": "192.168.178.85",
        "mac": "A4:CF:12:00:00:01", "version": "13.2.0(tasmota)",
        "hardware": "ESP8285", "module": 0,
        "module_name": "Milfra TB41", "ssid": "mohnen.net",
        "topic": "wohnzimmer", "device_name": "Wohnzimmer",
        "flash_kb": 1024, "template_name": "TB41",
        "template": {"NAME": "TB41", "GPIO": [0] * 14,
                     "FLAG": 0, "BASE": 18},
        "gpio_overrides": {
            0: g.norm_display("LedLink_i"), 3: g.norm_display("Relay_i2"),
            4: g.norm_display("HLWBL CF"), 5: g.norm_display("HLWBL CF1"),
            12: g.norm_display("HLWBL SEL"), 13: g.norm_display("Switch2"),
            14: g.norm_display("PWM1"), 15: g.norm_display("Relay_i1"),
            16: g.norm_display("Switch1"),
        },
        "friendly": ["Wohnzimmer Links", "Wohnzimmer Rechts"],
        "switchmode": [3, 3] + [0] * 26,
        "teleperiod": 10,
    },
    # 192.168.178.88 roterstern - module 18 Generic
    {
        "hostname": "roterstern", "ip": "192.168.178.88",
        "mac": "80:7D:3A:29:87:A1", "version": "9.5.0(tasmota)",
        "hardware": "ESP8266EX", "module": 18,
        "module_name": "Generic", "ssid": "mohnen.net",
        "topic": "roterstern", "device_name": "Roter Stern",
        "flash_kb": 1024,
        "template": {"NAME": "Generic",
                     "GPIO": [1] * 14, "FLAG": 0, "BASE": 18},
        "friendly": ["Roter Stern"],
    },
]

import yaml
from pathlib import Path

OUT = Path(__file__).parent / "esphome-yaml-test"
OUT.mkdir(exist_ok=True)

for d in FIXTURES:
    pins = g.effective_pins(d["module"], d["template"]["GPIO"],
                            d.get("gpio_overrides") or {},
                            d.get("gpios"))
    print("=" * 70)
    print(d["hostname"], "module", d["module"], d.get("module_name"))
    for p, c in sorted(pins.items()):
        print(f"   GPIO{p:>3}: {c.family:<10} {c.index} inv={c.inv} np={c.np} "
              f"({c.raw})")
    fn, text, warns = g.generate(d, pins, d["friendly"])
    (OUT / fn).write_text(text, encoding="utf8")
    print(f"-> {OUT / fn}")
    yaml.compose(text)  # syntax check (ignores !secret tags)
    print("-" * 70)
    print(text)
