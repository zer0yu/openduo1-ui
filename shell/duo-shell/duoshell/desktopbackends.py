"""Pure helpers for the desktop system backends (tests need no GTK)."""


def parse_scan_results(text):
    """wpa_supplicant SCAN_RESULTS lines as network dicts without BSSIDs."""
    out = []
    for line in (text or "").splitlines()[1:]:
        parts = line.split("\t")
        if len(parts) < 5:
            continue
        _bssid, freq, signal, flags, ssid = parts[:5]
        try:
            signal = int(signal)
        except ValueError:
            signal = None
        secure = "WPA" in flags or "RSN" in flags or "WEP" in flags
        enterprise = "EAP" in flags
        from . import status

        out.append(
            {"ssid": status.decode_ssid(ssid), "signal": signal, "secure": secure, "enterprise": enterprise, "frequency": freq}
        )
    out.sort(key=lambda n: -(n["signal"] if n["signal"] is not None else -999))
    # One row per network: a scan yields one BSS per radio, so a multi-band
    # network would otherwise appear as duplicate rows and every one of them
    # would carry the Connected badge. Hidden networks (no SSID) cannot be
    # told apart at all and stay individual rows.
    deduped = []
    seen = set()
    for network in out:
        ssid = network["ssid"]
        if ssid:
            if ssid in seen:
                continue
            seen.add(ssid)
        deduped.append(network)
    return deduped


def wifi_connect_commands(ssid, password=None):
    """wpa_supplicant control commands for one network; `{NET}` is replaced."""

    def quoted(value):
        return '"%s"' % (value or "").replace("\\", "\\\\").replace('"', '\\"')

    cmds = [["ADD_NETWORK"]]
    net = "{NET}"
    cmds.append(["SET_NETWORK", net, "ssid", quoted(ssid)])
    if password:
        cmds.append(["SET_NETWORK", net, "psk", quoted(password)])
    else:
        cmds.append(["SET_NETWORK", net, "key_mgmt", "NONE"])
    # Do not persist test or ad-hoc connections implicitly. wpa_supplicant
    # may keep the association for the running boot, but SAVE_CONFIG is a
    # separate explicit user/settings decision.
    cmds += [["ENABLE_NETWORK", net], ["SELECT_NETWORK", net]]
    return cmds
