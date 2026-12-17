# Physical Bazzite Conky

The existing Bazzite host dashboard gains two views in one Conky window.
System preserves the previously displayed readings and shortens its graph
height and font enough to fit the Deck. GPU & processes shows five-minute
AMD GPU/VRAM and CPU/GPU/SSD histories, host CPU share, RSS and per-process
resident VRAM of at least 256 MiB. Critical-temperature limits come only
from the kernel (`?` indicates unavailable). DRM client memory is
deduplicated within a process; shared buffers may appear in multiple
processes. This does not treat guest metrics as host hardware readings.

Launch and Relaunch are present in both views and report progress or
the specific preflight blocker on the dashboard. Relaunch runs the gate
before interrupting even the workstation window and confirms before
reopening it. Neither action can bypass the accepted source, archived
receipt, profile, or protected local display socket. This does not
configure or restart the Stean Deck guests.

Install on physical Bazzite from the reviewed source:

1. Run `python3 install.py --check`, then `python3 install.py`.
2. If the earlier experimental companion service is present, run
   `systemctl --user disable --now stean-bazzite-conky.service`.
3. Run `systemctl --user restart conky-monitor.service` in the existing
   graphical session. The original dashboard service remains the owner.

Rollback: restore `conky.conf` (and the prior `stean-bazzite-host/` if
needed) from the installer’s printed backup, then restart only
`conky-monitor.service`. The earlier companion is not needed for rollback
to the original pre-experiment dashboard.
