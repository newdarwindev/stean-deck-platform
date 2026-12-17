# Native physical Deck control card

A GNOME Shell 51 Wayland extension. Its small top-left Shell actor is not
an application window, does not reserve workspace space, and yields to
fullscreen windows. It uses GNOME's brightness manager and sound mixer
directly; it starts no separate process and does not alter remote services.
SSH is the existing system-unit state, RDP is the existing GNOME setting
(not listener verification), and the Deck chord is shown only when the
installed named screen-toggle unit is active.

Pack the extension with `gnome-extensions pack` from this directory. Install
the resulting reviewed ZIP using `gnome-extensions install` as the graphical
user, without `--force`. A new local extension is discovered on the next
normal graphical login. Before ending a session, preserve running user
services and make sure an already authorized same-user logind session will
remain active if lingering is disabled. No unsafe reload is supported.

After login, `gnome-extensions enable stean-controls@newdarwindev`. Confirm the
physical sliders, mute, and display chord while no one is using the related
device controls. Disable via
`gnome-extensions disable stean-controls@newdarwindev` if rollback is needed.
Do not retire any existing controls until the actual Deck is verified.

Physical Deck verification on 2026-12-17: following attended relogin, GNOME
reported the exact bundled extension ACTIVE, and the operator confirmed the
card stayed visible and remained responsive. The switch and four guest
service PIDs were unchanged across the graphical relogin. The previously
used GTK panel is not part of this extension.

The extension owns a narrowly scoped compact top-bar stylesheet (24 px,
8 pt clock and labels). Enabling this extension applies the style; disabling it
removes only its own top-bar class. These CSS rules do not install or change any
controller binding, user setting, or service.
