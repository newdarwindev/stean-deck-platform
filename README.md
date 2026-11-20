# Stean Deck Platform

An isolated monitoring workstation for Bazzite. The operator opens one viewer desktop with two live RDP tiles above a shared SSH workbench. A private lab switch connects the viewer to two Kali targets and a kiosk peer. Each target owns a separate single-node K3s cluster.

| Role | What runs there | Integration |
|---|---|---|
| Viewer | Xfce, FreeRDP, OpenSSH, tmux and GNOME Keyring | Pinned RDP sessions, left-side SSH tunnel, two-pane shell, resize-aware outer layout |
| Left | Xfce/xrdp, Langfuse, Homarr, OpenTelemetry, Tokscale and their data services | Conversation monitor, cluster health, TLS endpoints, synthetic traces and nested kiosk desktop |
| Right | Xfce/xrdp, K3s, Docker, Podman and nested QEMU runner slots | Conky and a terminal workbench over live workload, journal and storage data |
| Kiosk | Xfce/xrdp | Fullscreen test desktop for the left target |
| Bazzite | KVM/QEMU and user systemd | Virtual disks, an AF_UNIX Ethernet switch, loopback-only SSH control ports and a private viewer display socket |

### Prepare and deploy

Use a Linux x86-64 Bazzite host with KVM, QEMU, skopeo, Podman, xorriso, SSH, Python 3.11+ and a user systemd manager. The Bazzite profile allocates 10.5 GiB to the four outer guests. Sparse disks grow with writes. Image preparation uses temporary networked package factories. Deployed VMs use a separate switch without an uplink and restricted, loopback-forwarded management interfaces.

From the controller, `TARGET_HOST=bazzite make target` renders the chart inputs, syncs the modules and runs deployment and acceptance over SSH.

For separate media preparation and deployment:

1. On a build machine with Helm, Python and PyYAML, run `make render STATE=/absolute/path/to/staging`.
2. Copy the repository and the resulting `manifests/` directory to Bazzite. Place the manifests under `~/.local/state/stean-deck-platform/` or the chosen `STATE`.
3. In the checkout on Bazzite run `make deploy`. Runtime credentials, SSH identities, images, queues and acceptance results stay under the installation state directory or inside the virtual disks.
4. Open the viewer VNC socket at `$STATE/viewer/display.sock` with a local client. For remote viewing, forward a loopback TCP port over SSH to that Unix socket. The management host can attach a second terminal to the viewer's existing `remote-ssh` tmux session.
5. Run `make verify` to test live guests and service data. A successful run writes `acceptance.json` in the state directory.

### Module map

| Directory | Change here |
|---|---|
| profiles/ | Guest memory, disks, vCPUs, IP addresses and loopback control ports |
| platform/ | Upstream installation media digests |
| modules/hypervisor/ | Image factories, private Ethernet, NoCloud seeds and VM supervision |
| modules/desktop/ | Session bootstrap, target trust, viewer layout and password enrollment |
| modules/workloads/ | Pinned application dependencies, Helm values, Kubernetes resources and synthetic seed data |
| modules/monitoring/ | Dashboards, operator launchers and observations API |
| modules/runner/ | Private nested VMs and synthetic job execution |
| specs/ | Workstation behavior, data fields and deployment contracts |
| tests/ | Template checks and Bazzite acceptance gate |

Reusing the same state directory preserves guest disks and application credentials. Each systemd user unit is named `sdp-<role>`. Stop the four guest units before stopping `sdp-switch`. Preserve the backing images while any overlay references them. Rendered manifests, installation media and private state belong outside Git.
