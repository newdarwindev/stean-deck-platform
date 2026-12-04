# Bazzite deployment contract

| Phase | Durable output | Readiness |
|---|---|---|
| Fetch | SHA-256-addressed OS images, K3s binary and air-gap archive, verified chart/operator inputs | Source digests match the lock files |
| Bake | Independently sealed Ubuntu and Kali qcow2 images | NoCloud state reset and image factory powered down |
| Instantiate | Four independently named systemd user units with sparse overlays | KVM processes and guest-local SSH answer |
| Connect | User-owned Ethernet switch and one restricted control interface per guest | Positive inter-guest tests and failed external TCP connections |
| Bootstrap | Two independent K3s nodes, retained volumes, lab CA and generated credentials | Both nodes Ready, control planes have different identities |
| Load | Image archives imported under role-specific names with pull policy Never | Every application image present on its assigned node |
| Present | Langfuse, Homarr and Tokscale TLS views, xrdp targets and two FreeRDP clients | Data checks, actual GTK/terminal processes and X11 frame checks agree |

### Connections

| Origin | Destination | Purpose |
|---|---|---|
| Host loopback | SSH forwards 32210–32213 | Guest management through restricted SLIRP |
| Bazzite desktop or SSH tunnel | Viewer Unix VNC socket | Operator console |
| Viewer | Left and right TCP 22 | Workbench shells and left RDP tunnel |
| Viewer | Right TCP 3389 | Right desktop |
| Left | Kiosk TCP 3389 | Nested fullscreen desktop |
| Right | Left TCP 8443, 8445, 17444 | Telemetry and authorized lab application access |
| Left desktop | Loopback TCP 8443, 8444, 8445 | Native application views |
| Source producer | Guest loopback TCP 17445 | Durable OTLP source collector |

The virtual switch binds a Unix socket inside private installation state. It has no host NIC, bridge or physical uplink. The control NIC accepts only loopback-forwarded management traffic. Persistent networkd units select the current virtio MAC addresses so that both interfaces reacquire their static addresses on boot. K3s receives a dummy default route inside each cluster guest for its node-address checks. Its next hop has no peer. Pod traffic uses the cluster's own CNI. The image factories run independently with package-download access and stop before their disks become role backing images.

### Persistent state

The kiosk uses its xrdp seat and a 512 MiB private swap file to absorb login peaks within the 1 GiB RAM profile.

The Bazzite user manager supervises the switch and each VM. A guest-requested reboot relaunches its QEMU unit. Use `systemctl --user stop sdp-<role>` for an intentional stop. Re-pair the viewer with `make desktops` after restarting a target if its remote sessions have disconnected.

Guest images store application databases, retained claims, generated identities, keyrings and queues. The host state directory stores pinned media, sparse overlays, SSH management keys, the viewer unlock secret and the test receipt. The repository contains the rules that generate and connect those resources. To attach to a guest, read its port from the profile and use the installation's access key and known-hosts file.

### Acceptance

A release requires the Bazzite runtime test to pass end to end in the deployed environment. The test checks real application readiness, both seeded sessions, nested runner completion, two target SSH shells, both RDP windows, target desktop processes, kiosk and network isolation. A successful image build or Kubernetes render alone cannot produce the runtime receipt.

### Release evidence

The controller completed `TARGET_HOST=bazzite make target` at **2026-11-20 14:48:32 UTC**. The Bazzite runtime gate and the local index snapshot returned the same deployment fingerprint.

| Gate | Observed result |
|---|---|
| Template checks | 12 regression tests passed against the checked-in topology, render logic, offline image configuration and telemetry fixture. |
| Virtualization and isolation | Four KVM guests, private display handshake, active guest ACLs, successful allowed connections and denied external and cross-guest probes. Networked factories were stopped. |
| Cluster and storage | Two distinct Ready K3s control planes, 9 application deployments, four stateful sets and 8 bound claims. |
| Application data | Homarr returned its configured board. Langfuse returned the two newly emitted source traces and linked seed spans. The protected Tokscale profile held 384 synthetic tokens across an initialized schema of 16 tables. |
| Nested jobs and runtimes | Slots 0 and 2 passed their current-boot checksum jobs. Docker, rootless Podman and K3s reported running sample workloads. |
| Operator desktop | Both RDP frames, both live SSH children, the inner kiosk session and the signed-in dashboard panes were verified. The right dashboard showed a Ready node and the named Docker sample. |
| Recovery exercised | The right cluster retained its namespace identity. Its containers and nested VMs ran after a cold boot with persistent NIC rules. The kiosk rebooted and reconnected with one graphical login. |

