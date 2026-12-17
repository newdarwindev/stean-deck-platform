import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import St from 'gi://St';
import Meta from 'gi://Meta';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {Slider} from 'resource:///org/gnome/shell/ui/slider.js';
import {getMixerControl} from 'resource:///org/gnome/shell/ui/status/volume.js';

const clamp = n => Math.max(0, Math.min(1, n));
const text = (name, css) => new St.Label({text: name, style_class: css, y_align: Clutter.ActorAlign.CENTER});

const HELPER_SHA = '771af7eaf7d161e0b2ca20af875d7e633dbe53d346cf4bdea47d3a25b3571ebf';
const FOCUS_BUS = 'dev.newdarwin.SteanDeckControls';
const FOCUS_PATH = '/dev/newdarwin/SteanDeckControls';
const WORKSTATION = 'Stean Deck · Workstation';
const FOCUS_XML = `<node><interface name="${FOCUS_BUS}">
  <method name="FocusWorkstation"><arg type="b" direction="out"/><arg type="s" direction="out"/></method>
  <method name="ToggleWorkstation"><arg type="b" direction="out"/><arg type="s" direction="out"/></method>
</interface></node>`;
const ACTIONS = new Set(['ssh-on','ssh-off','rdp-on','rdp-off','screen']);
const helper = GLib.build_filenamev([GLib.get_home_dir(),'.config','conky','stean-bazzite-control','panel.py']);

function communicate(proc, cancel) {
    return new Promise((resolve,reject) =>
        proc.communicate_utf8_async(null,cancel,(source,result) => {
            try {
                const [ok,stdout] = source.communicate_utf8_finish(result);
                if (!ok || !source.get_successful())
                    throw Error('Existing local control is unavailable');
                resolve(stdout.trim());
            } catch (error) { reject(error); }
        }));
}

async function runHelper(action,cancel) {
    if (action !== 'status' && !ACTIONS.has(action))
        throw Error('Unsupported device action');
    const file = Gio.File.new_for_path(helper);
    const metadata = file.query_info('standard::type,unix::uid,unix::mode',
        Gio.FileQueryInfoFlags.NOFOLLOW_SYMLINKS,null);
    const uid = new Gio.Credentials().get_unix_user();
    if (metadata.get_file_type() !== Gio.FileType.REGULAR ||
        metadata.get_attribute_uint32('unix::uid') !== uid ||
        metadata.get_attribute_uint32('unix::mode') & 0o022)
        throw Error('Existing local control is unsafe or unavailable');
    const [,bytes] = file.load_contents(null);
    if (GLib.compute_checksum_for_bytes(GLib.ChecksumType.SHA256,new GLib.Bytes(bytes)) !== HELPER_SHA)
        throw Error('Existing local control does not match its approved revision');
    const proc = Gio.Subprocess.new(['/usr/bin/python3','-B',helper,action],
        Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE);
    return communicate(proc,cancel);
}

const PRESENTATION_DEFAULTS = Object.freeze({
    version: 1, theme: 'slate', width: 440, controlsFirst: true, title: 'DECK / CONTROLS',
    refresh: '↻', minimum: '◐', normal: '◉', down: '−', up: '+',
    mute: '🔇', unmute: '🔊', displayOff: '☾', displayOn: '☀', foreground: '↗',
    remoteOn: '▶', remoteOff: '⏻', remoteBusy: '🔒',
});
const THEMES = ['slate','midnight','contrast'];
const GLYPHS = new Set(Array.from('↻⟳⟲◐◑◉○●−+🔇🔊♫♪☾☀↗↥▶▷⏻🔒▣◇◆'));
const boundedGlyph = value => typeof value === 'string' && Array.from(value).length === 1 && GLYPHS.has(value);
function validatePresentation(value) {
    if (!value || typeof value !== 'object' || Array.isArray(value) || value.version !== 1)
        throw Error('Unknown presentation format');
    const next = {...PRESENTATION_DEFAULTS, ...value};
    if (Object.keys(value).some(key => !Object.hasOwn(PRESENTATION_DEFAULTS,key)))
        throw Error('Unknown presentation key');
    if (!THEMES.includes(next.theme) || !Number.isInteger(next.width) || next.width < 410 || next.width > 470 ||
        typeof next.controlsFirst !== 'boolean' || typeof next.title !== 'string' ||
        !/^[A-Za-z0-9 /+·&.-]{1,24}$/.test(next.title) ||
        Object.keys(PRESENTATION_DEFAULTS).slice(5).some(key => !boundedGlyph(next[key])))
        throw Error('Unsupported presentation values');
    return next;
}

