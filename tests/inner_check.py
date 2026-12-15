"""Run the inner desktop probes from the Bazzite release gate."""

import json
from pathlib import Path
import shlex

PROBE = Path(__file__).with_name("guest_desktop.py")


def desktop(guest):
    def run(role, mode, *args):
        display = guest(
            role,
            """
for session in $(loginctl list-sessions --no-legend | awk '$3 == "operator" {print $1}'); do
    if test "$(loginctl show-session "$session" -p Service --value)" = xrdp-sesman &&
       test "$(loginctl show-session "$session" -p State --value)" = active; then
        loginctl show-session "$session" -p Display --value
        break
    fi
done
""",
        )
        assert display.startswith(":"), "Missing active operator RDP session"
        prefix = (
            f"sudo -Hu operator env DISPLAY={shlex.quote(display)} "
            "XDG_RUNTIME_DIR=/run/user/$(id -u operator) python3 - "
        )
        return json.loads(
            guest(role, prefix + shlex.join((mode, *args)), PROBE.read_bytes())
        )

    frames = {role: run(role, "frames", role) for role in ("left", "right")}
    before = run("left", "monitor", "LIVE")
    forward = "stean-langfuse-native-tls"
    try:
        guest("left", "sudo systemctl stop " + forward)
        stale = run("left", "monitor", "STALE")
        assert stale["environment"] == before["environment"]
        assert stale["rows"] == before["rows"]
        assert stale["sample"]
    finally:
        guest("left", "sudo systemctl start " + forward)
    live = run("left", "monitor", "LIVE")
    assert live["sample"] != stale["sample"]
    interaction = run("left", "interaction")
    return {
        "frames": frames,
        "interaction": interaction,
        "stale": stale,
        "recovered": live,
        "browsers": run("left", "browsers"),
        "observerPaneRecovered": run("right", "recover"),
    }
