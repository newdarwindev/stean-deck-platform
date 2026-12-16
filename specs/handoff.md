# Operating handoff

## Persistent Strix deployment

The active branch on Strix is `kali-persistent-deployment`. Publish the same tested history to `main`. Follow the [Strix runbook](strix.md) from the Mac. Run `make launch` with the Strix environment for normal operation. When refreshing, compare the release receipt with both source fingerprints. The user manager owns the installed workstation. Do not reinitialize enrolled disks or clusters or change the Lima installation. The portable profile uses a separate controller edition and installation.

The remaining sections document the original Bazzite reference and its historical backlog. Treat its dated receipts separately from the live Strix checks.

## Start from a clean checkout

| Location | Requirement |
|---|---|
| Controller | Python 3.11+, PyYAML, Helm, Git, rsync and an SSH-configured Bazzite target with a trusted host key |
| Bazzite | x86-64, readable/writable KVM device, QEMU, Podman, skopeo, xorriso, curl, OpenSSH, make, Python and an active user systemd manager |
| Source | `profiles/bazzite.json` defines the four roles. `platform/*.json` and the workload chart/image locks identify the inputs. |
| State | Bazzite checkout is `~/.local/src/stean-deck-platform`. Default state is `~/.local/state/stean-deck-platform`. Keep these separate. |

Run from the controller repository root.

```bash
make test
TARGET_HOST=bazzite make target
python3 platform/fingerprint.py
ssh bazzite 'cd ~/.local/src/stean-deck-platform && python3 platform/fingerprint.py && make verify'
ssh bazzite 'cat ~/.local/state/stean-deck-platform/acceptance.json'
```

Compare both fingerprints and the receipt's `sourceSHA256`. Check that its UTC timestamp is from this run. A failed verification exits nonzero and leaves the previous successful receipt intact. Retain the installation state when repeating a deployment to exercise existing volumes and identities.

## Find the first failing stage

| Stage | Inspect on Bazzite, from the checkout | Required observation |
|---|---|---|
| Preflight and factories | `make preflight`, `systemctl --user list-units 'sdp-factory*'` | KVM and staged media available. Networked factories exit after sealing media. |
| Machines | `systemctl --user status sdp-switch sdp-viewer sdp-left sdp-right sdp-kiosk` | One private switch and four live VM units. The viewer display opens over its Unix socket. |
| Cluster and storage | `platform/guest.py left sudo kubectl get nodes,pvc -A` and repeat for right | Two independent control planes and bound application claims. |
| Applications | `platform/guest.py left sudo kubectl -n stean get deploy,sts,pods` | Nine deployments, four stateful sets and native HTTPS content. Inspect the affected pod or controller. |
| Traces | Run the left `probe.py` as operator. Use `make simulate-codex` for an explicit end-to-end run. | Both guests have persisted CLI turns with linked token-bearing generations. The old sample timers stay off. |
| Nested job dispatcher | `platform/guest.py right sudo journalctl -b -u stean-runner` and `platform/guest.py right sudo -Hu operator python3 /opt/stean/modules/runner/view.py` | The monitor reports the current reservation or latest completed job. The verification runs real checksum, failure and cancellation jobs. Docker, rootless Podman and K3s each have a live sample. |
| Viewer | `platform/guest.py viewer env DISPLAY=:0 wmctrl -lGx` | Left and right RDP plus the workbench. Check the inner guest windows and actual SSH children. |
| Release | `make verify` on Bazzite | A fresh receipt for the source being released. Publish reviewed source and gallery images only. |

Use `make machines`, `make clusters`, `make workloads` or `make desktops` to replay the owning stage. Machine and desktop reconciliation can reconnect the graphical sessions. The `platform/guest.py ROLE COMMAND ...` helper routes commands over the host-local management forward. Keep private keys, cookies, application passwords and authorization headers out of logs and commits.

## Current reference qualification

The November 21 Bazzite receipts cover the telemetry routes, the Lima viewer's 1920×1200 outer frames, and live runner dispatch and attribution. Use the project IDs, source pod identities and trace IDs in the earlier [reference qualification](deployment.md#lima-reference-qualification-on-bazzite). On Bazzite, run `python3 tests/runner_reboot.py` from the checkout to exercise recovery with a job pending. The [storage qualification](deployment.md#storage-and-guest-health-qualification-on-bazzite) covers the migrated claims volume, guest health report, pressure latches and both archive sources. The [inner RDP qualification](deployment.md#inner-rdp-qualification-on-bazzite) covers target window placement, live observation recovery, native browser panes and terminal recovery. The [device usage qualification](deployment.md#device-usage-qualification-on-bazzite) covers independent submissions, the protected native profile and offline reports. The Kali guests use a stock kernel with virtio GPU for the local graphical seats. The release gate checks the LightDM sessions and native panel layouts. It also runs two real Codex turns in each guest against a private mock Responses endpoint, verifies the official Langfuse plugin observations, and compares per-device model-token increases. The [fresh installation qualification](deployment.md#fresh-installation-qualification-on-bazzite) verifies independent credentials and restores the original workstation after testing.

Run these checks from the Bazzite checkout to inspect existing observations and the usage timer.

```bash
platform/guest.py left sudo -Hu operator python3 /opt/stean/modules/monitoring/left/probe.py
platform/guest.py right sudo -Hu operator python3 /opt/stean/modules/monitoring/sessions.py
platform/guest.py left sudo systemctl status stean-usage.timer
```

## Qualification backlog for the full reference workstation

The standard runtime receipt covers the compact Bazzite deployment. Track the additional behaviors below independently. A missing case remains open until someone observes its specified result on a deployment.

| Sequence | Implement or qualify | Extend the gate with |
|---|---|---|
| 1 | Split project creation and collector routing in `modules/workloads` and `modules/telemetry`. Retain native and diagnostic filters and future-only ingestion. | Distinct project IDs/credentials, negative cross-project reads, unknown scope handling, private-field removal and persistent replay after a controlled exporter outage. |
| 2 | Develop the job dispatcher, overlay lifecycle, slot proxy and synthetic repository inventory under `modules/runner`. Keep the default host memory budget in the profile. | Exact reservation-to-job linkage, success/failure/cancel paths, idle slot and unknown attribution, host/LAN canaries, and sustained recovery after reboot. |
| 3 | Implement thin-pool monitoring, SMART history, log archive generations and filtered JSON health reports within the guest boundary. | Threshold crossings and recovery timers on a disposable test volume, rotation/truncation and privacy/permission checks. |
| 4 | Finish desktop fidelity for both RDP and console profiles. Add diagnostic browser supervision, the historical board embed, device-level usage presentation, and the monitor's derived columns. | Real dashboard rows, populated device usage, stale/empty states, odd-width frame geometry, pane recovery and separate cold-login evidence. |
| 5 | Exercise recovery with persistent state, an empty media cache and a new installation, each as a separate qualification. | Compare identities and histories before/after restart, verify a new installation generates independent credentials, and attach current receipts to the release record. |

Use the exact field list and fixture inputs in [data contracts](data-contracts.md), the layout dimensions in [workstation behavior](workstation.md), and the routing and storage tests in [services](services.md). For each row, first add the smallest targeted test that can distinguish failure from a correct result. Implement the corresponding module, run the focused test and then rerun the end-to-end gate. A journal entry from a previous VM invocation or an HTTP health response alone cannot establish a current job result or a populated application.
