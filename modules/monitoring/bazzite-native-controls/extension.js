import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import St from 'gi://St';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {Slider} from 'resource:///org/gnome/shell/ui/slider.js';
import {getMixerControl} from 'resource:///org/gnome/shell/ui/status/volume.js';

const clamp = n => Math.max(0, Math.min(1, n));
const text = (name, css) => new St.Label({text: name, style_class: css, y_align: Clutter.ActorAlign.CENTER});

function proxy(name, path, iface, cancel) {
    return new Promise((resolve, reject) => Gio.DBusProxy.new_for_bus(
        Gio.BusType.SYSTEM, Gio.DBusProxyFlags.DO_NOT_AUTO_START | Gio.DBusProxyFlags.DO_NOT_CONNECT_SIGNALS,
        null, name, path, iface, cancel,
        (_source, result) => {
            try {
                resolve(Gio.DBusProxy.new_for_bus_finish(result));
            } catch (error) {
                reject(error);
            }
        }));
}

async function service(object, cancel) {
    const p = await proxy('org.freedesktop.systemd1', '/org/freedesktop/systemd1/unit/' + object,
        'org.freedesktop.systemd1.Unit', cancel);
    return [p.get_cached_property('ActiveState')?.deepUnpack(),
        p.get_cached_property('Description')?.deepUnpack()];
}

function rdpSetting() {
    const schema = Gio.SettingsSchemaSource.get_default()?.lookup('org.gnome.desktop.remote-desktop.rdp', true);
    if (!schema?.has_key('enable'))
        return 'Unavailable';
    const settings = new Gio.Settings({settings_schema: schema});
    return settings.get_boolean('enable') ? 'Enabled' : 'Disabled';
}

function shellHardware() {
    const light = Main.brightnessManager;
    const mixer = getMixerControl();
    return {
        light,
        mixer,
        services: async cancel => {
            const [ssh, chord] = await Promise.allSettled([
                service('sshd_2eservice', cancel), service('deck_2dscreen_2dtoggle_2eservice', cancel),
            ]);
            return {
                ssh: ssh.status === 'fulfilled' ? (ssh.value[0] === 'active' ? 'On' : (ssh.value[0] === 'inactive' ? 'Off' : 'Unavailable')) : 'Unavailable',
                rdp: rdpSetting(),
                chord: chord.status === 'fulfilled' && chord.value[0] === 'active' &&
                    chord.value[1] === 'Steam Deck Quick Access + R1 display toggle',
            };
        },
    };
}

export default class SteanControls extends Extension {
    hardware() { return shellHardware(); }

    enable() {
        this._signals = [];
        Main.panel.add_style_class_name('stean-compact-topbar');
        this._hw = this.hardware();
        this._panel = new St.BoxLayout({orientation: Clutter.Orientation.VERTICAL, reactive: true, style_class: 'stean-controls-card'});
        this._panel.add_child(text('STEAM DECK', 'stean-controls-kicker'));
        this._panel.add_child(text('Controls', 'stean-controls-title'));

        this._lights = this._slider(this._panel, 'Backlight');
        this._sound = this._slider(this._panel, 'Output volume');
        this._mute = this._button('Mute', () => {
            if (this._stream)
                this._stream.change_is_muted(!this._stream.is_muted);
        });
        this._sound.row.add_child(this._mute);
        this._short = text('Display shortcut: checking…', 'stean-controls-hint');
        this._panel.add_child(this._short);
        const access = new St.BoxLayout({style_class: 'stean-controls-access'});
        this._ssh = text('SSH —', 'stean-controls-label');
        this._rdp = text('RDP —', 'stean-controls-label');
        access.add_child(this._ssh);
        access.add_child(this._rdp);
        access.add_child(this._button('↻', () => this._refresh(), 'Refresh SSH and RDP status'));
        this._panel.add_child(access);

        this._bind(this._lights.scale, 'notify::value', () => {
            if (!this._quiet && this._lightScale)
                this._lightScale.value = clamp(this._lights.scale.value);
        });
        this._bind(this._sound.scale, 'notify::value', () => {
            if (!this._quiet && this._stream) {
                const amount = Math.round(clamp(this._sound.scale.value) * this._hw.mixer.get_vol_max_norm());
                if (this._stream.set_volume(amount))
                    this._stream.push_volume();
            }
        });
        this._bind(this._hw.light, 'changed', () => this._connectLight());
        for (const signal of ['default-sink-changed', 'state-changed'])
            this._bind(this._hw.mixer, signal, () => this._connectSound());
        this._connectLight();
        this._connectSound();

        // Shell chrome is not a window: no minimize affordance and no change
        // to workspace assignments or system work areas. Hide for fullscreen.
        Main.layoutManager.addChrome(this._panel,
            {affectsStruts: false, trackFullscreen: true});
        this._bind(Main.layoutManager, 'monitors-changed', () => this._place());
        this._place();
        void this._refresh();
    }

