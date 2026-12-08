"""Map a Tasmota device's effective pin configuration to an ESPHome YAML config.

Inputs come from three Tasmota namespaces, all normalized to `Comp`:
  GPI8_*   - legacy 8-bit names used by the built-in module tables
             (tasmota_modules.MODULES)
  GPIO_*   - UserSelectablePins enum names; template/GPIO JSON values decode
             as PIN_ENUM[num // 32] with instance num % 32 + 1
  display  - names returned by the device's own GPIOs command, e.g. "Relay_i2"

Only pins actually in use are emitted; everything else lands in comments.
"""
import re
from dataclasses import dataclass, field

from tasmota_modules import MODULES, PIN_ENUM

USER, NONE = "user", "none"


@dataclass
class Comp:
    family: str          # relay, button, switch, led, ledlink, pwm, counter,
                         # buzzer, dht, dsb, i2c, adc, ir, uart, energy,
                         # ws2812, input, output, rotary, deepsleep, spi,
                         # other, user, none
    index: int = 1
    inv: bool = False
    np: bool = False     # no pull-up
    sub: str = ""        # uart/energy kind (tuya, cse7766, sel, cf1, ...)
    raw: str = ""        # original tasmota name for comments


def _mods(mods):
    mods = mods or ""
    return "INV" in mods, "NP" in mods


# base name (without index/mods) -> family
_BASE = {
    "KEY": "button", "SWT": "switch", "REL": "relay", "LED": "led",
    "LEDLNK": "ledlink", "CNTR": "counter", "PWM": "pwm",
    "BUZZER": "buzzer", "LEDLNKI": "ledlink",
    "DHT11": "dht", "DHT21": "dht", "DHT22": "dht", "AM2301": "dht",
    "SI7021": "dht", "DHT11_OUT": "dht", "DHT22_OUT": "dht",
    "DSB": "dsb", "DSB_OUT": "dsb", "DS18B20": "dsb", "DS18B20_O": "dsb",
    "I2C_SCL": "i2c", "I2C_SDA": "i2c",
    "IRSEND": "irsend", "IRRECV": "irrecv",
    "ADC_JOY": "adc", "ADC_INPUT": "adc", "ADC_PH": "adc", "ADC_TEMP": "adc",
    "ADC_LIGHT": "adc", "ADC_MQ": "adc", "ADC_RANGE": "adc",
    "ADC_CT_POWER": "adc", "ADC_VOLTAGE": "adc", "ADC_CURRENT": "adc",
    "WS2812": "ws2812", "WS2812X": "ws2812",
    "INPUT": "input", "INTERRUPT": "input",
    "OUTPUT_HI": "output", "OUTPUT_LO": "output",
    "ROT1A": "rotary", "ROT1B": "rotary",
    "DEEPSLEEP": "deepsleep",
    "USER": "user", "NONE": "none",
    "SPI_MISO": "spi", "SPI_MOSI": "spi", "SPI_CLK": "spi", "SPI_CS": "spi",
    "SPI_DC": "spi", "SPI_CS1": "spi", "SPI_CS2": "spi",
    "SSPI_MISO": "spi", "SSPI_MOSI": "spi", "SSPI_SCLK": "spi",
    "SSPI_CS": "spi", "SSPI_DC": "spi",
    "SPI1_MISO": "spi", "SPI1_MOSI": "spi", "SPI1_CLK": "spi",
    "SPI1_CS": "spi", "SPI1_DC": "spi",
    "BACKLIGHT": "backlight", "DISPLAY_RESET": "other",
    "OLED_RESET": "other",
}

