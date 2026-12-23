# Physical Bazzite controls

The native GNOME Shell 51 card stays above the host wallpaper and below normal
windows. Both gesture labels are inside the corresponding touchable buttons.
The panel's Workstation button brings forward one existing exact window. The
physical Quick Access + Steam chord toggles that same verified window; it never
opens, closes, restarts, or changes any guest. Quick Access + R1 retains its
existing display behavior. The optional Viewer internal screenshot change is
not in this package.

The read-only legend below the two action tiles shows the [Bazzite workspace
and rear-button shortcuts](../../../README.md#steam-deck-host-shortcuts).
It uses the existing Viewer hint and adds no touch actions. The port label
points to [Deck Live](../../desktop/deck-live/README.md). Install its Bazzite
publisher and paired Strix listener separately from this dashboard bundle.

## Build and inspect

From this directory, run:

```sh
python3 bundle.py build /path/to/new-review-directory
python3 bundle.py verify /path/to/new-review-directory
```

The command stages a deterministic GNOME ZIP, the exact guarded helper,
the right Conky update, and the existing Deck observer/installer template. It
does not install, enable, restart, or contact anything. The allowlist excludes
host-generated files, the GTK experiment, credentials, guest disks, and any
capture from the device. `manifest.json` records hashes for each staged file and
each GNOME ZIP member; compare the manifest to the reviewed checkout. The ZIP
contains the same reviewed source bytes even if an older ZIP produced by GNOME
uses a different timestamp or compression.

## Apply in dependency order, when authorized

1. Confirm the existing physical Bazzite user session and original Conky
   dashboard are healthy. This package augments that layout; it is not a
   bare-metal installer. Keep the existing Conky autostart and unit. Use the
   staged `right-dashboard/install.py --check` before applying that layout.
2. Place the byte-identical `native/panel.py` in the user's existing
   `~/.config/conky/stean-bazzite-control/panel.py` (user owned, mode 0700);
   compare and preserve any existing file. Do not install or start the
   legacy GTK window. The native renderer verifies the helper hash before any
   privileged or remote-related action and uses its existing permissions.
3. In the existing GNOME desktop account, install the reviewed ZIP with
   `gnome-extensions install`. For an installed extension, use the supported
   replacement option after preserving the prior ZIP. Load the new JavaScript
   in one normal GNOME sign-out/sign-in, then verify `gnome-extensions info
   stean-controls@newdarwindev` says enabled/active. The enabled extension
   is reused at subsequent graphical starts. CSS-only changes may be refreshed
   by re-enabling the same extension. For a matching version 10 card with
   unchanged JavaScript, install `shortcuts-grips.svg` alongside `stylesheet.css`
   before re-enabling. The legend requires no logout.
4. Check that the host has `xdotool` and `python3-xlib` for the workspace
   buttons, including the first press after a fresh Wayland login.
   Only after the native `ToggleWorkstation` endpoint exists, install the
   approved staged observer using the existing `controller/install.sh`
   procedure. It is an operator action: it selects only the built-in
   gamepad at install time using existing native approval and preserves the
   existing least-privilege service design. Do not grant new device access,
   install a second observer, rewrite existing policy, or change the
   `user@UID.service` enablement behavior. Preserve a known-good observer
   before any replacement. On a currently deployed host, compare the
   existing unit and prefer the scoped observer-file replacement plus restart
   of this existing service, not editing the unit.
5. For a dedicated Chat workspace, follow the [optional Chat login setup](../../../README.md#steam-deck-host-shortcuts).
   The controller installer leaves the choice to the desktop user.
6. Verify the right dashboard returns through its own startup path, the two
   views remain available, and only the owner performs physical gestures.
   Start the existing Workstation through its gated Launch, if needed.
   Press/release Quick Access + Steam, wait for the 1.35-second quiet interval,
   then press/release again. Observe actual hide and restore, and record any
   Viewer screenshot separately. Check the display power chord only when the
   owner agrees the screen may turn off. No gate, protected image/disk, guest
   or desktop login-policy changes are part of this package.

## Roll back

Use the prior reviewed observer bytes and restore only its existing service
when needed. Restore the prior reviewed GNOME ZIP and activate it at a normal
attended GNOME login; do not change the user's login policy or reboot solely for
rollback. Keep pre-existing user workloads alive according to the host's
supported session policy. The right panel installer records its own rollback
copy. Never restore or overwrite a guest disk for a dashboard rollback.
