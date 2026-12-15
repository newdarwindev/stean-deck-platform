"""Guard installed plugin identity, settings, tracing and rollback."""

import sys
import tempfile
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules/monitoring"))
import statusline as cost


class StatuslineTests(unittest.TestCase):
    def test_existing_config_is_preserved_and_repeat_is_stable(self):
        text = '# keep\n[plugins."tracing@codex-observability-plugin"]\nenabled = true\n\n[tui] # keep\nstatus_line = ["used-tokens"]\n'
        settings = {"tui": {"status_line": ["used-tokens"]}}
        updated = cost.configure(text, settings)
        self.assertTrue(updated.startswith(text.split("status_line")[0]))
        self.assertEqual(updated.count("status_line = "), 1)
        self.assertIn('status_line = ["used-tokens"]', updated)
        self.assertIn("tui_extensions_statusline = true", updated)
        self.assertIn('tool = "statusline"', updated)
        settings["tui"].update(
            status_line_provider=cost.PROVIDER, status_line_use_colors=True
        )
        settings["features"] = {"tui_extensions_statusline": True}
        self.assertEqual(cost.configure(updated, settings), updated)
        if sys.version_info >= (3, 11):
            import tomllib

            parsed = tomllib.loads(updated)
            self.assertEqual(parsed["tui"], settings["tui"])
            self.assertTrue(parsed["plugins"][cost.TRACING]["enabled"])

    def test_duplicate_disabled_or_conflicting_entries_preserved(self):
        for d in [
            {"mcp_servers": {cost.NAME: {}}},
            {"tui": {"status_line_provider": {"server": "another"}}},
            {"features": {"tui_extensions_statusline": False}},
            {"features": {"other": True}},
        ]:
            with self.assertRaises(ValueError):
                cost.configure("", d)
        self.assertIn("estimated-thread-cost", cost.configure("", {}))

    def test_refuse_unexpected_marketplace_or_version(self):
        item = dict(
            enabled=True,
            installed=True,
            version="0.4.3",
            source={"path": str(cost.MARKET)},
        )
        cost.check_registration(item, "0.4.3")
        for change in [
            dict(enabled=False),
            dict(installed=False),
            dict(version="0.4.2"),
            dict(source={"path": "/tmp"}),
        ]:
            with self.assertRaises(ValueError):
                cost.check_registration(dict(item, **change), "0.4.3")

    def test_atomic_private_settings_and_concurrent_edit(self):
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "config.toml"
            cost.replace(file, "initial")
            cost.private(file)
            with self.assertRaises(FileExistsError):
                cost.replace(file, "duplicate")
            with self.assertRaises(RuntimeError):
                cost.replace(file, "unexpected", "before")
            self.assertEqual(file.read_text(), "initial")
            cost.replace(file, "updated", "initial")
            self.assertEqual(file.read_text(), "updated")
            file.chmod(0o644)
            with self.assertRaises(ValueError):
                cost.private(file)
            target = Path(tmp) / "link"
            target.symlink_to(file)
            with self.assertRaises(ValueError):
                cost.private(target)
            self.assertEqual(len(list(Path(tmp).iterdir())), 2)
