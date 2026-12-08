"""Analyze _audit_out.json -> per-device list of non-default settings."""
import json

R = json.load(open("_audit_out.json"))

CMD_SO = ["SetOption1", "SetOption13", "SetOption15", "SetOption16",
          "SetOption19", "SetOption65", "SetOption73", "SetOption114",
          "SetOption116", "SetOption117"]

def j(dev, cmd):
    v = R.get(dev, {}).get(cmd)
    return v if isinstance(v, dict) and "_err" not in v else None

def norm_resp(v):
    """Responses may nest under a key like {'Timers': {...}} or be flat."""
    return v or {}

interesting = []
for host in sorted(R):
    dev = R[host]
    notes = []
    st0 = j(host, "Status 0") or {}
    st = st0.get("Status", {})
    log = st0.get("StatusLOG", {})
    mem = st0.get("StatusMEM", {})
    sns = st0.get("StatusSNS", {})

    # --- Status 0 fields
    sm = st.get("SwitchMode")
    if sm and any(x != 0 for x in sm):
        notes.append(f"SwitchMode={sm}")
    if st.get("PowerOnState") not in (None, 3):
        notes.append(f"PowerOnState={st.get('PowerOnState')}")
    if st.get("LedState") not in (None, 1):
        notes.append(f"LedState={st.get('LedState')}")
    if st.get("LedMask") not in (None, "FFFF"):
        notes.append(f"LedMask={st.get('LedMask')}")
    for k in ("PowerRetain", "ButtonRetain", "SwitchRetain",
              "SensorRetain", "InfoRetain", "StateRetain"):
        if st.get(k):
            notes.append(f"{k}={st[k]}")
    for k in ("ButtonTopic", "SwitchTopic"):
        if st.get(k) not in (None, "0", ""):
            notes.append(f"{k}={st[k]}")
    if log.get("TelePeriod") not in (None, 300):
        notes.append(f"TelePeriod={log.get('TelePeriod')}")
    so = log.get("SetOption")
    # --- direct command replies
    pt = j(host, "PulseTime")
    if pt:
        sets = pt.get("PulseTime", {}).get("Set", [])
        rem = pt.get("PulseTime", {}).get("Remaining", [])
        if any(sets):
            notes.append(f"PulseTime.Set={sets} Remaining={rem}")
    tmr = j(host, "Timers")
    if tmr and tmr.get("Timers") == "ON":
        on = [k for k, v in tmr.items()
              if k.startswith("Timer") and isinstance(v, dict)
              and v.get("Enable")]
        notes.append(f"Timers ON enabled={len(on)}")
    il = j(host, "Interlock")
    if il:
        iv = il.get("Interlock")
        if iv not in (None, "OFF", 0, "0") and iv != []:
            notes.append(f"Interlock={iv} Groups={il.get('Groups')}")
    shm = j(host, "ShutterMode")
    if shm and shm.get("ShutterMode") not in (None, 0, "0"):
        notes.append(f"ShutterMode={shm}")
    for rn in ("Rule1", "Rule2", "Rule3"):
        r = j(host, rn)
        if r:
            rr = r.get(rn, r)
            if isinstance(rr, dict):
                if rr.get("State") not in (0, "0", None) or \
                        (rr.get("Rules") or "").strip():
                    notes.append(f"{rn}: State={rr.get('State')} "
                                 f"Rules={rr.get('Rules')!r}")
    dm = j(host, "Dimmer")
    if dm and dm.get("Dimmer") not in (None, 0):
        notes.append(f"Dimmer={dm.get('Dimmer')} "
                     f"Fade={ (j(host,'Fade') or {}).get('Fade')} "
                     f"Speed={(j(host,'Speed') or {}).get('Speed')}")
    em = j(host, "Emulation")
    if em and em.get("Emulation") not in (None, 0, "0"):
        notes.append(f"Emulation={em.get('Emulation')}")
    bt = j(host, "BlinkTime")
    bc = j(host, "BlinkCount")
    if (bt and bt.get("BlinkTime") not in (None, 10)) or \
            (bc and bc.get("BlinkCount") not in (None, 10)):
        notes.append(f"BlinkTime={bt and bt.get('BlinkTime')} "
                     f"BlinkCount={bc and bc.get('BlinkCount')}")
    pd = j(host, "PowerDelta")
    if pd and pd.get("PowerDelta") not in (None, 0, "0"):
        notes.append(f"PowerDelta={pd.get('PowerDelta')}")
    pr = j(host, "PowerRetain")
    if pr and pr.get("PowerRetain") not in (None, "OFF", 0):
        notes.append(f"PowerRetain={pr.get('PowerRetain')}")
    for c in CMD_SO:
        v = j(host, c)
        if v and list(v.values()) not in ([0], ["0"], ["OFF"], [None]):
            notes.append(f"{c}={list(v.values())[0]}")
    tp = j(host, "Template")
    if tp and tp.get("FLAG") not in (None, 0):
        notes.append(f"Template.FLAG={tp.get('FLAG')} "
                     f"BASE={tp.get('BASE')} NAME={tp.get('NAME')}")
    if notes:
        print(f"== {host} ({st0.get('StatusNET',{}).get('IPAddress','?')}, "
              f"mod {st.get('Module')}, {st0.get('StatusFWR',{}).get('Version','?')})")
        for n in notes:
            print("   ", n)
        interesting.append(host)
print(f"\n{len(interesting)}/{len(R)} devices with non-default features")
