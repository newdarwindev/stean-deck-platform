import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules/monitoring"))
import fixture_pad as pad


class Release(unittest.TestCase):
    def test_installer_refuses_conflicting_or_changed_registrations(self):
        other = {"statusline": {"enabled": True}}
        current = {
            **other,
            pad.PLUGIN: dict(
                installed=True,
                enabled=True,
                version="0.1.0",
                source={"path": str(pad.MARKET)},
            ),
        }
        pad.verify(current, other, "0.1.0")
        for plugin, key, value in [
            (pad.PLUGIN, "enabled", False),
            (pad.PLUGIN, "version", "0.0.1"),
            (pad.PLUGIN, "source", {"path": "wrong"}),
            ("statusline", "enabled", False),
        ]:
            changed = copy.deepcopy(current)
            changed[plugin][key] = value
            with self.assertRaises(ValueError):
                pad.verify(changed, other, "0.1.0")
