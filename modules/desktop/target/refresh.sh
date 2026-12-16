#!/bin/bash
# Only enrolled, retained desktops. No changes to identity, credentials or xrdp keys.
set -euo pipefail
role=$(hostname -s)
test "$role" = "$1"
test -e /opt/stean/.persistent-workstation
case "$role" in left|right|kiosk) ;; *) exit 2 ;; esac
uid=$(id -u operator)
loginctl enable-linger operator
systemctl start "user@$uid.service"
as_operator() {
    sudo -Hu operator env XDG_RUNTIME_DIR="/run/user/$uid" DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$uid/bus" "$@"
}
base=/opt/stean/modules
install -d -m 0755 /etc/systemd/user
as_operator python3 /opt/stean/packaged/lima-remote-desktop/dark-theme.py
install -d -m 0700 -o operator -g operator /home/operator/.config/autostart
cat >/home/operator/.config/autostart/stean.desktop <<'DESKTOP'
[Desktop Entry]
Type=Application
Name=Stean monitoring desktop
Exec=/bin/bash /opt/stean/modules/monitoring/target-session.sh
OnlyShowIn=XFCE;
DESKTOP
chown operator:operator /home/operator/.config/autostart/stean.desktop
cat >/etc/systemd/user/stean-ui.service <<'UNIT'
[Unit]
Description=Supervise a dedicated Xfce monitoring workspace
ConditionUser=operator
StartLimitIntervalSec=0
[Service]
UMask=0077
EnvironmentFile=%t/stean-ui.env
Environment=TZ=UTC KUBECONFIG=%h/.kube/config K3S_CONFIG_FILE=/dev/null
ExecStartPre=-/bin/bash /opt/stean/modules/monitoring/preferences.sh
ExecStart=/usr/bin/python3 /opt/stean/modules/monitoring/desktop.py
Restart=on-failure
RestartSec=5
TimeoutStopSec=8
KillMode=control-group
UNIT

if [[ "$role" != kiosk ]]; then
    /usr/bin/python3 -B "$base/desktop/target/session_policy.py"
    as_operator /usr/bin/python3 "$base/monitoring/statusline.py" --install
    as_operator /usr/bin/python3 -B "$base/monitoring/fixture_pad.py" --install
    cat > /etc/systemd/system/stean-memory.service <<'UNIT'
