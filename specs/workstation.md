# Operator workstation

The [Strix or Bazzite desktop](strix.md) opens a private viewer console. LightDM signs the viewer into Xfce. Both target desktops use a separate guest account, Xorg and xrdp. A fourth VM supplies the kiosk shown inside the left desktop.

On Bazzite the **Stean Deck Left Console** and **Stean Deck Right Console** launchers open each Kali guest's local LightDM session over its private VNC socket. The operator can choose the left panel mode from a terminal with `python3 /opt/stean/modules/monitoring/console.py left --mode auto`. Use `compact` or `expanded` for a fixed mode. The left console opens the dashboard panes on workspace 4.

```text
Strix workspace four or Bazzite application menu
  ├─ Stean Deck Workstation ── private Unix VNC socket ── viewer
  │    ┌─────────────────────────────┬─────────────────────────────┐
  │    │ Left RDP                    │ Right RDP                   │
  │    │ Langfuse Monitor            │ STRIX OBSERVE and Conky     │
  │    │ Codex Agents                │ Codex Agents                │
  │    ├─────────────────────────────┴─────────────────────────────┤
  │    │ SSH Workbench           left shell  │  right shell        │
  │    └───────────────────────────────────────────────────────────┘
  └─ Stean Deck SSH Workbench ── management SSH ── same tmux session
```

## Viewer contract

| Surface | Behavior | Binding |
|---|---|---|
| RDP | Pin both SHA-256 server certificates. Pass passwords through stdin. Disable clipboard sharing. Use a loopback SSH tunnel for left and direct private Ethernet for right. | `modules/desktop/wire.py` and `viewer/rdp.py` |
| Keyring | Create two items in the viewer Login collection. Unlock it from an owner-only credential on the host after an authorized graphical login or a new keyring daemon. Keep deliberate locks. | `viewer/keyring_state.py` and `unlock.py` |
| Terminal | Maintain two live OpenSSH clients in the `remote-ssh` tmux session. Both terminal clients share pane selection and input. | `viewer/workbench_monitor.py` and `workbench.py` |
| Desktop layout | Place the two RDP frames side by side in the top 72% of the workarea. Place the terminal below. Account for frame extents and odd pixel counts. | `viewer/dashboard.py` and the packaged Lima tiler |
| Reconnect | Bound the keyring wait to 45 seconds. Restart clients independently and retain the remote desktop and shell across outages. | `viewer/refresh.sh` and `target/session_policy.py` |

Strix follows its active display, measured at 1920×1080. The 1920×1200 Lima reference remains one of the test modes. For a workarea of width W and height H, the dividers are floor(W/2) and floor(0.72H). A 1921×1201 workarea has top frames of 960×864 and 961×864, and a 1921×337 terminal below. The workarea origin applies to all three frames.

## Inside the targets

| Role | Graphical session | Operator action |
|---|---|---|
| Left | GTK observation monitor, persistent agent terminal, local cluster report | Double-click an observation for its record and trace link. Switch the environment or open the full report. |
| Left kiosk | A separate pinned FreeRDP client on workspace index 1 | Switch to the second workspace to see the fourth guest's clock, hostname and uptime. |
| Right | STRIX OBSERVE terminal, Codex Agents and Conky | Switch tmux windows for cluster overview, read-only K9s, lazydocker, btop, storage or journals. |
| Console profiles | Left can start Conky and native web views outside its RDP login. Right observes local guest processes and resources. | Qualify physical-console behavior separately from RDP. |

### Inner desktop behavior

The two RDP sessions tile the outer X11 frames and update their placement after a display resize. The target tmux server runs in the operator's systemd user manager so the RDP clients can reconnect to existing sessions. Exited observer panes are restarted after 12 seconds.

The left observation monitor keeps its last good rows on an API failure. Its environment selector has independent cached rows and scroll offsets. It opens the selected observation with linked tool details and a trace link.

Open **Stean Dashboards** from the left guest's application menu. The launcher opens native Diagnostics traces and Conversations sessions side by side. The panes use independent cookies and reload their current pages every 30 seconds. A closed pane is reopened after 15 seconds. Running `python3 /opt/stean/modules/monitoring/left/browser.py --home` in the left graphical session opens the local dashboard home with its Homarr board embed.

Open **Usage by device** on the left desktop to see the current Tokscale device totals and UTC submission times. **Local Codex usage** opens the CLI report in a network-isolated terminal using the left guest’s own history.

## Reference presentation targets

The following historical Bazzite targets explain the original reference. The [current Strix gates](strix.md#what-each-gate-does) measure frame positions in the running sessions. Each active edge follows the Langfuse host tint and each inactive edge uses a near-background shade.

| Surface | Target | Qualification case |
|---|---|---|
| Left compact monitor | Poll every 5 s, display up to 60 observations from 30 days, retain the last good rows, preserve horizontal scroll, join child tools to turns. Use 80% column widths at 7.5 pt over RDP. | Interrupt the API while rows are present. Change environments during a request. Verify the stale state, UTC sample and detail dialog. |
| Left placement | GTK at (8,8), with width bounded by the available area and 76% of the display. Agent strip has 24 px insets, height min(224, round(0.22H)). | Resize the left RDP frame and check both content areas. |
| Left console | Compact mode below 1280 wide or 1000 high. Render clocks, CPU/RAM, temperature, grouped storage, USB, Kubernetes and rates. Select compact/expanded/auto. | Exercise compact mode, unmounted devices, missing SMART and 90%/95% capacity bands. |
| Browser panes | Two surf views, split 55:45, zoom 0.85, isolated cookies and 30 s refresh. Console workspace 3, RDP workspace 0 on explicit launch. Relaunch a closed pane after 15 s. | Close a pane, resize through the stacked-layout breakpoint, open the local home page and check project identity. |
| Right placement | With 12 px margins and gap, reserve T=min(floor(H/12),68), V=H−T−12 and lower pane height floor(0.35(V−12)). Place Observe above Agents. | At 960×864 check outer frames (12,0,936,570) and (12,582,936,270). |
| Right console | Sticky resource panel up to 480 px wide. A separate 1375 px repository panel fits a 1920 px display. | Render mixed runner, repository and runtime states. Withhold job attribution on ambiguous input. |
| Terminals and login | Preserve observer windows, retry exited panes after 12 s, restore layout and shared terminal attachment on a new login. | Reconnect each target and attach the host terminal concurrently. Verify the corresponding sessions and pane identities. |

## Guest workspace navigation

Use the Xfce workspace switcher inside either RDP frame (or Ctrl+Alt+Right inside that guest). Right starts on Observe. Resources, Repositories and KPIs have dedicated scrollable windows. At widths of at least 1850 and heights of at least 840 they share the Resources workspace. Left opens on Monitor. Kiosk and Browsers occupy the next two workspaces. The browser pair uses separate cookie files and reloads the current page every 30 seconds. Below 1000 pixels wide the home and health panes stack vertically. Close a pane and its supervisor reopens it after 15 seconds.

Left workspace four, Console, provides a scrollable resource panel with an auto/compact/expanded selector. Auto uses the active guest display dimensions. The viewer follows its host console allocation through virtio on Kali. The host launcher places its window on workspace index 3 before showing it and enters fullscreen without changing the host workspace.
