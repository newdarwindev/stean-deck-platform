"""A temporary operator SSH session can exit between enumeration and lookup."""

ACTIVE = r"""
sessions=$(loginctl list-sessions --no-legend)
for session in $(printf '%s\n' "$sessions" | awk '$3=="operator" {print $1}'); do
    record=$(loginctl show-session "$session" -p Service -p State -p Display 2>/dev/null) || continue
    display=$(printf '%s\n' "$record" | awk '
        /^Service=xrdp-sesman$/ { rdp=1 }
        /^State=active$/ { active=1 }
        /^Display=:[0-9]+([.][0-9]+)?$/ { display=substr($0,9) }
        END { if (rdp && active) print display }')
    if test -n "$display"; then
        printf '%s\n' "$display"
        break
    fi
done
"""

WINDOWS = (
    "display=$("
    + ACTIVE
    + ")"
    + r"""
if test -n "$display"; then
    sudo -Hu operator env DISPLAY="$display" wmctrl -lx || true
fi
"""
)
