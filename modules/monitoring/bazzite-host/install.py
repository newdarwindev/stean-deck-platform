"""Install read-only telemetry into the original physical Bazzite panel in place."""
import argparse
import hashlib
import os
from pathlib import Path
import re
import tempfile
import time

FILES = ("metrics.py", "controls.lua", "performance.lua", "system.lua")
MARKER = "STEAN_BAZZITE_TELEMETRY_V1"
LEGACY_ASSETS = "stean-bazzite-host"
GENERATION = re.compile(r"stean-bazzite-host-[a-f0-9]{64}")
START = "conky.text = [=[\n"


def sampler(assets):
    return '${texeci 10 /usr/bin/python3 "$HOME/.config/conky/' + assets + '/metrics.py" --panel}'


def lua_hook(assets):
    return "  lua_load = os.getenv('HOME') .. '/.config/conky/" + assets + "/controls.lua',"


SAMPLER = sampler(LEGACY_ASSETS)
PERFORMANCE = '${voffset 514} \n'
TAIL = '${endif}\n${voffset 22} \n]=]\n'
HEADER = ('${voffset 70}' + SAMPLER + '\n'
          '${if_match ${lua stean_host_view} == 0}')
HARDWARE = '${texeci 10 /usr/bin/python3 "$HOME/.config/conky/metrics.py" hardware}'


def augment(original, home):
    if MARKER in original:
        validate(original)
        return original
    if "lua_mouse_hook" in original or "lua_draw_hook_post" in original:
        raise ValueError("Existing Conky hooks require manual reconciliation")
    hooks = (
        f"  -- {MARKER}\n"
        f"{lua_hook(LEGACY_ASSETS)}\n"
        "  lua_draw_hook_post = 'stean_host_buttons',\n"
        "  lua_mouse_hook = 'stean_host_click',"
    )
    storage = str(home / ".config/conky/storage.lua")
    forms = (f"  lua_load = '{storage}',", f'  lua_load = "{storage}",',
             "  lua_load = os.getenv('HOME') .. '/.config/conky/storage.lua',")
    matches = [line for line in original.splitlines() if line in forms]
    config, n = (original.replace(matches[0], hooks, 1), 1) if len(matches) == 1 else (original, 0)
    start = START
    if n != 1 or config.count(start) != 1 or config.count("]=]") != 1:
        raise ValueError("The existing Bazzite configuration has unrecognized anchors")
    settings, _, body = config.partition(start)
    body, _, finish = body.partition("]=]")
    if finish.strip():
        raise ValueError("The existing Bazzite configuration contains additional Lua code")
    # Keep original fields and graph series, using a compact font and shorter graphs.
    settings = re.sub(r"(?m)^  gap_y = [0-9]+,$", "  gap_y = 14,", settings)
    settings = settings.replace("Noto Sans:pixelsize=12", "Noto Sans:pixelsize=10")
    body = re.sub(r"pixelsize=(12|13|14|18|19)", lambda m: "pixelsize=" + {
        "12": "10", "13": "10", "14": "11", "18": "14", "19": "15"
    }[m[1]], body)
    body = re.sub(r"((?:cpu|downspeed|upspeed)graph[^\n}]*?)\b15,", r"\g<1>10,", body)
    return (settings + start + HEADER + body + '${else}\n' + PERFORMANCE + TAIL).replace("Noto Sans", "DejaVu Sans").replace("Adwaita Mono", "DejaVu Sans Mono")


