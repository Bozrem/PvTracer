"""Independent fixture check for an analytically known booster load drop."""
from pathlib import Path
import json
import shutil
from tempfile import TemporaryDirectory
import unittest

from simulation.characterize.circuit import Circuit
from simulation.characterize.coupling import run_coupling
from simulation.characterize.scenarios import Conditions


@unittest.skipUnless(shutil.which("ngspice"), "ngspice unavailable")
class CouplingReferenceTest(unittest.TestCase):
    def test_external_load_drops_resistive_booster_by_17mv(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            channel = root / 'channel.cir'
            channel.write_text('''
.subckt REF force_p force_n sense_p sense_n command sweep_en supply ground readout_v readout_i
R_load force_p force_n 1k
E_voltage readout_v ground force_n ground 1
V_current readout_i ground 0
.ends REF
''')
            booster = root / 'booster.cir'
            booster.write_text('''
.subckt REFBOOST supply reference output ground
E_ref internal ground reference ground 1
R_out internal output 1
.ends REFBOOST
''')
            first, second = root / 'first.cir', root / 'second.cir'
            for adapter in (first, second):
                adapter.write_text('.include "channel.cir"\n')
            a = Circuit('channel', 'REF', first, {})
            v = Circuit('channel', 'REF', second, {})
            b = Circuit('booster', 'REFBOOST', booster, {})
            c = Conditions(1.0, .001, 0, precondition_s=.003,
                           observation_s=.003, dwell_s=.0001, max_step_s=1e-5)
            for mode, voltages in (('op', None), ('uic', {'booster_out': .25})):
                with self.subTest(mode=mode):
                    result = run_coupling(a, v, b, c, c, root / mode, load_a=.017,
                                          initial_conditions=voltages, jobs=2)
                    case = result['external_load']
                    self.assertNotIn('unavailable', case)
                    signals = case['application']['signals']
                    self.assertAlmostEqual(signals['booster_output_v']['at_1ms']['delta'], -.017, places=7)
                    self.assertAlmostEqual(signals['victim_readout_v']['at_1ms']['delta'], -.017, places=7)
                    self.assertAlmostEqual(case['release']['signals']['booster_output_v']['at_1ms']['delta'],
                                           .017, places=7)
                    self.assertEqual(len(result['aggressor']['victim_points']), 60)
                    run = root / mode / 'external_load'
                    deck = (run / 'run.cir').read_text()
                    self.assertEqual(' uic\n' in deck, mode == 'uic')
                    self.assertEqual('.ic v(booster_out)=0.25\n' in deck, mode == 'uic')
                    self.assertEqual('transient_initialization' in result, mode == 'uic')
                    record = json.loads((run / 'inputs.json').read_text())
                    staged = [run / entry['staged_path'] for entry in record['dependencies']
                              if Path(entry['path']).name in {'first.cir', 'second.cir'}]
                    self.assertEqual(sum(p.read_text().count('.include') for p in staged), 1)


if __name__ == '__main__':
    unittest.main()
