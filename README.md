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
`GPIO`) are fetched over HTTP; devices whose web UI is unreachable are
queried over the MQTT command channel instead (`cmnd/<topic>/<cmd>` →
`stat/<topic>/RESULT`).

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
- A `secrets.yaml` stub is written once (SSID prefilled from the device's
  Wi-Fi settings, `wifi_password: "TODO"`) — fill it in before compiling.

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
