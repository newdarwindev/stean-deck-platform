"""Read-only qualification plus the persistent guest start preflight."""

import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "modules/hypervisor"))
GIB = 1024**3


def output(*args):
    return subprocess.check_output(args, text=True, timeout=12).strip()


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def units():
    return {
        name.removeprefix("sdp-").removesuffix(".service")
        for row in output(
            "systemctl",
            "--user",
            "list-units",
            "--plain",
            "--no-legend",
            "--state=active",
            "sdp-*.service",
        ).splitlines()
        for name in row.split()[:1]
    }


def admit_memory(profile, active, available):
    pending = sum(
        spec["ram"] for role, spec in profile["roles"].items() if role not in active
    )
    reserve = profile["host"]["reserveMiB"]
    require(
        available >= pending + reserve,
        f"Need {pending} MiB to start guests and {reserve} MiB host reserve, have {available} MiB",
    )
    return pending


def available_mib():
    return (
        int(
            next(
                line.split()[1]
                for line in Path("/proc/meminfo").read_text().splitlines()
                if line.startswith("MemAvailable:")
            )
        )
        // 1024
    )


def wait_kvm(attempts=31, access=os.access, pause=time.sleep):
    """During early login logind may still be applying the active seat ACL."""
    for i in range(attempts):
        if access("/dev/kvm", os.R_OK | os.W_OK):
            return
        if i + 1 < attempts:
            pause(1)
    raise RuntimeError("Waiting for the active session to receive KVM access")


def pool_reserve(host):
    pool = json.loads(
        output(
            "sudo",
            "-n",
            "lvs",
            host["pool"],
            "--reportformat",
            "json",
            "--units",
            "b",
            "--nosuffix",
            "-o",
            "lv_size,data_percent,metadata_percent",
        )
    )["report"][0]["lv"][0]
    free_pool = float(pool["lv_size"]) * (1 - float(pool["data_percent"]) / 100)
    require(
        free_pool >= host["minPoolGiB"] * GIB and float(pool["metadata_percent"]) < 90,
        "Shared thin pool needs capacity review before starting or staging",
    )
    return free_pool


def before_start(role):
    # A boot service must work before any graphical login, without a D-Bus
    # activation of the desktop. Account for all simultaneously pending guests.
    from guest import PROFILE, STATE
    from installation import settings

    require(role in PROFILE["roles"], "Unknown service role")
    host = PROFILE.get("host", {})
    require(
        host.get("runtime") == "persistent" and settings.get("mount") == host["mount"],
        "Refusing to start a different installation",
    )
    require(
        shutil.disk_usage(STATE).free > 85 * GIB, "Stean volume needs capacity review"
    )
    require(
        shutil.disk_usage("/").free >= host["minRootGiB"] * GIB,
        "Host root reserve too low",
    )
    wait_kvm()
    pool_reserve(host)
    active = units()
    admit_memory(PROFILE, active - {role}, available_mib())
    if role not in active:
        # ExecStartPre only, before the new QEMU opens its append descriptor.
        from private_logs import SERIAL_LIMIT, prepare

        prepare(STATE / role / "serial.log", SERIAL_LIMIT)


def check_profile(previous, requested):
    for field in ("roles", "subnet"):
        require(
            previous[field] == requested[field],
            f"Existing {field} differs from the requested profile, refusing to replace it",
        )


def receipt(state):
    data = (state / "acceptance.json").read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    archive = state / "receipts" / f"{digest}.json"
    require(
        archive.read_bytes() == data, "The accepted receipt does not match its archive"
    )
    accepted = json.loads(data)
    require(
        set(accepted["clusterUIDs"]) == {"left", "right"}
        and len(set(accepted["clusterUIDs"].values())) == 2,
        "Invalid cluster identity receipt",
    )
    return accepted


def desktop(portable=False):
    env = dict(
        item.split("=", 1)
        for item in output("systemctl", "--user", "show-environment").splitlines()
        if "=" in item
    )
    if portable:
        # KDE may expose a native Wayland session without XWayland or wmctrl.
        # The portable console uses GTK monitor geometry, not Xfwm placement.
        for key in (
            "DISPLAY",
            "WAYLAND_DISPLAY",
            "XAUTHORITY",
            "DBUS_SESSION_BUS_ADDRESS",
            "XDG_RUNTIME_DIR",
        ):
            if env.get(key):
                os.environ[key] = env[key]
        require(
            env.get("DISPLAY") or env.get("WAYLAND_DISPLAY"),
            "Sign into the portable desktop as the SSH user",
        )
        return json.loads(
            output(
                "/usr/bin/python3",
                "-c",
                "import json, gi; gi.require_version('Gtk','3.0'); from gi.repository import Gtk, Gdk; "
                "Gtk.init_check(); display=Gdk.Display.get_default(); "
                "print(json.dumps([display.get_monitor(i).get_model() or str(i) for i in range(display.get_n_monitors())]))",
            )
        )
    require(
        env.get("DISPLAY") and env.get("XDG_SESSION_TYPE", "x11") == "x11",
        "Sign into the X11 desktop as the SSH user",
    )
    for key in ("DISPLAY", "XAUTHORITY", "DBUS_SESSION_BUS_ADDRESS", "XDG_RUNTIME_DIR"):
        if env.get(key):
            os.environ[key] = env[key]
    output("wmctrl", "-m")
    return [
        s.split()[0]
        for s in output("xrandr", "--current").splitlines()
        if " connected " in s and "+" in s
    ]