    _bind(actor, event, handler) {
        if (actor)
            this._signals.push([actor, actor.connect(event, handler)]);
    }

    _button(label, action, accessible = label) {
        const b = new St.Button({label, accessible_name: accessible, can_focus: true, reactive: true,
            style_class: 'stean-controls-button', y_align: Clutter.ActorAlign.CENTER});
        this._bind(b, 'clicked', action);
        return b;
    }

    _slider(parent, name) {
        const column = new St.BoxLayout({orientation: Clutter.Orientation.VERTICAL, style_class: 'stean-controls-section'});
        const top = new St.BoxLayout({style_class: 'stean-controls-line'});
        const title = text(name, 'stean-controls-label');
        title.x_expand = true;
        const value = text('—', 'stean-controls-value');
        top.add_child(title);
        top.add_child(value);
        column.add_child(top);
        const row = new St.BoxLayout({style_class: 'stean-controls-line'});
        const scale = new Slider(0);
        scale.accessible_name = name;
        row.add_child(scale);
        column.add_child(row);
        parent.add_child(column);
        return {row, scale, value};
    }

    _slot(slot, value, note, enabled) {
        this._quiet = true;
        slot.scale.reactive = enabled;
        slot.scale.can_focus = enabled;
        if (enabled)
            slot.scale.value = clamp(value);
        slot.value.text = enabled ? note : 'Unavailable';
        this._quiet = false;
    }

    _connectLight() {
        if (this._lightNotify)
            this._lightScale.disconnect(this._lightNotify);
        this._lightScale = this._hw.light.globalScale;
        const update = () => {
            const value = this._lightScale?.value;
            this._slot(this._lights, value, `${Math.round(value * 100)}%`, Number.isFinite(value));
        };
        this._lightNotify = this._lightScale?.connect('notify::value', update) ?? 0;
        update();
    }

    _connectSound() {
        for (const id of this._soundNotify ?? [])
            this._stream.disconnect(id);
        this._stream = this._hw.mixer.get_default_sink();
        const update = () => {
            const value = this._stream ? this._stream.volume / this._hw.mixer.get_vol_max_norm() : NaN;
            this._slot(this._sound, value, this._stream?.is_muted ? 'Muted' : `${Math.round(value * 100)}%`, Number.isFinite(value));
            this._mute.reactive = !!this._stream;
            this._mute.can_focus = !!this._stream;
            this._mute.label = this._stream?.is_muted ? 'Unmute' : 'Mute';
            this._mute.accessible_name = this._mute.label;
        };
        this._soundNotify = this._stream ? ['notify::volume','notify::is-muted'].map(s => this._stream.connect(s,update)) : [];
        update();
    }

    async _refresh() {
        this._cancel?.cancel();
        const cancel = new Gio.Cancellable();
        this._cancel = cancel;
        let data;
        try { data = await this._hw.services(cancel); } catch {
            data = {ssh:'Unavailable',rdp:'Unavailable',chord:false};
        }
        if (cancel.is_cancelled())
            return;
        this._short.text = data.chord ? 'Display toggle   … + R1' : 'Display shortcut not verified';
        this._ssh.text = 'SSH ' + data.ssh;
        this._rdp.text = 'RDP ' + data.rdp;
    }

    _place() {
        const monitor = Main.layoutManager.primaryMonitor;
        if (!monitor)
            return;
        const width = Math.min(274, monitor.width - 24);
        this._panel.set_width(width);
        this._panel.set_position(monitor.x + 8,
            monitor.y + Math.max(34, Main.layoutManager.panelBox.height) + 8);
    }

    disable() {
        Main.panel.remove_style_class_name('stean-compact-topbar');
        this._cancel?.cancel();
        if (this._lightNotify)
            this._lightScale.disconnect(this._lightNotify);
        this._lightNotify = 0;
        for (const id of this._soundNotify ?? [])
            this._stream.disconnect(id);
        this._soundNotify = [];
        for (const [actor, id] of this._signals)
            actor.disconnect(id);
        this._signals = [];
        if (this._panel) {
            Main.layoutManager.removeChrome(this._panel);
            this._panel.destroy();
        }
        this._panel = null;
    }
}
