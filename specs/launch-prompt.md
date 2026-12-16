# Launching Stean

For the installed Strix workstation, run the following from the Mac checkout.

```sh
SDP_PROFILE=profiles/strix.json TARGET_HOST=strix make launch
```

Wait for the private display socket connection and report the target, the acceptance timestamp and source fingerprint. If the fingerprint differs, compare the two checkouts and follow the [Strix update procedure](strix.md). Check the existing Xfce login, boot grace period and `journalctl --user -u sdp-workspace.service` on Strix before changing the installation. Preserve all active workloads, guest disks and clusters.

Only when explicitly targeting a separate Bazzite installation, use `SDP_PROFILE=profiles/bazzite.json TARGET_HOST=bazzite make launch`. Its console unit is `stean-workstation-console.service`.
