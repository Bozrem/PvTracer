"""Unit tests for corner deck parameter synchronization and decoupling (Track L, Package L2)."""
import json
from pathlib import Path
import tempfile
import unittest

from simulation.pvtracer_sim.cli import load_cases
from simulation.pvtracer_sim.screening.adapters import (
    DeckParameterMismatchError,
    load_channel_parameters,
    parse_spice_num,
    render_corner_deck,
    validate_against_design_intent,
    validate_deck_parameters,
)


SIMULATION_ROOT = Path(__file__).resolve().parents[1]


class CornerDeckSynchronizationTests(unittest.TestCase):
    """Test suite for Package L2: Corner Deck Parameter Synchronization & Decoupling."""

    def test_dynamic_parameter_loading_perovskite(self):
        """Verify dynamic parameter loading from channels.json for Perovskite."""
        params = load_channel_parameters("perovskite", simulation_root=SIMULATION_ROOT)
        self.assertEqual(params["RSHUNT"], 3.01)
        self.assertEqual(params["RDIFF_IN"], 499000.0)
        self.assertEqual(params["RFB"], 698000.0)
        self.assertEqual(params["RMEAS_IN"], 100000.0)
        self.assertEqual(params["RINT"], 100000.0)
        self.assertEqual(params["CINT"], 4.7e-08)
        self.assertEqual(params["R_SOURCE"], 30.0)
        self.assertEqual(params["RZ"], 3300.0)
        self.assertEqual(params["RZ_PLUS"], 3300.0)
        self.assertEqual(params["C_PLUS"], 4.7e-08)

    def test_dynamic_parameter_loading_tandem(self):
        """Verify dynamic parameter loading from channels.json for Tandem (RZ=0, R_SOURCE=2.0)."""
        params = load_channel_parameters("tandem", simulation_root=SIMULATION_ROOT)
        self.assertEqual(params["RSHUNT"], 0.511)
        self.assertEqual(params["RDIFF_IN"], 499000.0)
        self.assertEqual(params["RFB"], 348000.0)
        self.assertEqual(params["RFB_PAR"], 348000.0)
        self.assertEqual(params["RMEAS_IN"], 20000.0)
        self.assertEqual(params["RINT"], 20000.0)
        self.assertEqual(params["CINT"], 2.2e-08)
        self.assertEqual(params["R_SOURCE"], 2.0)
        self.assertEqual(params["RZ"], 0.0)
        self.assertEqual(params["RZ_PLUS"], 0.0)
        self.assertEqual(params["C_PLUS"], 2.2e-08)

    def test_render_corner_deck_perovskite(self):
        """Verify Perovskite corner deck renders all parameters dynamically with zero hardcoded values."""
        deck = render_corner_deck("perovskite", simulation_root=SIMULATION_ROOT)
        self.assertIn("PV_CELL_PEROVSKITE", deck)
        self.assertIn("RSHUNT=3.01", deck)
        self.assertIn("RDIFF_IN=499000", deck)
        self.assertIn("RFB=698000", deck)
        self.assertIn("RMEAS_IN=100000", deck)
        self.assertIn("RINT=100000", deck)
        self.assertIn("CINT=4.7e-08", deck)
        self.assertIn("R_SOURCE=30", deck)
        self.assertIn("RZ=3300", deck)
        self.assertIn("RZ_PLUS=3300", deck)
        self.assertIn("C_PLUS=4.7e-08", deck)
        # Ensure no unsubstituted placeholders remain
        self.assertNotIn("${", deck)
        # Ensure standard wrdata files exist
        self.assertIn("wrdata cap_1n.dat", deck)
        self.assertIn("wrdata cap_100n.dat", deck)
        self.assertIn("wrdata cap_10u.dat", deck)

    def test_render_corner_deck_tandem(self):
        """Verify Tandem corner deck renders specific passives and reflects RZ=0 without default masking."""
        deck = render_corner_deck("tandem", simulation_root=SIMULATION_ROOT)
        self.assertIn("PV_CELL_TANDEM", deck)
        self.assertIn("RSHUNT=0.511", deck)
        self.assertIn("RDIFF_IN=499000", deck)
        self.assertIn("RFB=348000", deck)
        self.assertIn("RFB_PAR=348000", deck)
        self.assertIn("RMEAS_IN=20000", deck)
        self.assertIn("RINT=20000", deck)
        self.assertIn("CINT=2.2e-08", deck)
        self.assertIn("R_SOURCE=2", deck)
        self.assertIn("RZ=0", deck)
        self.assertIn("RZ_PLUS=0", deck)
        self.assertIn("C_PLUS=2.2e-08", deck)
        self.assertNotIn("${", deck)
        self.assertIn("wrdata cap_1n.dat", deck)
        self.assertIn("wrdata cap_100n.dat", deck)
        self.assertIn("wrdata cap_10u.dat", deck)

    def test_validate_deck_parameters_success(self):
        """Verify that properly rendered corner decks pass automated validation."""
        p_deck = render_corner_deck("perovskite", simulation_root=SIMULATION_ROOT)
        p_params = validate_deck_parameters(p_deck, "perovskite", simulation_root=SIMULATION_ROOT)
        self.assertEqual(p_params["RSHUNT"], 3.01)
        self.assertEqual(p_params["RZ"], 3300.0)

        t_deck = render_corner_deck("tandem", simulation_root=SIMULATION_ROOT)
        t_params = validate_deck_parameters(t_deck, "tandem", simulation_root=SIMULATION_ROOT)
        self.assertEqual(t_params["RSHUNT"], 0.511)
        self.assertEqual(t_params["RZ"], 0.0)

    def test_validate_deck_parameters_catches_stale_perovskite_defaults_in_tandem(self):
        """Verify that stale legacy decks missing RZ/R_SOURCE fail validation immediately."""
        legacy_stale_tandem_deck = """
* Legacy unparameterized deck that concealed Tandem instability
.include "../../models/OPAx333.LIB"
.include "../../circuits/channel.cir"
X_CELL CP CM PV_CELL_TANDEM IPH=17m CJ=1n RS=0.5 RSH=200k
X_CHAN FP VCOMP SP SN VSET SWEEP_EN 3V3 VBIAS VM CV GI GATE SRC DR PVTRACER_CHANNEL
+ RSHUNT=0.511 RDIFF_IN=499k RFB=348k RFB_PAR=348k CDIFF=100p RMEAS_IN=10k RINT=10k CINT=10n RGATE=47 RGS=100k RSW_PD=100k VAC_INJ=0
.end
"""
        with self.assertRaises(DeckParameterMismatchError) as ctx:
            validate_deck_parameters(legacy_stale_tandem_deck, "tandem", simulation_root=SIMULATION_ROOT)
        self.assertIn("Missing required channel passive parameter", str(ctx.exception))
        self.assertIn("R_SOURCE", str(ctx.exception))

    def test_validate_deck_parameters_catches_intentional_mismatches(self):
        """Verify that intentional mismatches between channels.json and deck throw DeckParameterMismatchError."""
        t_deck = render_corner_deck("tandem", simulation_root=SIMULATION_ROOT)

        # Mismatch 1: RZ set to Perovskite 3300 instead of 0
        corrupt_rz = t_deck.replace("RZ=0", "RZ=3300")
        with self.assertRaises(DeckParameterMismatchError) as ctx:
            validate_deck_parameters(corrupt_rz, "tandem", simulation_root=SIMULATION_ROOT)
        self.assertIn("Parameter mismatch for 'RZ'", str(ctx.exception))

        # Mismatch 2: R_SOURCE set to Perovskite 30 instead of 2.0
        corrupt_rsource = t_deck.replace("R_SOURCE=2", "R_SOURCE=30")
        with self.assertRaises(DeckParameterMismatchError) as ctx:
            validate_deck_parameters(corrupt_rsource, "tandem", simulation_root=SIMULATION_ROOT)
        self.assertIn("Parameter mismatch for 'R_SOURCE'", str(ctx.exception))

        # Mismatch 3: RSHUNT mismatch
        corrupt_rshunt = t_deck.replace("RSHUNT=0.511", "RSHUNT=3.01")
        with self.assertRaises(DeckParameterMismatchError) as ctx:
            validate_deck_parameters(corrupt_rshunt, "tandem", simulation_root=SIMULATION_ROOT)
        self.assertIn("Parameter mismatch for 'RSHUNT'", str(ctx.exception))

        # Mismatch 4: Cell model mismatch
        corrupt_cell = t_deck.replace("PV_CELL_TANDEM", "PV_CELL_PEROVSKITE")
        with self.assertRaises(DeckParameterMismatchError) as ctx:
            validate_deck_parameters(corrupt_cell, "tandem", simulation_root=SIMULATION_ROOT)
        self.assertIn("Cell model mismatch", str(ctx.exception))

    def test_validate_deck_parameters_catches_unresolved_templates(self):
        """Verify that unrendered templates with placeholders throw validation errors."""
        deck_with_placeholder = "X_CHAN FP VCOMP SP SN VSET SWEEP_EN 3V3 VBIAS VM CV GI GATE SRC DR PVTRACER_CHANNEL RSHUNT=${RSHUNT}"
        with self.assertRaises(DeckParameterMismatchError) as ctx:
            validate_deck_parameters(deck_with_placeholder, "perovskite", simulation_root=SIMULATION_ROOT)
        self.assertIn("unresolved template parameters", str(ctx.exception))

    def test_design_intent_synchronization(self):
        """Verify synchronization check with hardware/design-intent.json."""
        # Baseline should pass cleanly
        params_p = load_channel_parameters("perovskite", simulation_root=SIMULATION_ROOT, check_design_intent=True)
        self.assertEqual(params_p["RSHUNT"], 3.01)

        params_t = load_channel_parameters("tandem", simulation_root=SIMULATION_ROOT, check_design_intent=True)
        self.assertEqual(params_t["RSHUNT"], 0.511)

        # Deliberate conflict in design-intent should fail validation
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            hw_dir = temp_root / "hardware"
            hw_dir.mkdir(parents=True)
            sim_dir = temp_root / "simulation"
            sim_dir.mkdir(parents=True)
            (sim_dir / "config").mkdir(parents=True)
            (sim_dir / "config" / "channels.json").write_text(
                (SIMULATION_ROOT / "config" / "channels.json").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            # Create corrupted design-intent where R200 is 1.5R instead of 0.511R
            intent_data = json.loads((SIMULATION_ROOT.parent / "hardware" / "design-intent.json").read_text(encoding="utf-8"))
            for comp in intent_data["sheets"]["Channel_T"]:
                if comp["reference"] == "R200":
                    comp["value"] = "1.5R 0.1%"
            (hw_dir / "design-intent.json").write_text(json.dumps(intent_data), encoding="utf-8")

            with self.assertRaises(DeckParameterMismatchError) as ctx:
                load_channel_parameters("tandem", simulation_root=sim_dir, check_design_intent=True)
            self.assertIn("Design-intent mismatch for tandem component R200", str(ctx.exception))

    def test_channels_json_override_dynamically_propagates(self):
        """Verify that updating channels.json automatically updates rendered decks without code changes."""
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            sim_dir = temp_root / "simulation"
            (sim_dir / "config").mkdir(parents=True)
            (sim_dir / "cases" / "decks").mkdir(parents=True)

            config = json.loads((SIMULATION_ROOT / "config" / "channels.json").read_text(encoding="utf-8"))
            config["profiles"]["tandem"]["parameters"]["RSHUNT"] = 0.75
            config["profiles"]["tandem"]["parameters"]["RZ"] = 1200.0
            config["profiles"]["tandem"]["parameters"]["RZ_PLUS"] = 1200.0
            (sim_dir / "config" / "channels.json").write_text(json.dumps(config), encoding="utf-8")

            (sim_dir / "cases" / "decks" / "capacitance_corners_tandem.cir").write_text(
                (SIMULATION_ROOT / "cases" / "decks" / "capacitance_corners_tandem.cir").read_text(encoding="utf-8"),
                encoding="utf-8",
            )

            deck = render_corner_deck("tandem", simulation_root=sim_dir)
            self.assertIn("RSHUNT=0.75", deck)
            self.assertIn("RZ=1200", deck)
            self.assertIn("RZ_PLUS=1200", deck)

    def test_case_definitions_and_decks_consistency(self):
        """Verify all corner cases and decks exist, are well-formed, and load cleanly via cli.load_cases()."""
        cases = {c["id"]: c for c in load_cases(SIMULATION_ROOT)}
        self.assertIn("capacitance_corners", cases)
        self.assertIn("capacitance_corners_perovskite", cases)
        self.assertIn("capacitance_corners_tandem", cases)

        p_case = cases["capacitance_corners_perovskite"]
        self.assertEqual(p_case["profile"], "perovskite")
        self.assertEqual(p_case["deck"], "cases/decks/capacitance_corners_perovskite.cir")
        self.assertEqual(p_case["parameters"]["R_SOURCE"], 30.0)
        self.assertEqual(p_case["parameters"]["RZ"], 3300.0)

        t_case = cases["capacitance_corners_tandem"]
        self.assertEqual(t_case["profile"], "tandem")
        self.assertEqual(t_case["deck"], "cases/decks/capacitance_corners_tandem.cir")
        self.assertEqual(t_case["parameters"]["R_SOURCE"], 2.0)
        self.assertEqual(t_case["parameters"]["RZ"], 0.0)

        c_case = cases["capacitance_corners"]
        self.assertEqual(c_case["profile"], "perovskite")
        self.assertEqual(c_case["deck"], "cases/decks/capacitance_corners.cir")
        self.assertTrue((SIMULATION_ROOT / p_case["deck"]).is_file())
        self.assertTrue((SIMULATION_ROOT / t_case["deck"]).is_file())
        self.assertTrue((SIMULATION_ROOT / c_case["deck"]).is_file())

    def test_parse_spice_num(self):
        """Verify SPICE numerical unit suffix parsing helper."""
        self.assertEqual(parse_spice_num("3.01"), 3.01)
        self.assertEqual(parse_spice_num("499k"), 499000.0)
        self.assertEqual(parse_spice_num("1e15"), 1e15)
        self.assertAlmostEqual(parse_spice_num("4.7e-08"), 4.7e-08)
        self.assertAlmostEqual(parse_spice_num("47n"), 4.7e-08)
        self.assertAlmostEqual(parse_spice_num("10u"), 1e-05)
        self.assertAlmostEqual(parse_spice_num("100p"), 1e-10)
        self.assertEqual(parse_spice_num("3k3"), 3300.0)
        self.assertEqual(parse_spice_num("0"), 0.0)
        self.assertEqual(parse_spice_num("2.0R"), 2.0)
        with self.assertRaises(ValueError):
            parse_spice_num("invalid_number")


if __name__ == "__main__":
    unittest.main()
