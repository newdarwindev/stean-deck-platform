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
