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
        from . import status

        out.append(
            {"ssid": status.decode_ssid(ssid), "signal": signal, "secure": secure, "frequency": freq}
        )
    out.sort(key=lambda n: -(n["signal"] if n["signal"] is not None else -999))
    return out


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
    cmds += [["ENABLE_NETWORK", net], ["SELECT_NETWORK", net], ["SAVE_CONFIG"]]
    return cmds
