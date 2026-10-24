import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

from simulation.pvtracer_sim.schematic import audit_schematic, compare_channel, number

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = Path(__file__).parent / "fixtures/channel_netlist.xml"


class SchematicTests(unittest.TestCase):
    def setUp(self):
        self.params = json.loads((ROOT / "config/channels.json").read_text())["profiles"]["perovskite"]["parameters"]

    def test_fixture_matches_shared_channel(self):
        result = compare_channel(ROOT / "circuits/channel.cir", FIXTURE, self.params, "P")
        self.assertEqual(result["status"], "PASS", result["failures"])

    def test_changed_schematic_value_and_pin_fail(self):
        with tempfile.TemporaryDirectory() as d:
            tree = ET.parse(FIXTURE)
            tree.find("./components/comp[@ref='R106']/value").text = "1k"
            tree.find("./nets/net/node[@ref='C105'][@pin='1']").set("pin", "9")
            path = Path(d)/"netlist.xml"
            tree.write(path)
            result = compare_channel(ROOT / "circuits/channel.cir", path, self.params, "P")
            self.assertEqual(result["status"], "FAIL")
            self.assertTrue(any("R106" in item for item in result["failures"]))
            self.assertTrue(any("C105.1" in item for item in result["failures"]))

    def test_added_simulation_component_requires_mapping(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/"channel.cir"
            path.write_text((ROOT/"circuits/channel.cir").read_text().replace(".ends PVTRACER_CHANNEL", "R_HIDDEN DIFF_P 0 1MEG\n.ends PVTRACER_CHANNEL"))
            with self.assertRaises(ValueError):
                compare_channel(path, FIXTURE, self.params, "P")

    def test_export_failure_never_uses_existing_netlist(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d)/"netlist.xml").write_bytes(FIXTURE.read_bytes())
            with patch("simulation.pvtracer_sim.schematic.subprocess.run", side_effect=OSError("forced export failure")):
                result = audit_schematic(ROOT, Path(d), executable="unavailable")
            self.assertEqual(result["status"], "INVALID")
            self.assertEqual(result["channels"], [])

    def test_component_units(self):
        self.assertEqual(number("3.01R 0.1%"), 3.01)
        self.assertAlmostEqual(number("2n2"), 2.2e-9)
        self.assertEqual(number("100MEG"), 1e8)


if __name__ == "__main__":
    unittest.main()
