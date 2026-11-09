import json
import math
import shutil
import tempfile
import unittest
from pathlib import Path

from simulation.characterize.circuit import load_circuit
from simulation.characterize.experiments import run_experiment
from simulation.characterize.loop_gain import analyze_dual
from simulation.characterize.scenarios import Conditions


class LoopGainTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which('ngspice'), 'ngspice unavailable')
    def test_loaded_feedback_against_analytical_return_ratio(self):
        # The split is loaded on both sides. Exact T = 1000 / (1+s*Rp*Cp)
        # times Zb/(Ra+Zb); Zb = 1/(1/Rb+s*Cb).
        fixture = '''* loaded feedback reference
.subckt REF_BOOSTER supply reference output ground a b
Vout output ground DC 0.25
E1 nx ground b ground -1000
Rp nx np 1000
Cp np ground 1.5915494309189535u
E2 n1 ground np ground 1
Ra n1 a 1000
Rb b ground 1000
Cb b ground 1n
.ends REF_BOOSTER
'''
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / 'reference.cir').write_text(fixture)
            (root / 'reference.json').write_text(json.dumps({
                'kind': 'booster', 'subckt': 'REF_BOOSTER',
                'netlist': 'reference.cir', 'probes': {'feedback': ['a', 'b']},
            }))
            circuit = load_circuit(root / 'reference.json')
            result = run_experiment(circuit, 'loop', Conditions(1, 0.01, 0), root / 'run')
            self.assertNotIn('unavailable', result, result.get('unavailable'))
            self.assertEqual(result['probe'], 'feedback')
            self.assertAlmostEqual(result['bias']['voltage']['output_v'], .25)
            self.assertEqual(result['bias']['voltage'], result['bias']['current'])
            result = result['loop']
        errors = []
        for f, re, im in zip(result['frequency_hz'], result['gain_re'], result['gain_im']):
            s = 2j * math.pi * f
            zb = 1 / (1 / 1000 + s * 1e-9)
            exact = 1000 / (1 + s * 1000 * 1.5915494309189535e-6) * zb / (1000 + zb)
            errors.append(abs(complex(re, im) / exact - 1))
        self.assertLess(max(errors), 1e-6)
        self.assertTrue(result['unity_crossings'])

    def test_unwrapped_phase_and_odd_180_crossings(self):
        phases = [0, -100, -200, -300, -400, -500, -600]
        # All magnitudes are two, so no unity crossings obscure phase crossings.
        gains = [2 * complex(math.cos(math.radians(p)), math.sin(math.radians(p))) for p in phases]
        tv = [-2 - 1 / g for g in gains]
        result = analyze_dual([10**i for i in range(len(tv))],
                              [z.real for z in tv], [z.imag for z in tv],
                              [0]*len(tv), [0]*len(tv))
        self.assertEqual([x['phase_deg'] for x in result['phase_crossings']], [-180, -540])
        self.assertEqual(result['unity_crossings'], [])

    def test_multiple_crossings_and_invalid_input(self):
        # ip=0 gives T=-1/(tv+2), so construct any desired T.
        gain = [2, .5, 2, .5]
        tv = [-2 - 1 / g for g in gain]
        result = analyze_dual([1, 10, 100, 1000], tv, [0]*4, [0]*4, [0]*4)
        self.assertEqual(len(result['unity_crossings']), 3)
        with self.assertRaises(ValueError):
            analyze_dual([1, 1], [0, 0], [0, 0], [0, 0], [0, 0])


if __name__ == '__main__':
    unittest.main()
