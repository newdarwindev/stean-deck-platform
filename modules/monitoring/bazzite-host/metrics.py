"""Read-only host metrics for the physical Bazzite dashboard."""
import json
import sys
import os
from pathlib import Path
import re
import tempfile
import stat
import time

MIB = 1024**2
SPARK = "▁▂▃▄▅▆▇█"


def text(path):
    try:
        return path.read_text().strip()
    except OSError:
        return ""


def integer(path):
    try:
        return int(text(path))
    except ValueError:
        return None


def clean(name):
    return re.sub(r"[^A-Za-z0-9_.+ -]", "_", name)[:32] or "process"


def label(name, args):
    if re.fullmatch(r"(python|pypy)[0-9.]*", name):
        args = args[1:]
        for _ in range(12):
            if not args:
                break
            flag = args[0]
            if flag == "--":
                args = args[1:]
                break
            if re.fullmatch(r"-[uBOIsSEPRbdqv]+", flag):
                args = args[1:]
            elif flag in {"-W", "-X"} and len(args) >= 2:
                args = args[2:]
            elif flag.startswith(("-W", "-X")):
                args = args[1:]
            else:
                break
        if args and not args[0].startswith("-") and args[0].endswith((".py", ".pyz")):
            return clean(Path(args[0]).name)
        if len(args) > 1 and args[0] == "-m" and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.]*", args[1]):
            return clean(args[1])
    if name.startswith("qemu"):
        for i, arg in enumerate(args):
            if arg == "-name" and i+1 < len(args):
                value = args[i+1]
            elif arg.startswith("-name="):
                value = arg.removeprefix("-name=")
            else:
                continue
            value = value.split(",", 1)[0].removeprefix("guest=")
            if re.fullmatch(r"[A-Za-z0-9_.+-]{1,96}", value):
                return clean("QEMU " + value)
    return clean(name)


def process_table(proc):
    rows = {}
    for p in proc.iterdir():
        if not p.name.isdecimal():
            continue
        head, sep, tail = text(p / "stat").rpartition(")")
        fields = tail.split()
        try:
            if sep:
                rows[p.name] = [fields[19], int(fields[11]) + int(fields[12]),
                                max(0, int(fields[21])) * os.sysconf("SC_PAGE_SIZE"),
                                head.partition("(")[2]]
        except (IndexError, ValueError):
            continue
    return rows


def process_name(proc, pid, name):
    try:
        with (proc / pid / "cmdline").open("rb") as f:
            args = f.read(4096).decode("utf-8", "replace").split("\0")
    except OSError:
        args = []
    return f"{label(name, args)} #{pid}"


