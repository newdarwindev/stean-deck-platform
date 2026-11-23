# Share the Stean viewer with Meeting Camera Lab Guest B

This opt-in RDP endpoint mirrors the actual Stean Deck Workstation viewer.
TigerVNC and x11vnc both enforce view-only access. xrdp disables clipboard,
drive, audio, and dynamic redirection channels. The bridge reads the existing
viewer Unix socket and places its xrdp listener on Bazzite loopback. A separate
LAN ingress on TCP 13391 admits only the WINPURR source address. WINPURR
provides a second, loopback-only listener inside Guest B.

## Start on Bazzite

1. Sign into Bazzite's graphical session as the owner of the installed Stean
   workspace. Start the accepted Stean deployment. Open the owner console with
   the shared flag so attaching the mirror preserves the local console.

   ```bash
   python3 modules/desktop/console.py --shared
   ```

   If an exclusive owner console is open, close that console window before
   starting the shared client. The installed VM and its private socket stay
   running. Run these commands with the same `SDP_STATE` as the deployment.

2. From a Bazzite shell in this checkout, pass the two actual LAN addresses
   and the authorized session lifetime. The example uses a four-hour window.

   ```bash
   modules/desktop/guest-b-rdp/start.sh "$bazzite_lan_ipv4" "$winpurr_lan_ipv4" 14400
   systemctl --user status stean-lab-b-rdp.service
   ```

3. Export the binding from a trusted Bazzite shell into a private file. Hand
   the bundle to the WINPURR operator over the existing management channel.

   ```bash
   umask 077
   state=${SDP_STATE:-$HOME/.local/state/stean-deck-platform}
   tar -C "$state/lab-b-rdp" -cf /path/to/private/guest-binding.tar cert-pin expires password
   ```

The private key stays on Bazzite. The pin, expiry, and short-lived password
travel in the private bundle. The operator imports the bundle into Guest B
and disposes of staging copies. The bundle belongs outside the checkout.

## Inspect or revoke

```bash
journalctl --user -u stean-lab-b-rdp.service
podman exec stean-lab-b-rdp tail -n 80 /tmp/xrdp.log
systemctl --user stop stean-lab-b-rdp.service
```

The user service ends at expiry or on host shutdown. Reopen the Stean viewer
after a reboot and start a fresh authorized session to restore access. Transfer
the fresh binding to Guest B before reconnecting.

The November 23 qualification used the live Bazzite workspace and WINPURR
Guest B. The source and recovery evidence is in the Lab B access issue.
[Lab B desktop route and reconnect](https://github.com/newdarwindev/meeting-camera-lab/issues/4#issuecomment-7096652261)
