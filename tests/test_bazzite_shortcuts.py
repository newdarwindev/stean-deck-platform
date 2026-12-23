"""The desktop legends and live web dashboard describe the same shortcuts."""

import shutil
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

MONITORING = Path(__file__).resolve().parents[1] / "modules/monitoring"
NATIVE = MONITORING / "bazzite-native-controls"
HOST = MONITORING / "bazzite-host"


class ShortcutLegends(unittest.TestCase):
    def test_web_lights_match_their_visible_shortcuts_and_destinations(self):
        page = (MONITORING.parent / "desktop/deck-live/web/index.html").read_text()
        matrix = page.split('<div class="matrix">', 1)[1].split("</section>", 1)[0]
        rows = {}
        for article in ET.fromstring("<div>" + matrix).findall("article"):
            target = " ".join("".join(article.find("h3").itertext()).split())
            rows[target] = []
            for shortcut in article.findall("div"):
                keycap = shortcut.find("kbd")
                self.assertEqual(shortcut.get("data-key"), keycap.text)
                rows[target].append((keycap.text, keycap.tail))
        self.assertEqual(
            rows,
            {
                "Bazzite": [("L1", "Workspace left"), ("R1", "Workspace right")],
                "Strix": [("R4", "Next workspace"), ("L4", "Screenshot")],
                "Strix incoming RDP": [("R5", "Next workspace"), ("L5", "Screenshot")],
            },
        )

    def test_native_card_keeps_the_chords_and_adds_the_matrix(self):
        svg = ET.parse(NATIVE / "shortcuts-grips.svg")
        rows = {}
        for label in svg.iter("{http://www.w3.org/2000/svg}text"):
            rows.setdefault(int(label.get("y")), []).append((int(label.get("x")), label.text))
        self.assertEqual(
            [[s for _, s in sorted(row)] for _, row in sorted(rows.items())],
            [
                ["Bazzite", "L1", "Workspace left", "R1", "Workspace right"],
                ["REAR BUTTONS", "LAN WebSocket · 8765"],
                ["Strix", "R4", "Next workspace", "L4", "Screenshot"],
                ["Strix incoming RDP", "R5", "Next workspace", "L5", "Screenshot"],
            ],
        )
        self.assertIn('url("shortcuts-grips.svg")', (NATIVE / "stylesheet.css").read_text())
        renderer = (NATIVE / "extension.js").read_text()
        self.assertIn("'Display','R1'", renderer)
        self.assertIn("'Workstation','STEAM'", renderer)

    @unittest.skipUnless(shutil.which("lua"), "Lua is needed to exercise Conky's draw hook")
    def test_conky_strip_on_both_tabs_at_normal_and_deck_scale(self):
        harness = """
package.loaded.cairo, package.loaded.cairo_xlib = true, true
local state = {meta={'meta', os.time()}, load={}, temp={}, deck_toggle='available'}
local script = loadfile(arg[1])
function dofile(path)
    if path:match('performance.lua$') then
        return {read=function() return state end, draw=function() end}
    elseif path:match('system.lua$') then return {install=function() end} end
end
setmetatable(_G, {__index=function(_, name)
    if name:match('^cairo_') then return function() end end
end})
function conky_surface() return {} end
function os.execute() error('Unexpected action from a shortcut label') end
local rows, x, y
function cairo_move_to(_, a, b) x,y=a,b end
function cairo_show_text(_, label)
    if y < 150 then
        assert(x >= 0 and x < conky_window.width)
        rows[y]=rows[y] or {}
        table.insert(rows[y], {x,label})
    end
end
script()
local function click(x,y)
    return conky_stean_host_click({type='button_down', button='left', x=x, y=y})
end
for _,geometry in ipairs({{464,728,12,99},{580,758,15,116}}) do
    local width,height,margin,limit=table.unpack(geometry)
    conky_window={width=width,height=height,text_start_y=margin}
    for view=0,1 do
        rows={}
        conky_stean_host_buttons()
        assert(conky_stean_host_view()==view)
        local seen={}
        for baseline, row in pairs(rows) do
            assert(baseline < limit, 'Status line covered')
            table.sort(row,function(a,b) return a[1]<b[1] end)
            local labels={}
            for i,cell in ipairs(row) do labels[i]=cell[2] end
            seen[labels[1]]=table.concat(labels,'|')
        end
        assert(seen['…']:match('…|%+|STEAM|.*|…|%+|R1|.*|L1|.*|R1'))
        assert(seen['Strix']:match('^Strix|R4|Next workspace|L4|Screenshot|LAN'))
        assert(seen['Strix incoming RDP']:match('^Strix incoming RDP|R5|Next workspace|L5|Screenshot|LAN'))
        for y=49,limit do
            for x=20,width-20,20 do assert(not click(x,y)) end
        end
        assert(click(view==0 and width-80 or 80, height-32))
    end
end
"""
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run(
                ["lua", "-", str(HOST / "controls.lua")],
                check=False,
                input=harness,
                text=True,
                capture_output=True,
                cwd=directory,
                timeout=5,
            )
        self.assertEqual(result.returncode, 0, result.stderr)