function shellHardware() {
    return {
        light: Main.brightnessManager,
        mixer: getMixerControl(),
        services: async cancel => JSON.parse(await runHelper('status',cancel)),
        action: runHelper,
        workstationPid: async cancel => {
            const proc = Gio.Subprocess.new(['/usr/bin/systemctl','--user','show',
                '--property=MainPID','--property=ActiveState','stean-workstation-console.service'],
                Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE);
            const value = await communicate(proc,cancel);
            const pid = Number(value.match(/^MainPID=(\d+)$/m)?.[1]);
            return /^ActiveState=active$/m.test(value) && Number.isSafeInteger(pid) && pid > 1 ? pid : null;
        },
    };
}

export default class SteanControls extends Extension {
    hardware() { return shellHardware(); }

    enable() {
        this._signals = [];
        this._presentation = PRESENTATION_DEFAULTS;
        this._lastToggleAt = 0;
        this._hw = this.hardware();
        Main.panel.add_style_class_name('stean-compact-topbar');
        this._panel = new St.BoxLayout({orientation: Clutter.Orientation.VERTICAL, reactive: true, style_class: 'stean-controls-card'});
        const header = new St.BoxLayout({style_class:'deck-header'});
        this._title = text('DECK / CONTROLS','deck-title');
        this._title.x_expand = true;
        header.add_child(this._title);
        this._refreshButton = this._button('↻', () => this._refresh(), 'Refresh connection status', 'deck-neutral');
        header.add_child(this._refreshButton);
        this._panel.add_child(header);

        const device = new St.BoxLayout({orientation: Clutter.Orientation.VERTICAL, style_class:'deck-bank'});
        this._lights = this._slider(device, '☀', 'Backlight', 'deck-amber');
        this._sound = this._slider(device, '♫', 'Volume', 'deck-mint');
        this._min = this._button('◐', () => this._lightPreset(false), 'Minimum non-zero backlight', 'deck-amber');
        this._regular = this._button('◉', () => this._lightPreset(true), 'Restore normal backlight', 'deck-amber');
        this._lights.tools.add_child(this._min);
        this._lights.tools.add_child(this._regular);

        this._volDown = this._button('−', () => this._adjustSound(-.05), 'Decrease volume five percent', 'deck-mint');
        this._mute = this._button('🔇', () => {
            if (this._stream)
                this._stream.change_is_muted(!this._stream.is_muted);
        }, 'Mute', 'deck-mint');
        this._volUp = this._button('+', () => this._adjustSound(.05), 'Increase volume five percent', 'deck-mint');
        for (const item of [this._volDown,this._mute,this._volUp])
            this._sound.tools.add_child(item);
        this._panel.add_child(device);
        this._deviceBank = device;

        const remote = new St.BoxLayout({style_class:'deck-grid'});
        this._remotes = {};
        for (const [protocol,glyph] of [['ssh','⌘'],['rdp','▣']]) {
            const cell = new St.BoxLayout({style_class:'deck-cell',x_expand:true});
            const label = text(glyph + '  ' + protocol.toUpperCase() + ' —','deck-reading');
            label.x_expand = true;
            const action = this._button('…',() => {
                const value = this._remotes[protocol].next;
                if (value) void this._act(value);
            }, protocol.toUpperCase() + ' unavailable', 'deck-blue');
            cell.add_child(label);
            cell.add_child(action);
            remote.add_child(cell);
            this._remotes[protocol] = {label,action,glyph};
        }
        this._panel.add_child(remote);
        this._remoteGrid = remote;

        const bottom = new St.BoxLayout({style_class:'deck-grid deck-action-grid'});
        this._screen = this._shortcutButton('☾','Display','R1', () => this._act('screen'),
            'Turn off display after local confirmation; Quick Access plus right bumper toggles', 'deck-lilac');
        this._foreground = this._shortcutButton('↗','Workstation','STEAM', () => this._focus(),
            'Show the existing Stean Deck Workstation; Quick Access plus Steam toggles', 'deck-blue');
        bottom.add_child(this._screen);
        bottom.add_child(this._foreground);
        this._panel.add_child(bottom);
        this._panel.add_child(text('Viewer exit   Ctrl + Alt  ›  Super','deck-hint'));
        this._status = text('Reading local controls…','deck-status');
        this._status.clutter_text.set_ellipsize(3);
        this._panel.add_child(this._status);
        this._state = {};
        this._showServiceState();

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

        // GNOME 51's wallpaper is inside the ordinary window group.
        // Inserting immediately over it keeps the native card under normal
        // application windows and off the task switcher on every workspace.
        const wallpaper = Main.layoutManager._backgroundGroup;
        if (!wallpaper || wallpaper.get_parent() !== global.window_group)
            throw Error('Expected GNOME desktop layer not available');
        global.window_group.insert_child_above(this._panel,wallpaper);
        this._bind(global.display,'restacked', () => {
            if (this._panel?.get_parent() === global.window_group)
                global.window_group.set_child_above_sibling(this._panel,wallpaper);
        });
        this._bind(Main.layoutManager, 'monitors-changed', () => this._place());
        this._bind(global.display, 'workareas-changed', () => this._place());
        this._bind(Main.layoutManager.panelBox, 'notify::height', () => this._place());
        this._place();
        this._watchPresentation();
        void this._refresh();
        this._focusBus = Gio.bus_own_name(Gio.BusType.SESSION,FOCUS_BUS,
            Gio.BusNameOwnerFlags.NONE,null,connection => {
                this._focusObject = Gio.DBusExportedObject.wrapJSObject(FOCUS_XML,{
                    FocusWorkstationAsync: async (_parameters,invocation) => {
                        const result = await this._focus();
                        invocation.return_value(new GLib.Variant('(bs)',result));
                    },
                    ToggleWorkstationAsync: async (_parameters,invocation) => {
                        const result = await this._focus(true);
                        invocation.return_value(new GLib.Variant('(bs)',result));
                    },
                });
                this._focusObject.export(connection,FOCUS_PATH);
            },null);
    }

