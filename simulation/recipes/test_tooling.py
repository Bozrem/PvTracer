"""Unit tests for candidate generation, thermal diagnostic setup, and probe replay."""

from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import re
import shutil
import tempfile
import unittest

from simulation.characterize.circuit import load_circuit
from simulation.characterize.experiments import run_experiment
from simulation.characterize.scenarios import ROOT, nominal
from simulation.circuits.candidate import (
    _BOOSTER_BASE,
    _CHANNEL_BASE,
    parse_spice_value,
    write_candidate,
)
from simulation.circuits.prepare_thermal_diagnostics import prepare
from simulation.recipes.coupling_path import _selected_entry_extrema
from simulation.recipes.replay_probe import main as replay_probe_main, patch_deck, replay_probe


class CandidateAndProbeTests(unittest.TestCase):
    def test_parse_spice_value_handles_suffixes(self):
        self.assertAlmostEqual(parse_spice_value("9.1k"), 9100.0)
        self.assertAlmostEqual(parse_spice_value("47n"), 4.7e-8)
        self.assertAlmostEqual(parse_spice_value("100MEG"), 1e8)
        self.assertAlmostEqual(parse_spice_value("5m"), 5e-3)

    def test_write_candidate_builds_loadable_channel_and_booster_adapters(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "cands"
            chan_desc = write_candidate(
                out,
                "silicon-shunt-1r05",
                "silicon",
                overrides={"RSHUNT": 1.05, "RZ": 2200.0},
                linear_ina=True,
            )
            circuit = load_circuit(chan_desc)
            self.assertEqual(circuit.kind, "channel")
            text = (out / "silicon-shunt-1r05.cir").read_text(encoding="utf-8")
            self.assertIn("RSHUNT=1.05", text)
            self.assertIn("RZ=2200", text)
            self.assertIn("RZ_PLUS=2200", text)
            self.assertIn("(200*1.05)", text)
            self.assertIn(".subckt INA190A4", text)

            boost_desc = write_candidate(out, "booster-270", "booster", overrides={"RBLEED": 270.0})
            booster = load_circuit(boost_desc)
            self.assertEqual(booster.kind, "booster")
            self.assertIn("RBLEED=270", (out / "booster-270.cir").read_text(encoding="utf-8"))

    def test_prepare_thermal_diagnostics_writes_expected_adapters_and_fixtures(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "diag"
            prepare(out)
            self.assertTrue((out / "linear_ina190.cir").is_file())
            self.assertTrue((out / "positive.json").is_file())
            self.assertTrue((out / "negative.json").is_file())
            tandem5 = load_circuit(out / "tandem-linear-5.json")
            self.assertEqual(tandem5.subckt, "PVTRACER_TANDEM_LEAKAGE")
            net = (out / "tandem-linear-5.cir").read_text(encoding="utf-8")
            self.assertIn("RDIFF_IN=99800", net)
            self.assertIn("RFB=69600", net)
            self.assertIn("RFB_PAR=69600", net)
            self.assertIn("CDIFF=5e-10", net)
            self.assertIn("/(134600)", net)

    def test_patch_deck_injects_options_uic_and_vectors(self):
        deck = """Title
.options method=gear reltol=1e-4
.control
tran 5e-06 0.01 0 5e-06
let a = real(v(x))
wrdata waveform.dat a
quit
.endc
.end
"""
        patched = patch_deck(
            deck,
            vectors={"gate": "v(xdut.gate)"},
            options=["gmin=1e-10", "method=trap"],
            max_step_us=2.5,
            initial_conditions={"xdut.gate": 1.1},
        )
        self.assertIn(".options gmin=1e-10 method=trap", patched)
        self.assertIn(".ic v(xdut.gate)=1.1", patched)
        self.assertIn("tran 2.5e-06 0.01 0 2.5e-06 uic", patched)
        self.assertIn("let gate = real(v(xdut.gate))", patched)
        self.assertIn("wrdata waveform.dat a gate", patched)
        # Re-applying uic must not duplicate the uic keyword.
        patched_twice = patch_deck(patched, initial_conditions={"xdut.source": 0.25})
        self.assertNotIn("uic uic", patched_twice)

    @unittest.skipUnless(shutil.which("ngspice"), "ngspice unavailable")
    def test_replay_probe_runs_end_to_end_on_staged_reference(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cond = nominal("perovskite")
            cond = type(cond)(cond.voc_v, cond.isc_a, cond.capacitance_f,
                              precondition_s=0.002, observation_s=0.002, max_step_s=1e-5)
            ref = load_circuit(Path("simulation/characterize/references/ideal.json"))
            run_dir = root / "orig"
            result = run_experiment(ref, "step", cond, run_dir)
            self.assertNotIn("unavailable", result)

            probed = root / "probed"
            meta = replay_probe(
                run_dir / "trace",
                probed,
                vectors={"sense_diff": "v(sense_p,sense_n)"},
                max_step_us=5.0,
            )
            self.assertEqual(meta["returncode"], 0)
            self.assertIsNone(meta["error"])
            lines = (probed / "waveform.dat").read_text(encoding="utf-8").splitlines()
            self.assertIn("sense_diff", lines[0].split())
            self.assertTrue((probed / "probe.json").is_file())

    @unittest.skipUnless(shutil.which("ngspice"), "ngspice unavailable")
    def test_replay_probe_flags_ignored_initial_conditions_as_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            orig = root / "orig"
            orig.mkdir()
            (orig / "run.cir").write_text("""Title
Vs supply 0 1
R1 supply out 1k
C1 out 0 1u
.control
tran 10u 100u 0 10u
let output_v = real(v(out))
wrdata waveform.dat output_v
quit
.endc
.end
""", encoding="utf-8")
            ic_file = root / "bad_ic.json"
            ic_file.write_text(json.dumps({"missing_node": 0.5}), encoding="utf-8")
            probed = root / "probed"
            with contextlib.redirect_stderr(io.StringIO()):
                code = replay_probe_main([str(orig), str(probed), "--uic", str(ic_file)])
            self.assertNotEqual(code, 0)
            meta = json.loads((probed / "probe.json").read_text(encoding="utf-8"))
            self.assertIn("ignored initial conditions", meta["error"])

    def test_candidate_base_parameters_match_adopted_baseline_netlists(self):
        circuits_dir = ROOT / "simulation/circuits"
        for desc_path in sorted([*circuits_dir.glob("*.json"), *(circuits_dir / "candidates").glob("*.json")]):
            circuit = load_circuit(desc_path)
            self.assertTrue(circuit.netlist.is_file())

        for profile in ("perovskite", "silicon", "tandem"):
            text = (circuits_dir / f"{profile}_characterization.cir").read_text(encoding="utf-8")
            m = re.search(r"PVTRACER_CHANNEL_CORE\s+(.*)$", text, flags=re.M)
            self.assertIsNotNone(m, profile)
            parsed = {}
            for token in m.group(1).split():
                key, val = token.split("=", 1)
                parsed[key] = parse_spice_value(val)
            for key, val in parsed.items():
                self.assertAlmostEqual(
                    float(_CHANNEL_BASE[profile][key]), val, places=12,
                    msg=f"{profile} parameter {key} differs from candidate._CHANNEL_BASE",
                )

        booster_cir = (circuits_dir / "booster.cir").read_text(encoding="utf-8")
        m_boost = re.search(r"PARAMS:\s*(.*?)\n\+", booster_cir, flags=re.S)
        self.assertIsNotNone(m_boost)
        params_block = re.sub(r"^\+", "", booster_cir[booster_cir.index("PARAMS:") + 7:booster_cir.index("* Remote DC sensing")], flags=re.M)
        for token in params_block.split():
            key, val = token.split("=", 1)
            self.assertAlmostEqual(
                float(_BOOSTER_BASE[key]), parse_spice_value(val), places=12,
                msg=f"booster parameter {key} differs from candidate._BOOSTER_BASE",
            )

    @unittest.skipUnless(shutil.which("ngspice"), "ngspice unavailable")
    def test_power_sense_and_booster_probe_presets_run_on_dut_decks(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cond = nominal("tandem")
            cond = type(cond)(cond.voc_v, cond.isc_a, cond.capacitance_f,
                              precondition_s=0.002, observation_s=0.002)
            tandem = load_circuit(ROOT / "simulation/circuits/tandem.json")
            step_res = run_experiment(tandem, "step", cond, root / "t_step")
            self.assertNotIn("unavailable", step_res)
            meta_t = replay_probe(
                root / "t_step/trace",
                root / "t_probe",
                presets=["channel-power", "channel-sense"],
            )
            self.assertEqual(meta_t["returncode"], 0)
            self.assertIsNone(meta_t["error"])
            t_headers = (root / "t_probe/waveform.dat").read_text(encoding="utf-8").splitlines()[0].split()
            for expected in ("vds", "idrain", "fet_w", "sense_branch_v", "diff_p", "vbias"):
                self.assertIn(expected, t_headers)

            booster = load_circuit(ROOT / "simulation/circuits/booster.json")
            boost_res = run_experiment(booster, "load-step", cond, root / "b_step")
            self.assertNotIn("unavailable", boost_res)
            meta_b = replay_probe(root / "b_step/trace", root / "b_probe", presets=["booster-q1"])
            self.assertEqual(meta_b["returncode"], 0)
            self.assertIsNone(meta_b["error"])
            b_headers = (root / "b_probe/waveform.dat").read_text(encoding="utf-8").splitlines()[0].split()
            for expected in ("q1_ic", "q1_ib", "q1_vce", "q1_vbe", "q1_w"):
                self.assertIn(expected, b_headers)

    def test_selected_entry_extrema_and_repo_markdown_links(self):
        with tempfile.TemporaryDirectory() as tmp:
            wf = Path(tmp) / "waveform.dat"
            wf.write_text(
                "time aggressor_terminal_v\n0 4.0\n0.02 4.0\n0.0205 3.6\n0.0216 4.0\n",
                encoding="utf-8",
            )
            delta_mv, delay_us = _selected_entry_extrema(wf, 0.02, 0.0216)
            self.assertAlmostEqual(delta_mv, -400.0)
            self.assertAlmostEqual(delay_us, 500.0)

        docs = [
            *sorted((ROOT / "docs").rglob("*.md")),
            ROOT / "README.md",
            ROOT / "AGENTS.md",
            ROOT / "simulation/README.md",
            ROOT / "simulation/CIRCUIT_API.md",
            ROOT / "analysis/README.md",
            ROOT / ".agents/skills/candidate-benchmark/SKILL.md",
        ]
        runs_root = (ROOT / "simulation/runs").resolve()
        for doc in docs:
            text = doc.read_text(encoding="utf-8")
            for m in re.finditer(r"\[([^\]]+)\]\(([^)]+)\)", text):
                target = m.group(2)
                if target.startswith(("http://", "https://", "#")):
                    continue
                rel = target.split("#", 1)[0]
                resolved = (doc.parent / rel).resolve()
                if resolved == runs_root or runs_root in resolved.parents:
                    continue
                self.assertTrue(resolved.exists(), f"broken link in {doc}: {target} -> {resolved}")


if __name__ == "__main__":
    unittest.main()
