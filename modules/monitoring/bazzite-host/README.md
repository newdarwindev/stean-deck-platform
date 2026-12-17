# Physical Bazzite Conky companion

The companion uses the left side of the Deck desktop, next to the original
right-hand Conky. It leaves every existing metric and the original service
untouched. It does not alter the Conky in the Stean Deck guests.

AMD GPU/VRAM samples come from sysfs. The last 30 ten-second readings form
the five-minute histories. CPU/GPU/SSD use critical limits from the kernel,
not guesses (`?` means unavailable). GPU process resident VRAM uses DRM
fdinfo, deduplicated per client within a process; shared buffers may appear
in multiple processes. Missing readings are not shown as zero.

From a verified copy of this directory on physical Bazzite, run
`python3 install.py --check`, then `python3 install.py`.
Run `systemctl --user daemon-reload` and
`systemctl --user enable --now stean-bazzite-conky.service` from a
running graphical session already configured for the original Conky.
To roll back a first install, run
`systemctl --user disable --now stean-bazzite-conky.service`.
For an update, restore only the prior companion files and unit from the
backup printed by the installer, reload the user daemon, and restart that
companion service.

Launch uses the established accepted-profile launcher on the target.
Relaunch requires confirmation, runs the gate before stopping the frontend,
and reopens only the workstation window. Neither shortcut bypasses the
fingerprint, acceptance receipt or protected local display socket.