    _bind(actor, event, handler) {
        if (actor)
            this._signals.push([actor, actor.connect(event, handler)]);
    }

    _button(label, action, accessible = label, tone = 'deck-neutral') {
        const b = new St.Button({label, accessible_name: accessible, can_focus: true, reactive: true,
            style_class: 'stean-controls-button ' + tone, y_align: Clutter.ActorAlign.CENTER});
        this._bind(b, 'clicked', action);
        return b;
    }

    _shortcutButton(glyph, description, key, action, accessible, tone) {
        const button = this._button('', action, accessible, tone);
        button.set_style_class_name('stean-controls-button deck-key-action ' + tone);
        button.x_expand = true;
        button.y_align = Clutter.ActorAlign.FILL;
        const body = new St.BoxLayout({orientation: Clutter.Orientation.VERTICAL, style_class:'deck-key-body'});
        const heading = new St.BoxLayout({style_class:'deck-key-heading'});
        button.glyphLabel = text(glyph, 'deck-action-glyph ' + tone);
        heading.add_child(button.glyphLabel);
        heading.add_child(text(description,'deck-action-name'));
        body.add_child(heading);
        const caps = new St.BoxLayout({style_class:'deck-key-combo'});
        caps.add_child(text('…','deck-keycap'));
        caps.add_child(text('+','deck-key-plus'));
        caps.add_child(text(key,'deck-keycap deck-keycap-long'));
        body.add_child(caps);
        button.keyCombo = caps;
        button.set_child(body);
        return button;
    }

