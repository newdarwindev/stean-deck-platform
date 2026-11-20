"""Bazzite acceptance gate. Run on the hypervisor after all roles converge."""
from datetime import datetime,timezone
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"modules/hypervisor"))
from guest import PROFILE,STATE,ssh

def guest(name,command):
    return ssh(PROFILE["roles"][name]["ssh"],"set -eu\n"+command,stdout=subprocess.PIPE,timeout=60).stdout.decode().strip()

def verify_host():
    if 'ID=bazzite' not in Path('/etc/os-release').read_text().splitlines():
        raise ValueError('Bazzite runtime is required')
    for name in PROFILE["roles"]:
        unit='sdp-'+name
        pid=int(subprocess.check_output(['systemctl','--user','show',unit,'-p','MainPID','--value']))
        args=Path(f'/proc/{pid}/cmdline').read_bytes().decode().split('\0')
        nets=[args[i+1] for i,arg in enumerate(args) if arg=='-netdev']
        if len(nets)!=2 or not any(s.startswith('stream,') and str(STATE/'l2.sock') in s for s in nets):
            raise ValueError(unit+' missing private Ethernet connection')
        if not any(s.startswith('user,') and 'restrict=on' in s and 'hostfwd=tcp:127.0.0.1:' in s for s in nets):
            raise ValueError(unit+' management NIC differs')
    if not (STATE/'viewer/display.sock').is_socket():
        raise ValueError('Viewer console missing')


ISOLATION="""python3 - <<'CHECK'
import socket
for address in [('1.1.1.1',443),('2606:4700:4700::1111',443),('10.0.2.2',22)]:
    try: sock=socket.create_connection(address,1.5)
    except OSError: continue
    sock.close()
    raise SystemExit('Unexpected connection '+str(address))
CHECK
"""

def verify():
    verify_host()
    results={}
    for name in PROFILE["roles"]:
        guest(name,ISOLATION)
        results[name]=guest(name,"hostname; ip -o -4 addr show dev lab0 | awk '{print $4}'").splitlines()
    guest("viewer","ssh -o BatchMode=yes rdp-left 'test $(hostname) = left'; ssh -o BatchMode=yes rdp-right 'test $(hostname) = right'")
    viewer=guest("viewer","export DISPLAY=:0; wmctrl -lGx")
    for title in ["SSH Workbench","Left RDP","Right RDP"]:
        if title.lower() not in viewer.lower():raise ValueError("Missing viewer frame "+title)
    panes=guest("viewer","tmux list-panes -t '=remote-ssh' -F '#{pane_dead}'").splitlines()
    if panes!=['0','0']:raise ValueError('Two live SSH panes required')
    deployments=["langfuse-web","langfuse-worker","homarr-workload","codex-otel-collector","langfuse-redis",
                 "langfuse-s3-all-in-one","tokscale-hub","tokscale-gateway","private-app-gateway"]
    for dep in deployments:
        guest("left",f"sudo kubectl -n stean rollout status deployment/{dep} --timeout=30s")
    for role in ["left","right"]:
        guest(role,"sudo kubectl wait --for=condition=Ready node/$(hostname) --timeout=20s; systemctl is-active xrdp")
    for svc in ["sdp-slot@0","sdp-slot@2"]:
        guest("right",f"systemctl is-active {svc}; sudo journalctl -u {svc} -b --no-pager -o cat | grep -q STEAN_JOB_PASS")
    guest("left","curl -fsS --max-time 8 https://localhost:8443/api/public/ready >/dev/null; curl -fsS --max-time 8 https://localhost:8444/api/health/ready >/dev/null; curl -fsS --max-time 8 https://localhost:8445/healthz >/dev/null")
    guest("left","sudo -Hu operator python3 /opt/stean/modules/monitoring/left/probe.py")
    guest("left","sudo -u operator pgrep -f 'observations.py' >/dev/null; sudo -u operator pgrep -f 'kiosk.pass|/v:kiosk' >/dev/null")
    guest("right","sudo -Hu operator tmux list-windows -t observe | grep -q Storage")
    guest("kiosk","sudo -u operator pgrep xfce4-session >/dev/null")
    return {"testedAt":datetime.now(timezone.utc).isoformat(),"guests":results,
            "viewerFrames":viewer.splitlines(),"readyDeployments":deployments}

if __name__=="__main__":
    report=verify()
    path=STATE/'acceptance.json'
    tmp=path.with_suffix('.new')
    tmp.write_text(json.dumps(report,indent=2)+'\n')
    os.replace(tmp,path)
    print("Bazzite deployment passed ·",path)
