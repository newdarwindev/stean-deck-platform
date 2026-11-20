import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "modules/workloads"))
import render
from addons import extras


class Templates(unittest.TestCase):
    def test_postgresql_majors_resolve_to_separate_images(self):
        refs = json.loads((ROOT / "modules/workloads/images.json").read_text())
        for role in ["langfuse-postgresql", "tokscale-postgres"]:
            self.assertEqual(
                render.alias(refs[role]), "localhost/stean/" + role + ":locked"
            )

    def test_application_exposure(self):
        for obj in extras():
            if obj["kind"] == "Service":
                self.assertEqual(obj["spec"].get("type", "ClusterIP"), "ClusterIP")

    def test_role_addresses_are_unique(self):
        roles = json.loads((ROOT / "profiles/bazzite.json").read_text())["roles"]
        for field in ["ip", "ssh"]:
            self.assertEqual(len({r[field] for r in roles.values()}), len(roles))
