# Strix workstation

The Mac controls an enrolled Kali host with `ssh strix`. All four VMs, their disks, the private switch and the interactive desktop run on Strix. The unprivileged controller account must have an active Xfce session, access to KVM and the existing user services. The installation record in `~/.config/stean-deck-platform/installation.json` identifies the data mount by UUID. Keep it with the VM backing chains. The controller refuses a missing enrollment, a different OS or a divergent target checkout.

## Run from the Mac

Use a clean clone with Python 3, Git, OpenSSH, make and uv or venv. Allow initial downloads of the locked UI packages, controller fonts, gallery and document dependencies. The portable factory also needs the media and rendering tools described in [deployment](deployment.md).

```sh
cd ~/repos/github/newdarwindev/stean-deck-platform
export SDP_PROFILE=profiles/strix.json TARGET_HOST=strix
make test
make target
make launch
make qualify
make verify-target
python3 platform/fingerprint.py
ssh strix 'cd ~/Projects/stean-deck-platform && git rev-parse HEAD && python3 platform/fingerprint.py'
```

For a daily launch use only the export and `make launch`. The host launcher waits for 900 seconds of host uptime after boot, opens one fullscreen window on workspace four and leaves the current desktop selected. Supervision continues after the Mac disconnects. To open a second terminal, run `ssh -t strix 'cd ~/Projects/stean-deck-platform && SDP_PROFILE=profiles/strix.json python3 modules/desktop/workbench.py'`. Use **Ctrl+B**, then **D** to detach.

The persistent update checks the mount, KVM, nested virtualization, X11, free space and room for any stopped guests plus 6,144 MiB of host RAM. It fast-forwards `kali-persistent-deployment`, verifies pinned GitHub sources in [ui-sources.json](../platform/ui-sources.json), builds deterministic application layers and checks installed files. It preserves enrolled bases, overlays, cluster identities, charts, project history and account pairing. Never run an image factory against enrolled data. An update also rebuilds the Strix guides. If a local checkout differs from the deployed fingerprint, use the matching commit or deploy an approved clean update.

## What each gate does

| Controller target | Scope |
|---|---|
| `make qualify` | Check the live host and available headroom. A failed reserve check calls for waiting for the existing workload to finish. |
| `make images verify-images` | Rebuild the four application archives under the installation cache and compare files, modes, resources and attached disk chains with the running guests. |
| `make verify-target` | Check KVM, network separation, services, nested jobs, desktop frames, the terminal and storage. Only a complete pass replaces the acceptance receipt. |
| `make verify-input` | Open a second GTK viewer on a temporary display and send pointing and key events to dedicated probe windows. |
| `make verify-displays` | Exercise five resolutions with X11 and QMP checks. The original mode is restored, including after failure. |
| `make verify-recovery` | From another host workspace, with the Viewer unattended, exercise a standalone terminal, SSH, each RDP client, the tunnel, supervisors, a deliberate keyring lock, daemon recovery and an actual Viewer logout. Detach other terminals and close extra Viewer windows first. The check compares both Xorg sessions and persistent shell IDs across each exercise. |
| `make simulate-codex` | Add four attributed conversation turns with real CLI tool calls to the isolated fixture project. |
| `make verify-cost` | Run interactive turns in temporary terminals and compare Langfuse receipts and both token and cost displays. Uses the installed pricing. |
| `make verify-portable` | Stage the Steam Controller edition in temporary storage and replay the selectors through the packaged plugin. No remote installation required. |

## Use the workstation

The two upper desktop frames occupy the first 72 percent of the screen. The lower Workbench keeps one SSH wrapper per target and a separate persistent shell on each guest. The selected host has a two-pixel border. Left uses the monitor's orchid `#e681cb`, right its mint `#81e6dd`. Inactive edges use `#191724` and `#121e25`. Click either pane or use **Alt+Left** and **Alt+Right**. **Ctrl++**, **Ctrl+−** and **Ctrl+0** change or reset the terminal font.

Use `..` for the directory, `.js list` to browse a family, `.js odd` for one item and `.js exit` to close that fixture. `..pdf` opens the handbook. `..html` opens the site and `...` opens both. Type text after a speech or music voice, for example `.tts slt Hello` or `.tts music Soft instrumental with piano`. Audio flows through the selected guest and Viewer mixers to the normal Strix output. Volume and mute work at each stage. The hardware volume belongs to the operator.

| Gesture | Strix | Steam Deck / Steam Controller |
|---|---|---|
| Focus a pane | L / R | L1 / R1 |
| Open the directory | Z then A | View then A |
| Clear the partial sequence | Start | Menu |
| Continue selection | D-pad and A, B, X, Y | D-pad and A, B, X, Y |

