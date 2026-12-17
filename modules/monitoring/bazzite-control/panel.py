"""Physical Bazzite Control Center. All actions use the current user and existing rules."""
import argparse
import ast
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time

MUTTER = "org.gnome.Mutter.DisplayConfig"
OBJECT = "/org/gnome/Mutter/DisplayConfig"
RDP = "org.gnome.desktop.remote-desktop.rdp"
SINK = "@DEFAULT_AUDIO_SINK@"
ACTIONS = {"ssh-on", "ssh-off", "rdp-on", "rdp-off", "screen", "min", "normal",
           "brightness", "volume", "mute", "vol-down", "vol-up", "sample", "status"}


def cmd(*args, strict=True, timeout=6):
    r = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    if strict and r.returncode:
        raise RuntimeError(f"{Path(args[0]).name} returned {r.returncode}")
    return r.stdout.strip() if r.returncode == 0 else ""


def property_(name):
    return json.loads(cmd("/usr/bin/busctl", "--user", "--json=short", "get-property",
                          MUTTER, OBJECT, MUTTER, name))["data"]


def backlight():
    serial, monitors = property_("Backlight")
    active = [{key: row[key]["data"] for key in ("connector", "active", "min", "max", "value")}
              for row in monitors if row["active"]["data"] and row["connector"]["data"].startswith("eDP-")]
    if len(active) != 1:
        raise ValueError("No single active built-in backlight")
    m = active[0]
    if m["min"] <= 0 or m["max"] <= m["min"] or not m["min"] <= m["value"] <= m["max"]:
        raise ValueError("Invalid backlight bounds")
    return serial, m


def volume():
    value = cmd("/usr/bin/wpctl", "get-volume", SINK)
    m = re.fullmatch(r"Volume:\s+([0-9.]+)(?:\s+(\[MUTED\]))?", value)
    if not m:
        raise ValueError("No active audio output")
    return round(float(m[1]) * 100), bool(m[2])


def state(service, user=False):
    return cmd("/usr/bin/systemctl", *(["--user"] if user else []),
               "show", "-p", "ActiveState", "--value", service, strict=False).strip() or "unavailable"


def rdp_port():
    data = cmd("/usr/bin/gsettings", "get", RDP, "port")
    m = re.fullmatch(r"(?:uint16 )?(\d+)", data)
    if not m or not 1 <= int(m[1]) <= 65535:
        raise ValueError("Unknown existing RDP port")
    return int(m[1])


def sockets(port, established=False):
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("Invalid port")
    return len(cmd("/usr/bin/ss", "-Htn" if established else "-Hltn",
                   *(["state", "established"] if established else []),
                   f"( sport = :{port} )").splitlines())


def quick(fn):
    try: return fn()
    except (OSError, RuntimeError, ValueError, KeyError, subprocess.SubprocessError): return None


def screen_binding():
    if state("deck-screen-toggle.service") == "active" and cmd(
            "/usr/bin/systemctl", "show", "-p", "Description", "--value",
            "deck-screen-toggle.service", strict=False) == "Steam Deck Quick Access + R1 display toggle":
        return "Quick Access (…) + R1"
    paths = cmd("/usr/bin/gsettings", "get", "org.gnome.settings-daemon.plugins.media-keys",
                "custom-keybindings")
    prefix = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/"
    for path in ast.literal_eval(paths.removeprefix("@as ")):
        if not isinstance(path, str) or not re.fullmatch(re.escape(prefix) + r"custom[0-9]+/", path):
            continue
        schema = "org.gnome.settings-daemon.plugins.media-keys.custom-keybinding:" + path
        command = ast.literal_eval(cmd("/usr/bin/gsettings", "get", schema, "command"))
        if MUTTER in command and "PowerSaveMode" in command:
            binding = ast.literal_eval(cmd("/usr/bin/gsettings", "get", schema, "binding"))
            if re.fullmatch(r"[A-Za-z0-9<>+_ -]{1,60}", binding):
                return binding
    return "Not mapped"


def snapshot():
    ssh = state("sshd.service")
    remote = state("gnome-remote-desktop.service", True)
    enabled = quick(lambda: cmd("/usr/bin/gsettings", "get", RDP, "enable"))
    port = quick(rdp_port)
    connected = quick(lambda: sockets(22, True))
    rdp_connected = quick(lambda: sockets(port, True)) if port else None
    light = quick(backlight)
    audio = quick(volume)
    mode = quick(lambda: property_("PowerSaveMode"))
    brightness = round(light[1]["value"] * 100 / light[1]["max"]) if light else None
    listener = quick(lambda: sockets(22))
    rdp_listener = quick(lambda: sockets(port)) if port else None
    return {
        "ssh": "On" if ssh == "active" and listener else
               ("Off" if ssh == "inactive" and listener == 0 else "Unavailable"),
        "ssh_peers": connected,
        "rdp": ("On" if remote == "active" and enabled == "true" and rdp_listener else
                ("Off" if enabled == "false" and rdp_listener == 0 else "Unavailable")),
        "rdp_port": port,
        "rdp_peers": rdp_connected,
        "screen": "On" if mode == 0 else ("Off" if mode == 3 else "Unavailable"),
        "brightness": brightness, "volume": audio[0] if audio else None,
        "muted": ("yes" if audio[1] else "no") if audio else None,
        "binding": quick(screen_binding) or "Unavailable",
    }


def write(path, message):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as f:
        f.write(message)
    os.replace(f.name, path)


def confirm(title, message):
    return subprocess.run(["/usr/bin/zenity", "--question", f"--title={title}",
                           f"--text={message}"], check=False, timeout=120).returncode == 0