# GPI8/GPIO name -> (uart family, which pin). Anything with a serial pin gets
# a uart block; Tuya's two pins also trigger the `tuya:` platform hint.
_UART = {
    "TXD": "serial", "RXD": "serial",
    "TUYA_TX": "tuya", "TUYA_RX": "tuya",
    "CSE7766_TX": "cse7766", "CSE7766_RX": "cse7766",
    "PZEM0XX_TX": "pzem", "PZEM004_RX": "pzem", "PZEM016_RX": "pzem",
    "PZEM017_RX": "pzem",
    "SBR_TX": "serial_bridge", "SBR_RX": "serial_bridge",
    "MHZ_TXD": "mhz19", "MHZ_RXD": "mhz19",
    "SDS0X1_TX": "sds011", "SDS0X1_RX": "sds011",
    "SDM120_TX": "sdm", "SDM120_RX": "sdm",
    "SDM630_TX": "sdm", "SDM630_RX": "sdm",
    "SAIR_TX": "senseair", "SAIR_RX": "senseair",
    "BL0940_RX": "bl0940", "BL0939_RX": "bl0939", "BL0942_RX": "bl0942",
    "ADE7953_RX": "ade7953", "ADE7953_TX": "ade7953",
    "ZIGBEE_TX": "zigbee", "ZIGBEE_RX": "zigbee", "ZIGBEE_RST": "zigbee",
}

_ENERGY = {
    "NRG_SEL": "sel", "NRG_SEL_INV": "sel_inv", "NRG_CF1": "cf1",
    "HLW_CF": "cf", "HJL_CF": "cf_bl0937",
    "ADE7953_IRQ": "ade_irq",
}


def norm_name(name):
    """GPI8_KEY1_INV / GPIO_REL1 / GPI8_LEDLNK / bare enum names -> Comp."""
    raw = name
    n = re.sub(r"^(GPI8|GPIO)_", "", name)
    if n in _ENERGY:                      # check before mod-strip: NRG_SEL_INV
        return Comp("energy", 1, "INV" in n, False, _ENERGY[n], raw)
    if n in _UART:
        return Comp("uart", 1, False, False, _UART[n], raw)
    m = re.match(r"(.*?)(_INV_NP|_INV_PD|_INV_BI|_BI_INV|_INV|_NP|_PD|_BI|_TC|_O\b.*)$", n)
    mods = ""
    if m:
        n, mods = m.group(1), m.group(2)
    inv, np_ = _mods(mods)
    # trailing instance digit: REL2, KEY3, SWT8, ROT2A ...
    mm = re.match(r"^([A-Za-z0-9_]*?)(\d+)([AB]?)$", n)
    idx = 1
    base = n
    if mm and (mm.group(1) + mm.group(2)) not in _BASE:
        base, idx = mm.group(1), int(mm.group(2))
        if mm.group(3):
            base += mm.group(3)  # ROT1A/ROT1B style A/B suffix
    if base in _UART:
        return Comp("uart", idx, inv, np_, _UART[base], raw)
    if base in _ENERGY:
        return Comp("energy", idx, inv, np_, _ENERGY[base], raw)
    fam = _BASE.get(base, "other")
    return Comp(fam, idx, inv, np_, "", raw)


