"""Install shared controls and extend the original physical Bazzite panel in place."""
import argparse
import os
from pathlib import Path
import re
import shutil
import tempfile
import time

FILES = ("metrics.py", "controls.py", "controls.lua", "performance.lua", "system.lua")
MARKER = "STEAN_BAZZITE_INTEGRATED_V4"
PRIOR_MARKER = "STEAN_BAZZITE_INTEGRATED_V2"
V3_MARKER = "STEAN_BAZZITE_INTEGRATED_V3"
SAMPLER = '${texeci 10 /usr/bin/python3 "$HOME/.config/conky/stean-bazzite-host/metrics.py" --panel}'
PERFORMANCE = '${voffset 514} \n'
TAIL = '${endif}\n${voffset 22} \n]=]\n'
HEADER = ('${voffset 70}' + SAMPLER + '\n'
          '${color1}${lua stean_host_status}${color}\n'
          '${if_match ${lua stean_host_view} == 0}')


def augment(original):
    if MARKER in original:
        return original
    if PRIOR_MARKER in original or V3_MARKER in original:
        a = ('${else}\n${color1}GPU / THERMALS / TOP PROCESSES${color}\n'
             if PRIOR_MARKER in original else '${else}\n' + SAMPLER + '\n')
        b = '${endif}\n]=]'
        if original.count(a) != 1 or original.count(b) != 1 or original.count('${voffset 100}\n') != 1:
            raise ValueError("The existing integrated performance view has unrecognized anchors")
        head, _, rest = original.partition(a)
        _, _, tail = rest.partition(b)
        head = head.replace(PRIOR_MARKER, MARKER, 1).replace(V3_MARKER, MARKER, 1)
        head = head.replace('${voffset 100}\n', '${voffset 70}' + SAMPLER + '\n', 1)
        return (head + '${else}\n' + PERFORMANCE + TAIL + tail.lstrip('\n')).replace("Noto Sans", "DejaVu Sans").replace("Adwaita Mono", "DejaVu Sans Mono")
    if "lua_mouse_hook" in original or "lua_draw_hook_post" in original:
        raise ValueError("Existing Conky hooks require manual reconciliation")
    hooks = (
        f"  -- {MARKER}\n"
        "  lua_load = os.getenv('HOME') .. '/.config/conky/stean-bazzite-host/controls.lua',\n"
        "  lua_draw_hook_post = 'stean_host_buttons',\n"
        "  lua_mouse_hook = 'stean_host_click',"
    )
    config, n = re.subn(r"(?m)^  lua_load = ['\"][^'\"]+/storage\.lua['\"],$",
                        lambda _: hooks, original)
    start = "conky.text = [=[\n"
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


def augment_system(config):
    """Upgrade specifically the recognized physical System text, leaving Performance byte-for-byte."""
    if SYSTEM_MARKER in config:
        return config
    markers = {
        '${color2}${cpugraph 10,440 244A60 72DCEB -t}${color}\n': '',
        '${color2}Swap ${swap} / ${swapmax}${alignr}Load ${loadavg 1}':
            '${color2}Swap ${swap} / ${swapmax}${alignr}Load ${loadavg 1}\n'+SYSTEM_GRAPH,
        '${texeci 10 /usr/bin/python3 /var/home/standart/.config/conky/metrics.py hardware}':
            '${texeci 10 /usr/bin/python3 /var/home/standart/.config/conky/metrics.py hardware}\n'
            '${color2}${lua stean_system_thermals}${color}',
        'BUSY${alignr}CPU    RAM': '${color1}${font DejaVu Sans:bold:pixelsize=10}BUSIEST${font}'
            '${alignr}CPU %     RAM %${color}',
        '${top name 1}': '${lua stean_system_process 1}',
        '${top name 2}': '${lua stean_system_process 2}',
    }
    cpu = re.search(r"(?m)^([^\n]*}  CPU\$\{font\}[^\n]*)\n([^\n]*\$\{cpubar 5\}[^\n]*)\n"
                    r"([^\n]*cpu cpu8[^\n]*)\n"
                    r"([^\n]*\$\{cpugraph 10,440 244A60 72DCEB -t\}[^\n]*)\n"
                    r"([^\n]*}  RAM\$\{font\}[^\n]*)\n([^\n]*\$\{membar 5\}[^\n]*)\n", config)
    if cpu is None or any(config.count(old)!=1 for old in markers):
        return config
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




PRESENTATION_MARKER = "-- STEAN_BAZZITE_KEYCAP_PRESENTATION_V1"

def presentation(config):
    """Apply the right-hand keycap palette and local System-label typography."""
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


def replace(path, payload):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(payload)
    if path.exists():
        os.chmod(f.name, path.stat().st_mode & 0o777)
    os.replace(f.name, path)


def install(config, check=False, source=Path(__file__).parent):
    original = config / "conky.conf"
    target = config / "stean-bazzite-host"
    if any(p.is_symlink() for p in (config, original, target)):
        raise ValueError("Refusing an unexpected symlink")
    updated = presentation(augment_system(augment(original.read_text())))
    if check:
        return None
    backup = config / f"stean-bazzite-backup-{time.time_ns()}"
    backup.mkdir(mode=0o700)
    shutil.copy2(original, backup / original.name)
    if target.exists():
        shutil.copytree(target, backup / target.name)
    target.mkdir(mode=0o700, exist_ok=True)
    for name in FILES:
        replace(target / name, (source / name).read_bytes())
    replace(original, updated.encode())
    return backup


def install_system(config, check=False, source=Path(__file__).parent):
    original = config / "conky.conf"
    target = config / "stean-bazzite-host"
    if not target.is_dir() or any(p.is_symlink() for p in (config, original, target)):
        raise ValueError("Missing or unsafe integrated Bazzite dashboard")
    before = original.read_text()
    after = presentation(augment_system(before))
    if MARKER not in after or SYSTEM_MARKER not in after:
        raise ValueError("Unrecognized System view: no files changed")
    if check:
        return None
    backup = config / f"stean-bazzite-system-backup-{time.time_ns()}"
    backup.mkdir(mode=0o700)
    shutil.copy2(original, backup / original.name)
    for name in ("controls.lua","system.lua"):
        if (target / name).exists():
            shutil.copy2(target / name, backup / name)
        replace(target / name, (source / name).read_bytes())
    replace(original, after.encode())
    return backup


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--config-dir", type=Path, default=Path.home() / ".config/conky")
    p.add_argument("--check", action="store_true")
    p.add_argument("--system-only", action="store_true")
    args = p.parse_args()
    run = install_system if args.system_only else install
    backup = run(args.config_dir, args.check)
    print(f"Backup: {backup}" if backup else "Original host settings and integration anchors verified")


if __name__ == "__main__":
    main()
