"""Resize the viewer's virtio virtual output to the private console allocation."""

import re
import subprocess
import sys


def run(*args):
    return subprocess.check_output(["xrandr", *map(str, args)], text=True)


def resize(w, h):
    if not (320 <= w <= 8192 and 200 <= h <= 8192):
        return
    status = run("--query")
    output = re.search(
        r"^(Virtual-\d+) connected (?:primary )?(\d+)x(\d+)\+", status, re.M
    )
    if not output or (int(output[2]), int(output[3])) == (w, h):
        return
    connector = output[1]
    wanted = f"{w}x{h}"
    previous = f"deck-console-{output[2]}x{output[3]}"
    if not re.search(r"^\s+" + wanted + r"\s", status, re.M):
        wanted = "deck-console-" + wanted
        if wanted not in status:
            # Only synthesize timings for the emulated output; virtio accepts odd active widths.
            total_w, total_h = w + 160, h + 36
            run(
                "--newmode",
                wanted,
                f"{total_w * total_h * 60 / 1e6:.3f}",
                w,
                w + 48,
                w + 80,
                total_w,
                h,
                h + 3,
                h + 9,
                total_h,
                "+hsync",
                "-vsync",
            )
            run("--addmode", connector, wanted)
    run("--output", connector, "--mode", wanted)
    if previous in status:
        run("--delmode", connector, previous)
        run("--rmmode", previous)


if __name__ == "__main__":
    resize(int(sys.argv[1]), int(sys.argv[2]))
