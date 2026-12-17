# Physical Bazzite Conky telemetry

An optional update for the existing right-hand Bazzite host Conky, not a
bare-Deck installer. The System tab retains existing storage, workload,
battery, network and sensor readings; CPU/RAM meters share a row and compact
histories show CPU, RAM, GPU and VRAM. GPU & Processes shows five-minute load
and thermal histories plus separate CPU share, RSS and resident VRAM process
lists. The VRAM list starts at 256 MiB; shared buffers may appear against more
than one process. Missing telemetry or kernel temperature limits are shown
as unavailable, not as zero. Process labels display sanitized identities, not
full arguments. Click a tab to switch views.

No Launch, Relaunch or Acceptance controls, guest modifications, system
service changes or new access rules are installed. This does not replace the
left controls or accept a new Deck runtime checkout.

## Preflight and rollback

From the reviewed source, run `python3 install.py --check` as the existing
desktop user. The installer expects the original Deck layout and its existing
`~/.config/conky/storage.lua` and `metrics.py` collectors. An unrecognized
layout (including an existing different Lua hook) is not changed. In
particular, do not run this installer over the existing experimental
integrated dashboard to downgrade it.

After approval, `python3 install.py` records the original configuration
and prior telemetry assets in a private backup directory and prints its
path. Restart only the existing user Conky service when appropriate; the
installer does not restart it or create a new autostart entry. To undo the
change, restore the backup's `conky.conf` and the saved files in
`stean-bazzite-host/` if present, then restart only that same
Conky instance. An unused new telemetry directory can be retained after
rollback; the original configuration does not reference it.

The overlay is not a substitute for release acceptance. Applying it to
the desktop alone does not update the runtime checkout or receipt; changing
the runtime source requires requalification as usual.
