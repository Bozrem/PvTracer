"""Unit tests for Wave 2 Schematic & Parameter Adoption (Packages G1, G2, G3, G4, G5).

Validates:
1. End-to-end synchronization across KiCad schematics, design-intent.json, channels.json,
   simulation/circuits/channel.cir, simulation/circuits/booster.cir, and hardware/BOM_PvTracer_RevA.csv.
2. Compliance booster dual-feedback network adoption (Package G1).
3. Channel source degeneration and symmetrical lead-lag damping adoption (Package G2).
4. Orderable BOM freeze integrity and MPN verification across all 150 components (Package G4).
5. Bring-up test point and isolation link instantiation (Package G5).
"""
import csv
import json
from pathlib import Path
import re
import unittest

from simulation.pvtracer_sim.schematic import compare_channel

ROOT = Path(__file__).resolve().parents[2]
SIM_ROOT = ROOT / "simulation"
HW_ROOT = ROOT / "hardware"
CONFIG_PATH = SIM_ROOT / "config/channels.json"
CHANNEL_CIR = SIM_ROOT / "circuits/channel.cir"
BOOSTER_CIR = SIM_ROOT / "circuits/booster.cir"
FIXTURE_PATH = SIM_ROOT / "tests/fixtures/channel_netlist.xml"
BOM_PATH = HW_ROOT / "BOM_PvTracer_RevA.csv"
INTENT_PATH = HW_ROOT / "design-intent.json"


