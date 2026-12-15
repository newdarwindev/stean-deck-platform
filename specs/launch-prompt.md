# Agent prompt for launching Stean

> Launch Stean Deck Workstation on the Bazzite target from this checkout. Run `TARGET_HOST=bazzite make launch` from the repository root. Use a different SSH alias only if I supply one. Use the existing accepted installation. If the target needs installation or an update, run `TARGET_HOST=bazzite make target` first.
>
> Wait for the command to finish. Report the target, the acceptance timestamp and source fingerprint, and whether the viewer connected. If it fails, report the first failing stage and its error. For a viewer startup failure, inspect `journalctl --user -u stean-workstation-console.service` on the target.
