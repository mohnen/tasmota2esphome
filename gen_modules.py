# /// script
# requires-python = ">=3.10"
# ///
"""Extract Tasmota built-in module pin tables -> tasmota_modules.py

Parses _tasmota_template.h (downloaded from arendst/Tasmota development):
  enum SupportedModulesESP8266      -> module number (index+1) -> enum name
  kModuleNames                      -> display names
  kModuleTemplateList               -> module index -> TMP_* template name
  enum SupportedTemplates8285/8266  -> TMP_* name -> index
  kModules8266 (mytmplt8266)        -> 11 io bytes (GPIO0-5,12-16) + flag(=ADC0)
  kModules8285 (mytmplt8285)        -> 13 io bytes (GPIO0-5,9,10,12-16) + flag

Entries use GPI8_* names (legacy 8-bit ids). We keep the GPI8 names as-is;
semantic decode happens in esphome_gen.py.

Conditional compilation: module entries contain #ifdef blocks for optional
features. We evaluate them against DEFINES (feature set of a stock
tasmota.bin release build). Best effort - unmatched pins fall back to the
device's live template/GPIO data anyway.
"""
import re
import sys

HERE = __file__.rsplit("\\", 1)[0]
HDR = HERE + "\\_tasmota_template.h"

# Feature defines enabled in stock tasmota.bin (affects a few module entries)
DEFINES = {
    "ESP8266",
    "USE_SONOFF_RF", "USE_SONOFF_SC", "USE_SONOFF_IFAN", "USE_ZIGBEE_EZSP",
    "USE_TUYA_MCU", "USE_ARMTRONIX_DIMMERS", "USE_PS_16_DZ", "USE_EXS_DIMMER",
    "USE_PWM_DIMMER", "USE_SONOFF_D1", "USE_SONOFF_L1", "ROTARY_V1",
    "USE_SHELLY_DIMMER", "USE_BERRY", "USE_COUNTER", "USE_BUZZER",
}


def preprocess(lines, defines):
    """Yield (lineno, text) keeping only branches true under `defines`."""
    stack = []  # (parent_active, this_cond, in_else)
    out = []
    for i, raw in enumerate(lines):
        line = raw.strip()
        m = re.match(r"#\s*ifdef\s+(\w+)", line)
        if m:
            active = all(s[0] and (s[1] if not s[2] else not s[1]) for s in stack)
            stack.append((active, m.group(1) in defines, False))
            continue
        m = re.match(r"#\s*ifndef\s+(\w+)", line)
        if m:
            active = all(s[0] and (s[1] if not s[2] else not s[1]) for s in stack)
            stack.append((active, m.group(1) not in defines, False))
            continue
        m = re.match(r"#\s*if\b(.*)", line)
        if m:
            expr = m.group(1)
            dm = re.search(r"defined\s*\(\s*(\w+)\s*\)", expr)
            val = (dm.group(1) in defines) if dm else False
            if "||" in expr:  # crude OR handling
                names = re.findall(r"defined\s*\(\s*(\w+)\s*\)", expr)
                if names:
                    val = any(n in defines for n in names)
            active = all(s[0] and (s[1] if not s[2] else not s[1]) for s in stack)
            stack.append((active, val, False))
            continue
        if re.match(r"#\s*else", line):
            if stack:
                p, c, _ = stack.pop()
                stack.append((p, c, True))
            continue
        if re.match(r"#\s*endif", line):
            if stack:
                stack.pop()
            continue
        keep = all(s[0] and (s[1] if not s[2] else not s[1]) for s in stack)
        if keep:
            out.append((i + 1, raw))
    return out


def section(lines, start_pat, end_pat):
    """Return lines between start and end markers (inclusive)."""
    on = False
    out = []
    for n, t in lines:
        if not on and start_pat in t:
            on = True
        if on:
            out.append((n, t))
            if end_pat in t:
                break
    return out


def parse_enum(lines, enum_name):
    """Parse `enum Name { A, B, ... };` -> ordered names."""
    txt = "\n".join(t for _, t in section(lines, f"enum {enum_name}", "};"))
    body = txt[txt.index("{") + 1: txt.rindex("}")]
    names = []
    for tok in re.split(r",", body):
        tok = re.sub(r"//.*", "", tok).strip()
        tok = re.sub(r"/\*.*?\*/", "", tok).strip()
        if not tok:
            continue
        if "=" in tok:  # explicit assignment e.g. TMP_WEMOS = TMP_MAXMODULE_8285
            name, val = [x.strip() for x in tok.split("=", 1)]
            names.append((name, val))
        else:
            names.append((tok, None))
    return names


def parse_brace_entries(lines, marker):
    """Parse a `const ... kXxx[] = { {...}, {...} };` table -> list of token lists."""
    start = next(i for i, (n, t) in enumerate(lines) if marker in t)
    depth = 0
    entries = []
    cur = None
    for n, t in lines[start:]:
        t = re.sub(r"//.*", "", t)
        t = re.sub(r"/\*.*?\*/", "", t)
        for ch_tok in re.finditer(r"[{}]|,|GPI8_\w+|\d+", t):
            c = ch_tok.group(0)
            if c == "{":
                depth += 1
                if depth == 2:
                    cur = []
            elif c == "}":
                depth -= 1
                if depth == 1 and cur is not None:
                    entries.append(cur)
                    cur = None
                if depth == 0:
                    return entries
            elif depth == 2 and cur is not None:
                if c != ",":
                    cur.append(c)


