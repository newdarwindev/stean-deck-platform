"""Build every game from the fixture catalog and finish it in real Emacs."""

from collections import deque
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "modules/telemetry"))
from mock_sources import entries, source


def shortest(initial, won, moves):
    todo = deque([(initial, [])])
    visited = {initial}
    while todo:
        state, path = todo.popleft()
        if won(state):
            return path
        for key, next_state in moves(state):
            if next_state not in visited:
                todo.append((next_state, path + [key]))
                visited.add(next_state)
    raise AssertionError("The board has no solution")


def pour(data):
    caps, goal = data[:-1], data[-1]
    choices = (
        [(-1, 0), (-1, 1), (0, 1), (0, -1), (1, -1), (1, 0)]
        if len(caps) == 2
        else [(0, 1), (1, 2), (2, 0), (0, 2), (1, 0), (2, 1)]
    )

    def moves(jugs):
        for i, (src, dst) in enumerate(choices):
            result = list(jugs)
            n = min(
                100 if src < 0 else jugs[src], 100 if dst < 0 else caps[dst] - jugs[dst]
            )
            if src >= 0:
                result[src] -= n
            if dst >= 0:
                result[dst] += n
            yield i, tuple(result)

    return shortest(
        (0, 0) if len(caps) == 2 else (caps[0], 0, 0),
        lambda j: j.count(goal) == len(caps) - 1,
        moves,
    )


def trail(mode):
    walls = {
        1: {14, 15, 20, 27, 28, 32, 52, 56, 57, 64, 69, 70},
        2: {14, 15, 16, 20, 21, 22, 50, 51, 52, 56, 57, 58},
    }.get(mode, set())

    def moves(state):
        body, stars = state
        y, x = divmod(body[0], 12)
        for key, u, v in [
            ("left", x - 1, y),
            ("right", x + 1, y),
            ("up", x, y - 1),
            ("down", x, y + 1),
        ]:
            if mode == 1 and not (0 <= u < 12 and 0 <= v < 7):
                continue
            cell = u % 12 + 12 * (v % 7)
            if mode == 4 and cell in {25, 58}:
                cell = 83 - cell
            if cell in body[:-1] or cell in walls:
                continue
            hit = cell in (stars[:1] if mode == 2 else stars)
            next_body = (cell,) + (body if hit else body[:-1])
            if hit and mode == 3:
                next_body = next_body[::-1]
            yield key, (next_body, tuple(i for i in stars if not hit or i != cell))

    # Aim at each successive star to keep the search bounded.
    body, stars = (41, 40, 39), (18, 31, 66, 73, 9)
    path = []
    while stars:
        segment = shortest((body, stars), lambda s: len(s[1]) < len(stars), moves)
        for k in segment:
            body, stars = dict(moves((body, stars)))[k]
        path.extend(segment)
    return path


class EmacsGames(unittest.TestCase):
    def test_every_game_has_a_distinct_buffer_and_prefix(self):
        games = entries("elisp")
        self.assertEqual(len(games), 30)
        self.assertEqual(len({r["title"] for r in games.values()}), 30)
        for name, item in games.items():
            lang, hint, text = source("elisp", name)
            self.assertEqual(lang, "emacs-lisp")
            self.assertEqual(item["body"], hint)
            self.assertIn(f"(defun stean-{name}-open ()", text)
            self.assertIn(f"*Stean • {item['title']}*", text)
            self.assertNotRegex(
                text, r"@[A-Z]+@|\bsd-|shell-command|call-process|url-retrieve"
            )

    @unittest.skipUnless(shutil.which("emacs"), "Requires GNU Emacs")
    def test_complete_in_emacs(self):
        emacs = shutil.which("emacs")
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            files = []
            case = []
            for name, item in entries("elisp").items():
                file = folder / (name + ".el")
                file.write_text(source("elisp", name)[2], encoding="utf-8")
                files.append(str(file))
                engine = item["engine"]
                path = (
                    trail(item["mode"])
                    if engine == "trails"
                    else pour(item["data"])
                    if engine == "pour"
                    else []
                )
                case.append(f'("{name}" {engine} ({" ".join(map(str, path))}))')
            runner = Path(__file__).with_name("play_emacs.el")
            env = {**os.environ, "HOME": tmp, "LC_ALL": "C.UTF-8"}

            def check(*args):
                result = subprocess.run(
                    [emacs, "-Q", "--batch", *args],
                    cwd=tmp,
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=75,
                )
                self.assertEqual(
                    result.returncode, 0, (result.stdout + result.stderr)[-2400:]
                )
                return result.stdout

            check(
                "--eval",
                "(setq byte-compile-error-on-warn t)",
                "-f",
                "batch-byte-compile",
                *files,
            )
            for suffix in (".el", ".elc"):
                output = check(
                    "--load",
                    str(runner),
                    "--eval",
                    f"""(stean-test-all '({" ".join(case)}) "{suffix}")""",
                )
                self.assertEqual(output.count("PASS "), 30, output[-200:])


if __name__ == "__main__":
    unittest.main()
