"""Do not send a registered Kali installation through Bazzite image factories."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules/hypervisor"))
from guest import PROFILE, STATE
from installation import settings

if settings.get("mount") or PROFILE.get("host", {}).get("runtime") == "persistent":
    sys.exit(
        "This installation retains its guests. Use make refresh or the controller's make target."
    )
if "ID=bazzite" not in Path("/etc/os-release").read_text().splitlines():
    sys.exit("Image bootstrap requires a Bazzite host")
if (STATE / "acceptance.json").exists():
    sys.exit(
        "Accepted installation. Use the controller to refresh it without rebuilding."
    )
if sys.argv[1:] == ["--empty"]:
    from portable import mode

    mode(STATE, Path(__file__).resolve().parents[1], PROFILE)
    from images import Images

    # Verify all external inputs before launching a networked factory.
    Images(STATE, PROFILE, build=True).describe()
