import sys
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from acceptance import verification_gate


class AcceptanceRoutingTests(unittest.TestCase):
    def test_bazzite_always_uses_its_live_gate(self):
        for managed in (False, True):
            with self.subTest(managed=managed):
                self.assertEqual(verification_gate("bazzite", managed), "bazzite")

    def test_kali_keeps_the_retained_workstation_gate(self):
        for managed in (False, True):
            with self.subTest(managed=managed):
                self.assertEqual(verification_gate("kali", managed), "persistent")

    def test_unmanaged_portable_runtime_uses_portable_gate(self):
        self.assertEqual(verification_gate("other", True), "portable")
        self.assertEqual(verification_gate("other", False), "bazzite")


if __name__ == "__main__":
    unittest.main()
