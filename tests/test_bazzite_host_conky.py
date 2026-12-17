import importlib.util
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch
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
            active = m.validate(upgraded)
            self.assertEqual(set(p.name for p in (config/active).iterdir()), set(m.FILES))
            second = m.install(config, home=home)
            self.assertEqual(f.read_text(), upgraded)
            self.assertEqual((second / "conky.conf").read_text(), upgraded)
            m.replace_config(f, (backup / f.name).read_bytes(), f.read_bytes())
            self.assertEqual(f.read_text(), original)
            self.assertNotIn(active, f.read_text())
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

    def managed_fixture(self, home, module):
        config = home / ".config/conky"
        config.mkdir(parents=True)
        for asset in ("storage.lua", "metrics.py"):
            (config / asset).touch()
        (config / "conky.conf").write_text(self.fixture(home))
        module.install(config, home=home)
        return config

    def test_installed_wrapper_rejects_damage_before_check_or_apply(self):
        m = load("install")
        with tempfile.TemporaryDirectory() as d:
            home = Path(d)
            config = self.managed_fixture(home, m)
            f = config / "conky.conf"
            good = f.read_text()
            name = m.validate(good)
            before = sorted(p.name for p in config.iterdir())
            for damaged in (
                good.replace(m.sampler(name), ""),
                good.replace(m.sampler(name), m.sampler(m.LEGACY_ASSETS)),
                good.replace(m.PERFORMANCE, "${voffset 999} \n"),
                good.replace(m.TAIL, "${voffset 0} \n]=]\n"),
                good.replace(m.SYSTEM_GRAPH, ""),
                good.replace("legacy storage", "legacy storage${endif}"),
            ):
                f.write_text(damaged)
                for check in (True, False):
                    with self.subTest(check=check, damaged=damaged[-80:]):
                        with self.assertRaises(ValueError):
                            m.install(config, check=check, home=home)
                        self.assertEqual(f.read_text(), damaged)
                        self.assertEqual(sorted(p.name for p in config.iterdir()), before)
            f.write_text(good)
            (config/name/"system.lua").write_text("-- modified")
            with self.assertRaisesRegex(ValueError, "fingerprint"):
                m.install(config, check=True, home=home)

    def test_injected_stage_and_switch_failures_do_not_mix_active_assets(self):
        m = load("install")
        with tempfile.TemporaryDirectory() as d:
            home = Path(d)
            config = self.managed_fixture(home, m)
            f = config / "conky.conf"
            before = f.read_bytes()
            active = m.validate(before.decode())
            prior = {n: (config/active/n).read_bytes() for n in m.FILES}
            source = home / "next"
            shutil.copytree(ROOT, source)
            for name in m.FILES:
                with (source/name).open("a") as stream:
                    stream.write("\n" + ("#" if name.endswith(".py") else "--") + " next generation\n")
            new_bytes = {n: (source/n).read_bytes() for n in m.FILES}
            future = m.generation_name(new_bytes)

            def inject_middle(path, payload):
                if path.name == "performance.lua":
                    raise OSError("injected middle stage")
                write(path, payload)
            write = m.write_file
            with patch.object(m, "write_file", side_effect=inject_middle):
                with self.assertRaisesRegex(OSError, "injected middle stage"):
                    m.install(config, source=source, home=home)
            self.assertFalse((config/future).exists())
            self.assertEqual(f.read_bytes(), before)
            self.assertEqual({n: (config/active/n).read_bytes() for n in m.FILES}, prior)

            def inject_switch(src, dst):
                self.assertEqual(dst, f)
                self.assertEqual(f.read_bytes(), before)
                self.assertEqual({n: (config/future/n).read_bytes() for n in m.FILES}, new_bytes)
                raise OSError("injected config activation")
            with patch.object(m.os, "replace", side_effect=inject_switch):
                with self.assertRaisesRegex(OSError, "injected config activation"):
                    m.install(config, source=source, home=home)
            self.assertEqual(f.read_bytes(), before)
            self.assertEqual({n: (config/active/n).read_bytes() for n in m.FILES}, prior)

            backup = m.install(config, source=source, home=home)
            self.assertEqual(m.validate(f.read_text()), future)
            m.replace_config(f, (backup/f.name).read_bytes(), f.read_bytes())
            self.assertEqual(f.read_bytes(), before)
            self.assertEqual(m.validate(f.read_text()), active)
            self.assertEqual({n: (config/active/n).read_bytes() for n in m.FILES}, prior)

    def test_sampler_demands_private_absolute_desktop_runtime(self):
        m = load("metrics")
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            private = root / "run"
            private.mkdir(mode=0o700)
            link = root / "link"
            link.symlink_to(private, target_is_directory=True)
            self.assertEqual(m.runtime_dir(str(private)), private)
            for bad in (None, "", "relative", str(link), str(root/"missing")):
                self.assertIsNone(m.runtime_dir(bad))
            private.chmod(0o755)
            self.assertIsNone(m.runtime_dir(str(private)))

    def test_reader_checks_owner_file_type_mode_and_size(self):
        m = load("metrics")
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as d:
            runtime = Path(d)
            cache = runtime / "stean-bazzite-performance.tsv"
            data = b"load\tGPU\t47\n"
            cache.write_bytes(data)
            cache.chmod(0o600)
            self.assertEqual(m.read_panel(str(runtime)), data)
            fstat = m.os.fstat
            for wrong_uid_at in (1, 2):
                calls = 0
                def mismatch(fd):
                    nonlocal calls
                    calls += 1
                    info = fstat(fd)
                    return SimpleNamespace(st_mode=info.st_mode,
                                           st_uid=info.st_uid+1 if calls==wrong_uid_at else info.st_uid)
                with patch.object(m.os, "fstat", side_effect=mismatch):
                    self.assertEqual(m.read_panel(str(runtime)), b"")
            self.assertEqual(m.read_panel(str(runtime)+"/."), b"")
            cache.chmod(0o644)
            self.assertEqual(m.read_panel(str(runtime)), b"")
            cache.chmod(0o600)
            cache.write_bytes(b"x" * 16385)
            self.assertEqual(m.read_panel(str(runtime)), b"")
            cache.unlink()
            os.mkfifo(cache, mode=0o600)
            self.assertEqual(m.read_panel(str(runtime)), b"")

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
        with tempfile.TemporaryDirectory(prefix="Deck quote ' and spaces ") as d:
            home = Path(d)
            config = self.managed_fixture(home, m)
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
dofile(arg[1])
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
            active = config / m.validate((config/"conky.conf").read_text())
            private = home / "private"
            unsafe = home / "unsafe"
            private.mkdir(mode=0o700)
            unsafe.mkdir(mode=0o755)
            link = home / "link"
            link.symlink_to(private, target_is_directory=True)
            file_link = home / "file-link"
            file_link.mkdir(mode=0o700)
            cache = "stean-bazzite-performance.tsv"
            for directory in (private, unsafe):
                (directory/cache).write_text(
                    "meta\t" + str(int(time.time())) + "\t1\n"
                    "load\tGPU\t47\n"
                )
                (directory/cache).chmod(0o600)
            (file_link/cache).symlink_to(private/cache)
            cases = ((None, False), ("relative", False), (str(private), True),
                     (str(unsafe), False), (str(link), False), (str(link)+"/", False),
                     (str(file_link), False))
            for value, expected in cases:
                with self.subTest(runtime=value):
                    env = dict(os.environ, HOME=str(home))
                    env.pop("XDG_RUNTIME_DIR", None)
                    if value is not None:
                        env["XDG_RUNTIME_DIR"] = value
                    runtime_read = (
                        'local state = dofile(arg[2]).read(); '
                        f'assert((state.load.GPU ~= nil) == {str(expected).lower()});\n'
                    )
                    result = subprocess.run(
                        ["lua", "-", str(active/"controls.lua"), str(active/"performance.lua")],
                        input=runtime_read + script, text=True, capture_output=True, env=env,
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)


    @unittest.skipUnless(shutil.which("lua"), "Lua is needed for the shared reader clock check")
    def test_shared_sampler_throttles_redraws_and_never_extends_freshness(self):
        m = load("install")
        with tempfile.TemporaryDirectory() as d:
            home = Path(d)
            config = self.managed_fixture(home, m)
            active = config / m.validate((config/"conky.conf").read_text())
            script = """
local now, stamp, launches, runtime = 100, 100, 0, "/private/first"
local safe = true
os.time = function() return now end
os.getenv = function(name) assert(name == "XDG_RUNTIME_DIR"); return runtime end
io.popen = function(command, mode)
    assert(command:match("^/usr/bin/python3 %-I ") and mode == "r")
    launches = launches + 1
    local lines = safe and {"meta\t" .. stamp .. "\t1", "load\tGPU\t47"} or {}
    local i = 0
    return {
        read = function(_, what) assert(what=="*l"); i=i+1; return lines[i] end,
        close = function() return true end,
    }
end
local a = dofile(arg[1])
local system = dofile(arg[2])
system.install(a.read)
local function good(system_expected)
    assert(a.read().load.GPU[3] == "47")
    assert(conky_stean_system_gpu_graph() == system_expected)
end
for _=1,20 do good(47) end
assert(launches == 1)
now = 107; good(47); assert(launches == 1)
now = 108; good(47); assert(launches == 2)
-- Detect expiry even while cached within the polling interval.
now=130; good(47); assert(launches == 3)
now=133; assert(a.read().expired and a.read().load.GPU==nil)
assert(conky_stean_system_gpu_graph()==0 and launches==3)
stamp=133; runtime="/private/second"
assert(a.read().load.GPU[3]=="47" and launches==4)
safe=false; runtime="/private/unsafe"
assert(a.read().load.GPU==nil and launches==5)
runtime=nil; assert(a.read().load.GPU==nil and launches==5)
runtime="relative"; assert(a.read().load.GPU==nil and launches==5)
runtime="/private/second"; safe=true
assert(a.read().load.GPU[3]=="47" and launches==6)
safe=false; now=141
assert(a.read().load.GPU==nil and launches==7)
"""
            result = subprocess.run(
                ["lua", "-", str(active/"performance.lua"), str(active/"system.lua")],
                input=script, text=True, capture_output=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
