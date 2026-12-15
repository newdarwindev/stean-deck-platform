"""Do not send a registered Kali installation through Bazzite image factories."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules/hypervisor"))
from guest import PROFILE
from installation import settings

if settings.get("mount") or PROFILE.get("host", {}).get("runtime") == "persistent":
    sys.exit(
        "This installation retains its guests. Use make refresh or the controller's make target."
    )
if "ID=bazzite" not in Path("/etc/os-release").read_text().splitlines():
    sys.exit("Image bootstrap requires a Bazzite host")