_KEYMAP = {
    "BUTTON": "KEY", "SWITCH": "SWT", "RELAY": "REL", "LED": "LED",
    "LEDLINK": "LEDLNK", "COUNTER": "CNTR", "PWM": "PWM",
    "BUZZER": "BUZZER", "OPTION": "USER", "USER": "USER", "NONE": "NONE",
    "I2C_SCL": "I2C_SCL", "I2C_SDA": "I2C_SDA", "IR_RECV": "IRRECV",
    "IRSEND": "IRSEND", "DS18B20": "DSB", "DS18B20_O": "DSB",
    "DHT11": "DHT11", "DHT22": "DHT22", "DHT21": "DHT21",
    "AM2301": "DHT22", "SI7021": "SI7021",
    "ADC_INPUT": "ADC_INPUT", "ADC_JOY": "ADC_JOY",
    "ADC_TEMP": "ADC_TEMP", "ADC_LIGHT": "ADC_LIGHT", "ADC_PH": "ADC_PH",
    "ADC_CT_POWER": "ADC_CT_POWER", "ADC_VOLTAGE": "ADC_VOLTAGE",
    "ADC_CURRENT": "ADC_CURRENT", "ADC_BUTTON": "ADC_BUTTON",
    "ADC_RANGE": "ADC_RANGE", "ADC_MQ": "ADC_MQ",
    "OUTPUT_HI": "OUTPUT_HI", "OUTPUT_LO": "OUTPUT_LO",
    "INPUT": "INPUT", "INTERRUPT": "INTERRUPT",
    "ROTARY_A": "ROT1A", "ROTARY_B": "ROT1B",
    "DEEPSLEEP": "DEEPSLEEP",
    "WS2812": "WS2812", "WS2812X": "WS2812",
    "SERIAL_TX": "TXD", "SERIAL_RX": "RXD",
    "TUYA_TX": "TUYA_TX", "TUYA_RX": "TUYA_RX",
    "CSE7766_TX": "CSE7766_TX", "CSE7766_RX": "CSE7766_RX",
    "BL0937_CF": "HJL_CF", "HLW8012_SEL": "NRG_SEL",
    "HLW8012_CF1": "NRG_CF1", "HLW8012_CF": "HLW_CF",
    "HLWBL_SEL": "NRG_SEL", "HLWBL_CF1": "NRG_CF1", "HLWBL_CF": "HLW_CF",
    "CSE7761_TX": "ADE7953_TX", "CSE7761_RX": "ADE7953_RX",
    "SPI_MISO": "SPI_MISO", "SPI_MOSI": "SPI_MOSI", "SPI_CLK": "SPI_CLK",
    "SPI_CS": "SPI_CS", "SPI_DC": "SPI_DC",
    "BACKLIGHT": "BACKLIGHT",
}
_BASE.update({"ADC_BUTTON": "adc", "ADC_RANGE": "adc", "ADC_MQ": "adc"})


def _lookup(b, idx, inv, np_, raw):
    kk = _KEYMAP.get(b, b)
    if kk in _UART:
        return Comp("uart", idx, inv, np_, _UART[kk], raw)
    if kk in _ENERGY:
        c = Comp("energy", idx, inv, np_, _ENERGY[kk], raw)
        if c.sub == "sel" and inv:
            c.sub = "sel_inv"
        return c
    if kk in _BASE:
        return Comp(_BASE[kk], idx, inv, np_, "", raw)
    return None


def norm_display(name):
    """Device GPIOs/GPIO display names: 'Relay_i2', 'Switch3', 'BL0937 CF',
    'LedLink', 'Button_n1', 'DHT22' -> Comp.

    Trailing digits are ambiguous (family name 'DHT22'/'HLWBL CF1' vs
    instance 'Relay2'), so the longest base is tried first, dropping one
    digit at a time until a known name matches."""
    raw = name
    name = str(name).strip()
    inv = "_i" in name or name.endswith("i")
    np_ = "_n" in name
    m = re.match(r"^(.*?)(\d+)$", name)
    stem, digits = (m.group(1), m.group(2)) if m else (name, "")
    for cut in range(len(digits), -1, -1):
        base = stem + digits[:cut]
        idx = int(digits[cut:]) if digits[cut:] else 1
        b = re.sub(r"_[in]+$", "", base).replace(" ", "_").upper()
        c = _lookup(b, idx, inv, np_, raw)
        if c:
            return c
    return Comp("other", 1, inv, np_, "", raw)