Shoulders only change keyboard focus. The plugin in the focused shell resolves the sequence with the installed map. The preview disappears on focus loss. A draft, approval dialog or tmux copy mode blocks submission. `.dash` applies actions in the current guest. `.viewer` provides commands for the Viewer terminal. The login installer prints the command and waits five seconds in a terminal before enabling it. `~/.local/bin/stean-viewer status` checks the local interface. The existing desktop consumes local requests without a network listener.

[Strix guide](https://newdarwindev.github.io/stean-deck-platform/) · [Steam guide](https://newdarwindev.github.io/stean-deck-platform/bazzite/) · [Reviewed images](https://github.com/newdarwindev/stean-deck-platform/releases/tag/fixture-previews-20261216.1)

Use `make guide` to render both editions, or `make presentation` to rebuild just the indexed hint decks and maps. The publication workflow builds the guides and uploads the static site. A permanent link uses a name, for example [Odd one out](https://newdarwindev.github.io/stean-deck-platform/#fixture/js/odd). Named image objects use the same family and fixture stem, such as `js/odd.jpg`. A settled fixture switch captures only an eligible app window. Current objects persist in the Strix asset volume through guest rebuilds. The S3 interface uses a private Unix socket and needs no cloud credentials. Only reviewed, hash-pinned copies in [gallery.json](../modules/guide/gallery.json) enter published documents. Keep raw desktop captures, operational evidence, VM disks and installation secrets outside Git.

## Local Stean controls

The optional [Strix theme](../modules/desktop/strix) styles the existing GTK 3 host controls on workspaces **04** (Workstation) and **05** (Monitor). It runs on X11 display `:0` or `:0.0` when `XRDP_SESSION` is unset or empty. Lato is used for labels and Fira Code for readings. The background turns solid when compositing is off.

The controls still use the host's `stean-workspace-status` reader, guest sample, window actions and audio callbacks. Service state is separate from readiness. Stale readings clear on refresh, and an unfamiliar report is shown verbatim.

For a first installation on an enrolled host with the standalone `~/.local/bin/stean-workspace-controls` script, run this from the checkout in Bash. The original stays in the private release directory for rollback.

```bash
set -eu
umask 077
theme=modules/desktop/strix
name=stean-workspace-controls
launcher="$HOME/.local/bin/$name"
store="$HOME/.local/share/stean-deck-platform/controls"
test -f "$launcher" && test ! -L "$launcher" || exit 1
mkdir -p "$store"
release=$(mktemp -d "$store/release.XXXXXXXX")
install -m 700 "$launcher" "$release/original"
patch --batch --forward --fuzz=0 -o "$release/$name" "$release/original" < "$theme/$name.patch"
chmod 700 "$release/$name"
install -m 600 "$theme/stean_controls_theme.py" "$theme/stean_controls.css" "$release/"
cmp "$launcher" "$release/original"
ln -s "$release/$name" "$release/current"
mv -T "$release/current" "$launcher"
```

The existing Xfce autostart entries pick up the change at login. To roll back, restore the saved `original` file beside the resolved launcher to `~/.local/bin/stean-workspace-controls` by atomic rename, then relaunch the two controls. Leave the Viewer and guest services running.

## Troubleshooting

| Symptom | Inspect first |
|---|---|
| No fullscreen console | On Strix run `systemctl --user status sdp-workspace sdp-viewer`. Check the Xfce login, boot grace period and the registered volume. |
| Login or keys unavailable | Check `systemctl --user status sdp-unlock.timer` on Strix. A deliberate lock stays locked for that keyring invocation. Unlock it normally. The host can restore a new daemon in the authorized graphical login. |
| One desktop missing | Check the corresponding `stean-rdp@left` or `stean-rdp@right` user service on the Viewer. The left client also needs `stean-tunnel`. Verify the enrolled certificate before changing a pin. |
| Header shows stale or offline | Inspect `stean-workbench` on the Viewer and `stean-metrics` in the guest. A new SSH transport waits for a fresh poll. A missing guest sensor displays a dash. |
| Missing sound | Check the guest and Viewer Xfce panel mute states, then the Strix output. A busy GPU can defer a music request. |
| Missing telemetry | Check Conversations separately from Diagnostics, the local mock health and the guest Stop hook. Acknowledge the indexing delay before comparing the footer. Existing history is retained. |

The release receipt is private at `/srv/stean-deck/state/acceptance.json`. Compare its `sourceSHA256` with both printed fingerprints. The hash covers the Makefile and files under modules, platform, profiles and tests. Documentation-only commits can share a runtime fingerprint.