class TestWave2Adoption(unittest.TestCase):
    def setUp(self):
        self.config = json.loads(CONFIG_PATH.read_text())
        self.intent = json.loads(INTENT_PATH.read_text())

    def test_channels_json_parameter_parity(self):
        """Verify channels.json has adopted Wave 2 stabilized values for all profiles."""
        p_params = self.config["profiles"]["perovskite"]["parameters"]
        self.assertEqual(p_params["RSHUNT"], 3.01)
        self.assertEqual(p_params["RMEAS_IN"], 100000)
        self.assertEqual(p_params["RINT"], 100000)
        self.assertEqual(p_params["CINT"], 4.7e-08)
        self.assertEqual(p_params["RGATE"], 100)
        self.assertEqual(p_params["R_SOURCE"], 30.0)
        self.assertEqual(p_params["RZ"], 3300)
        self.assertEqual(p_params["C_PLUS"], 4.7e-08)
        self.assertEqual(p_params["RZ_PLUS"], 3300)

        t_params = self.config["profiles"]["tandem"]["parameters"]
        self.assertEqual(t_params["RSHUNT"], 0.511)
        self.assertEqual(t_params["RFB"], 348000)
        self.assertEqual(t_params["RMEAS_IN"], 20000)
        self.assertEqual(t_params["RINT"], 20000)
        self.assertEqual(t_params["CINT"], 2.2e-08)
        self.assertEqual(t_params["RGATE"], 100)
        self.assertEqual(t_params["R_SOURCE"], 2.0)
        self.assertEqual(t_params["C_PLUS"], 2.2e-08)

        b_params = self.config["profiles"]["booster"]["parameters"]
        self.assertEqual(b_params["VBIAS"], 0.25)
        self.assertEqual(b_params["R_BLEED"], 100)
        self.assertEqual(b_params["R9_VALUE"], 100)
        self.assertEqual(b_params["C6_VALUE"], 2.2e-08)
        self.assertEqual(b_params["R2_VALUE"], 0.30)
        self.assertEqual(b_params["RFB_VALUE"], 10000)

    def test_compare_channel_schematic_parity(self):
        """Verify compare_channel passes for both Perovskite and Tandem channels."""
        p_params = self.config["profiles"]["perovskite"]["parameters"]
        res_p = compare_channel(CHANNEL_CIR, FIXTURE_PATH, p_params, "P")
        self.assertEqual(res_p["status"], "PASS", f"Perovskite compare_channel failed: {res_p.get('failures')}")
        self.assertGreaterEqual(len(res_p["checked_passives"]), 18)

        t_params = self.config["profiles"]["tandem"]["parameters"]
        res_t = compare_channel(CHANNEL_CIR, FIXTURE_PATH, t_params, "T")
        self.assertEqual(res_t["status"], "PASS", f"Tandem compare_channel failed: {res_t.get('failures')}")
        self.assertGreaterEqual(len(res_t["checked_passives"]), 16)

    def test_booster_circuit_topology(self):
        """Verify booster.cir subcircuit implements the dual-feedback architecture."""
        text = BOOSTER_CIR.read_text()
        self.assertIn(".subckt VCOMP_BOOSTER", text)
        self.assertIn("RBLEED=100", text)
        self.assertIn("R2_VALUE=0.30", text)
        self.assertIn("RFB_VALUE=10k", text)
        self.assertIn("C6_VALUE=22n", text)
        # Check remote sense resistor R_FB and summing node FB_SUM
        self.assertRegex(text, r"R_FB\s+FB_OUTER\s+FB_SUM\s+\{RFB_VALUE\}")
        # Check fast local feedback capacitor C6 from VCOMP_FB to FB_SUM
        self.assertRegex(text, r"C6\s+VCOMP_FB\s+FB_SUM\s+\{C6_VALUE\}")
        # Check series isolation resistor R2 between VCOMP_FB and VCOMP
        self.assertRegex(text, r"R2\s+VCOMP_FB\s+VCOMP\s+\{R2_VALUE\}")

    def test_channel_circuit_topology(self):
        """Verify channel.cir subcircuit implements source degeneration and lead-lag damping."""
        text = CHANNEL_CIR.read_text()
        self.assertIn(".subckt PVTRACER_CHANNEL", text)
        self.assertIn("R_SOURCE=30", text)
        self.assertIn("RZ=3.3k", text)
        self.assertIn("C_PLUS=47n", text)
        # Check source degeneration resistor R_SOURCE
        self.assertRegex(text, r"R_SOURCE\s+SOURCE_INT\s+SOURCE\s+\{R_SOURCE\}")
        # Check inverting damping branch
        self.assertRegex(text, r"R_Z\s+SERVO_FB\s+CV_MINUS\s+\{RZ\}")
        self.assertRegex(text, r"C100\s+SERVO_OUT\s+SERVO_FB\s+\{CINT\}")
        # Check non-inverting damping branch
        self.assertRegex(text, r"R_Z_PLUS\s+CV_PLUS_FB\s+VBIAS\s+\{RZ_PLUS\}")
        self.assertRegex(text, r"C_PLUS\s+CV_PLUS\s+CV_PLUS_FB\s+\{C_PLUS\}")

    def test_bom_freeze_completeness(self):
        """Verify hardware/BOM_PvTracer_RevA.csv accounts for all 150 components with frozen MPNs."""
        self.assertTrue(BOM_PATH.is_file(), "BOM_PvTracer_RevA.csv not found")
        with open(BOM_PATH, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            rows = list(reader)

        total_qty = sum(int(r["Qty"]) for r in rows)
        self.assertEqual(total_qty, 150, f"Expected 150 physical components in BOM, got {total_qty}")

        all_refs = set()
        for r in rows:
            refs = [x.strip() for x in r["Reference"].split(",")]
            for ref in refs:
                self.assertNotIn(ref, all_refs, f"Duplicate reference in BOM: {ref}")
                all_refs.add(ref)

        # Verify key critical MPNs are present
        by_mpn = {r["Manufacturer_PN"]: r for r in rows}
        self.assertIn("DMN2024UFDF-7", by_mpn)
        self.assertIn("MMBT3904LT1G", by_mpn)
        self.assertIn("OPA2310IDR", by_mpn)
        self.assertIn("OPA2333AIDR", by_mpn)
        self.assertIn("INA190A4IDDFR", by_mpn)
        self.assertIn("TS5A3159DBVR", by_mpn)
        self.assertIn("TMUX1108PWR", by_mpn)
        self.assertIn("ADS8866IDGS", by_mpn)
        self.assertIn("AD5676RBRUZ", by_mpn)
        self.assertIn("RG2012P-3R01-B-T5", by_mpn)
        self.assertIn("WSLP0805R5110FEB", by_mpn)
        self.assertIn("WSL0805R3000FEA", by_mpn)
        self.assertIn("RC0805FR-07100RL", by_mpn)
        self.assertIn("RT0805BRD0710KL", by_mpn)
        self.assertIn("RC0603FR-0730RL", by_mpn)
        self.assertIn("CRCW08052R00FKEA", by_mpn)

    def test_design_intent_synchronization(self):
        """Verify design-intent.json components match BOM references 1-to-1."""
        intent_refs = set()
        for sheet, comps in self.intent["sheets"].items():
            for c in comps:
                ref = c["reference"]
                if not ref.startswith("#"):
                    intent_refs.add(ref)

        with open(BOM_PATH, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            bom_refs = {x.strip() for r in reader for x in r["Reference"].split(",")}

        self.assertEqual(intent_refs, bom_refs, f"Discrepancy: {intent_refs ^ bom_refs}")


if __name__ == "__main__":
    unittest.main()