SYSTEM_MARKER = "-- STEAN_BAZZITE_SYSTEM_V1"
SYSTEM_GRAPH = (
    '${color2}${font DejaVu Sans:bold:pixelsize=9}CPU HISTORY'
    '${goto 113}RAM HISTORY${goto 226}GPU HISTORY${goto 339}VRAM HISTORY${font}${color}\n'
    '${color1}${cpugraph 9,103 244A60 72DCEB -t}'
    '${goto 113}${color3}${memgraph 9,103 274D43 9AE6B4 -t}'
    '${goto 226}${color4}${if_match ${lua stean_system_has GPU} == 1}'
    '${lua_graph stean_system_gpu_graph 9,103 392652 C6A0F6 100 -t}${else}n/a${endif}'
    '${goto 339}${color5}${if_match ${lua stean_system_has VRAM} == 1}'
    '${lua_graph stean_system_vram_graph 9,103 493C27 F5C784 100 -t}${else}n/a${endif}${color}'
)


def augment_system(config, home):
    """Upgrade specifically the recognized physical System text, leaving Performance byte-for-byte."""
    if SYSTEM_MARKER in config:
        return config
    markers = {
        '${color2}${cpugraph 10,440 244A60 72DCEB -t}${color}\n': '',
        '${color2}Swap ${swap} / ${swapmax}${alignr}Load ${loadavg 1}':
            '${color2}Swap ${swap} / ${swapmax}${alignr}Load ${loadavg 1}\n'+SYSTEM_GRAPH,
        HARDWARE: HARDWARE + '\n${color2}${lua stean_system_thermals}${color}',
        'BUSY${alignr}CPU    RAM': '${color1}${font DejaVu Sans:bold:pixelsize=10}BUSIEST${font}'
            '${alignr}CPU %     RAM %${color}',
        '${top name 1}': '${lua stean_system_process 1}',
        '${top name 2}': '${lua stean_system_process 2}',
    }
    # Match only the expected legacy collector rooted in the current HOME.
    legacy = '${texeci 10 /usr/bin/python3 ' + str(home / ".config/conky/metrics.py") + ' hardware}'
    quoted = '${texeci 10 /usr/bin/python3 "' + str(home / ".config/conky/metrics.py") + '" hardware}'
    forms = (HARDWARE, legacy, quoted)
    if sum(config.count(form) for form in forms) != 1:
        raise ValueError("Unrecognized System hardware collector: no files changed")
    config = config.replace(legacy, HARDWARE, 1).replace(quoted, HARDWARE, 1)
    cpu = re.search(r"(?m)^([^\n]*}  CPU\$\{font\}[^\n]*)\n([^\n]*\$\{cpubar 5\}[^\n]*)\n"
                    r"([^\n]*cpu cpu8[^\n]*)\n"
                    r"([^\n]*\$\{cpugraph 10,440 244A60 72DCEB -t\}[^\n]*)\n"
                    r"([^\n]*}  RAM\$\{font\}[^\n]*)\n([^\n]*\$\{membar 5\}[^\n]*)\n", config)
    if cpu is None or any(config.count(old)!=1 for old in markers):
        raise ValueError("Unrecognized System layout: no files changed")
    cpu_title, cpu_bar, cores, _, ram_title, ram_bar = cpu.groups()
    cpu_title=cpu_title.replace("${alignr}", "  ")
    ram_title=ram_title.replace("${alignr}", "  ")
    pair=(cpu_title+"${goto 226}"+ram_title+"\n"+
          cpu_bar.replace("${cpubar 5}","${cpubar 5,209}")+"${goto 226}"+
          ram_bar.replace("${membar 5}","${membar 5,209}")+"\n"+cores+"\n")
    config=config[:cpu.start()]+pair+config[cpu.end():]
    markers.pop('${color2}${cpugraph 10,440 244A60 72DCEB -t}${color}\n')
    for old,new in markers.items():
        config=config.replace(old,new,1)
    # Elevate only named System section labels; native readings stay unchanged.
    for label in ("GPU & THERMALS", "STORAGE", "CONTAINERS & VMs", "BATTERY", "NETWORK"):
        config=config.replace("DejaVu Sans:style=SemiBold:pixelsize=10}"+label+"${font}",
                              "DejaVu Sans:bold:pixelsize=11}"+label+"${font}",1)
    config=config.replace("DejaVu Sans:bold:pixelsize=14}  BAZZITE",
                          "DejaVu Sans:bold:pixelsize=16}  BAZZITE",1)
    return config.replace('  -- '+MARKER, '  -- '+MARKER+'\n  '+SYSTEM_MARKER,1)


