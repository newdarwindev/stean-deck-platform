"""Collect only the guest disk health fields displayed by the workspace."""

from pathlib import Path
import subprocess
import time

from storage import STATE, json_command, publish, read


def normalize(name, data):
    temperature = data.get("temperature", {}).get("current")
    health = data.get("smart_status", {}).get("passed")
    nvme = data.get("nvme_smart_health_information_log", {}).get("critical_warning")
    temperature = temperature if type(temperature) is int else None
    health = health if type(health) is bool else None
    critical = health is False or bool(nvme)
    return {
        "device": name,
        "temperatureC": temperature,
        "healthPassed": health,
        "status": "critical"
        if critical
        else "hot"
        if temperature is not None and temperature >= 70
        else "available"
        if temperature is not None or health is not None
        else "unavailable",
    }


def collect():
    disks = json_command("lsblk", "-J", "-d", "-o", "KNAME,TYPE")["blockdevices"]
    for disk in disks:
        if disk["type"] != "disk":
            continue
        name = disk["kname"]
        try:
            data = json_command("smartctl", "-a", "-j", str(Path("/dev") / name))
        except (OSError, ValueError, subprocess.SubprocessError):
            data = {}
        yield normalize(name, data)


def update(state, rows, now):
    history = [
        sample
        for sample in state.get("history", [])
        if 0 <= now - sample["sampledAt"] <= 86400
    ]
    history.append({"sampledAt": now, "devices": rows})
    previous = {row["device"]: row["status"] for row in state.get("devices", [])}
    cooldown = {
        key: when
        for key, when in state.get("notifiedAt", {}).items()
        if 0 <= now - when < 3600
    }
    events = []
    for row in rows:
        name, status = row["device"], row["status"]
        if status in ("hot", "critical"):
            key = name + ":" + status
            if key not in cooldown:
                events.append(f"{name} {status}")
                cooldown[key] = now
        elif previous.get(name) in ("hot", "critical") and status == "available":
            events.append(f"{name} recovered")
    return {
        "sampledAt": now,
        "devices": rows,
        "history": history,
        "notifiedAt": cooldown,
    }, events


def status(state, now):
    return {
        "sampledAt": state.get("sampledAt"),
        "stale": "sampledAt" not in state or not 0 <= now - state["sampledAt"] < 180,
        "devices": state.get("devices", []),
    }


if __name__ == "__main__":
    path = STATE / "smart.json"
    snapshot, events = update(read(path, {}), list(collect()), time.time())
    publish(path, snapshot)
    for event in events:
        print(f"Workspace disk {event}", flush=True)