def gpu_processes(proc, device_id):
    usage = []
    seen = False
    for p in proc.iterdir():
        if not p.name.isdecimal():
            continue
        clients = {}
        try:
            for fd in (p / "fd").iterdir():
                try:
                    if not os.readlink(fd).startswith("/dev/dri/"):
                        continue
                except OSError:
                    continue
                data = dict(line.split(":", 1) for line in text(p / "fdinfo" / fd.name).splitlines()
                            if ":" in line)
                if data.get("drm-pdev", "").strip() != device_id:
                    continue
                key = data.get("drm-client-id", "").strip()
                resident = re.fullmatch(r"\s*(\d+)\s+KiB\s*", data.get("drm-resident-vram", ""))
                if key and resident:
                    seen = True
                    clients[key] = max(clients.get(key, 0), int(resident[1]))
        except OSError:
            continue
        kib = sum(clients.values())
        if kib >= 256 * 1024:
            usage.append((kib // 1024, p.name, text(p / "comm")))
    return seen, sorted(usage, reverse=True)[:3]


def spark(history, low=0, high=100):
    return "".join("·" if v is None else SPARK[min(7, max(0, int((v-low)*8 / (high-low))))]
                   for v in history)


def sample(proc=Path("/proc"), sys=Path("/sys"), previous=None):
    previous = previous or {}
    devices = sorted((sys / "class/drm").glob("card[0-9]*/device"))
    dev = next((p for p in devices if (p / "gpu_busy_percent").is_file()), None)
    used, total, gpu = (integer(dev / f) if dev else None for f in
                       ("mem_info_vram_used", "mem_info_vram_total", "gpu_busy_percent"))
    vram = 100 * used / total if used is not None and total else None
    hist = previous.get("hist", {})
    values = {"GPU": gpu, "VRAM": vram}
    temps = {}
    sensors = {}
    hwmon = {text(p / "name"): p for p in (sys / "class/hwmon").glob("hwmon*")}
    for title, chip in (("CPU", "k10temp"), ("GPU", "amdgpu"), ("SSD", "nvme")):
        p = hwmon.get(chip)
        temp = integer(p / "temp1_input") if p else None
        limit = integer(p / "temp1_crit") if p else None
        temps[title] = (temp, limit if limit and 0 < limit < 200000 else None)
        sensors[title] = clean(text(p / "temp1_label") or chip) if temp is not None else ""
        values[title + "temp"] = temp / 1000 if temp is not None else None
    hist = {k: [*hist.get(k, [])[-29:], v] for k, v in values.items()}
    perc = lambda v: f"{v:.0f}%" if v is not None else "N/A"
    out = [f"GPU {perc(gpu)} {spark(hist['GPU'][::-3][::-1])}   VRAM {perc(vram)} {spark(hist['VRAM'][::-3][::-1])}"]
    thermal = []
    for title, (temp, limit) in temps.items():
        state = "N/A" if temp is None else f"{temp/1000:.0f}°"
        if temp is not None and limit is None:
            state += "?"
        elif temp is not None and limit is not None and temp >= limit - 10000:
            state += " LIMIT" if temp >= limit else " HOT"
        graph = spark(hist[title + "temp"][::-6][::-1], 20, limit/1000 if limit and limit > 20000 else 100)
        thermal.append(f"{title} {state} {graph}")
    out.append("  ".join(thermal))
    shown, workloads = gpu_processes(proc, dev.resolve().name) if dev else (False, [])
    out.append("GPU ≥256 MiB: " + (" • ".join(f"{process_name(proc, p, n).rpartition(chr(32)+chr(35))[0][:12]} #{p} {v}M" for v,p,n in workloads)
                                  if workloads else ("none observed" if shown else "unavailable")))
    rows = process_table(proc)
    try:
        host_ticks = [int(v) for v in text(proc / "stat").splitlines()[0].split()[1:9]]
        ticks = sum(host_ticks)
        idle = host_ticks[3] + host_ticks[4]
    except (ValueError, IndexError):
        ticks = idle = None
    last = previous.get("cpu", {})
    prior_ticks = previous.get("ticks")
    dt = ticks - prior_ticks if ticks is not None and prior_ticks is not None else 0
    previous_idle = previous.get("idle")
    host_busy = (max(0., min(100., 100 * (1 - (idle-previous_idle)/dt)))
                 if dt > 0 and idle is not None and previous_idle is not None else None)
    mem = {}
    for line in text(proc / "meminfo").splitlines():
        pieces = line.split()
        if len(pieces) >= 2 and pieces[0] in {"MemTotal:", "MemAvailable:"} and pieces[1].isdigit():
            mem[pieces[0]] = int(pieces[1])
    ram = (100 * (1-mem["MemAvailable:"]/mem["MemTotal:"])
           if mem.get("MemTotal:") and "MemAvailable:" in mem else None)
    busy = []
    if dt > 0:
        for pid, (start, cpu, _, name) in rows.items():
            if pid in last and start == last[pid][0] and cpu > last[pid][1]:
                busy.append((100 * (cpu-last[pid][1])/dt, pid, name))
    top_cpu = sorted(busy, reverse=True)[:3]
    top_rss = sorted(((r[2], pid, r[3]) for pid, r in rows.items()), reverse=True)[:3]
    structured = [
        ("host", "" if host_busy is None else f"{host_busy:.1f}", "" if ram is None else f"{ram:.1f}"),
        ("meta", str(int(time.time())), str(len(rows)), str(len(hist["GPU"]))),
        ("load", "CPU", "" if host_busy is None else f"{host_busy:.1f}", "", ""),
        ("load", "RAM", "" if ram is None else f"{ram:.1f}",
         "" if ram is None else str((mem["MemTotal:"]-mem["MemAvailable:"])*1024),
         "" if ram is None else str(mem["MemTotal:"]*1024)),
        ("load", "GPU", "" if gpu is None else str(gpu), "", ""),
        ("load", "VRAM", "" if vram is None else f"{vram:.1f}",
         "" if used is None else str(used), "" if total is None else str(total)),
        ("gpu-status", "visible" if shown else "unavailable"),
        ("cpu-status", "visible" if dt else "sampling"),
    ]
    for key, (temp, limit) in temps.items():
        structured.append(("temp", key, "" if temp is None else f"{temp/1000:.1f}",
                           "" if limit is None else f"{limit/1000:.1f}", sensors[key]))
    hist.update({key: [*previous.get("hist", {}).get(key, [])[-29:], value]
                 for key, value in (("CPU", host_busy), ("RAM", ram))})
    for key, series in hist.items():
        structured.append(("history", key, *("-" if x is None else f"{x:.2f}" for x in series)))
    for key, group in (("VRAM", workloads), ("CPU", top_cpu), ("RSS", top_rss)):
        for value, pid, name in group:
            name = process_name(proc, pid, name).rsplit(" #", 1)[0]
            structured.append(("process", key, name, pid, f"{value:.1f}"))

    def brief(pid, name):
        name, _, suffix = process_name(proc, pid, name).rpartition(" #")
        return f"{name[:16]} #{suffix}"

    cpu_rows = [f"CPU {pct:.1f}% {brief(pid, name)}"
                for pct,pid,name in top_cpu[:2]]
    rss_rows = [f"RSS {rss/MIB:.0f}M {brief(pid, name)}"
                for rss,pid,name in top_rss[:2]]
    for i, rss in enumerate(rss_rows):
        out.append((cpu_rows[i] if i < len(cpu_rows) else "CPU sampling") + "  |  " + rss)
    return "\n".join(out), {"hist": hist, "ticks": ticks, "idle": idle,
                            "cpu": {pid: r[:2] for pid, r in rows.items()}, "display": structured}


def private(info, mode):
    return info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) == mode


def runtime_path(value):
    if not value or not os.path.isabs(value) or any(p in {".", ".."} for p in value.split("/")):
        return None
    return Path(value.rstrip("/") or "/")


def read_panel(value):
    """Read a bounded sample through the same validated runtime directory handle."""
    path = runtime_path(value)
    if path is None:
        return b""
    try:
        parent = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            if not private(os.fstat(parent), 0o700):
                return b""
            fd = os.open("stean-bazzite-performance.tsv", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                         dir_fd=parent)
            with os.fdopen(fd, "rb") as stream:
                info = os.fstat(stream.fileno())
                if not stat.S_ISREG(info.st_mode) or not private(info, 0o600):
                    return b""
                data = stream.read(16385)
                return data if len(data) <= 16384 else b""
        finally:
            os.close(parent)
    except OSError:
        return b""


def runtime_dir(value):
    """Use only the desktop's private, absolute XDG runtime directory."""
    path = runtime_path(value)
    if path is None:
        return None
    try:
        info = path.lstat()
    except OSError:
        return None
    if not stat.S_ISDIR(info.st_mode) or not private(info, 0o700):
        return None
    return path


if __name__ == "__main__":
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if sys.argv[1:] == ["--read-panel"]:
        sys.stdout.buffer.write(read_panel(runtime))
        sys.exit(0)
    directory = runtime_dir(runtime)
    if directory is None:
        sys.exit(0)  # No rendered output or fallback cache without the desktop runtime.
    cache = directory / "stean-bazzite-conky-v1.json"
    try:
        previous = json.loads(cache.read_text()) if time.time() - cache.stat().st_mtime < 30 else {}
    except (OSError, ValueError):
        previous = {}
    output, state = sample(previous=previous)
    with tempfile.NamedTemporaryFile(dir=directory, mode="w", delete=False) as f:
        json.dump(state, f)
    os.replace(f.name, cache)
    if "--panel" in sys.argv[1:]:
        with tempfile.NamedTemporaryFile(dir=directory, mode="w", delete=False) as f:
            for row in state["display"]:
                print(*row, sep="\t", file=f)
        os.replace(f.name, directory / "stean-bazzite-performance.tsv")
    else:
        print(output)
