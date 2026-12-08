# tasmota2esphome

Finds Tasmota devices on the local network and generates ESPHome YAML
configs for them, ready to paste into the ESPHome dashboard (each as a
"New device" config). One file per device, under `./esphome-yaml/`.

Run with [uv](https://docs.astral.sh/uv/) — no install needed:

```powershell
uv run .\tasmota2esphome.py            # discover, pick devices, generate
uv run .\tasmota2esphome.py --list     # only list found devices
uv run .\tasmota2esphome.py --all      # generate for everything found
```

## Discovery

Two methods, run together by default (`--discover http|mqtt|both`):

- **HTTP** (primary): scans `--subnet` (default: local /24) on port 80 and
  probes `http://<ip>/cm?cmnd=Status 0`. Replies containing `Status` +
  `StatusNET` are Tasmota. Finds every device with its web UI reachable.
- **MQTT**: connects to `--mqtt host:port` (default `192.168.178.3:1883`,
  anonymous) and broadcasts `cmnd/tasmotas/Status 0` plus
  `cmnd/sonoffs/Status 0`, collecting `stat/<topic>/STATUS*` replies for
  `--mqtt-time` seconds. Also useful for devices outside the scan subnet.

Results are merged by MAC address.

For every selected device the details (`Module`, `Template`, `GPIOs`,
`GPIO`, `PulseTime`, `Status 0`, `SetOption114`/`73`, `Rule1`-`Rule3`)
are fetched over HTTP; devices whose web UI is unreachable are
queried over the MQTT command channel instead (`cmnd/<topic>/<cmd>` →
`stat/<topic>/RESULT`/`STATUS*`).

## What the generated config contains

- `substitutions:` with `device_name`, `device_name_friendly` and a
  generated `api_encryption_key` — `esphome.name`/`friendly_name`,
  `api.encryption.key` and the `ap:` fallback SSID all reference them.
  On re-runs the existing `api_encryption_key` is kept so the HA
  integration isn't invalidated.
- `esphome`/`esp8266`/`esp32` block (board guessed from `StatusMEM.FlashSize`
  + `StatusFWR.Hardware`), `logger`, `api` (encryption enabled),
  `ota` (esphome platform + `encryption:`), `wifi` (`!secret`
  placeholders, `min_auth_mode: WPA2`, `ap:` fallback), `captive_portal`,
  commented `web_server`.
- **Only the GPIOs actually in use** — mirroring what Tasmota runs:
  `Module 0` → the device's custom template; `Module > 0` → the built-in
  module's pin table (the stored template is then inactive), plus any
  `GPIO`-command overrides:

  | Tasmota                     | ESPHome                                   |
  |-----------------------------|-------------------------------------------|
  | Relay (incl. `_i`)          | `switch` gpio (+inverted)                 |
  | Button / Switch (`_n`,`_i`) | `binary_sensor` gpio (+pullup/inverted)   |
  | Led / Led_i                 | `light` binary + `output` gpio            |
  | LedLink (_i)                | `status_led`                              |
  | PWM (_i)                    | `light` esp8266_pwm / ledc                |
  | Counter                     | `sensor` pulse_counter                    |
  | Buzzer                      | `switch` gpio (+rtttl comment)            |
  | DHT11/21/22/AM2301/SI7021   | `sensor` dht (model per name)             |
  | DS18B20 (`DSB`)             | `one_wire` gpio + `dallas_temp`           |
  | ADC Input/Joy/…             | `sensor` adc A0                           |
  | IRsend / IRrecv             | `remote_transmitter` / `remote_receiver`  |
  | I2C SDA/SCL                 | `i2c:` block                              |
  | Rotary A/B                  | `sensor` rotary_encoder (TODO)            |
  | Serial chips (Tuya, CSE7766, PZEM, MHZ19…) | `uart:` + platform hint comments |
  | Energy metering (HLW8012/BL0937 pins)      | `sensor` hlw8012 (TODO calibrate)  |
  | anything else               | `# TODO` comment with Tasmota name+pin    |

- `FriendlyName[i]` becomes the entity name of relay/PWM channel *i*;
  `DeviceName`/`hostname` becomes the ESPHome `name`/`friendly_name`.
- `PulseTime<i>` (relay auto-off) becomes
  `on_turn_on: delay: Ns → switch.turn_off` on the corresponding relay.
- `PowerOnState` becomes the relay `restore_mode`.
- `TelePeriod` becomes the sensors' `update_interval` (default 60s).
- **Input→relay coupling**: like Tasmota, button/switch channel *i*
  toggles PWM light *i* or relay *i* locally — emitted as
  `on_press`/`on_state`/`on_release` automations on the `binary_sensor`.
  `SwitchMode` picks the trigger (toggle, follow, pushbutton…);
  `SetOption114`/`SetOption73` (detached inputs) and `SwitchMode` 15/16
  (PUSH_IGNORE) produce a state-only sensor plus a comment instead.
- **Dimmer coupling**: a PWM channel whose index matches a relay (e.g.
  Milfra TB41: mains relay + triac PWM) gets
  `on_turn_on`/`on_turn_off` → `relay_i`, so the HA light energizes the
  relay like Tasmota's fused POWER channel.
- Enabled `Rule1/2/3` entries are emitted as `#` comments in the YAML
  (see "Features not converted").
- A `secrets.yaml` stub is written once (SSID prefilled from the device's
  Wi-Fi settings, `wifi_password: "TODO"`) — fill it in before compiling.

## Features not converted

Checked against the fleet and deliberately **not** carried into the YAML:

- **Rules** — no general translation exists; enabled rules appear as
  `# enabled Tasmota rule …` comments for manual porting.
- **Timers** — Tasmota timers (incl. sunrise/sunset modes) have no
  direct ESPHome equivalent; use HA automations/`sun` triggers instead.
- **Emulation** (`Emulation` Wemo/Hue) — no ESPHome equivalent; devices
  are integrated via the native API anyway.
- **MQTT retain flags / topics** (`PowerRetain`, `ButtonRetain`,
  `SwitchRetain`, `ButtonTopic`, `SwitchTopic`) — the generated configs
  don't use MQTT at all, so these become no-ops.
- **Hold-to-dim / multi-click** (`SwitchMode` 5–12) — approximated as
  plain press-toggle; add `on_multi_click` or hold-dimming
  automations manually where needed.
- **Energy calibration** (`PowerCal`/`VoltageSet`/`CurrentSet`) —
  ESPHome's `hlw8012`/`cse7766` need their own calibration pass.
- **Button debounce / multipress tweaks** (`SetOption1/13`, `SwitchDebounce`,
  `ButtonDebounce`) — ESPHome uses its own `filters:`; add if needed.
- **LED signalling flags** (`LedState`, `LedMask`) — the LED still maps
  to a `light`/`status_led`, but which events it signals isn't carried.
- **Interlock / shutter mode, PowerDelta/PowerLow/High thresholds,
  BlinkTime/BlinkCount, savedata** — not used in the audited fleet;
  would land as TODO comments anyway.

## Options

```
--discover http|mqtt|both   discovery method (default both)
--subnet CIDR               subnet for the HTTP scan (default: local /24)
--mqtt HOST[:PORT]          broker for MQTT discovery (default 192.168.178.3:1883)
--mqtt-user/--mqtt-pass     broker credentials if not anonymous
--mqtt-time SECONDS         how long to listen for stat/ replies (default 15)
--tasmota-auth USER:PASS    for devices that have a web password set
--out DIR                   output directory (default ./esphome-yaml)
--all                       generate for every device found
--list                      discovery only, don't generate
```

## Notes / caveats

- **This does not flash the devices.** ESPHome cannot be installed OTA onto
  stock Tasmota directly; flash via serial, or use the Tasmota "minimal"
  firmware + ESPHome `.bin.gz` upload path. Generating the YAML only
  prepares the config — the device still runs Tasmota until you flash it.
- Serial-MCU devices (Sonoff Dual R2, Tuya) get `uart:` blocks and TODO
  comments rather than full protocol emulation.
- Energy metering chips need calibration values (`hlw8012`, `cse7766`) —
  emitted commented/placeholder where the values can't be derived.
- Component numbers are decoded using the device's own `GPIOs` table
  (fetched per device — the numbering varies between Tasmota builds and
  architectures). `PIN_ENUM` (ESP8266 `UserSelectablePins` from the
  Tasmota source tree) is only the offline fallback for MQTT replies
  that lack it.

## Files

| file                  | purpose                                              |
|-----------------------|------------------------------------------------------|
| `tasmota2esphome.py`  | CLI: discovery, picker, per-device fetch, writes YAML |
| `esphome_gen.py`      | Tasmota component -> ESPHome mapping + YAML emitter   |
| `tasmota_modules.py`  | generated: Tasmota module pin tables + PIN_ENUM       |
| `gen_modules.py`      | regenerates `tasmota_modules.py` from the Tasmota headers (`_tasmota_template*.h`) |
| `test_fixtures.py`    | offline test replaying captured device data           |

Made with support of devin.ai
