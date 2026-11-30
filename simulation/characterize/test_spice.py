"""Check staged deck replay and simulator diagnostic handling."""

import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from simulation.characterize.provenance import NGSPICE_ARGS, sha256_file
from simulation.characterize.spice import SpiceError, run_spice


@unittest.skipUnless(shutil.which("ngspice"), "ngspice unavailable")
class SpiceRunnerTest(unittest.TestCase):
    def test_ignored_initial_condition_rejects_waveform(self):
        body = "Vs supply 0 1\nR1 supply out 1k\nC1 out 0 1u\n.ic v(missing_node)=0.5"
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaisesRegex(SpiceError, "ignored initial conditions.*missing_node"):
                run_spice(body, "tran 10u 100u 0 10u uic", {"output_v": "v(out)"}, Path(temp))

    def test_nested_includes_replay_after_moving_run(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "model source"
            for name, resistor in (("top", "1k"), ("bottom", "2k")):
                directory = source / name
                directory.mkdir(parents=True)
                (directory / "part.cir").write_text(
                    f".subckt {name} a b\nR1 a b {resistor}\n.ends\n"
                )
            adapter = source / "divider.cir"
            adapter.write_text('.include "top/part.cir"\n.include "bottom/part.cir"\n')
            body = f'.include "{adapter}"\nVs supply 0 3\nXa supply out top\nXb out 0 bottom'
            original = root / "original run"
            run_spice(body, "op", {"output_v": "v(out)"}, original)

            saved = original.rename(root / "relocated run")
            source.rename(root / "unused source")
            (saved / "waveform.dat").unlink()
            record = json.loads((saved / "inputs.json").read_text())
            for entry in record["dependencies"]:
                self.assertEqual(sha256_file(saved / entry["staged_path"]), entry["staged_sha256"])

            subprocess.run(["ngspice", *NGSPICE_ARGS, "run.cir"], cwd=saved,
                           capture_output=True, check=True)
            samples = (saved / "waveform.dat").read_text().splitlines()
            self.assertAlmostEqual(float(samples[1].split()[1]), 2.0)
