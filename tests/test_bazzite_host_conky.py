import importlib.util
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "modules/monitoring/bazzite-host"


def load(name):
    spec = importlib.util.spec_from_file_location("host_" + name, ROOT / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class BazziteHostConky(unittest.TestCase):
    def test_label_does_not_expose_options_or_paths(self):
        m = load("metrics")
        self.assertEqual(m.label("python3", ["python3", "-u", "/private/render.py", "--token=secret"]), "render.py")
        self.assertEqual(m.label("python3", ["python3", "-c", "secret"]), "python3")
        self.assertEqual(m.label("qemu-system-x86", ["qemu", "-name", "guest=sdp-left,debug-threads=on"]), "QEMU sdp-left")
        self.assertEqual(m.spark([None, 0, 100]), "·▁█")

    def test_python_and_qemu_identifiers_cover_option_forms_without_arguments(self):
        m = load("metrics")
        self.assertEqual(m.label("python3.14", ["python3.14", "-uB", "-X", "dev", "/tmp/voice_worker.pyz",
                                               "private_argument"]), "voice_worker.pyz")
        self.assertEqual(m.label("python3", ["python3", "-Wignore", "-m", "project.worker", "--private"]),
                         "project.worker")
        self.assertEqual(m.label("python3", ["python3", "-c", "secret.py"]), "python3")
        self.assertEqual(m.label("qemu-system-x86", ["qemu", "-name=guest=sdp-left,debug-threads=on"]),
                         "QEMU sdp-left")
        self.assertEqual(m.label("qemu-system-x86", ["qemu", "-name", "guest=/private/path"]), "qemu-system-x86")

    def test_host_history_and_named_thermal_limits_are_measured(self):
        m = load("metrics")
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            proc, sys = root/"proc", root/"sys"
            proc.mkdir()
            (proc/"stat").write_text("cpu 30 0 10 50 10 0 0 0\n")
            (proc/"meminfo").write_text("MemTotal: 1000 kB\nMemAvailable: 400 kB\n")
            for idx, (chip, label, temperature, crit) in enumerate((
                    ("k10temp", "Tctl", "70000", None), ("amdgpu", "edge", "60000", None),
                    ("nvme", "Composite", "48000", "88000"))):
                p = sys/"class"/"hwmon"/f"hwmon{idx}"
                p.mkdir(parents=True)
                for name,value in (("name", chip), ("temp1_label", label),
                                   ("temp1_input", temperature), ("temp1_crit", crit)):
                    if value is not None:
                        (p/name).write_text(value)
            _, before = m.sample(proc, sys)
            (proc/"stat").write_text("cpu 40 0 10 60 10 0 0 0\n")
            (proc/"meminfo").write_text("MemTotal: 1000 kB\nMemAvailable: 300 kB\n")
            _, current = m.sample(proc, sys, before)
            self.assertEqual(current["hist"]["CPU"], [None, 50])
            self.assertEqual(current["hist"]["RAM"], [60, 70])
            self.assertIn(("temp", "GPU", "60.0", "", "edge"), current["display"])
            self.assertIn(("temp", "SSD", "48.0", "88.0", "Composite"), current["display"])

    def fixture(self, home):
        return r"""conky.config = {
  lua_load = 'DYNAMIC_HOME/.config/conky/storage.lua',
  own_window_colour = '111722',
}
conky.text = [=[
${font panel}  CPU${font}${alignr}${cpu}% ${freq_g}
${color1}${cpubar 5}${color}
1 ${cpu cpu1}% 8 ${cpu cpu8}%
${color2}${cpugraph 10,440 244A60 72DCEB -t}${color}
${font panel}  RAM${font}${alignr}${mem} / ${memmax} ${memperc}%
${color3}${membar 5}${color}
${color2}Swap ${swap} / ${swapmax}${alignr}Load ${loadavg 1}
${texeci 10 /usr/bin/python3 DYNAMIC_HOME/.config/conky/metrics.py hardware}
legacy storage
legacy runtimes
legacy battery
legacy networking
BUSY${alignr}CPU    RAM
${top name 1}${alignr}${top cpu 1}% ${top mem 1}%
${top name 2}${alignr}${top cpu 2}% ${top mem 2}%
]=]
""".replace("DYNAMIC_HOME", str(home))

    def test_install_preserves_both_tabs_and_original_for_rollback(self):
        m = load("install")
        with tempfile.TemporaryDirectory(prefix="Bazzite fixture ") as d:
            home = Path(d) / "Test User"
            config = home / ".config/conky"
            config.mkdir(parents=True)
            for asset in ("storage.lua", "metrics.py"):
                (config / asset).touch()
            f = config / "conky.conf"
            original = self.fixture(home)
            f.write_text(original)
            self.assertIsNone(m.install(config, check=True, home=home))
            self.assertEqual(sorted(p.name for p in config.iterdir()),
                             ["conky.conf", "metrics.py", "storage.lua"])
            self.assertEqual(f.read_text(), original)
            backup = m.install(config, home=home)
            self.assertEqual((backup / "conky.conf").read_text(), original)
            upgraded = f.read_text()
            self.assertNotIn(str(home), upgraded)
            self.assertIn(m.HARDWARE, upgraded)
            self.assertIn("stean_host_view", upgraded)
            self.assertEqual(set(p.name for p in (config/"stean-bazzite-host").iterdir()), set(m.FILES))
            second = m.install(config, home=home)
            self.assertEqual(f.read_text(), upgraded)
            self.assertEqual((second / "conky.conf").read_text(), upgraded)
            self.assertEqual(
                (second/"stean-bazzite-host/controls.lua").read_bytes(),
                (config/"stean-bazzite-host/controls.lua").read_bytes(),
            )
        self.assertIn(m.SYSTEM_MARKER, upgraded)
        for value in ("memgraph", "gpu_graph", "vram_graph", "cpu cpu8", "freq_g",
                      "stean_system_process 2", "top cpu 2", "top mem 2",
                      "legacy storage", "legacy runtimes", "legacy battery", "legacy networking"):
            self.assertIn(value, upgraded)
        self.assertTrue(upgraded.endswith("${else}\n"+m.PERFORMANCE+m.TAIL))
        self.assertEqual(m.augment_system(upgraded, Path("/irrelevant")), upgraded)

    def test_unknown_forms_refuse_before_writes_in_check_and_apply(self):
        m = load("install")
        with tempfile.TemporaryDirectory() as d:
            home = Path(d) / "new-user"
            config = home / ".config/conky"
            config.mkdir(parents=True)
            for asset in ("storage.lua", "metrics.py"):
                (config / asset).touch()
            known = self.fixture(home)
            f = config / "conky.conf"
            for unknown in (
                known.replace("BUSY", "changed layout"),
                known.replace(str(home), "/another/account"),
                known.replace("legacy storage", "${top name 1}"),
                known.replace("  lua_load =", "  lua_mouse_hook = 'another_panel',\n  lua_load ="),
            ):
                for check in (True, False):
                    with self.subTest(check=check):
                        f.write_text(unknown)
                        with self.assertRaisesRegex(ValueError, "(?i)unrecognized|existing conky hooks"):
                            m.install(config, check=check, home=home)
                        self.assertEqual(f.read_text(), unknown)
                        self.assertEqual(sorted(p.name for p in config.iterdir()),
                                         ["conky.conf", "metrics.py", "storage.lua"])

    def test_telemetry_palette_preserves_data_expressions_and_is_idempotent(self):
        m = load("install")
        before = ("  -- " + m.MARKER + "\n"
                  "  own_window_colour = '111722',\n"
                  "  color2 = 'AAB8CB',\n"
                  "DejaVu Sans:bold:pixelsize=16}  BAZZITE ${cpu} ${mem} ${top cpu 1}\n")
        after = m.presentation(before)
        self.assertIn(m.PRESENTATION_MARKER, after)
        self.assertIn("BAZZITE SYSTEM ${cpu} ${mem} ${top cpu 1}", after)
        self.assertEqual(m.presentation(after), after)




    @unittest.skipUnless(shutil.which("lua"), "Lua is needed for the headless draw and hit-map check")
    def test_two_tab_render_and_hit_map_without_external_commands(self):
        m = load("install")
        with tempfile.TemporaryDirectory() as d:
            home = Path(d)
            config = home / ".config/conky"
            config.mkdir(parents=True)
            for asset in ("storage.lua", "metrics.py"):
                (config / asset).touch()
            (config / "conky.conf").write_text(self.fixture(home))
            m.install(config, home=home)
            script = """
local drawn = {}
setmetatable(_G, {__index=function(_, key)
    if key:match("^cairo_") then return function() end end
    if key:match("^CAIRO_") then return 0 end
end})
package.preload.cairo = function() return {} end
package.preload.cairo_xlib = function() return {} end
function cairo_show_text(_, value) drawn[value] = true end
function cairo_text_extents() end
cairo_text_extents_t = {create=function() return {width=0, x_advance=0, x_bearing=0} end}
function conky_surface() return {} end
function conky_parse() return "" end
conky_window = {width=580,height=758}
os.execute = function() error("Telemetry must never spawn a command from a click") end
dofile(os.getenv("HOME") .. "/.config/conky/stean-bazzite-host/controls.lua")
local function click(x,y)
    return conky_stean_host_click({type="button_down",button="left",x=x,y=y})
end
conky_stean_host_buttons()
assert(conky_stean_host_view()==0 and drawn["System overview"])
assert(not drawn["GPU & PROCESSES"])
assert(not click(130,20))  -- title, never an action
assert(not click(289,718)) -- gap between tabs
assert(click(420,720) and conky_stean_host_view()==1)
conky_stean_host_buttons()
assert(drawn["GPU & PROCESSES"] and drawn["CPU HOST SHARE"] and drawn["GPU RESIDENT VRAM"])
for _, label in ipairs({"Launch","Relaunch","Run Acceptance"}) do assert(not drawn[label]) end
assert(click(140,720) and conky_stean_host_view()==0)
drawn={}
conky_stean_host_buttons()
assert(drawn["System overview"] and not drawn["GPU & PROCESSES"])
"""
            result = subprocess.run(
                ["lua", "-"], input=script, text=True, capture_output=True,
                env=dict(os.environ, HOME=str(home), XDG_RUNTIME_DIR=str(home)),
            )
            self.assertEqual(result.returncode, 0, result.stderr)