def main():
    raw = open(HDR, encoding="utf8").read().splitlines()
    lines = preprocess(raw, DEFINES)

    # module number (1-based) -> enum name; module 0 = custom template
    mod_enum = [n for n, _ in parse_enum(lines, "SupportedModulesESP8266")]
    mod_enum = [n for n in mod_enum if n != "MAXMODULE"]

    # display names
    names_sec = "\n".join(t for _, t in section(lines, "const char kModuleNames[]", ";"))
    disp = names_sec[names_sec.index('"') + 1: names_sec.rindex('"')].split("|")

    # module index -> template name (plain array, not an enum)
    sec = section(lines, "kModuleTemplateList", "};")
    txt = "\n".join(t for _, t in sec)
    body = txt[txt.index("{") + 1: txt.rindex("}")]
    tmpl_map = []
    for tok in re.split(r",", body):
        tok = re.sub(r"//.*", "", tok).strip()
        if tok.startswith("TMP_"):
            tmpl_map.append(tok)

    # TMP_* name -> index
    t8285 = [n for n, _ in parse_enum(lines, "SupportedTemplates8285")
             if n != "TMP_MAXMODULE_8285"]
    t8266 = [n for n, _ in parse_enum(lines, "SupportedTemplates8266")
             if n != "TMP_MAXMODULE_8266"]
    tmp_index = {name: i for i, name in enumerate(t8285)}
    base = len(tmp_index)  # TMP_WEMOS == TMP_MAXMODULE_8285
    for i, name in enumerate(t8266):
        tmp_index[name] = base + i
    tmp_wemos = tmp_index["TMP_WEMOS"]

    # module number -> (display name, template index)
    modules = {}
    for mi, enum_name in enumerate(mod_enum):
        number = mi + 1
        tname = tmpl_map[mi] if mi < len(tmpl_map) else None
        modules[number] = {
            "enum": enum_name,
            "name": disp[mi] if mi < len(disp) else enum_name,
            "template": tmp_index.get(tname) if tname else None,
        }

    # pin layouts: which array index maps to which GPIO
    io8266 = list(range(0, 6)) + list(range(12, 17))           # 11 io + flag
    io8285 = list(range(0, 6)) + [9, 10] + list(range(12, 17))  # 13 io + flag

    tab8266 = parse_brace_entries(lines, "kModules8266[")
    tab8285 = parse_brace_entries(lines, "kModules8285[")

    def pinmap(tokens, layout):
        gp = {}
        adc0 = None
        for i, tok in enumerate(tokens):
            if i == len(layout):  # flag byte = ADC0
                adc0 = tok if tok != "0" else None
                continue
            if tok != "0" and tok != "GPI8_NONE":
                gp[layout[i]] = tok
        return gp, adc0

    tables = []
    for ent in tab8266:
        tables.append(pinmap(ent, io8266))
    for ent in tab8285:
        tables.append(pinmap(ent, io8285))

    # resolve: template index < TMP_WEMOS -> kModules8266[i], else kModules8285[i-TMP_WEMOS]
    out = {}
    for num, m in modules.items():
        ti = m["template"]
        if ti is None:
            continue
        gp, adc0 = tables[ti] if ti < tmp_wemos else tables[ti]
        out[num] = {"name": m["name"], "gpio": gp, "adc0": adc0}

    # ESP8266 variant of enum UserSelectablePins (ESP32-only entries ifdef'd out).
    # Template/GPIO JSON numbers = enum_index * 32 + (instance - 1).
    pin_enum = [n for n, _ in parse_enum(lines, "UserSelectablePins")
                if n not in ("GPIO_SENSOR_END", "GPIO_MAX", "GPIO_USER",
                             "GPIO_FIX_START")]

    hdr = (
        "# Generated by gen_modules.py from tasmota_template.h (arendst/Tasmota)\n"
        "# module_number -> {\"name\": str, \"gpio\": {gpio: \"GPI8_x\"}, \"adc0\": \"GPI8_x\"|None}\n"
        "# module 0 = user template (not listed)\n"
        "# PIN_ENUM: UserSelectablePins as compiled for ESP8266; a template/GPIO\n"
        "# JSON number N decodes as PIN_ENUM[N // 32] with instance N % 32 + 1\n"
    )
    with open(HERE + "\\tasmota_modules.py", "w", encoding="utf8") as f:
        f.write(hdr)
        f.write("MODULES = " + repr(out).replace("}, ", "},\n ") + "\n")
        f.write("PIN_ENUM = " + repr(pin_enum) + "\n")
    print(f"modules: {len(out)}, templates8266: {len(tab8266)}, templates8285: {len(tab8285)}, pin_enum: {len(pin_enum)}")
    print("enum spot checks:", [(i, pin_enum[i]) for i in (0, 1, 5, 7, 9, 10, 13, 37, 41)])
    for num in (1, 18, 39, 45):
        print(num, out.get(num))


if __name__ == "__main__":
    main()
