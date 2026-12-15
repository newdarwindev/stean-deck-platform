"""Resource feeds require actual samples and visible failure states."""

import json
from pathlib import Path
import sys
import tempfile
import unittest

BASE = Path(__file__).resolve().parents[1] / "modules/monitoring/right"
sys.path.insert(0, str(BASE))
from resources import FIELDS, density, host_data, parse, storage, tone_for


class ResourceTests(unittest.TestCase):
    def test_conky_protocol_and_invalid_percentages(self):
        content = (BASE / "metrics.conf").read_text()
        line = next(row for row in content.splitlines() if row.startswith("STEAN|"))
        self.assertEqual(line.count("|"), len(FIELDS))
        fields = ["0"] * len(FIELDS)
        for pct in ("99", "49.9", "32%"):
            fields[0] = pct
            self.assertEqual(
                parse("STEAN|" + "|".join(fields))["cpu"], round(float(pct.rstrip("%")))
            )
        for pct in ("bad", "-4", "101%"):
            fields[0] = pct
            with self.assertRaises(ValueError):
                parse("STEAN|" + "|".join(fields))
        with self.assertRaises(ValueError):
            parse("STEAN|4|30")

    def test_small_mode_boundaries_and_storage_bands(self):
        self.assertEqual(density("auto", 1280, 1000), "expanded")
        self.assertEqual(density("auto", 1279, 1000), "compact")
        self.assertEqual(density("auto", 1280, 999), "compact")
        self.assertEqual(density("expanded", 636, 576), "expanded")
        self.assertEqual(density("compact", 1920, 1200), "compact")
        self.assertEqual(
            [tone_for(i, 90, 95) for i in (None, 89, 90, 94, 95)],
            ["muted", "live", "warning", "warning", "danger"],
        )

    def test_grouping_preserves_unmounted_volumes(self):
        disk = dict(
            type="disk",
            size=96 * 1024**3,
            name="vda",
            children=[{"mountpoints": ["/"]}],
        )
        seed = dict(type="rom", size=4096, name="sr0", mountpoints=[None])
        self.assertEqual(
            storage([disk, seed]), [("vda   96.0 GiB", "/"), ("sr0", "unmounted")]
        )

    def test_no_gpu_or_runner_fabricated_when_absent(self):
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory) / "host.json"
            sample = dict(
                checked=50,
                runtime={},
                poolDataPercent=54.2,
                rootFreeBytes=40 * 1024**3,
                thinFreeBytes=200 * 1024**3,
                dataFreeBytes=96 * 1024**3,
            )
            file.write_text(json.dumps(sample))
            self.assertEqual(host_data(file, 119)[1], ("GPU", "unavailable", "muted"))
            self.assertEqual(host_data(file, 120), [("Host feed", "stale", "warning")])
            sample["runtime"]["runnerVMs"] = 0
            file.write_text(json.dumps(sample))
            self.assertEqual(host_data(file, 69)[0][1], "0")
