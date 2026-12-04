"""Read-only inventory of the desktop host's virtual machines and containers."""

import json
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from conky_style import badge, literal, tint

VM_PROCESS = re.compile(r"qemu-system.+|qemu-kvm|VirtualBoxVM|VBoxHeadless|vmware-vmx|firecracker|cloud-hyperviso|crosvm")


def query(*command):
    try:
        return subprocess.check_output(
            command, text=True, encoding="utf-8", errors="replace",
            stderr=subprocess.DEVNULL, timeout=3,
        ).splitlines()
    except (OSError, subprocess.SubprocessError):
        return None


def guest_name(pid, process):
    try:
        args = Path(f"/proc/{pid}/cmdline").read_bytes().decode(errors="replace").split("\0")
    except OSError:
        return process
    for flag in ("-name", "--comment"):
        if flag in args[:-1]:
            name = args[args.index(flag) + 1].split(",", 1)[0].removeprefix("guest=")
            if name:
                return " ".join(name.split())[:44]
    return process


def virtual_machines():
    processes = query("/usr/bin/ps", "-eo", "pid=,stat=,rss=,comm=")
    if processes is None:
        return [badge("VM inventory unavailable", "warning")]
    guests = []
    for line in processes:
        pid, state, rss, process = line.split(maxsplit=3)
        if state[0] in "ZX" or not VM_PROCESS.fullmatch(process):
            continue
        stopped = state[0] in "Tt"
        name = badge(guest_name(pid, process), "muted" if stopped else "info")
        usage = tint(f"PID {pid} · {int(rss) / 1024:,.0f} MiB RSS", "muted")
        status = f" · {badge('stopped', 'warning')}" if stopped else ""
        guests.append(f"  {name} · {usage}{status}")
    return [badge(f"VM instances  {len(guests)}", "info" if guests else "muted", "▣"), *guests]


def names_preview(names):
    preview = ", ".join(names[:3])
    suffix = f" +{len(names) - 3} more" if len(names) > 3 else ""
    limit = 55 - len(suffix)
    return (preview[:limit - 1] + "…" if len(preview) > limit else preview) + suffix


def pod_summary(lines):
    try:
        pods = json.loads("\n".join(lines))["items"]
        affected = []
        system = 0
        names = []
        total = 0
        for pod in pods:
            meta, status = pod["metadata"], pod.get("status", {})
            if meta.get("deletionTimestamp") or status.get("phase") in ("Failed", "Succeeded"):
                continue
            total += 1
            if meta["namespace"] == "kube-system":
                system += 1
            else:
                names.append(meta["name"])
            if not any(c["type"] == "Ready" and c["status"] == "True"
                       for c in status.get("conditions", [])):
                affected.append((meta["namespace"], meta["name"]))
    except (ValueError, KeyError, TypeError):
        return badge("Kubernetes unavailable", "warning"), None

    if not total:
        return badge("K8s 0 pods", "muted", "✦"), None
    label = f"K8s {total - len(affected)}/{total} ready · {system} system"
    if not affected:
        return badge(label, "good", "✦"), names_preview(names)
    namespace, name = min(affected, key=lambda p: (p[0] == "kube-system", p))
    suffix = f" +{len(affected) - 1} more" if len(affected) > 1 else ""
    preview = f"{namespace}/{name}"
    limit = 55 - len(suffix)
    if len(preview) > limit:
        preview = preview[:limit - 1] + "…"
    return badge(label, "warning", "✦"), "unready: " + preview + suffix


def container_summary():
    with ThreadPoolExecutor(max_workers=3) as pool:
        docker = pool.submit(query, "/usr/bin/docker", "--host", "unix:///var/run/docker.sock",
                             "ps", "--format", "{{.Names}}")
        kube = pool.submit(query, "kubectl", "--context=local",
                           "--request-timeout=2s", "get", "pods", "--all-namespaces",
                           "-o", "json")
        podman = pool.submit(query, "podman", "ps", "--format", "{{.Names}}")
        containers, pods = docker.result(), kube.result()

    rootless = podman.result()
    print("Podman unavailable" if rootless is None else f"Podman {len(rootless)} · {literal(names_preview(rootless))}")
    if containers is None:
        docker_status = badge("Docker unavailable", "warning")
    else:
        docker_status = badge(f"Docker running  {len(containers)}", "info" if containers else "muted", "▣")
    pod_status, affected = pod_summary(pods)
    print(f"{docker_status}   │   {pod_status}")
    if containers:
        print(f"  {tint('Containers', 'accent')} · {literal(names_preview(containers))}")
    if affected:
        print(f"  {tint('Pod preview', 'accent')} · {literal(affected)}")


if __name__ == "__main__":
    print(*virtual_machines(), sep="\n")
    container_summary()
