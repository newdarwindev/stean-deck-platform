"""Load local media through SSH, then reconcile the two independent K3s nodes."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"hypervisor"))
from guest import ROOT, PROFILE, STATE, ssh

MEDIA=json.loads((ROOT/"platform/k3s-media.json").read_text())
CACHE=STATE/"cache"


def transfer(role,source,target):
    with source.open("rb") as stream:
        ssh(PROFILE["roles"][role]["ssh"],"sudo sh -ec 'umask 077; cat > "+target+".new && mv "+target+".new "+target+"'",stdin=stream)


def init(role):
    port=PROFILE["roles"][role]["ssh"]
    for name,dest in [("k3s","/usr/local/bin/k3s"),("k3s-airgap-images-amd64.tar.zst","/var/lib/rancher/k3s/agent/images/airgap.tar.zst")]:
        digest=MEDIA[name]["sha256"]
        ssh(port,"sudo mkdir -p "+str(Path(dest).parent))
        check=ssh(port,"sudo sha256sum "+dest+" 2>/dev/null || true",stdout=subprocess.PIPE).stdout.decode()
        if check.split(" ")[0]!=digest:
            transfer(role,CACHE/digest,dest)
            ssh(port,"echo '"+digest+"  "+dest+"' | sudo sha256sum -c -")
    ssh(port,"sudo chmod 755 /usr/local/bin/k3s; sudo bash /opt/stean/modules/workloads/node.sh "+role)


def load_images(available=False):
    port=PROFILE["roles"]["left"]["ssh"]
    names=[*json.loads((ROOT/"modules/workloads/images.json").read_text()),
           *json.loads((ROOT/"modules/workloads/operators.json").read_text()),"tokscale-hub"]
    present=set(ssh(port,"sudo k3s ctr images ls -q",stdout=subprocess.PIPE).stdout.decode().splitlines())
    for name in names:
        tag=f"localhost/stean/{name}:locked"
        if available and not (CACHE/(name+".tar")).is_file():
            continue
        if tag in present:
            continue
        print(f"Import {name}",flush=True)
        with (CACHE/(name+".tar")).open("rb") as stream:
            ssh(port,"sudo k3s ctr images import - >/dev/null",stdin=stream)
        ssh(port,"sudo k3s ctr images ls -q | grep -Fx "+tag)


def apply():
    role="left"
    port=PROFILE["roles"][role]["ssh"]
    manifests=STATE/"manifests"
    for name in ["cert-manager","clickhouse-operator","homarr","langfuse","addons"]:
        transfer(role,manifests/(name+".json"),"/var/lib/stean/"+name+".json")
    ssh(port,"sudo bash /opt/stean/modules/workloads/apply.sh")
    ssh(port,"sudo python3 /opt/stean/modules/workloads/seed.py")
    ssh(port,"sudo python3 /opt/stean/modules/workloads/homarr.py")


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("action",choices=["right","left","images","available","apply"])
    action=parser.parse_args().action
    if action in {"images","available"}:load_images(action=="available")
    elif action=="apply":apply()
    else:init(action)
