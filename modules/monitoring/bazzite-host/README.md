# Physical Bazzite Conky

The existing Bazzite host dashboard gains two views in one Conky window.
System preserves the previously displayed readings and shortens its graph
height and font enough to fit the Deck. GPU & processes shows five-minute
host CPU/RAM, AMD GPU/VRAM and CPU/GPU/SSD histories, host CPU share, RSS and per-process
resident VRAM of at least 256 MiB. Critical-temperature limits come only
from the kernel (missing limits are explicitly unavailable), beside each actual sensor name. DRM client memory is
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

The Performance view draws vector charts from the real sample stream rather
than relying on a terminal font's block glyphs. Stale samples stop driving
the cards. Top three processes appear separately by resident GPU memory,
CPU share of the complete host, and RSS.

Run Acceptance checks the exact current checkout, free host/guest memory,
disk, existing fixture ownership, and deployment lock. The local confirmation
summarizes workload effects. It invokes only the existing Bazzite `make verify`
gate, never an image refresh, with the original launch receipt controls still
in force. A run writes a protected log and status under the Deck state
directory; the dashboard shows the run directory's name.

The System view keeps the original storage, workload, battery, network,
and sensor detail. Its CPU and RAM meters share a row; four small load
histories, current thermal limit labels and a PID for each busy process fit
above the unchanged footer. For an existing integrated installation, use
`install.py --system-only --check`, then `install.py --system-only` and
restart only `conky-monitor.service`. This path does not replace the
Performance renderer or touch the left panel or guests.

The shared host action strip shows boxed keys. Only an active, reviewed
observer paired with a native Shell endpoint that offers the toggle may label
Quick Access + Steam as show/hide. The published dashboard does not install
that optional binding. Otherwise it is visibly unavailable. Quick Access + R1
continues to document the existing display shortcut; the legend sends no input.

Both tabs also show plain L1/R1 for local workspace movement and the
[Strix rear-button matrix](../../../README.md#steam-deck-host-shortcuts).
The two Strix rows show the LAN port of the [Deck Live dashboard](../../desktop/deck-live/README.md).
The legend has no click targets. When upgrading an integrated dashboard, keep `controls.lua`,
`performance.lua`, `metrics.py` and the matching Deck observer together.
The bundle check verifies the observer fingerprint in the sampler.
