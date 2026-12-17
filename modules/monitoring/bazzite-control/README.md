# Bazzite physical Control Center

The left panel is a GTK4 desktop application for the physical Steam Deck.
The existing right Conky, guest displays and guest services are independent.
GTK handles touch, mouse and keyboard interactions. On Bazzite GNOME the
service uses GTK's XWayland backend so it can stay beside the original Conky;
the app also runs under pure Wayland without automatic placement.

The app uses the existing Mutter, PipeWire and service controls and reads
back changes. Display sleep and SSH/RDP changes ask for local confirmation.
Turning off a remote service is unavailable while it has an active client.
No firewall, account, network or gesture configuration is modified. The screen
shortcut is reported as **Quick Access (…) + R1** when the checked-in Deck
screen service is active; otherwise the app checks GNOME's existing bindings.

Install in the current graphical user's session, not as root:

```sh
python3 modules/monitoring/bazzite-control/install.py --check
python3 modules/monitoring/bazzite-control/install.py
systemctl --user daemon-reload
systemctl --user restart stean-bazzite-control.service
```

The installer backs up the previous panel directory and unit. To roll back,
restore those files from the reported backup, daemon-reload and restart
only the left service. To hide it without restoring, stop that service.
