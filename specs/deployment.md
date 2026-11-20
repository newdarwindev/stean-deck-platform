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

The virtual switch binds a Unix socket inside private installation state. It has no host NIC, bridge or physical uplink. The control NIC accepts only loopback-forwarded management traffic. K3s receives a dummy default route inside each cluster guest for its node-address checks. Its next hop has no peer. Pod traffic uses the cluster's own CNI. The image factories run independently with package-download access and stop before their disks become role backing images.

### Persistent state

Guest images store application databases, retained claims, generated identities, keyrings and queues. The host state directory stores pinned media, sparse overlays, SSH management keys, the viewer unlock secret and the test receipt. The repository contains the rules that generate and connect those resources. To attach to a guest, read its port from the profile and use the installation's access key and known-hosts file.

### Acceptance

A release requires the Bazzite runtime test to pass end to end in the deployed environment. The test checks real application readiness, both seeded sessions, nested runner completion, two target SSH shells, both RDP windows, target desktop processes, kiosk and network isolation. A successful image build or Kubernetes render alone cannot produce the runtime receipt.
