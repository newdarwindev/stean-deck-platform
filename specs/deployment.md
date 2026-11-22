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

### Lima reference qualification on Bazzite

The existing installation was redeployed on November 21, 2026. The full runtime gate passed at **11:32:10 UTC** with source fingerprint `2c4c42c19378749e51f9337eef822d5c0e6ed212f45b5d64bb184c3ffe71e543`. The controller and Bazzite checkout returned the same fingerprint.

| Compared surface | Verified result |
|---|---|
| Langfuse project routing | The central and source collectors persisted native and standard conversation records in Conversations. Diagnostics received the allowed event count and timeline. Its credential and the Conversations credential each read only their assigned project. Unknown scopes reached Diagnostics with content removed. The pre-cutoff and malformed fixtures were absent from both projects. |
| Persistent export | The right source accepted a new payload while the Langfuse HTTPS forward was stopped. The source pod changed identity before the forward reopened. The verification read the original trace IDs from Langfuse without resubmitting the payload. |
| Viewer | Live X11 frame measurements matched Lima at 1920×1200. The left and right RDP outer frames were 960×864, and the SSH workbench was 1920×336. The Bazzite desktop launcher opened a live Unix VNC connection to the isolated viewer. |

Runner jobs, storage and log supervision, the inner desktop panels, and qualification from a fresh installation remain in the [successor handoff](handoff.md#qualification-backlog-for-the-full-reference-workstation).

### Nested runner qualification on Bazzite

The full deployment passed. Following a right-guest reboot, the full runtime gate passed again at **11:48:46 UTC on November 21, 2026**. Both checkouts matched the receipt fingerprint `0bca4a6d8734f5013983ce80d3feade50b00562c30093073a5ea0704436ecc61`.

| Case | Verified result |
|---|---|
| Dispatch and cleanup | Slots 0, 1 and 2 completed the success, bad-checksum and cancellation cases. Each VM used and released a dedicated TAP and overlay. The base disk checksum stayed the same. |
| Isolation and attribution | The nested guests failed to reach the parent, the other lab guest and the management gateway. The left guest could not reach the right guest's loopback runner API. The signed-in dashboard showed the live runner inventory, and tests withheld job attribution on identity mismatches. |
| Right-guest reboot | Job 8 resumed with the same resource and run IDs and a new QEMU process after the boot ID changed. Its post-boot disk and network checks passed. Cancellation released the recovered reservation. The initial reboot verifier timed out during shutdown. The prior-boot journal and persistent ledger verified that same run once the guest returned. |
| Workstation | The desktop launcher was relaunched after acceptance and opened an established Unix VNC connection. All four outer guest units were active. |

### Storage and guest health qualification on Bazzite

The left guest rebooted through the offline PVC copy and activated `/dev/mapper/stean_claims-storage` before K3s. The eight application claim IDs and volume bindings were identical before and after the copy. A private mount namespace confirmed that the original claim directories remain underneath the new mount.

The full runtime gate passed at **12:10:56 UTC on November 21, 2026**. The receipt matched source fingerprint `d883a4f531c9eff8cc0dc6cee16378950e63217aaeaa6eea412f31a1c0792187` on both checkouts. The workstation launcher was restarted and opened an established connection to the viewer socket.

| Case | Verified result |
|---|---|
| Storage pressure | A disposable thin pool crossed both thresholds. A separate sampler process loaded the active latches. The test advanced the sampling clock through the five-minute recovery period after freeing the test volumes. |
| Health and privacy | The left report measured the eight bound application claims and published shared capacity separately. The report was readable by the operator group, with mode 0640. The virtual disk exposed no SMART readings. Hot, critical, missing and stale SMART cases used controlled records. |
| Log retention | The right guest retained 11 pod log generations and one containerd generation at acceptance. A containerd archive segment matched bytes from its live source. The rotation fixture verified the final writes to a renamed inode and the new generation after truncation. |

### Inner RDP qualification on Bazzite

The full runtime gate passed at **12:31:35 UTC on November 21, 2026**, with fingerprint `88086d81234438f6e09c27f78e0e79b71466b173e9843806a2ba843e20bf163a` on both checkouts. The launcher was restarted after acceptance and connected to the viewer socket.

| Case | Verified result |
|---|---|
| Inner frames | Measured both 956×860 RDP desktops. The right outer frames were (12,0,932,568) and (12,580,932,268). The left frames were (8,8,726,631) and (24,647,908,189). |
| Observation monitor | The live GTK table kept all 60 rows while Langfuse was unavailable, then resumed polling. The operator switched environments and opened a real observation's detail dialog. |
| Native dashboard panes | Surf authenticated both independent local sessions, opened the Diagnostics and Conversations URLs and tiled the panes. Closing Diagnostics started a replacement process while the Sessions process remained. The local dashboard home opened. |
| Terminal recovery | The right desktop reattached to the existing tmux server after a cold RDP login. A terminated observer pane recovered with a new process. The visible dashboard showed node readiness, live Docker output, and repository and runner results. |

### Device usage qualification on Bazzite

The full runtime gate passed at **12:40:30 UTC on November 21, 2026**. The local and Bazzite checkouts matched receipt fingerprint `0e05936adeeb8c2d4d3d0538c04b314851d9468b2226f09bc07a1b137621977b`. The launcher was restarted and reconnected to the viewer socket.

| Case | Verified result |
|---|---|
| Device identity | The left CLI kept its existing device ID. The right CLI registered a separate device ID. Both submission timers ran with independently issued credentials. |
| Persisted totals | The native Tokscale profile showed both devices. The device API returned 3,472 left and 3,552 right tokens at acceptance, which matched the per-device daily totals in PostgreSQL. The signed-in desktop window displayed both rows. |
| Repeat submission | With the fixture writers paused, both submission services ran twice. Each device kept the same token totals across the repeated submissions. The fixture timers were restored afterward. |
| Access and local reports | The desktop credential could read the fixture device list. The profile page and another device-list route rejected it. Anonymous requests from the right guest could neither read the private device list nor submit data. Each guest also produced a populated Codex-only report inside the offline sandbox. |

### Empty media cache qualification on Bazzite

On November 21, 2026 at **12:56:51 UTC**, `make media` fetched both distributions into a new private state directory. An independent SHA-256 read matched both entries in `platform/media.json`. Bazzite retained the evidence in `~/.local/state/stean-media-qualification.3nqWRWvN/media-acceptance.json`. The existing installation continued running during the downloads.

### Local consoles and mock inference qualification on Bazzite

The full release gate passed on November 21, 2026 at **13:30:08 UTC** with source fingerprint `3e11d9e6ddf3efbe5ea9239149e119e52bd4a9dbba20d867d4d302e0788cb887`.

| Case | Verified result |
|---|---|
| Local graphical seats | Both Kali guests booted `7.1.5+kali-amd64` and signed in through LightDM on `:0`. All three host VNC sockets were owner-only. The existing RDP viewer and inner desktop tests passed. |
| Left console | The panel switched automatically at the tested resolutions, honored manual overrides and displayed the real claims mount and unmounted partitions. The pressure fixture exercised the 90% and 95% bands. Diagnostics and Conversations opened on workspace 4. A 3 GiB guest-local swap file kept the application services responsive while the browser panes were open. |
| Right console | At 1920×1200 the sticky resource panel measured 480 px and the separate repository panel measured 1375 px. The repository endpoint reported the checked fixture repository. |
| Mock inference | Both guests ran Codex against their private Responses endpoint. Langfuse stored the conversation and redacted native diagnostics under the CLI thread ID. Tokscale persisted exactly 12 input and four output tokens per device for the fixture model. |

### Official Langfuse plugin qualification on Bazzite

The full release gate passed on November 21, 2026 at **13:49:18 UTC**. Both checkouts and the receipt matched source fingerprint `5f2a8ca327f5ea54c4ee2015ead7e0b4d63d44b0d15124fa8874ea102862ec7e`.

The installed Langfuse Codex plugin v0.4.3 bundle matched the published package and Lima's installed bundle. The release gate started Codex 0.171.0 in each Kali guest and resumed each session for a second turn against the guest's loopback Responses endpoint. The official Stop hook uploaded four Codex Turn observations and four LLM generations to the self-hosted Conversations project. Each generation reported 12 input and four output tokens. Native diagnostics used the same two CLI thread IDs, and their observations omitted the test prompts and answers. PostgreSQL recorded increases of 24 input and eight output tokens for each Tokscale device.

The first fresh-install attempt exposed an ordering dependency in metrics API discovery while applying the dashboard's read permissions. The declaration now applies the core and metrics RBAC rules directly, so it can run before the aggregated API has registered. The original guest identities, K3s and Langfuse project IDs, claim bindings and Tokscale histories matched after the original stack returned. Its viewer reconnected over the original socket.

### Fresh installation qualification on Bazzite

The independently seeded installation passed the full release gate on November 21, 2026 at **14:20:08 UTC** with source fingerprint `d7f69532d9d194f7d6e33bc27b3fa195c0fedc6e49742e194a464b1fb36bd68b`. The fresh installation used separate disks and independently built distribution images. Its receipt is stored at `~/.local/state/stean-media-qualification.3nqWRWvN/acceptance.json`.

The installer resumed after two first-boot timing fixes. It applies dashboard RBAC independently of metrics API discovery and waits for the Kubernetes readiness endpoint after the Kali kernel reboot. The clean guest machine IDs, SSH keys, RDP and Langfuse credentials, diagnostic project ID, cluster IDs and both Tokscale device IDs were independent of the original installation. Both guests completed two official Langfuse-traced Codex turns with the private model fixture and recorded 24 input and eight output tokens per device.

After the independent test, the original workstation returned and passed the same release gate at **14:26:48 UTC** with the same fingerprint. Its original guest identities, SSH and application credentials, K3s and Langfuse project IDs, claim IDs and bindings, and Tokscale device histories matched the pre-test records. The Bazzite launcher reconnected over the original viewer socket.
