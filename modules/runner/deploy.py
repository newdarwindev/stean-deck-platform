"""Install the staged tools and boot the nested guest fixtures."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"hypervisor"))
from guest import STATE, PROFILE, ssh

def configure():
    for role in ["right","left"]:
        port=PROFILE["roles"][role]["ssh"]
        with (STATE/"cache/kali-tools.tar").open("rb") as stream:
            ssh(port,"sudo mkdir -p /var/lib/stean/debs && sudo tar xf - -C /var/lib/stean/debs",stdin=stream)
        ssh(port,"sudo bash -ec 'cd /var/lib/stean/debs; export DEBIAN_FRONTEND=noninteractive; dpkg --auto-deconfigure --unpack ./*.deb; dpkg --configure -a'")
        if role=="right":
            ssh(port,"sudo bash /opt/stean/modules/runner/install.sh")

if __name__=="__main__":configure()