def norm_json(num, pin_enum=PIN_ENUM, gpios=None):
    """Template/GPIO JSON number -> Comp.

    Prefers the device's own GPIOs table (`gpios`: base_num -> display name)
    since the enum numbering varies between Tasmota builds; falls back to
    the compile-time PIN_ENUM when no device table is available."""
    if num == 0:
        return Comp("none", raw="None")
    if num == 1:
        return Comp("user", raw="User")
    base, inst = num - num % 32, num % 32 + 1
    if gpios is not None:
        if base in gpios:
            nm = str(gpios[base])
            return norm_display(nm + (str(inst) if inst > 1 else ""))
        return Comp("other", inst, raw=f"gpio#{num}")
    if base // 32 >= len(pin_enum):
        return Comp("other", inst, raw=f"gpio#{num}")
    c = norm_name(pin_enum[base // 32])
    c.index = inst
    return c


# template GPIO[] slot -> real GPIO number (14 user slots + ADC0)
SLOTS = [0, 1, 2, 3, 4, 5, 9, 10, 12, 13, 14, 15, 16, -1]


def slug(s):
    s = re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
    return s or "device"


def _pin(n):
    return "A0" if n in (-1, 17) else f"GPIO{n}"


# ---------------------------------------------------------------- YAML emit

def _board_block(hw, flash_kb):
    """(platform_name, lines) from StatusFWR.Hardware + StatusMEM.FlashSize."""
    hw = (hw or "").upper()
    if "ESP32-C3" in hw:
        return "esp32", ["esp32:", "  board: esp32-c3-devkitm-1", "  variant: esp32c3"]
    if "ESP32-S2" in hw:
        return "esp32", ["esp32:", "  board: esp32-s2-saola-1", "  variant: esp32s2"]
    if "ESP32-S3" in hw:
        return "esp32", ["esp32:", "  board: esp32-s3-devkitc-1", "  variant: esp32s3"]
    if "ESP32-C2" in hw:
        return "esp32", ["esp32:", "  board: esp32-c2-devkitm-1", "  variant: esp32c2"]
    if "ESP32" in hw:
        return "esp32", ["esp32:", "  board: esp32dev"]
    board = "esp8285" if "8285" in hw else (
        "esp01_1m" if (flash_kb or 1024) <= 1024 else "esp12e")
    return "esp8266", ["esp8266:", f"  board: {board}", "  restore_from_flash: true"]


def _indent(txt, n=2):
    pad = " " * n
    return "\n".join(pad + l if l.strip() else l for l in txt.split("\n"))


def _pin_yaml(pin, inv=False, pullup=None):
    """gpio pin spec -> '- platform: gpio\n    pin: {...}' inner dict lines."""
    if not inv and not pullup:
        return f"pin: {_pin(pin)}"
    bits = [f"number: {_pin(pin)}"]
    if inv:
        bits.append("inverted: true")
    if pullup:
        bits += ["mode:", "  input: true", "  pullup: true"]
    return "pin:\n" + _indent("\n".join(bits))


def generate(info, comps, friendly_names=None, api_key=None):
    """info: dict(hostname, ip, mac, version, hardware, flash_kb, module,
    module_name, template_name, ssid, topic, device_name)
    comps: {gpio_pin_int: Comp}  (ADC0 at key -1)
    api_key: reuse an existing api.encryption key, else a fresh random one.
    Returns (filename, yaml_text, warnings[])."""
    import base64
    import secrets
    friendly_names = friendly_names or []
    pts = info.get("pulsetime") or []
    smm = info.get("switchmode") or []
    so114 = bool(info.get("so114"))      # switches detached from relays
    so73 = bool(info.get("so73"))        # buttons detached from relays
    ui = (f"{info['teleperiod']}s" if info.get("teleperiod") else "60s")
    restore = {0: "ALWAYS_OFF", 1: "ALWAYS_ON",
               2: "RESTORE_INVERTED_DEFAULT_ON",
               3: "RESTORE_DEFAULT_ON",
               4: "ALWAYS_ON"}.get(info.get("poweronstate"),
                                  "RESTORE_DEFAULT_ON")
    api_key = api_key or base64.b64encode(secrets.token_bytes(32)).decode()
    name = slug(info.get("hostname") or info.get("topic") or info.get("device_name", "device"))
    fname = (info.get("device_name") or friendly_names[0] if friendly_names
             else info.get("device_name") or name)
    fname = str(fname).strip() or name
    platform, board = _board_block(info.get("hardware"), info.get("flash_kb"))
    is32 = platform == "esp32"
    warns = []

    hdr = [
        f"# Generated by tasmota2esphome - do not edit header blindly",
        f"#   device   : {fname} ({info.get('hostname', '?')}) @ {info.get('ip', '?')}",
        f"#   mac      : {info.get('mac', '?')}",
        f"#   tasmota  : {info.get('version', '?')} on {info.get('hardware', '?')}",
        f"#   module   : {info.get('module', '?')} {info.get('module_name', '')}",
    ]
    if info.get("template_name"):
        hdr.append(f"#   template : {info.get('template_name')}")
    if info.get("ssid"):
        hdr.append(f"#   wifi     : {info.get('ssid')}")
    hdr.append("#   flash ESPHome onto this device via Tasmota OTA (minimal build)")
    hdr.append("#   or serial - it will not run until flashed.")

    y = ["\n".join(hdr), "",
         "substitutions:", f"  device_name: {name}",
         f"  device_name_friendly: \"{fname}\"",
         f"  api_encryption_key: \"{api_key}\"", "",
         "esphome:", "  name: ${device_name}",
         "  friendly_name: ${device_name_friendly}", "",
         *board, "",
         "logger:", "", "api:", "  encryption:",
         "    key: ${api_encryption_key}",
         "", "ota:", "  - platform: esphome", "    encryption:", "",
         "wifi:", "  ssid: !secret wifi_ssid",
         "  password: !secret wifi_password",
         "  min_auth_mode: WPA2",
         "  ap:", "    ssid: \"${device_name} fallback\"",
         "", "captive_portal:", "# web_server:", "#   port: 80", ""]

    switches, binsens, sensors, lights, outputs = [], [], [], [], []
    extra_top = []          # i2c, uart, spi, one_wire, status_led...
    comments = []           # unmapped pins
    uarts = {}              # uart family -> {tx, rx}
    i2c = {}
    spi = False
    onewire = []
    dht_model = {"dht11": "DHT11", "dht22": "AM2302", "si7021": "SI7021"}

    # Tasmota couples input channel i to POWER channel i (unless detached
    # by SetOption73/114 or SwitchMode 15/16). Rebuild that coupling as
    # ESPHome automations: button/switch i toggles light_i (PWM dimmer,
    # which itself drives relay_i below) or relay_i.
    relay_idx = {c.index for c in comps.values() if c.family == "relay"}
    pwm_idx = {c.index for c in comps.values() if c.family == "pwm"}

    def _coupling(fam, idx):
        """-> (automation_lines, note) for a button/switch input."""
        if fam == "switch":
            mode = smm[idx - 1] if idx - 1 < len(smm) else 0
            detached, so = so114, "114"
        else:
            mode, detached, so = 0, so73, "73"
        if detached:
            return None, (f"{fam} {idx} detached (SetOption{so}) - "
                          f"reports state only, no local coupling")
        if mode in (15, 16):
            return None, (f"SwitchMode{idx}={mode} (PUSH_IGNORE) - "
                          f"reports state only")
        if idx in pwm_idx:
            act, tgt = "light", f"light_{idx}"
        elif idx in relay_idx:
            act, tgt = "switch", f"relay_{idx}"
        else:
            return None, None
        if mode == 0:
            trig = "on_state" if fam == "switch" else "on_press"
            return [(trig, f"{act}.toggle: {tgt}")], None
        if mode in (1, 2):
            on_a, off_a = ("turn_on", "turn_off") if mode == 1 \
                else ("turn_off", "turn_on")
            return [("on_press", f"{act}.{on_a}: {tgt}"),
                    ("on_release", f"{act}.{off_a}: {tgt}")], None
        if mode in (13, 14):
            return [("on_press" if mode == 13 else "on_release",
                     f"{act}.turn_on: {tgt}")], None
        # 3-12: pushbutton/hold/multi-click variants -> press toggles
        return [("on_press", f"{act}.toggle: {tgt}")], \
            (f"SwitchMode{idx}={mode} approximated as press-toggle "
             f"(hold-to-dim / multi-click not replicated)")

    for pin in sorted(comps):
        c = comps[pin]
        p = _pin(pin)
        fam, i = c.family, c.index
        # FriendlyName[i] corresponds to Tasmota POWER channels = relays/PWMs
        label = (friendly_names[i - 1].strip()
                 if fam in ("relay", "pwm") and i - 1 < len(friendly_names)
                 else "")
        ent_name = label or f"{fam.replace('_', ' ').title()} {i}".replace(" 1", "")
        if fam in ("none", "user"):
            continue
        if fam == "relay":
            extra = ""
            pt = (pts[i - 1] if i - 1 < len(pts) else 0) or 0
            if pt:  # Tasmota PulseTime -> auto-off timer
                secs = pt - 100 if pt >= 112 else pt / 10
                extra = ("\n    on_turn_on:\n"
                         f"      - delay: {secs:g}s\n"
                         f"      - switch.turn_off: relay_{i}")
            switches.append(
                "  - platform: gpio\n"
                f"    name: \"{ent_name}\"\n"
                f"{_indent(_pin_yaml(pin, inv=c.inv), 4)}\n"
                f"    id: relay_{i}\n"
                f"    restore_mode: {restore}" + extra)
        elif fam in ("button", "switch"):
            pullup = not c.np
            inv = not c.inv  # buttons/switches are active-low unless _i
            lines, note = _coupling(fam, i)
            auto = "".join(f"\n    {trig}:\n      - {act}"
                           for trig, act in (lines or []))
            if note:
                comments.append(f"# GPIO{pin}: {note}")
            binsens.append(
                "  - platform: gpio\n"
                f"    name: \"{ent_name}\"\n"
                f"{_indent(_pin_yaml(pin, inv=inv, pullup=pullup), 4)}"
                + auto)
        elif fam == "ledlink":
            extra_top.append(
                "status_led:\n"
                f"{_indent(_pin_yaml(pin, inv=c.inv), 2)}")
        elif fam == "led":
            oid = f"led_{i}"
            outputs.append(
                "  - platform: gpio\n"
                f"    id: {oid}\n"
                f"{_indent(_pin_yaml(pin, inv=c.inv), 4)}")
            lights.append(
                "  - platform: binary\n"
                f"    name: \"{ent_name}\"\n"
                f"    output: {oid}\n"
                "    disabled_by_default: true")
        elif fam == "pwm":
            plat = "ledc" if is32 else "esp8266_pwm"
            if c.inv:
                comments.append(f"# GPIO{pin}: PWM_i{i} - inverted PWM; use "
                                f"output.inverted or a transistor stage")
            # Tasmota couples the PWM dim channel with the same-index mains
            # relay (e.g. Milfra TB41) - the light toggles the relay too
            extra = ""
            if i in relay_idx:
                extra = (f"\n    on_turn_on:\n      - switch.turn_on: relay_{i}"
                         f"\n    on_turn_off:\n      - switch.turn_off: relay_{i}")
            lights.append(
                f"  - platform: {plat}\n"
                f"    name: \"{ent_name}\"\n"
                f"    id: light_{i}\n"
                f"    pin: {p}" + extra)
        elif fam == "counter":
            sensors.append(
                "  - platform: pulse_counter\n"
                f"    name: \"{ent_name}\"\n"
                f"{_indent(_pin_yaml(pin, pullup=not c.np), 4)}\n"
                f"    update_interval: {ui}\n"
                "    count_mode:\n"
                "      rising_edge: DISABLE\n"
                "      falling_edge: INCREMENT")
        elif fam == "buzzer":
            switches.append(
                "  - platform: gpio\n"
                f"    name: \"{ent_name}\"\n"
                f"{_indent(_pin_yaml(pin, inv=c.inv), 4)}\n"
                f"    id: buzzer")
            comments.append(f"# GPIO{pin}: buzzer - for melodies add the rtttl platform")
        elif fam == "dht":
            model = dht_model.get(c.raw.lower().split()[0]
                                  .replace("gpi8_", "").replace("gpio_", ""),
                                  "DHT22")
            sensors.append(
                "  - platform: dht\n"
                f"    model: {model}\n"
                f"    pin: {p}\n"
                "    temperature:\n"
                f"      name: \"{ent_name} Temperature\"\n"
                "    humidity:\n"
                f"      name: \"{ent_name} Humidity\"\n"
                f"    update_interval: {ui}")
        elif fam == "dsb":
            onewire.append(pin)
            sensors.append(
                "  - platform: dallas_temp\n"
                f"    name: \"{ent_name}\"\n"
                "    one_wire_id: ow_0  # first/only sensor")
        elif fam == "i2c":
            i2c["sda" if "SDA" in c.raw.upper() else "scl"] = p
        elif fam == "adc":
            sensors.append(
                "  - platform: adc\n"
                f"    name: \"{ent_name}\"\n"
                "    pin: A0\n"
                f"    update_interval: {ui}")
        elif fam == "irsend":
            extra_top.append(
                "remote_transmitter:\n"
                f"  pin: {p}\n"
                "  carrier_duty_percent: 50%")
        elif fam == "irrecv":
            extra_top.append(
                "remote_receiver:\n"
                f"  pin: {p}\n"
                "  dump: all")
        elif fam == "uart":
            u = uarts.setdefault(c.sub or "serial", {})
            u["tx" if "TX" in c.raw.upper() else "rx"] = p
        elif fam == "energy":
            energy = uarts.setdefault("__energy", {})
            energy[c.sub or "cf"] = p
        elif fam == "ws2812":
            if is32:
                lights.append(
                    "  - platform: esp32_rmt_led_strip\n"
                    f"    name: \"{ent_name}\"\n"
                    f"    pin: {p}\n"
                    "    chipset: ws2812\n"
                    "    num_leds: 1  # TODO set strip length")
            else:
                lights.append(
                    "  - platform: neopixelbus\n"
                    f"    name: \"{ent_name}\"\n"
                    f"    pin: {p}\n"
                    "    type: GRB\n"
                    "    variant: WS2812\n"
                    "    num_leds: 1  # TODO set strip length\n"
                    "    method: BIT_BANG  # or ESP8266_UART1")
        elif fam == "input":
            binsens.append(
                "  - platform: gpio\n"
                f"    name: \"{ent_name}\"\n"
                f"{_indent(_pin_yaml(pin, pullup=True), 4)}")
        elif fam == "output":
            switches.append(
                "  - platform: gpio\n"
                f"    name: \"{ent_name}\"\n"
                f"{_indent(_pin_yaml(pin), 4)}\n"
                f"    restore_mode: {'ALWAYS_ON' if 'HI' in c.raw else 'ALWAYS_OFF'}")
        elif fam == "rotary":
            extra_top.append(
                "sensor:\n"
                "  - platform: rotary_encoder\n"
                f"    name: \"{ent_name}\"\n"
                "    # TODO pin_a/pin_b - rotary needs both A and B pins")
        elif fam == "deepsleep":
            comments.append(f"# GPIO{pin}: DeepSleep kill pin - map to deep_sleep prevent_pin")
        elif fam == "spi":
            spi = True
            comments.append(f"# GPIO{pin}: {c.raw}")
        elif fam == "backlight":
            switches.append(
                "  - platform: gpio\n"
                f"    name: \"{ent_name}\"\n"
                f"    {_pin_yaml(pin)}")
        else:
            comments.append(f"# GPIO{pin}: {c.raw} - not mapped, add manually")

    for r in info.get("rules") or []:
        if r.get("state") in (1, "1", "ON", True):
            comments.append(
                f"# enabled Tasmota rule {r['name']} not converted:")
            for ln in (r.get("text") or "").splitlines():
                comments.append(f"#   {ln}")

    # ---- uart / energy blocks
    uart_lines = []
    for famkey, u in uarts.items():
        if famkey == "__energy":
            continue
        tx = u.get("tx", "GPIO1")
        rx = u.get("rx", "GPIO3")
        baud = {"tuya": 9600, "cse7766": 4800, "pzem": 9600, "mhz19": 9600,
                "sds011": 9600, "senseair": 9600, "bl0940": 4800,
                "bl0939": 4800, "bl0942": 9600,
                "zigbee": 115200, "ade7953": 4800}.get(famkey, 9600)
        uart_lines += ["uart:", f"  tx_pin: {tx}", f"  rx_pin: {rx}",
                       f"  baud_rate: {baud}", ""]
        if famkey == "tuya":
            uart_lines += ["# tuya platform for the serial MCU:", "tuya:", ""]
        elif famkey == "cse7766":
            uart_lines += ["# energy monitoring (Sonoff S31 / Pow R2):",
                           "# sensor:",
                           "#   - platform: cse7766",
                           "#     current:", "#       name: Current",
                           "#     voltage:", "#       name: Voltage",
                           "#     power:", "#       name: Power", ""]
        elif famkey == "ade7953":
            uart_lines += ["# sensor:",
                           "#   - platform: ade7953_i2c  # or ade7953_spi", ""]
    if "__energy" in uarts:
        e = uarts["__energy"]
        if "cf" in e or "cf_bl0937" in e:
            model = "BL0937" if "cf_bl0937" in e else "HLW8012"
            extra_top.append(
                "# energy metering (%s) - check model + calibration:" % model)
            sensors = [
                "  - platform: hlw8012",
                "    sel_pin:",
                f"      number: {e.get('sel', e.get('sel_inv', 'GPIO?'))}",
                "      inverted: true" if "sel_inv" in e else "      inverted: false",
                f"    cf_pin: {e.get('cf', e.get('cf_bl0937', 'GPIO?'))}",
                f"    cf1_pin: {e.get('cf1', 'GPIO?')}",
                "    current:", "      name: Current",
                "    voltage:", "      name: Voltage",
                "    power:", "      name: Power",
                f"    update_interval: {ui}",
                "    # model: BL0937  # uncomment for BL0937 chips"] + sensors
        else:
            comments.append("# energy pins present but no CF pin found")

    if onewire:
        extra_top.append("one_wire:\n  - platform: gpio\n"
                         f"    pin: {_pin(onewire[0])}")
    if i2c:
        extra_top.append("i2c:\n" + "\n".join(
            f"  {k}: {v}" for k, v in i2c.items()) + "\n  scan: true")
    if spi:
        extra_top.append("# spi:  # TODO - SPI pins present, wire up devices")

    for sec, items in (("switch", switches), ("binary_sensor", binsens),
                       ("sensor", sensors), ("output", outputs),
                       ("light", lights)):
        if items:
            y += [sec + ":", "\n".join(items), ""]
    for blk in extra_top:
        y += [blk, ""]
    if uart_lines:
        y += uart_lines + [""]
    if comments:
        y += ["# --- unmapped / attention ---", *comments, ""]
    return f"{name}.yaml", "\n".join(y), warns


def effective_pins(module_no, template_gpio, gpio_overrides, gpios=None):
    """The pin config Tasmota actually runs, mirroring ModuleGpios():

    - module > 0: the built-in module table only. The stored template is
      leftover data and is NOT applied (Tasmota only uses it for module 0).
    - module == 0: the stored template GPIO[] array. Slot value 0 = None,
      1 = User/unassigned, >1 = an AGPIO-encoded component (decoded via
      the device's own GPIOs table when given, else PIN_ENUM).
    - cmnd/GPIO user overrides win in both cases.
    """
    pins = {}

    def add(g, c):
        if c is not None and c.family not in ("none", "user"):
            pins[g] = c

    if module_no:
        mod = MODULES.get(module_no, {})
        for g, v in mod.get("gpio", {}).items():
            if isinstance(v, str):
                add(g, norm_name(v))
            else:
                add(g, norm_json(v, gpios=gpios))
        if mod.get("adc0"):             # flag byte -> ADC0
            add(-1, norm_name(mod["adc0"]))
    elif template_gpio:
        for i, v in enumerate(template_gpio):
            if v <= 1:                  # 0 = None, 1 = User (unassigned)
                continue
            g = SLOTS[i] if i < len(SLOTS) else i
            if isinstance(v, str):
                add(g, norm_name(v))
            else:
                add(g, norm_json(v, gpios=gpios))

    for g, c in gpio_overrides.items():
        add(g, c)
    return pins
