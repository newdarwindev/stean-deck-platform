# Physical Bazzite Control Center

Separate left-hand Conky owned by the logged-in physical Bazzite user. The
right dashboard and Deck guests are independent. Install with `python3
install.py --check`, then `python3 install.py`, then
`systemctl --user daemon-reload` and
`systemctl --user enable --now stean-bazzite-control.service`.

The SSH toggle uses the preconfigured system SSH service and native
administrator permission. The RDP toggle uses GNOME Remote Desktop in the
existing user session. Both prompt locally after checking for active clients
and recheck before turning anything off. No port, account, credential,
firewall, system service defaults, or route changes are installed. Display
and nonzero backlight use Mutter's display controls; audio uses the existing
PipeWire output. Click a point on a level track to set it. Screen-off asks
for local confirmation. A screen toggle shortcut is shown only for a
matching existing GNOME binding, never created or remapped.

To revert, disable and stop only the new user service:
`systemctl --user disable --now stean-bazzite-control.service`. Retain the
installer's backup and installed files unless separately replacing them.
