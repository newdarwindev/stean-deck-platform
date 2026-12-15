#!/bin/bash
set -euo pipefail
base=/opt/stean/modules/monitoring/system
case "$1" in
left)
    systemctl is-active --quiet stean-storage-watch.service stean-smart.timer stean-health-report.timer
    test "$(findmnt -n --mountpoint /var/lib/rancher/k3s/storage -o SOURCE)" = /dev/mapper/stean_claims-storage
    test -f /var/lib/rancher/k3s/storage/.stean-volume-v1
    test "$(stat -c '%a:%U:%G' /run/stean-health/report.json)" = 640:root:operator
    runuser -u operator -- test -r /run/stean-health/report.json
    runuser -u nobody -- test ! -r /run/stean-health/report.json
    work=$(mktemp -d /var/lib/stean-health/qualification.XXXXXX)
    vg=stean_test_${work##*.}
    loop=
    clean() {
        if mountpoint -q "$work/fs"; then umount "$work/fs"; fi
        if [[ -n "$loop" ]]; then
            if vgs --devices "$loop" "$vg" >/dev/null 2>&1; then
                vgremove --devices "$loop" -ff -y "$vg" >/dev/null
            fi
            losetup -d "$loop"
        fi
        rm -rf "$work"
    }
    trap clean EXIT
    mkdir "$work/fs"
    truncate -s 384M "$work/pv"
    loop=$(losetup --find --show "$work/pv")
    pvcreate --devices "$loop" -y "$loop" >/dev/null
    vgcreate --devices "$loop" "$vg" "$loop" >/dev/null
    lvcreate --devices "$loop" -L 256M --poolmetadatasize 8M --thinpool data "$vg" >/dev/null
    lvcreate --devices "$loop" -V 480M -T "$vg/data" -n sample >/dev/null
    dev=/dev/"$vg"/sample
    mkfs.ext4 -q -m 0 -E nodiscard,lazy_itable_init=0,lazy_journal_init=0 "$dev"
    mount "$dev" "$work/fs"
    PYTHONPATH="$base" python3 - "$work" "$vg" "$loop" <<'PY'
import json
from pathlib import Path
import subprocess
import sys
from datetime import datetime, timezone

from storage import sample, volume_free

p = Path(sys.argv[1])
fs, receipt = p / "fs", p / "storage.json"
vg, disk = sys.argv[2:]
start = volume_free(fs)
free = start["thinPoolFreeBytes"]
assert free is not None and start["filesystemFreeBytes"] > free == start["availableBytes"], start
mib = 1024**2
warning, urgent = free - 8 * mib, free - 25 * mib
state = sample(fs, receipt, warning, urgent, 0)
assert not state["warning"]["active"] and not state["urgent"]["active"]
def allocate(name, count):
    subprocess.run(("lvcreate", "--devices", disk, "-V", "64M", "-T", f"{vg}/data",
                    "-n", name), check=True, stdout=subprocess.DEVNULL)
    subprocess.run(("dd", "if=/dev/urandom", f"of=/dev/{vg}/{name}", "bs=1M",
                    f"count={count}", "conv=fsync", "status=none"), check=True)
allocate("first", 14)
state = sample(fs, receipt, warning, urgent, 5)
assert state["warning"]["active"] and not state["urgent"]["active"], state
allocate("second", 24)
state = sample(fs, receipt, warning, urgent, 10)
assert state["warning"]["active"] and state["urgent"]["active"], state
pressed = state["volume"]["thinPoolFreeBytes"]
subprocess.run((
    sys.executable, "-c",
    "from pathlib import Path; import sys; from storage import sample; "
    "sample(Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]), 11)",
    str(fs), str(receipt), str(warning), str(urgent),
), check=True)
retained = json.loads(receipt.read_bytes())
assert retained["warning"]["active"] and retained["urgent"]["active"]

subprocess.run(("lvremove", "--devices", disk, "-y", f"{vg}/first", f"{vg}/second"),
               check=True, stdout=subprocess.DEVNULL)
restored = volume_free(fs)
assert restored["availableBytes"] > warning, restored
for now in range(15, 315, 5):
    state = sample(fs, receipt, warning, urgent, now)
    assert state["warning"]["active"] and state["urgent"]["active"], state
    assert state["volume"]["availableBytes"] > warning, state
state = sample(fs, receipt, warning, urgent, 315)
assert not state["warning"]["active"] and not state["urgent"]["active"], state
report = json.loads(Path("/run/stean-health/report.json").read_bytes())
assert (datetime.now(timezone.utc) - datetime.fromisoformat(report["generatedAt"])).total_seconds() < 160
assert report["cluster"]["nodes"][0]["ready"]
live = report["storage"]["volume"]
assert live["thinPoolFreeBytes"] is not None and live["backingFilesystemFreeBytes"] is not None, live
assert live["availableBytes"] == min(live[key] for key in (
    "filesystemFreeBytes", "thinPoolFreeBytes", "backingFilesystemFreeBytes"
))
claims = report["cluster"]["claims"]
assert claims and all(item["phase"] == "Bound" for item in claims)
assert any(isinstance(item["measuredUsedBytes"], int) and item["measuredUsedBytes"] > 0
           for item in claims), claims
assert all(set(row) == {"name", "phase", "ready"}
           for section in ("nodes", "pods", "controllers")
           for row in report["cluster"][section])
devices = report["smart"]["devices"]
assert devices and not report["smart"]["stale"]
assert all(set(row) == {"device", "temperatureC", "healthPassed", "status"} for row in devices)
print(json.dumps({"poolInitialFreeBytes": free, "poolLowFreeBytes": pressed,
                  "rearmSeconds": 300, "claims": len(claims), "smart": devices,
                  "liveStorage": report["storage"]["volume"],
                  "reportGeneratedAt": report["generatedAt"]}))
PY
    ;;
right)
    systemctl is-active --quiet stean-log-archive.service stean-containerd-archive.service
    test "$(stat -c '%a:%U:%G' /var/log/stean-archive)" = 700:root:root
    live=$(find /var/log/stean-archive -mindepth 2 -name '*.log' -type f -size +0c | wc -l)
    test "$live" -gt 0
    daemon=$(find /var/lib/rancher/k3s/agent/stean-log-archive -mindepth 2 -name '*.log' -type f -size +0c | wc -l)
    test "$daemon" -gt 0
    work=$(mktemp -d /var/log/stean-archive-qualification.XXXXXX)
    trap 'rm -rf "$work"' EXIT
    src="$work/source/pod/container/0.log"
    mkdir -p "$(dirname "$src")" "$work/archive"
    sample() { python3 "$base/archive.py" --source "$work/source" --destination "$work/archive" --once; }
    printf 'first generation\n' > "$src"
    sample
    mv "$src" "$src.1"
    printf 'renamed inode tail\n' >> "$src.1"
    rm "$src.1"
    printf 'next generation\n' > "$src"
    sample
    printf 'after copytruncate writes a longer record\n' > "$src"
    sample
    sample
    PYTHONPATH="$base" python3 - "$work" "$live" "$daemon" <<'PY'
from pathlib import Path
import json
import sys
files = sorted((Path(sys.argv[1]) / "archive").glob("*/*.log"))
assert [file.read_text() for file in files] == [
    "first generation\nrenamed inode tail\n", "next generation\n",
    "after copytruncate writes a longer record\n",
]
print(json.dumps({"livePodLogGenerations": int(sys.argv[2]),
                  "liveContainerdLogGenerations": int(sys.argv[3]),
                  "qualifiedGenerations": len(files)}))
PY
    ;;
*) exit 2 ;;
esac