    _slider(parent, glyph, name, tone) {
        const row = new St.BoxLayout({style_class:'deck-strip'});
        const title = text(glyph, 'deck-symbol ' + tone);
        const value = text('—', 'deck-value ' + tone);
        value.x_align = Clutter.ActorAlign.END;
        const scale = new Slider(0);
        scale.accessible_name = name;
        scale.x_expand = true;
        scale.add_style_class_name(tone);
        const tools = new St.BoxLayout({style_class:'deck-tools'});
        row.add_child(title);
        row.add_child(scale);
        row.add_child(value);
        row.add_child(tools);
        parent.add_child(row);
        return {row, scale, value, tools};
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
            this._sensitive(this._min,Number.isFinite(value));
            this._sensitive(this._regular,Number.isFinite(value));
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
            for (const button of [this._volDown,this._mute,this._volUp])
                this._sensitive(button,!!this._stream);
            this._mute.label = this._stream?.is_muted ? this._presentation.unmute : this._presentation.mute;
            this._mute.accessible_name = this._stream?.is_muted ? 'Unmute' : 'Mute';
        };
        this._soundNotify = this._stream ? ['notify::volume','notify::is-muted'].map(s => this._stream.connect(s,update)) : [];
        update();
    }

    _sensitive(button,value) {
        button.reactive = value;
        button.can_focus = value;
        if (value) button.remove_style_class_name('stean-controls-disabled');
        else button.add_style_class_name('stean-controls-disabled');
    }

    _lightPreset(normal) {
        if (!this._lightScale) return;
        if (normal) this._lightScale.value = Math.max(.02,this._beforeMin ?? .4);
        else {
            if (this._lightScale.value > .03) this._beforeMin = this._lightScale.value;
            this._lightScale.value = .02;
        }
    }

    _adjustSound(delta) {
        if (this._stream) this._sound.scale.value = clamp(this._sound.scale.value + delta);
    }

    _showServiceState() {
        const s = this._state;
        const mapped = s.binding === 'Quick Access (…) + R1';
        this._screen.keyCombo.visible = mapped;
        this._screen.glyphLabel.text = s.screen === 'Off' ? this._presentation.displayOn : this._presentation.displayOff;
        this._screen.accessible_name = mapped
            ? (s.screen === 'Off' ? 'Wake display after local confirmation; Quick Access plus right bumper toggles'
                                 : 'Turn off display after local confirmation; Quick Access plus right bumper toggles')
            : 'Display shortcut not verified';
        this._sensitive(this._screen,mapped && ['On','Off'].includes(s.screen) && !this._busy);
        for (const key of ['ssh','rdp']) {
            const w = this._remotes[key];
            const [state,peers] = [s[key],s[key+'_peers']];
            const port = key === 'ssh' ? 22 : s.rdp_port;
            const info = Number.isInteger(peers) && peers > 0 ? ` · ${peers} connected`
                : (Number.isInteger(port) ? ` · :${port}` : '');
            w.label.text = `${w.glyph}  ${key.toUpperCase()}  ${state ?? '—'}${info}`;
            w.next = state === 'On' && peers === 0 ? key+'-off'
                : (state === 'Off' && peers === 0 ? key+'-on' : null);
            w.action.label = w.next ? (w.next.endsWith('-off') ? this._presentation.remoteOff : this._presentation.remoteOn)
                : (peers > 0 ? this._presentation.remoteBusy : '—');
            w.action.accessible_name = key.toUpperCase() + (w.next ? (w.next.endsWith('-off') ? ' turn off after local confirmation' : ' turn on after local confirmation') : (peers > 0 ? ' in use' : ' unavailable'));
            this._sensitive(w.action,!!w.next && !this._busy);
        }
    }

    async _refresh(status = '') {
        this._cancel?.cancel();
        const cancel = new Gio.Cancellable();
        this._cancel = cancel;
        let data;
        try { data = await this._hw.services(cancel); } catch { data = {}; }
        if (cancel.is_cancelled()) return;
        this._state = data;
        this._showServiceState();
        this._status.text = status || (Object.keys(data).length ? '●  Local   ·   No remote changes' : '○  Local services unavailable');
    }

    async _act(action) {
        if (this._busy || !ACTIONS.has(action)) return;
        this._busy = true;
        this._showServiceState();
        this._status.text = 'Waiting for local confirmation…';
        const cancel = new Gio.Cancellable();
        this._actionCancel = cancel;
        let response;
        try { response = await this._hw.action(action,cancel); }
        catch { response = 'Local control did not complete'; }
        if (cancel.is_cancelled()) return;
        this._busy = false;
        // Existing helper output is supplemental; never use it as markup.
        await this._refresh(response.replace(/[\x00-\x1f]/g,' ').slice(0,110));
    }

    async _focus(toggle = false) {
        if (this._focusCancel || Main.sessionMode.isLocked || Main.sessionMode.isGreeter)
            return [false,'Workstation focus unavailable in this session'];
        const cancel = new Gio.Cancellable();
        this._focusCancel = cancel;
        let result;
        try {
            const pid = await this._hw.workstationPid(cancel);
            if (cancel.is_cancelled() || Main.sessionMode.isLocked || Main.sessionMode.isGreeter)
                return [false,'Workstation focus unavailable in this session'];
            const candidates = global.display.get_tab_list(Meta.TabList.NORMAL_ALL,null).filter(w =>
                w.get_pid() === pid && w.get_title() === WORKSTATION &&
                w.get_window_type() === Meta.WindowType.NORMAL);
            if (candidates.length !== 1) {
                console.log(`Deck focus: matches=${candidates.length}`);
                result = [false,'Existing Workstation window not found · use the gated Launch button'];
            } else {
                const window = candidates[0];
                const state = () => {
                    const active = global.workspace_manager.get_active_workspace();
                    const target = window.get_workspace();
                    return {
                        active: active?.index() ?? -1, target: target?.index() ?? -1,
                        focused: global.display.focus_window === window,
                        onWorkspace: target === active || window.is_on_all_workspaces(),
                        mapped: !!window.get_compositor_private()?.mapped,
                        minimized: !!window.minimized,
                        visible: !!window.showing_on_its_workspace(),
                    };
                };
                const ready = status => status.focused && status.onWorkspace &&
                    status.mapped && !status.minimized && status.visible;
                const before = state();
                const now = GLib.get_monotonic_time();
                if (toggle && now - this._lastToggleAt < 1_350_000) {
                    result = [false,'Repeated Workstation toggle ignored'];
                } else if (toggle && ready(before)) {
                    this._lastToggleAt = now;
                    window.minimize();
                    let after = state(), stable = 0, hostFocus = false;
                    for (let n = 0; n < 8 && stable < 2 && !cancel.is_cancelled(); n++) {
                        await new Promise(resolve => GLib.timeout_add_once(GLib.PRIORITY_DEFAULT,75,resolve));
                        after = state();
                        const other = global.display.focus_window;
                        hostFocus = !other || other.get_pid() !== pid;
                        stable = after.minimized && !after.mapped && !after.visible && hostFocus ? stable + 1 : 0;
                    }
                    if (cancel.is_cancelled())
                        return [false,'Workstation toggle canceled'];
                    console.log(`Deck toggle: before=${JSON.stringify(before)} after=${JSON.stringify(after)} hostFocus=${hostFocus}`);
                    result = stable >= 2 ? [true,'Workstation is hidden; guest remains running']
                        : [false,'Workstation did not hide'];
                } else if (ready(before)) {
                    console.log(`Deck focus: already visible ${JSON.stringify(before)}`);
                    result = [true,'Workstation already in front'];
                } else {
                    if (toggle) this._lastToggleAt = now;
                    if (window.minimized)
                        window.unminimize();
                    const time = global.display.get_current_time_roundtrip?.() ?? global.get_current_time();
                    Main.activateWindow(window,time);
                    let after = state(), stable = 0;
                    for (let n = 0; n < 8 && stable < 2 && !cancel.is_cancelled(); n++) {
                        await new Promise(resolve => GLib.timeout_add_once(GLib.PRIORITY_DEFAULT,75,resolve));
                        after = state();
                        stable = ready(after) ? stable + 1 : 0;
                    }
                    if (cancel.is_cancelled())
                        return [false,'Workstation focus canceled'];
                    console.log(`Deck focus: time=${time} before=${JSON.stringify(before)} after=${JSON.stringify(after)}`);
                    result = stable >= 2 ? [true,'Workstation is now in front']
                        : [false,'Workstation stayed behind · use the host app switcher'];
                }
            }
        } catch {
            result = [false,'Could not verify the existing Workstation'];
        } finally {
            this._focusCancel = null;
        }
        if (!cancel.is_cancelled())
            this._status.text = result[1];
        return result;
    }

    _watchPresentation() {
        const directory = Gio.File.new_for_path(GLib.get_user_config_dir());
        this._presentationFile = directory.get_child('stean-deck-controls.json');
        try {
            this._presentationWatch = directory.monitor_directory(Gio.FileMonitorFlags.WATCH_MOVES,null);
            this._bind(this._presentationWatch,'changed',(_monitor,file,other) => {
                if (file?.equal(this._presentationFile) || other?.equal(this._presentationFile)) {
                    if (this._presentationTimer) GLib.Source.remove(this._presentationTimer);
                    this._presentationTimer = GLib.timeout_add_once(GLib.PRIORITY_DEFAULT,120,() => {
                        this._presentationTimer = 0;
                        this._readPresentation();
                    });
                }
            });
        } catch { /* Built-in defaults remain usable without a monitor. */ }
        this._readPresentation();
    }

    async _readPresentation() {
        this._presentationRead?.cancel();
        const cancel = this._presentationRead = new Gio.Cancellable();
        const attrs = 'standard::type,standard::size,unix::uid,unix::mode';
        const uid = new Gio.Credentials().get_unix_user();
        const acceptable = info => info.get_file_type() === Gio.FileType.REGULAR &&
            info.get_size() <= 4096 && info.get_attribute_uint32('unix::uid') === uid &&
            !(info.get_attribute_uint32('unix::mode') & 0o022);
        const run = (object,start,finish,...args) => new Promise((resolve,reject) =>
            object[start](...args, cancel, (source,result) => {
                try { resolve(source[finish](result)); }
                catch (error) { reject(error); }
            }));
        let next, stream;
        try {
            const flags = Gio.FileQueryInfoFlags.NOFOLLOW_SYMLINKS;
            const info = await run(this._presentationFile,'query_info_async','query_info_finish',
                attrs,flags,GLib.PRIORITY_DEFAULT);
            if (!acceptable(info)) return;
            stream = await run(this._presentationFile,'read_async','read_finish',GLib.PRIORITY_DEFAULT);
            const opened = await run(stream,'query_info_async','query_info_finish',attrs,GLib.PRIORITY_DEFAULT);
            if (!acceptable(opened)) return;
            const buffer = await run(stream,'read_bytes_async','read_bytes_finish',4097,GLib.PRIORITY_DEFAULT);
            if (buffer.get_size() > 4096) return;
            next = validatePresentation(JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(buffer.get_data())));
        } catch (error) {
            if (!error.matches?.(Gio.IOErrorEnum, Gio.IOErrorEnum.NOT_FOUND)) return;
            next = PRESENTATION_DEFAULTS;
        } finally {
            if (stream) stream.close_async(GLib.PRIORITY_DEFAULT,null,(source,result) => {
                try { source.close_finish(result); } catch { /* No configuration writes. */ }
            });
        }
        if (cancel.is_cancelled() || !this._panel) return;
        this._presentation = next;
        for (const theme of THEMES)
            this._panel.remove_style_class_name('deck-theme-' + theme);
        this._panel.add_style_class_name('deck-theme-' + next.theme);
        this._title.text = next.title;
        this._refreshButton.label = next.refresh;
        this._min.label = next.minimum;
        this._regular.label = next.normal;
        this._volDown.label = next.down;
        this._volUp.label = next.up;
        this._mute.label = this._stream?.is_muted ? next.unmute : next.mute;
        this._foreground.glyphLabel.text = next.foreground;
        this._panel.set_child_below_sibling(next.controlsFirst ? this._deviceBank : this._remoteGrid,
            next.controlsFirst ? this._remoteGrid : this._deviceBank);
        this._showServiceState();
        this._place();
    }

    _place() {
        const monitor = Main.layoutManager.primaryMonitor;
        if (!monitor)
            return;
        const area = Main.layoutManager.getWorkAreaForMonitor(Main.layoutManager.primaryIndex);
        if (!area) return;
        this._panel.set_width(Math.min(this._presentation.width,Math.max(300,Math.floor(area.width*.37))));
        this._panel.set_position(area.x+15,area.y);
    }


    disable() {
        if (this._presentationTimer) GLib.Source.remove(this._presentationTimer);
        this._presentationTimer = 0;
        this._presentationRead?.cancel();
        this._presentationWatch?.cancel();
        this._presentationWatch = null;
        this._cancel?.cancel();
        this._actionCancel?.cancel();
        this._focusCancel?.cancel();
        this._focusObject?.unexport();
        this._focusObject = null;
        if (this._focusBus) Gio.bus_unown_name(this._focusBus);
        this._focusBus = 0;
        Main.panel.remove_style_class_name('stean-compact-topbar');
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
            this._panel.destroy();
        }
        this._panel = null;
    }
}