PRESENTATION_MARKER = "-- STEAN_BAZZITE_TELEMETRY_PRESENTATION_V1"

def presentation(config):
    """Apply the right-hand telemetry palette and local System-label typography."""
    if PRESENTATION_MARKER in config or MARKER not in config:
        return config
    literals = {
        "  own_window_colour = '111722',": "  own_window_colour = '101721',",
        "  color2 = 'AAB8CB',": "  color2 = 'B7C7D9',",
        "DejaVu Sans:bold:pixelsize=16}  BAZZITE": "DejaVu Sans:bold:pixelsize=13}  BAZZITE SYSTEM",
        "DejaVu Sans:bold:pixelsize=10}BUSIEST": "DejaVu Sans:bold:pixelsize=10}HOST PROCESSES",
    }
    for old, new in literals.items():
        if config.count(old) == 1:
            config = config.replace(old,new,1)
    return config.replace('  -- ' + MARKER, '  -- ' + MARKER + '\n  ' + PRESENTATION_MARKER, 1)


def validate(config):
    """Validate an installed full wrapper and return its single asset generation."""
    settings, separator, body = config.partition(START)
    hooks = re.findall(
        r"(?m)^  lua_load = os.getenv\('HOME'\) \.\. '/\.config/conky/"
        r"(stean-bazzite-host(?:-[a-f0-9]{64})?)/controls\.lua',$", settings)
    if len(hooks) != 1 or not separator or config.count(START) != 1:
        raise ValueError("Unrecognized telemetry hooks: no files changed")
    assets = hooks[0]
    if not all(
        len(re.findall(r"(?m)^\s*" + key + r"\s*=", settings)) == 1
        and settings.splitlines().count(f"  {key} = '{value}',") == 1
        for key, value in (("lua_draw_hook_post", "stean_host_buttons"),
                           ("lua_mouse_hook", "stean_host_click"))
    ) or len(re.findall(r"(?m)^\s*lua_load\s*=", settings)) != 1:
        raise ValueError("Unrecognized telemetry hooks: no files changed")
    if not all(settings.splitlines().count(marker) == 1 for marker in
               ("  -- " + MARKER, "  " + SYSTEM_MARKER, "  " + PRESENTATION_MARKER)):
        raise ValueError("Unrecognized telemetry markers: no files changed")
    header = HEADER.replace(SAMPLER, sampler(assets), 1)
    performance = "${else}\n" + PERFORMANCE + TAIL
    if (not body.startswith(header) or not body.endswith(performance)
            or body.count(sampler(assets)) != 1 or body.count("--panel}") != 1
            or body.count("${if_match ${lua stean_host_view} == 0}") != 1
            or body.count("]=]") != 1):
        raise ValueError("Unrecognized sampler or Performance wrapper: no files changed")
    system = body[len(header):-len(performance)]
    if not all(system.count(value) == 1 for value in (
        SYSTEM_GRAPH, HARDWARE, "${lua stean_system_thermals}",
        "${lua stean_system_process 1}", "${lua stean_system_process 2}",
        "${cpubar 5,209}", "${membar 5,209}",
    )):
        raise ValueError("Unrecognized System view: no files changed")
    # Ignore nested expression braces while requiring balanced Conky conditionals.
    seen_else = []
    for token in re.findall(r"\$\{(if_[a-z_]+|else|endif)(?:[ }])", system):
        if token.startswith("if_"):
            seen_else.append(False)
        elif not seen_else or (token == "else" and seen_else[-1]):
            raise ValueError("Unrecognized System conditional: no files changed")
        elif token == "endif":
            seen_else.pop()
        else:
            seen_else[-1] = True
    if seen_else:
        raise ValueError("Unrecognized System conditional: no files changed")
    return assets