def apply_backlight(serial, monitor, target):
    minimum, maximum = monitor["min"], monitor["max"]
    step = max(1, round(maximum / 500))
    if abs(monitor["value"] - target) <= step:
        return monitor["value"], True

    cmd("/usr/bin/busctl", "--user", "call", MUTTER, OBJECT, MUTTER, "SetBacklight",
        "usi", str(serial), monitor["connector"], str(target))
    # Observe the actual settled value without compensating for display policy.
    time.sleep(.25)
    current_serial, current = backlight()
    if (current_serial != serial or current["connector"] != monitor["connector"]
            or current["min"] != minimum or current["max"] != maximum):
        raise ValueError("Display changed; actual backlight could not be confirmed")
    applied = current["value"]
    return applied, abs(target - applied) <= step


def set_brightness(mode, value, state_path):
    serial, m = backlight()
    if mode == "min":
        target = m["min"]
    elif mode == "normal":
        try: target = int(state_path.read_text())
        except (OSError, ValueError): target = round(m["max"] * .40)
    else:
        target = round(m["max"] * value / 100)
    target = max(m["min"], min(m["max"], target))
    if target == m["min"] and m["value"] > m["min"]:
        write(state_path, str(m["value"]))
    applied, matched = apply_backlight(serial, m, target)
    percent = round(applied * 100 / m["max"])
    if matched:
        return f"Backlight {percent}% (verified)."
    return f"Backlight read back at {percent}%; display policy or hardware limited the request."


def service_action(action):
    prefix, direction = action.split("-")
    label = prefix.upper()
    if prefix == "ssh" and state("sshd.service") not in {"active", "inactive"}:
        raise ValueError("Existing SSH service is not available")
    if prefix == "rdp" and state("gnome-remote-desktop.service", True) != "active":
        raise ValueError("Existing GNOME Remote Desktop session is not running")
    port = 22 if prefix == "ssh" else rdp_port()
    if direction == "off" and sockets(port, True):
        raise ValueError(f"{label} has an active client; disconnect it locally first")
    if not confirm(f"Turn {label} {direction}?",
                   f"Change only the existing Bazzite {label} service. Firewall, credentials and access rules stay unchanged."):
        return f"{label}: cancelled."
    if direction == "off" and sockets(port, True):
        raise ValueError(f"{label} received a connection; action cancelled")
    if prefix == "ssh":
        # Existing system authority may require the administrator's native prompt.
        cmd("/usr/bin/pkexec", "/usr/bin/systemctl", "start" if direction == "on" else "stop", "sshd.service", timeout=120)
    else:
        cmd("/usr/bin/grdctl", "rdp", "enable" if direction == "on" else "disable")
    target = "On" if direction == "on" else "Off"
    for _ in range(8):
        if snapshot()[prefix] == target:
            return f"{label} is {target.lower()} (verified)."
        time.sleep(.4)
    return f"{label} command returned; listener state not confirmed."


def act(action, value, runtime):
    if action.startswith(("ssh-", "rdp-")):
        return service_action(action)
    if action == "screen":
        mode = property_("PowerSaveMode")
        if mode not in (0, 3):
            raise ValueError("Screen power control is unavailable in this session")
        if mode == 0 and not confirm("Turn off the physical display?",
                                     "Use a local key or touch the Deck to wake it. Existing shortcut: " + (quick(screen_binding) or "unavailable") + "."):
            return "Screen unchanged."
        cmd("/usr/bin/busctl", "--user", "set-property", MUTTER, OBJECT, MUTTER,
            "PowerSaveMode", "i", "3" if mode == 0 else "0")
        return "Screen power changed." if property_("PowerSaveMode") != mode else "Screen power change was not confirmed."
    if action in {"min", "normal", "brightness"}:
        return set_brightness(action, value, runtime / "stean-control-regular-backlight")
    if action == "mute":
        cmd("/usr/bin/wpctl", "set-mute", SINK, "toggle")
    else:
        if action in {"vol-down", "vol-up"}:
            value = volume()[0] + (-5 if action == "vol-down" else 5)
        cmd("/usr/bin/wpctl", "set-volume", "-l", "1.0", SINK, f"{max(0,min(100,value))}%")
    v, muted = volume()
    return "Audio muted." if muted else f"Volume {v}%."


def main():
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=sorted(ACTIONS))
    p.add_argument("value", type=int, nargs="?")
    a = p.parse_args()
    runtime = Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}"))
    status = runtime / "stean-control-action"
    if a.action == "status":
        print(json.dumps(snapshot()))
        return
    if a.action == "sample":
        data = snapshot()
        payload = [f"timestamp\t{int(time.time())}"]
        payload.extend(f"{k}\t{v if v is not None else 'n/a'}" for k, v in data.items())
        write(runtime / "stean-control-state", "\n".join(payload) + "\n")
        return
    if not Path("/etc/os-release").read_text().splitlines().count("ID=bazzite"):
        raise SystemExit("Not Bazzite")
    if a.action in {"brightness", "volume"} and (a.value is None or not 0 <= a.value <= 100):
        raise SystemExit("Use 0–100")
    with (runtime / "stean-control-click.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("Another control is still running.")
            return
        try:
            write(status, "Checking local control…\n")
            result = act(a.action, a.value, runtime)
        except (ValueError, RuntimeError) as e:
            result = "Blocked: " + str(e)
        except (OSError, KeyError, subprocess.SubprocessError):
            result = "Blocked: existing local control did not answer."
        write(status, result + "\n")
        print(result)


if __name__ == "__main__":
    main()