[Unit]
Description=Bound read-ahead and provide RAM-only compression on small Kali desktops
After=local-fs.target systemd-modules-load.service
Before=k3s.service
ConditionPathExists=/opt/stean/.persistent-workstation
[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/bin/bash /opt/stean/modules/desktop/target/compressed-memory.sh
TimeoutStartSec=30
[Install]
WantedBy=multi-user.target
UNIT
    systemctl daemon-reload
    systemctl enable stean-memory
    # Re-evaluate the idempotent RAM budget on an already running image.
    systemctl restart stean-memory
    cat > /etc/systemd/user/stean-metrics.service <<'UNIT'
[Unit]
Description=One local sample for Observe, Conky and SSH Workbench
ConditionUser=operator
StartLimitIntervalSec=0
[Service]
UMask=0077
ExecStart=/usr/bin/python3 /opt/stean/modules/desktop/target/metrics.py --watch
Restart=always
RestartSec=4
Nice=5
TimeoutStopSec=6
[Install]
WantedBy=default.target
UNIT
    cat > /etc/systemd/user/stean-shell.service <<'UNIT'
[Unit]
Description=Stean persistent remote shell
ConditionUser=operator
StartLimitIntervalSec=0
[Service]
UMask=0077
ExecStart=/usr/bin/python3 /opt/stean/modules/desktop/target/shell_server.py
Restart=always
RestartSec=3
[Install]
WantedBy=default.target
UNIT
    cat > /etc/systemd/user/stean-monitor-tmux.service <<'UNIT'
[Unit]
Description=Keep the observer sessions independent of X11
ConditionUser=operator
StartLimitIntervalSec=0
[Service]
UMask=0077
Environment=TZ=UTC KUBECONFIG=%h/.kube/config K3S_CONFIG_FILE=/dev/null
ExecCondition=/bin/sh -c '! /usr/bin/tmux show-options -sv exit-empty >/dev/null 2>&1'
ExecStart=/usr/bin/tmux -u -D
Restart=always
RestartSec=3
[Install]
WantedBy=default.target
UNIT
    cat >>/etc/systemd/user/stean-ui.service <<'UNIT'
[Unit]
Wants=stean-monitor-tmux.service stean-metrics.service
After=stean-monitor-tmux.service
UNIT
fi

if [[ "$role" == right ]]; then
    bash "$base/monitoring/right/install-journal.sh"
fi
if [[ "$role" == left ]]; then
    bash "$base/monitoring/left/install-health.sh"
    bash "$base/monitoring/left/install-graphs.sh"
    dir=/home/operator/.local/share/applications
    install -d -m 0750 -o operator -g operator "$dir"
    launcher() {
        cat > "$dir/stean-$1.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=$2
Exec=$3
Icon=$4
Categories=System;Monitor;
Terminal=false
DESKTOP
        chown operator:operator "$dir/stean-$1.desktop"
    }
    launcher dashboards 'Stean Dashboards' "/usr/bin/python3 $base/monitoring/left/browser.py" web-browser
    launcher device-usage 'Usage by device' "/usr/bin/python3 $base/monitoring/left/usage_panel.py" utilities-system-monitor
    launcher local-usage 'Local Codex usage' "/usr/bin/python3 $base/monitoring/terminal_window.py \"Local Codex usage\"" utilities-terminal
    cat >/etc/systemd/system/stean-browser-login.service <<'UNIT'
[Unit]
Description=Check the two Stean Langfuse browser sessions
After=stean-langfuse-native-tls.service
[Service]
Type=oneshot
UMask=0077
ExecStart=/usr/bin/python3 /opt/stean/modules/monitoring/left/renew.py
TimeoutStartSec=90
UNIT
    cat >/etc/systemd/system/stean-browser-login.timer <<'UNIT'
[Timer]
OnBootSec=2min
OnUnitInactiveSec=30min
AccuracySec=30
[Install]
WantedBy=timers.target
UNIT
    systemctl daemon-reload
    systemctl enable --now stean-browser-login.timer
fi

as_operator systemctl --user daemon-reload
stamp=/var/lib/stean/managed-desktop.sha256
cd "$base"
fingerprint=$(
    { find monitoring desktop/target -type f ! -path '*/__pycache__/*' -print0 | sort -z | xargs -0 sha256sum
      sha256sum desktop/{kiosk-client.sh,viewer/desktop-preferences,viewer/tones.py,viewer/panel.css,viewer/capture.py,viewer/previews.py,viewer/scene.py,viewer/edge_panels.py,viewer/terminal.py}
      sha256sum desktop/media/{panel.py,mixer}
      find ../packaged -type f ! -path '*/__pycache__/*' -print0 | sort -z | xargs -0 sha256sum
    } | sha256sum | cut -d' ' -f1
)
if [[ "$role" != kiosk ]]; then
    metric_version=$(sha256sum desktop/target/metrics.py /etc/systemd/user/stean-metrics.service | sha256sum | cut -d' ' -f1)
    if [[ ! -s "$stamp.metrics" || $(cat "$stamp.metrics") != "$metric_version" ]]; then
        as_operator systemctl --user try-restart stean-metrics
    fi
    as_operator systemctl --user enable --now stean-metrics
    printf '%s\n' "$metric_version" > "$stamp.metrics"
fi
if [[ ! -e "$stamp" ]]; then
    # Remove the old per-login dashboard only once. A new xrdp login invokes
    # the manager. Shell logins, local seats and target services are unrelated.
    attached=$(as_operator tmux -N list-clients -F '#{client_pid}' 2>/dev/null || true)
    if [[ -n "$attached" ]]; then
        echo "Preserving attached tmux clients; defer desktop replacement to normal re-entry."
    else
        for session in $(loginctl list-sessions --no-legend | awk '$3 == "operator" {print $1}'); do
            if [[ $(loginctl show-session "$session" -p Service --value) == xrdp-sesman ]]; then
                loginctl terminate-session "$session"
            fi
        done
    fi
elif [[ $(cat "$stamp") != "$fingerprint" ]]; then
    as_operator systemctl --user try-restart stean-ui
fi
if [[ "$role" == left ]] && as_operator systemctl --user is-active --quiet stean-ui; then
    as_operator systemctl --user start stean-langfuse
fi
if [[ "$role" != kiosk ]]; then
    tmux_unit=$(as_operator systemctl --user show stean-monitor-tmux.service -p FragmentPath --value 2>/dev/null || true)
    if [[ "$tmux_unit" == /run/user/*/systemd/transient/* ]]; then
        # Keep a live transient tmux server and its attached Codex clients.
        # Install the persistent boot link; the manager loads it on next start.
        wants=/home/operator/.config/systemd/user/default.target.wants
        install -d -m 0755 -o operator -g operator "$wants"
        as_operator ln -sfn /etc/systemd/user/stean-monitor-tmux.service "$wants/stean-monitor-tmux.service"
        as_operator systemctl --user enable --now stean-shell
    else
        as_operator systemctl --user enable --now stean-monitor-tmux stean-shell
    fi
    if as_operator tmux -N -L stean-shell has-session -t =terminal 2>/dev/null; then
        as_operator tmux -N -L stean-shell source-file "$base/desktop/target/pad.conf"
    fi
fi
test -d /var/lib/stean || install -d -m 0700 /var/lib/stean
printf '%s\n' "$fingerprint" > "$stamp"
