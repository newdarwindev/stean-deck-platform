import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "modules/hypervisor"))
from lab_profile import load_profile
from network import runtime_units


class Topology(unittest.TestCase):
    def setUp(self):
        self.profile = load_profile(ROOT / "profiles/bazzite.json")

    def invalid(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "profile.json"
            path.write_text(json.dumps(self.profile))
            with self.assertRaises(ValueError):
                load_profile(path)

    def test_persistent_units_bind_current_mac_and_use_the_profile_prefix(self):
        units = {
            Path(unit["path"]).name: unit["content"]
            for unit in runtime_units("10.20.0.6", 32212, "10.20.0.0/27")
        }
        for name, mac, address in (
            ("mgmt0", "52:54:00:44:d4:00", "10.0.2.15/24"),
            ("lab0", "52:54:00:44:d4:01", "10.20.0.6/27"),
        ):
            link = units[f"05-stean-{name}.link"]
            network = units[f"05-stean-{name}.network"]
            self.assertIn(f"MACAddress={mac}", link)
            self.assertIn(f"Name={name}", link)
            self.assertIn(f"MACAddress={mac}", network)
            self.assertIn(f"Address={address}", network)
            self.assertNotIn("Gateway=", network)

    def test_private_subnet_overlaps_cluster(self):
        self.profile["subnet"] = "10.42.0.0/16"
        self.invalid()

    def test_network_address_is_unusable(self):
        self.profile["roles"]["viewer"]["ip"] = "10.182.44.0"
        self.invalid()

    def test_low_port_byte_collides_with_another_mac(self):
        self.profile["roles"]["viewer"]["ssh"] = (
            self.profile["roles"]["left"]["ssh"] + 256
        )
        self.invalid()

    def test_factory_port_is_reserved(self):
        self.profile["roles"]["kiosk"]["ssh"] = 32216
        self.invalid()