def generation_name(payloads):
    digest = hashlib.sha256()
    for name in FILES:
        digest.update(name.encode() + b"\0" + hashlib.sha256(payloads[name]).digest())
    return LEGACY_ASSETS + "-" + digest.hexdigest()


def check_generation(path, expected=None):
    if path.is_symlink() or not path.is_dir():
        raise ValueError("Missing or unsafe telemetry asset generation: no files changed")
    payloads = {}
    for name in FILES:
        asset = path / name
        if asset.is_symlink() or not asset.is_file():
            raise ValueError("Missing or unsafe telemetry asset: no files changed")
        payloads[name] = asset.read_bytes()
    if GENERATION.fullmatch(path.name):
        if (set(p.name for p in path.iterdir()) != set(FILES)
                or generation_name(payloads) != path.name or (expected is not None and payloads != expected)):
            raise ValueError("Telemetry asset generation differs from its fingerprint: no files changed")


def write_file(path, payload):
    with path.open("xb") as stream:
        stream.write(payload)
        stream.flush()
        os.fsync(stream.fileno())


def replace_config(path, payload, old_bytes):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        tmp = Path(stream.name)
        try:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
            os.fchmod(stream.fileno(), path.stat().st_mode & 0o777)
            if path.is_symlink() or path.read_bytes() != old_bytes:
                raise ValueError("Conky configuration changed before activation; no overwrite")
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)


def install(config, check=False, source=Path(__file__).parent, home=None):
    original = config / "conky.conf"
    if config.is_symlink() or original.is_symlink():
        raise ValueError("Refusing an unexpected symlink")
    home = Path.home() if home is None else home
    if not (config / "storage.lua").is_file() or not (home / ".config/conky/metrics.py").is_file():
        raise ValueError("Existing Conky storage or hardware collector is missing: no files changed")
    old_bytes = original.read_bytes()
    before = old_bytes.decode()
    active = validate(before) if MARKER in before else None
    if active is not None:
        check_generation(config / active)
    updated = presentation(augment_system(augment(before, home), home))
    previous = validate(updated)
    payloads = {name: (source / name).read_bytes() for name in FILES}
    release = generation_name(payloads)
    target = config / release
    updated = updated.replace(lua_hook(previous), lua_hook(release), 1).replace(sampler(previous), sampler(release), 1)
    if validate(updated) != release:
        raise ValueError("Incomplete telemetry layout: no files changed")
    if target.exists() or target.is_symlink():
        check_generation(target, payloads)
    if check:
        return None

    backup = config / f"stean-bazzite-backup-{time.time_ns()}"
    backup.mkdir(mode=0o700)
    write_file(backup / original.name, old_bytes)
    os.chmod(backup / original.name, original.stat().st_mode & 0o777)
    try:
        if not target.exists():
            with tempfile.TemporaryDirectory(dir=config, prefix=".stean-telemetry-") as work:
                staged = Path(work) / release
                staged.mkdir(mode=0o700)
                for name, payload in payloads.items():
                    write_file(staged / name, payload)
                check_generation(staged, payloads)
                os.rename(staged, target)
        check_generation(target, payloads)
        # This single switch changes all four assets together. Previous versions
        # remain available to any still-running renderer and for exact rollback.
        replace_config(original, updated.encode(), old_bytes)
    except OSError as exc:
        raise OSError(f"Telemetry install did not complete. Previous configuration: {backup}: {exc}") from exc
    return backup


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--check", action="store_true")
    args = p.parse_args()
    try:
        backup = install(Path.home() / ".config/conky", args.check)
    except (ValueError, OSError) as exc:
        p.exit(1, f"{exc}\n")
    print(f"Backup: {backup}" if backup else "Original host settings and integration anchors verified")


if __name__ == "__main__":
    main()