def check_host(profile, system, arch, nested):
    host = profile.get("host", {"os": "bazzite"})
    require(
        system in {"kali", "bazzite"} and host["os"] == system,
        f"Host OS {system} does not match the {host['os']} profile",
    )
    require(arch == "x86_64", "KVM x86-64 required")
    require(nested, "Enable nested KVM on this host before starting the right guest")


def qualify():
    from guest import PROFILE, STATE
    from installation import settings
    from lab_profile import load_profile

    system = platform.freedesktop_os_release()["ID"]
    nested = any(
        p.read_text().strip().lower() in ("1", "y", "yes")
        for p in Path("/sys/module").glob("kvm_*/parameters/nested")
    )
    check_host(PROFILE, system, platform.machine(), nested)
    if system == "kali":
        import importlib.util

        require(
            importlib.util.find_spec("PIL") is not None,
            "Install python3-pil for fixture previews",
        )
    for tool in (
        "qemu-system-x86_64",
        "qemu-img",
        "systemctl",
        "ssh",
        "ss",
        "rsync",
        *(
            ("xrandr", "wmctrl", "xprop", "xdotool")
            if system == "kali"
            else ("pw-play",)
        ),
        "findmnt",
        "fc-match",
    ):
        require(shutil.which(tool), f"Missing required program: {tool}")
    require(
        os.access("/dev/kvm", os.R_OK | os.W_OK), "KVM is inaccessible to this session"
    )
    require(
        "kvm" in output("qemu-system-x86_64", "-accel", "help").split(),
        "QEMU lacks KVM",
    )
    output(
        "systemd-run", "--user", "--pipe", "--quiet", "--wait", "test", "-w", "/dev/kvm"
    )
    output(
        "/usr/bin/python3",
        "-c",
        "import gi; gi.require_version('GtkVnc', '2.0'); from gi.repository import GtkVnc",
    )
    screens = desktop(portable=system == "bazzite")
    require(screens, "No connected outputs on the user desktop")
    active = units()
    require(
        not any(u.startswith("factory-") for u in active),
        "Networked factory still running",
    )
    report = dict(
        os=system,
        screens=screens,
        kvm=True,
        nested=True,
        qemu=output("qemu-system-x86_64", "--version").splitlines()[0],
    )
    if system == "bazzite":
        return report
    host = PROFILE["host"]
    require(
        settings.get("mount") == host["mount"] and settings.get("uuid"),
        "The existing Kali installation needs its registered data mount",
    )
    require(
        STATE.is_dir()
        and STATE.stat().st_uid == os.getuid()
        and STATE.stat().st_mode & 0o077 == 0,
        "Installation state must be owner-only",
    )
    previous = (STATE / "installed-profile").read_text().strip()
    require(Path(previous).parent == Path("profiles"), "Invalid installed profile path")
    check_profile(load_profile(ROOT / previous), PROFILE)
    receipt(STATE)
    for name in ("access", "known_hosts", "keyring-master"):
        path = STATE / name
        require(
            path.is_file()
            and not path.is_symlink()
            and path.stat().st_size
            and path.stat().st_uid == os.getuid()
            and not path.stat().st_mode & 0o077,
            f"Invalid private installation file {name}",
        )
    for role, spec in PROFILE["roles"].items():
        path = STATE / role
        for name in ("root.qcow2", "seed.iso"):
            require(
                (path / name).is_file() and not (path / name).is_symlink(),
                f"Missing retained {role} {name}",
            )
        info = json.loads(
            output("qemu-img", "info", "-U", "--output=json", str(path / "root.qcow2"))
        )
        backing = STATE / ("factory-" + spec["os"]) / "base.qcow2"
        require(
            info["format"] == "qcow2"
            and info["virtual-size"] == spec["disk"] * GIB
            and Path(info["full-backing-filename"]) == backing
            and backing.is_file(),
            f"Unexpected {role} overlay geometry or backing image",
        )
        if role not in active:
            import socket

            with socket.socket() as probe:
                probe.bind(("127.0.0.1", spec["ssh"]))
    memory = available_mib()
    pending = admit_memory(PROFILE, active, memory)
    free_pool = pool_reserve(host)
    free_root = shutil.disk_usage("/").free
    free_data = shutil.disk_usage(STATE).free
    require(free_root >= host["minRootGiB"] * GIB, "Host root reserve too low")
    require(free_data > 90 * GIB, "Dedicated filesystem is below its warning threshold")
    report.update(
        availableMiB=memory,
        pendingMiB=pending,
        poolFreeGiB=int(free_pool / GIB),
        rootFreeGiB=free_root // GIB,
        dataFreeGiB=free_data // GIB,
    )
    return report


if __name__ == "__main__":
    if sys.argv[1:2] == ["--start-guest"] and len(sys.argv) == 3:
        before_start(sys.argv[2])
    else:
        print(json.dumps(qualify(), sort_keys=True))
