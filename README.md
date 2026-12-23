# Stean Deck Platform

| Controller | Fixture handbook | Interactive guide | Button hints | Codex map |
|---|---|---|---|---|
| Strix · GameCube | **[Download PDF](https://newdarwindev.github.io/stean-deck-platform/stean-fixtures.pdf)** | [Button map](https://newdarwindev.github.io/stean-deck-platform/) | [Presentation PDF](https://newdarwindev.github.io/stean-deck-platform/stean-controller.pdf) | [JSON](https://newdarwindev.github.io/stean-deck-platform/fixtures.json) |
| Bazzite · Steam Deck and Steam Controller | **[Download PDF](https://newdarwindev.github.io/stean-deck-platform/bazzite/stean-fixtures.pdf)** | [Button map](https://newdarwindev.github.io/stean-deck-platform/bazzite/) | [Presentation PDF](https://newdarwindev.github.io/stean-deck-platform/bazzite/stean-controller.pdf) | [JSON](https://newdarwindev.github.io/stean-deck-platform/bazzite/fixtures.json) |

Choose a side with **L / R** on Strix or **L1 / R1** on Steam hardware. Press the D-pad and face buttons in order. Use **Z then A** or **View then A** for the directory. **Start** or **Menu** clears the sequence. The website marks focus locally. On the workstation the shoulders switch Workbench panes, and a selection runs only from an empty, idle Codex prompt.

![Fixture guide](https://github.com/newdarwindev/stean-deck-platform/actions/workflows/fixture-guide.yml/badge.svg) [Fixture guide](https://github.com/newdarwindev/stean-deck-platform/actions/workflows/fixture-guide.yml)

A monitoring workstation for Strix and Bazzite. One viewer presents two live RDP desktops and a shared two-pane SSH terminal. The targets run separate Kubernetes clusters. A fourth guest provides a kiosk desktop inside the left session.

| Guest | Allocation | Workloads |
|---|---:|---|
| Viewer · Ubuntu | 1,152 MiB | Xfce, two pinned FreeRDP sessions, GNOME Keyring, SSH and tmux |
| Left · Kali | 6,656 MiB | Langfuse, Homarr, Tokscale, OpenTelemetry, databases, queues and the observation monitor |
| Right · Kali | 2,304 MiB | K3s, Docker, rootless Podman, two nested QEMU jobs and the terminal monitoring dashboard |
| Kiosk · Ubuntu | 1,024 MiB | Xfce/xrdp, reachable from left on the private switch |

## Launch on Strix

Use the existing Mac SSH alias and the [Strix profile](profiles/strix.json). The registered installation uses a dedicated data volume on a Kali KVM host. The Mac supplies code and commands. Strix runs all four guests, accepts mouse, keyboard and controller input, and plays the sound.

```bash
export SDP_PROFILE=profiles/strix.json TARGET_HOST=strix
make launch
make qualify
make verify-target
```

For an update, first run `make test` on a clean committed checkout, then `make target`. The controller checks both histories, stages pinned UI packages and the matching GameCube guides, updates the managed application files in place and verifies the running workstation. Existing VM disks and clusters stay in place. The Strix update path needs the enrolled installation. See [setup and recovery](specs/strix.md) before using it.

| Additional check | Command |
|---|---|
| Rebuild and compare the four application images | `make images verify-images` |
| Mouse, keyboard, odd dimensions and display restoration | `make verify-input verify-displays` |
| Four real Codex turns and interactive token pricing | `make simulate-codex verify-cost` |
| Controlled client failures and a Viewer logout | Switch away from the workstation on Strix, then run `make verify-recovery` |
| Build both editions of the handbooks, hints, HTML and JSON | `make guide` |
| Isolated Steam Controller replay and portable images | `make verify-portable` |

The last two commands run locally. For the remote checks keep the two environment variables above. The fourth Xfce workspace contains the fullscreen viewer. Press **Print** for the current desktop, **Alt+Print** for a window or **Shift+Print** for a region.

## Deploy on Bazzite

Use an SSH-configured x86-64 Bazzite host with KVM, QEMU, skopeo, Podman, xorriso, make and a user systemd manager. The controller needs SSH, rsync, Helm, Python and PyYAML. The default profile reserves **10.875 GiB** for outer guests. Virtual disks are sparse. Initial staging needs network access for locked media and distribution packages.

```bash
make test
TARGET_HOST=bazzite make target
```

The command renders manifests, syncs this checkout, stages media on Bazzite, creates four guest disks, deploys the applications and verifies them. Networked image factories shut down before acceptance. The runtime switch has no uplink. The four management SSH ports bind to Bazzite loopback.

Open **Stean Deck Workstation** from the Bazzite application menu. **Stean Deck SSH Workbench** attaches Kitty to the viewer's existing tmux session. You can verify the deployment again from the controller.

```bash
ssh bazzite 'cd ~/.local/src/stean-deck-platform && make verify'
```

A passing deployment writes `~/.local/state/stean-deck-platform/acceptance.json` on Bazzite. It records the source fingerprint, cluster identities, application results, tested traces, nested slot results and viewer frames. A release records the tested fingerprint in [deployment evidence](specs/deployment.md#release-evidence).

## Launch on Bazzite

From the checkout on the controller, run `TARGET_HOST=bazzite make launch`. Sign in to the Bazzite graphical desktop with the same account used by the SSH alias. The command checks the installed profile and its release receipt, starts the guest units, opens **Stean Deck Workstation** in that desktop session, and prints the acceptance timestamp and source fingerprint after the viewer connects to its private socket. A subsequent launch reuses the connected viewer. Run `TARGET_HOST=bazzite make target` first to install or update the target.

[Agent prompt for launching Stean](specs/launch-prompt.md)

Run `TARGET_HOST=bazzite make simulate-codex` to replay four real Codex turns with fixture tool calls and retrieve their exact Langfuse traces. See [mock inference verification](specs/services.md#mock-inference-for-end-to-end-codex-tests).

### Steam Deck host shortcuts

On Bazzite, tap **L1** or **R1** alone to move one GNOME workspace left or right. The move happens on release and stops at the outer workspace. The observer uses `xdotool` on the session's local XWayland display. At a fresh login, GNOME may omit `_NET_CURRENT_DESKTOP` until the first switch. In that case the observer uses `python3-xlib` to read the desktop GNOME assigns to a temporary minimized window that cannot take focus. It skips locked sessions, checks the result of each move and never types into the focused application.

Hold **… (Quick Access)** and tap **R1** to toggle all active displays while the workstation keeps running. That chord cancels the workspace tap in either press order. Release **… + Steam** to show or hide the existing Workstation through the native Controls card.

The [native Controls card](modules/monitoring/bazzite-native-controls/README.md) and both [host Conky tabs](modules/monitoring/bazzite-host/README.md) show the same rear-button map. Press a rear button directly, without holding **…**.

| Destination | Next workspace | Screenshot |
|---|---|---|
| Strix | R4 | L4 |
| Strix incoming RDP | R5 | L5 |

With [Deck Live](modules/desktop/deck-live/README.md) installed, open `http://<bazzite-ip>:8765/` from the LAN. The animated Deck shows held buttons and the latest tap. Bazzite publishes a read-only WebSocket at `/ws`. Strix subscribes to a separate, mutually authenticated copy and acts once per new grip press. Connecting while a button is down never fires it.

The observer keeps its local user-session D-Bus signal `dev.newdarwin.SteanDeckControls.RearButton(sss)` on `/dev/newdarwin/SteanDeckControls`. The fields are the button, destination (`strix` or `strix-incoming-rdp`) and action (`next-workspace` or `screenshot`). Local shortcuts still work with Deck Live stopped.

Run `bash modules/desktop/deck-screen/install.sh` as the desktop user to install the observer. The service opens the built-in gamepad's kernel HID debug stream and drops privileges. This also works in desktop mouse mode, where the joystick event device can be silent. Keep the dashboard's observer fingerprint in sync with the deployed script.

For the three-workspace layout, use **Chat → Controls → Strix console**. A brief, silent GNOME banner shows the workspace name and position, including at the outer edges. It uses Python GI, libnotify and `xprop`. Switching still works without notifications.

With ChatGPT closed, Chat and Controls can show the same desktop. To start the installed ChatGPT app on workspace 1 at each GNOME login, run these commands as the desktop user.

```sh
install -Dm644 modules/desktop/deck-screen/stean-deck-chat.service ~/.config/systemd/user/stean-deck-chat.service
systemctl --user daemon-reload
systemctl --user enable --now stean-deck-chat.service
```

The unit places only the launched app's own ChatGPT window and leaves other windows alone. Closing Chat keeps it closed for the rest of the login. To stop future launches, run `systemctl --user disable stean-deck-chat.service`.

Check transitions with `journalctl -u deck-screen-toggle.service -n 10`. Disable all of these bindings with `sudo systemctl disable --now deck-screen-toggle.service`.

## Customize the template

Copy [the Bazzite profile](profiles/bazzite.json) to `profiles/<name>.json` and select it with `SDP_PROFILE=profiles/<name>.json TARGET_HOST=bazzite make target`. The profile defines guest roles, addresses, memory in MiB, disk limits in GiB, vCPUs and loopback SSH ports. Use a separate installation when changing topology. An existing disk keeps its provisioned geometry and identity.

| Directory | Responsibility |
|---|---|
| `profiles/`, `platform/` | Topology and resource parameters, media locks, controller entry point and source fingerprint |
| `modules/hypervisor/` | Image factories, NoCloud seeds, KVM guests, private Ethernet, ACLs and systemd supervision |
| `modules/workloads/` | Chart rendering, offline images, application bootstrap, TLS, storage and service access |
| `modules/desktop/`, `modules/monitoring/` | Guest identity pairing, viewer console, remote sessions, read-only dashboards and observation fields |
| `modules/telemetry/`, `modules/runner/` | Codex conversations, on-demand fixtures, usage submissions, container runtime fixtures and nested jobs |
| `tests/` | Template regression tests, application probes and live release gates |

Use the controller entry point for Bazzite so verified guides and UI packages are available before image provisioning. Preserve the backing images and overlays together when retaining installation state. Credentials, cookies, captures and virtual disks are installation data and belong outside Git.

## Specifications and handoff

- [Strix installation, controllers and troubleshooting](specs/strix.md)
- [Deployment contract and evidence](specs/deployment.md)
- [Services, storage and telemetry](specs/services.md)
- [Operator workstation and layout](specs/workstation.md)
- [Observation fields and qualification fixtures](specs/data-contracts.md)
- [Implementation goal and successor handoff](specs/handoff.md)
