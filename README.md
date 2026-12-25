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

## Mail and shutdown on the RIGHT guest

In the RIGHT Workbench, enter `.mail` or `.shutdown` for help. These live commands use the existing operator session. They have no controller shortcuts.

| Command | Result |
| --- | --- |
| `.mail status` | Total and unread counts for INBOX |
| `.mail inbox`, `.mail unread` | Up to ten recent headers with message UIDs |
| `.mail read 42` | Plain text of the message with UID 42 |
| `.mail latest`, `.mail lifecycle` | Newest message in the inbox or on the Lifecycle list |
| `.shutdown check` | Checks system inhibitors, renderers, long-running CPU use, load and power-off permission |
| `.shutdown request` | Opens a confirmation prompt on that guest's desktop if the checks pass |

Mail requires the guest's existing SOUL account, a private aerc profile and the local mail CA. The reader connects over verified IMAPS, selects INBOX read-only and uses BODY.PEEK. Message text stays in a guest terminal outside Codex history and tracing. Press **q** to close. Use your mail client for attachments, HTML-only messages and bodies over 128 KiB. Mail cannot trigger a command.

**Save work before requesting shutdown.** The checks can miss background jobs. Cancel if a render or another long task is running. Press **Enter** to cancel or let the prompt expire after 45 seconds. To proceed, type the exact phrase shown in the guest terminal. The guest checks for blockers again and asks the operating system for a normal power-off. System authentication may still be required. The command never targets the parent or another guest.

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

### Optional display shortcut on Steam Deck

On the Deck's Bazzite GNOME desktop, hold **… (Quick Access)** and tap **R1** to turn the display off. Repeat to turn it back on. The workstation keeps running. GNOME applies the power change to all active displays.

Run `bash modules/desktop/deck-screen/install.sh` from this checkout as the desktop user to install or update the shortcut. It uses sudo to install a system service that starts with your user manager. The service opens the built-in gamepad's kernel HID debug stream, drops privileges and runs the listener as your user. This also works in desktop mouse mode, where the joystick event device can be silent.

Check transitions with `journalctl -u deck-screen-toggle.service -n 10`. Disable the shortcut with `sudo systemctl disable --now deck-screen-toggle.service`.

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
