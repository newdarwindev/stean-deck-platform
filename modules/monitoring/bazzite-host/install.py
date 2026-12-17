"""Install shared controls and extend the original physical Bazzite panel in place."""
import argparse
import os
from pathlib import Path
import re
import shutil
import tempfile
import time

FILES = ("metrics.py", "controls.py", "controls.lua", "performance.lua")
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
    updated = augment(original.read_text())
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


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--config-dir", type=Path, default=Path.home() / ".config/conky")
    p.add_argument("--check", action="store_true")
    args = p.parse_args()
    backup = install(args.config_dir, args.check)
    print(f"Backup: {backup}" if backup else "Original host settings and integration anchors verified")


if __name__ == "__main__":
    main()
