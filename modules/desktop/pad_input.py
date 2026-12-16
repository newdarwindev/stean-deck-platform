"""Focus-bound Linux gamepad input for the GTK workstation. Never grab a device."""

import os
from pathlib import Path
import stat
import struct
import subprocess

EVENT = struct.Struct("@llHHi")
# Linux input-event-codes. U/R/D/L are D-pad directions. Brackets are shoulders.
BUTTONS = {
    0x130: "A",
    0x131: "B",
    0x133: "X",
    0x134: "Y",
    0x135: "Z",
    0x136: "[",
    0x137: "]",
    0x139: "Z",
    0x13A: "Z",
    0x13B: "S",
    0x220: "U",
    0x221: "D",
    0x222: "L",
    0x223: "R",
}
# hid-steam exposes View as BTN_SELECT (0x13a) and Menu as BTN_START.
# Neither trigger, the Steam button, Quick Access nor a grip is a guide key.
# This also applies to Steam Input's virtual gamepad on Bazzite.
STEAM = {k: v for k, v in BUTTONS.items() if k not in (0x135, 0x139)}
VALVE = {"1102", "1142", "1205", "1302", "1303", "1304", "1305", "11ff"}
HAT = {16: ("L", "R"), 17: ("U", "D")}

# This USB pad uses contiguous HID bits Y B A X L R ZL ZR minus plus.
# Use the legends printed on the pad, not SDL's Xbox-position aliases.
# The Linux generic HID driver reports the physical A as BTN_C (0x132).
HORIPAD = {
    0x130: "Y",
    0x131: "B",
    0x132: "A",
    0x133: "X",
    0x134: "[",
    0x135: "]",
    0x136: "Z",
    0x137: "Z",
    0x139: "S",
    **{code: button for code, button in BUTTONS.items() if code >= 0x220},
}


def steam_device(props):
    fields = dict(
        line[2:].split("=", 1)
        for line in props
        if line.startswith("E:") and "=" in line
    )
    # USB IDs may be absent on the virtual or Bluetooth node.
    vendor = fields.get("ID_VENDOR_ID", "").lower()
    model = fields.get("ID_MODEL_ID", "").lower()
    name = fields.get("ID_MODEL", "").lower().replace("_", " ")
    return (vendor == "28de" and model in VALVE) or name == "steam virtual gamepad"


def mapping(props, edition="gamecube"):
    if {"E:ID_VENDOR_ID=0f0d", "E:ID_MODEL_ID=00c1", "E:ID_MODEL=HORIPAD_S"} <= set(
        props
    ):
        return HORIPAD
    if edition == "steam" or steam_device(props):
        return STEAM
    return BUTTONS


def edges(events, state, buttons=BUTTONS):
    out = []
    for _, _, kind, code, value in EVENT.iter_unpack(events):
        if kind == 1 and code in buttons and value in (0, 1):
            key = buttons[code] if value else ""
        elif kind == 3 and code in HAT and value in (-1, 0, 1):
            key = HAT[code][value > 0] if value else ""
        elif kind == 0 and code == 3:  # dropped input, discard any partial choice
            state.clear()
            out.append("S")
            continue
        else:
            continue
        identity = kind, code
        # Some virtual devices publish the same D-pad edge as both a hat
        # and a button. Suppress the duplicate until both have released.
        if (
            key
            and state.get(identity) != key
            and not (key in "UDLR" and key in state.values())
        ):
            out.append(key)
        state[identity] = key
    return "".join(out).encode("ascii")


def joystick(props):
    return (
        "E:ID_INPUT_JOYSTICK=1" in props
        and "E:ID_INPUT_KEYBOARD=1" not in props
        and "E:ID_INPUT_MOUSE=1" not in props
    )


def device(
    directory=Path("/dev/input"),
    database=Path("/run/udev/data"),
    *,
    with_map=False,
    edition="gamecube",
):
    # udev grants the local seat temporary read access to controllers.
    candidates = []
    for path in sorted(directory.glob("event[0-9]*")):
        try:
            meta = path.lstat()
            if not stat.S_ISCHR(meta.st_mode):
                continue
            dev = meta.st_rdev
            props = database / f"c{os.major(dev)}:{os.minor(dev)}"
            properties = props.read_text().splitlines()
            if not joystick(properties):
                continue
            buttons = mapping(properties, edition)
            preferred = (
                steam_device(properties) if edition == "steam" else buttons is HORIPAD
            )
            candidates.append((not preferred, path, meta, buttons))
        except (OSError, UnicodeError):
            continue
    for _, path, meta, buttons in sorted(candidates):
        try:
            fd = os.open(
                path, os.O_RDONLY | os.O_CLOEXEC | os.O_NONBLOCK | os.O_NOFOLLOW
            )
            opened = os.fstat(fd)
            if (opened.st_rdev, opened.st_ino) == (meta.st_rdev, meta.st_ino):
                return (fd, buttons) if with_map else fd
            os.close(fd)
        except (OSError, UnicodeError):
            continue
    return None


class Controller:
    def __init__(self, window, glib, command, edition="gamecube"):
        self.edition = edition
        self.window = window
        self.glib = glib
        self.command = command
        self.fd = None
        self.link = None
        self.watch = None
        self.state = {}
        self.buttons = BUTTONS
        window.connect("notify::is-active", lambda *_: self.sync())
        window.connect("destroy", lambda *_: self.close())
        glib.timeout_add(900, self.sync)

    def close(self):
        if self.watch is not None:
            self.glib.source_remove(self.watch)
            self.watch = None
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None
        self.state.clear()
        if self.link:
            link = self.link
            self.link = None
            link.stdin.close()

            def reap():
                if link.poll() is None:
                    link.terminate()
                return link.poll() is None

            self.glib.timeout_add(1200, reap)

    def read(self, fd, condition):
        try:
            events = os.read(fd, EVENT.size * 64)
            if not events or not self.window.is_active():
                raise BrokenPipeError
            buttons = edges(events, self.state, self.buttons)
            if buttons and os.write(self.link.stdin.fileno(), buttons) != len(buttons):
                raise BrokenPipeError
            return True
        except (OSError, ValueError, struct.error):
            self.watch = None
            self.close()
            return False

    def sync(self):
        if not self.window.is_active():
            self.close()
            return True
        if self.link and self.link.poll() is not None:
            self.close()
        if self.fd is None:
            controller = device(with_map=True, edition=self.edition)
            if controller is not None:
                self.fd, self.buttons = controller
                try:
                    self.link = subprocess.Popen(
                        self.command,
                        stdin=subprocess.PIPE,
                        stdout=subprocess.DEVNULL,
                        bufsize=0,
                    )
                    os.set_blocking(self.link.stdin.fileno(), False)
                    glib = self.glib
                    self.watch = glib.io_add_watch(
                        self.fd,
                        glib.PRIORITY_DEFAULT,
                        glib.IO_IN | glib.IO_HUP | glib.IO_ERR,
                        self.read,
                    )
                except OSError:
                    self.close()
        return True
