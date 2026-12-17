# Physical Bazzite controls

The native GNOME Shell 51 card stays above the host wallpaper and below normal
windows. Both gesture labels are inside the corresponding touchable buttons.
The panel's Workstation button brings forward one existing exact window. The
physical Quick Access + Steam chord toggles that same verified window; it never
opens, closes, restarts, or changes any guest. Quick Access + R1 retains its
existing display behavior. The optional Viewer internal screenshot change is
not in this package.

## Build and inspect

From this directory, run:

```sh
python3 bundle.py build /path/to/new-review-directory
python3 bundle.py verify /path/to/new-review-directory
```

The command stages one deterministic GNOME ZIP, the exact guarded helper,
and the qualified Deck observer with its existing installer and unit
template. It does not install, enable, restart, or contact anything. The
allowlist excludes the right Conky and its installer, all legacy GTK
runtime files, credentials, guest disks, and captures. The existing right
Conky and its independent configuration remain untouched. Verify against
the reviewed checkout before copying. The deterministic ZIP may have a
different archive hash from the GNOME-generated ZIP, with identical members.

## Apply in dependency order, when authorized

1. Confirm that the existing Bazzite GNOME 51 desktop and native login are
   healthy. Before writing, record the active extension UUID/version and
   enabled state; save its prior reviewed ZIP or exact installed members,
   the matching helper, and the observer as one rollback set. Record
   hashes, ownership, modes, and any component that was absent. If using
   the full observer installer, also preserve the existing unit and its
   enabled state. Check that the scoped destinations resolve under the
   intended user's home and managed system unit path, and stop on
   unexpected links, owners, or existing bytes rather than overwriting
   them. Keep the copies in a private directory outside the active paths.
   This is not a new-host deployment recipe; no changes to Conky, the
   desktop session policy, or guest disks are needed.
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
   by re-enabling the same extension; that does not reload JavaScript.
4. Only after the native `ToggleWorkstation` endpoint exists, install the
   approved staged observer using the existing `controller/install.sh`
   procedure. It is an operator action: it selects only the built-in
   gamepad at install time using existing native approval and preserves the
   existing least-privilege service design. Do not grant new device access,
   install a second observer, rewrite existing policy, or change the
   `user@UID.service` enablement behavior. Preserve a known-good observer
   before any replacement. On a currently deployed host, compare the
   existing unit and prefer the scoped observer-file replacement plus restart
   of this existing service, not editing the unit.
5. Let the owner verify the hardware gestures with an existing Workstation
   window, on the host desktop. Press and release Quick Access + Steam and
   observe an actual toggle, wait through the 1.35-second quiet interval,
   then press and release again. Record any Viewer screenshot separately;
   this bundle does not suppress the existing screenshot handler. Verify
   Quick Access + R1 only when the owner agrees the screen may turn off.
   No launch, gate, image/disk, guest or login-policy changes are part of
   this package.

## Roll back

Before activating the prior extension, restore its matching helper bytes
and original mode as well as the extension ZIP/members. A reverted renderer
can reject a newer helper even when the extension itself loads. Compare
restored bytes and modes to the saved rollback set; if the prior renderer
has a helper digest, verify it before activation. If a component did not
previously exist, remove only the exact file introduced by this deployment
and only after identifying its unchanged deployed bytes.

Activate the prior extension at a normal attended GNOME login and restore its
previous enabled state. Restore the previous observer and its original mode;
restart only its existing service when needed and after its prior dependency
is available. Only restore or reload the unit if this deployment changed it
and the approved rollback requires it. Verify the prior panel and shortcuts
that were present, rather than assuming successful copies prove restoration.
Do not change login policy or reboot solely for rollback. Keep pre-existing
workloads alive under the host's supported session policy. Never restore or
overwrite a guest disk for a controls rollback.