**Deployment fingerprint** `4d0cfb8c7c1cadf90c3a5681fb808915fbbb01dee284aa965bafb7170a72ce9f`

**Running Tokscale image built on Bazzite** `sha256:3b4a3d9cb674137db944c90dad7e031af6facb1f447be144cbaff0caecc1780b`

Keep the full receipt in host installation state. The [successor handoff](handoff.md) describes the remaining full-reference qualification cases.

## Kali host deployment

Use `make deploy-local` on kali-strix1. The host installation is configured in
`~/.config/stean-deck-platform/installation.json`. It identifies the data mount
by filesystem UUID and sets state, temporary and build-cache locations. Preserve
this file and all qcow2 backing chains with the installation state.

After every reboot, the Xfce viewer launcher waits until host uptime reaches
900 seconds. **The Stean Deck workspace launches only after the 15-minute grace
period.** An early desktop login waits for the remaining interval. A later login
opens the viewer as soon as its socket is ready. Guests start during the interval.
The viewer is maximized on the named Stean Deck workspace without changing focus.
A disconnected viewer reconnects automatically.

Guest units request ACPI shutdown before terminating QEMU. Serial and RDP logs
append across invocations. Factory preparation retains cloud-init logs. Monitor
physical thin-pool usage before staging and retain protected logs during cleanup.
Host reboot qualification requires a coordinated reboot and a fresh runtime receipt.

### Kali rollout evidence, 2026-12-04

The four guests and private switch are enabled user services. The runtime gate
passed both after initial deployment and after cold restarts of the right guest
and viewer. The right node retained namespace UID
`89c5ca73-2995-4e42-aecc-9ceb893a7ae6`. Both original serial-log prefixes were
verified by SHA-256 after restart. Persistent MAC-selected `.link` files enforce
`mgmt0` and `lab0` names on later boots, including Kali cloud images that disable
the default network link policy.

The host viewer occupies workspace index 3, named Stean Deck. The active desktop
and focused window were observed unchanged through initial launch and viewer
reconnection. A rendered viewer capture shows both RDP desktops and the two SSH
panes. Evidence, build logs and captures are retained under `/srv/stean-deck/logs`.
Successful runtime receipts are archived by digest under the installation state's
`receipts` directory before replacing `acceptance.json`.

Host reboot qualification remains pending a coordinated maintenance window.
After reboot, verify `workspace-events.jsonl` records this boot's viewer mapping
at uptime 900 seconds or later, verify one host viewer on Stean Deck, and run
`make verify` again. Before the window, record both cluster namespace UIDs and
save a receipt. Retain all earlier receipts and logs.

To roll back the installation, disable the Stean desktop autostart entry, stop
`sdp-workspace-session` if active, then stop `sdp-viewer`, `sdp-left`, `sdp-right`
and `sdp-kiosk` before stopping `sdp-switch`. Disable the guest units and
`sdp-unlock.timer` to stop automatic boot. Retain the dedicated volume, UUID
configuration, complete backing chains, private keys and archived receipts.

The hostname reconciliation also updates cloud-init's Debian hosts template.
This prevents later boots from removing peer names used by the right monitoring
pane. Re-running cloud-init's `update_etc_hosts` module on the deployed right
guest retained the `left` mapping and a successful session API query. The runtime
gate now queries sessions from both targets directly so a broken peer lookup
fails acceptance.

Viewer login preferences disable X11 screen blanking, DPMS, and Xfce idle screen
saving. The virtual monitor must remain active while the host window is on a
hidden workspace. The runtime gate verifies disabled DPMS and a zero screensaver
timeout. QMP framebuffer capture confirmed restored live pixels after waking the
monitor; an X11 root-window capture alone cannot detect a powered-off virtual
monitor.

## Kali workstation port, December 4, 2026

The baseline was `79cf8da`. Its receipt SHA-256 was `8d3e9488e97ffdca4f93823f129af46dff7f85f7071a47a20b9c7fba18c814e5`. The viewer was 1280×800, the SeaweedFS data directory used 552 KiB, host root had 32,730,185,728 bytes available, and the 579.16 GiB thin pool was 56.83% allocated. The full measurements and actual framebuffer are in `/srv/stean-deck/logs/port-79cf8da/baseline.txt` and `baseline.png`.

| Increment | Deployed result | Evidence under `/srv/stean-deck/logs/port-79cf8da/` |
|---|---|---|
| `634231a` | Exact outer-frame tiling, named guest workspaces, stacked and side-by-side browser panes. At 1921×1201 the upper frames measure 960×864 and 961×864. | `layout-gate.log`, `wide-frames.txt`, `odd-viewer-stride.png`, `wide.png` |
| `f4a2a7a` | Guest workload health, fixture repository and reservation views, engineering KPIs with evidence links. Right slot 2 suppresses the mismatched job. | `providers-gate.log`, `compact-repos.png`, `compact-kpi.png`, `final-faults.log` |
| `53776b3` | Separate conversation and archive project views. Both contain the same historical IDs, three observations per project, and 12 input / 4 output tokens. Replay checks exact payloads and parentage. | `monitor-gate.log`, `final-faults.log` |
| Storage and release | SeaweedFS requests 768 MiB with a 1 GiB limit. The node requests 3340 MiB in total and sets 8242 MiB of limits against 6433 MiB RAM. A signed object read and claim inventory survived restart. | `hardening.log`, `queue-drill.log`, `final-faults.log`, `final-restart-deploy.log` |

The exporter retained 68,610 bytes through its restart, drained to zero and delivered all 30 submitted traces. The disposable claim rehearsal interrupted a copy with the original still mounted in the deployment specification. After retry and cutover, rollback restored the original content and hard-link inventory. The production PVC remained at 10 GiB. Local snapshots of memory pressure, mount capacity, the two Tokscale devices and preserved serial-log prefixes accompany the acceptance evidence.

A capture at 988.508 seconds of viewer idle time is in `idle-16min.png`. The host resize and reopen checks kept the original active window on host workspace one and the viewer on workspace four. `restarted-operator-stride.png` records the QEMU output after restarting the viewer and targets. QEMU's PPM writer can pad each RGB row to four-byte alignment. The framebuffer gate measures the stride and samples colors separately in all three frames.

The 88 audit decisions are in [reference-inputs.md](reference-inputs.md). The real host reboot and the 900-second launch measurement are reserved for the December 5 maintenance window. The comparison UIDs are `d227febc-e2a4-42ba-941b-11e1d31a8f2f` on left and `89c5ca73-2995-4e42-aecc-9ceb893a7ae6` on right.

The host launcher records active workspace and focus before and after mapping. After the final pre-reboot receipt, arm the one-time check with `python3 platform/verify_boot.py --arm`. On the first mapping after the host boot ID changes, the check verifies the launch evidence, runs live acceptance and compares cluster identities against the pinned receipt. The durable result is `/srv/stean-deck/state/next-boot-result.json` and the execution log is `boot-verification.log`. Arming the check leaves reboot timing with the operator.

The post-restart deployment passed at 2026-12-04T20:20:10.295169+00:00. The archived receipt SHA-256 is `3edbe6523ae0808ac6c35a9f44a01c79fcdbac3e453a2b2810061d04d360aa53` and the source fingerprint is `e2d743dc3d0a3d2e2c76c6a21cb160f8bf8628583a286cbf18746b21870bf77f`. All 24 unit tests passed, all 106 packaged module hashes matched on each of the four guests, and the signed-in 1910×1044 QEMU capture is in `final-workstation.png`.
