#!/usr/bin/env python3
"""Export the real KiCad netlist and check the A0 electrical connection contract.

Requires only Python's standard library and kicad-cli. This verifies wiring, not
analog performance or physical pin/land-pattern correctness.
"""
import csv
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET

BASE = Path(__file__).resolve().parent
OUT = BASE / 'verification'
OUT.mkdir(exist_ok=True)
CLI = (os.environ.get('KICAD_CLI') or shutil.which('kicad-cli') or
       '/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli')
SCHEMATIC = BASE / 'PvTracer_RevA.kicad_sch'

if 'KICAD_FOOTPRINT_DIR' not in os.environ:
    for candidate in [
        Path('/Applications/KiCad/KiCad.app/Contents/SharedSupport/footprints'),
        Path('/usr/share/kicad/footprints'),
    ]:
        if candidate.is_dir():
            os.environ['KICAD_FOOTPRINT_DIR'] = str(candidate)
            os.environ.setdefault('KICAD8_FOOTPRINT_DIR', str(candidate))
            os.environ.setdefault('KICAD10_FOOTPRINT_DIR', str(candidate))
            break


def run(*args):
    try:
        argv = list(map(str, args))
        # Export into a fresh location. A failed tool must never leave the next
        # check reading an older file under the requested output name.
        with tempfile.TemporaryDirectory(prefix='export-', dir=OUT) as directory:
            output_index = argv.index('-o') + 1
            destination = Path(argv[output_index])
            fresh = Path(directory) / destination.name
            argv[output_index] = str(fresh)
            subprocess.run([CLI, *argv], check=True, timeout=60)
            if not fresh.is_file():
                raise RuntimeError(f'Exporter did not create {fresh.name}')
            fresh.replace(destination)
    except Exception as e:
        (OUT / 'connectivity.json').write_text(json.dumps({
            'status': 'invalid', 'reason': str(e),
            'limitations': ['Fresh CAD export failed; previous exports are not current evidence'],
        }, indent=2) + '\n')
        raise


run('sch', 'export', 'netlist', '--format', 'kicadxml', SCHEMATIC,
    '-o', OUT / 'netlist.xml')
run('sch', 'erc', '--format', 'json', '--severity-all',
    SCHEMATIC, '-o', OUT / 'erc.json')
intent = json.loads((BASE / 'design-intent.json').read_text())
root = ET.parse(OUT / 'netlist.xml').getroot()
actual_groups = {}
pin_to_net = {}
for net in root.findall('./nets/net'):
    code = net.attrib['code']
    nodes = {(node.attrib['ref'], node.attrib['pin']) for node in net.findall('node')}
    actual_groups[code] = nodes
    for pin in nodes:
        assert pin not in pin_to_net, f'Pin appears twice: {pin}'
        pin_to_net[pin] = code

global_names = set(intent['globalNets'])
expected = {}
for sheet, components in intent['sheets'].items():
    for component in components:
        ref = component['reference']
        if ref.startswith('#'):
            continue
        for pin, name in component['nets'].items():
            group = ('global', name) if name in global_names else (sheet, name)
            expected.setdefault(group, set()).add((ref, pin))

failures = []
for group, pins in expected.items():
    missing = pins - pin_to_net.keys()
    if missing:
        failures.append(f'{group}: missing pins {sorted(missing)}')
        continue
    codes = {pin_to_net[p] for p in pins}
    if len(codes) != 1:
        failures.append(f'{group}: split across {len(codes)} nets')
        continue
    actual = actual_groups[next(iter(codes))]
    if actual != pins:
        failures.append(f'{group}: extra pins {sorted(actual - pins)}')

# Topology-specific invariants protect the Rev 4 architecture:
def net(ref, pin):
    return pin_to_net[(ref, str(pin))]


# 1. 4-wire Kelvin integrity
assert len({net('J100', 3), net('J200', 3), net('J100', 4), net('J3', 2)}) == 4, \
    'Negative sense leads, force return and ground must remain distinct'
assert net('U101', 3) == net('U201', 3) == net('U1', 7), 'Current sense REF must use quiet bias'
assert net('U101', 3) != net('J100', 4), 'Quiet VBIAS must not merge with power VCOMP'

# 2. Simultaneous sampling ADCs
assert net('U6', 6) == net('U7', 6), 'ADCs require common conversion trigger'
assert net('U6', 7) != net('U7', 7), 'ADC output pins must remain separate'

# 3. Rev 4 TS5A3159 active return switches (U102, U202)
# Break-before-make: COM (pin 4) -> MOSFET source; NC (pin 3) -> VCOMP; NO (pin 1) -> GND_SWEEP; IN (pin 6) -> SWEEP_EN; V+ (pin 5) -> 3V3_A; GND (pin 2) -> GND
for offset, ch, sw_en in [(100, 'P', 'SWEEP_EN_P'), (200, 'T', 'SWEEP_EN_T')]:
    sw_ref = f'U{offset+2}'
    q_ref = f'Q{offset}'
    j_cell = f'J{offset}'
    degen_ref = f'R{offset+12}'
    assert net(sw_ref, 4) == net(degen_ref, 2), f'Channel {ch} return COM must connect to degeneration resistor {degen_ref} pin 2'
    assert net(q_ref, 2) == net(degen_ref, 1), f'Channel {ch} MOSFET source must connect to degeneration resistor {degen_ref} pin 1'
    assert net(sw_ref, 3) == net(j_cell, 4) == net('J100', 4), f'Channel {ch} default return NC must equal VCOMP (HOLD)'
    assert net(sw_ref, 1) == net('NT1', 1), f'Channel {ch} active return NO must equal GND_SWEEP'
    assert net(sw_ref, 6) == net(f'R{offset+9}', 1), f'Channel {ch} switch IN must connect to pull-down'
    assert net(sw_ref, 5) == net('R1', 2), f'Channel {ch} switch V+ must connect to 3V3_A'
    assert net(sw_ref, 2) == net('J3', 2), f'Channel {ch} switch GND must connect to GND'
    assert net(f'JP{offset+1}', 1) != net(f'JP{offset+1}', 2), f'Open ARM {offset+1} must isolate gate drive'

# 4. Rev 4 Integrated VCOMP compliance booster (U8A + Q1) and Net-Tie NT1
assert net('NT1', 1) != net('NT1', 2), 'Net-Tie NT1 must keep GND_SWEEP and GND distinct'
assert net('NT1', 2) == net('J3', 2), 'Net-Tie NT1 pin 2 must tie to GND'
assert net('U8', 3) == net('U1', 5), 'Booster non-inverting input must connect to quiet BIAS_DIV'
assert net('U8', 2) == net('C6', 1) == net('R15', 1), 'Booster feedback summing node FB_SUM must connect U8 pin 2, C6 pin 1, and R15 pin 1'
assert net('Q1', 2) == net('R2', 1) == net('C6', 2), 'Booster emitter node VCOMP_FB must connect Q1 pin 2, R2 pin 1, and C6 pin 2'
assert net('U8', 1) == net('R9', 1), 'Booster output must drive Q1 base resistor R9'
assert net('Q1', 1) == net('R9', 2), 'Q1 base must connect to base resistor R9'
assert net('Q1', 3) == net('R1', 2), 'Q1 collector must be powered from 3V3_A'
assert net('R2', 2) == net('R15', 2) == net('J100', 4), 'R2 sense and R15 remote sense must connect to VCOMP rail'
assert net('R12', 1) == net('J100', 4) and net('R12', 2) == net('J3', 2), 'R12 must provide minimum bleed from VCOMP to GND'

# 5. Rev 4 VREF_DIV2 buffer (U8B) and calibration routing
assert net('U8', 5) == net('R13', 2) == net('R14', 1), 'U8B non-inverting input must connect to R13/R14 divider'
assert net('U8', 6) == net('U8', 7), 'U8B must be configured as unity-gain follower'
assert net('U8', 7) == net('U3', 12) == net('U4', 12), 'Buffered VREF_DIV2 must route to TMUX1108 pin 12 calibration inputs'

# 6. Rev 4 Rail bleed resistor (R8)
assert net('R8', 1) == net('R1', 2) and net('R8', 2) == net('J3', 2), 'R8 2.2k must bleed 3V3_A rail to GND'

# 7. Rev 4 Inbound digital protection resistors R30-R40
assert net('J3', 1) == net('R30', 2) and net('R30', 1) == net('U2', 6), 'SCLK protected by R30'
assert net('J3', 3) == net('R31', 2) and net('R31', 1) == net('U2', 7), 'DAC_SDI protected by R31'
assert net('J3', 5) == net('R32', 2) and net('R32', 1) == net('U2', 5), 'DAC_SYNC_N protected by R32'
assert net('J3', 7) == net('R33', 2) and net('R33', 1) == net('U6', 6), 'ADC_CONVST protected by R33'
assert net('J3', 13) == net('R34', 2) and net('R34', 1) == net('U3', 1), 'MUX_A0 protected by R34'
assert net('J3', 14) == net('R35', 1) and net('R35', 2) == net('U3', 16), 'MUX_A1 protected by R35'
assert net('J3', 15) == net('R36', 2) and net('R36', 1) == net('U3', 15), 'MUX_A2 protected by R36'
assert net('J3', 16) == net('R37', 1) and net('R37', 2) == net('U3', 2), 'MUX_EN protected by R37'
assert net('J3', 17) == net('R38', 2) and net('R38', 1) == net('U2', 17), 'DAC_RESET_N protected by R38'
assert net('J3', 19) == net('R39', 2) and net('R39', 1) == net('U102', 6), 'SWEEP_EN_P protected by R39'
assert net('J3', 20) == net('R40', 1) and net('R40', 2) == net('U202', 6), 'SWEEP_EN_T protected by R40'

# 8. Symmetrical diff-amp RF and feedback capacitors
assert net('C104', 1) == net('U1', 7) and net('C104', 2) == net('U100', 3), 'C104 sits across R102 to VBIAS'
assert net('C105', 1) == net('U100', 1) and net('C105', 2) == net('U100', 2), 'C105 sits across feedback R104 between VMEAS_P and DIFF_N_P'
assert net('C204', 1) == net('U1', 7) and net('C204', 2) == net('U200', 3), 'C204 sits across R202 to VBIAS'
assert net('C205', 1) == net('U200', 1) and net('C205', 2) == net('U200', 2), 'C205 sits across feedback R204 between VMEAS_T and DIFF_N_T'

# 9. Rescaled C0G servo integrator (SPACE-02) and lead-lag damping
assert net('R106', 2) == net('R113', 2) == net('U100', 6), 'R106 and R113 lead-lag form integrator at U100B inverting input'
assert net('C100', 2) == net('R113', 1), 'C100 and R113 must connect in series'
assert net('C100', 1) == net('U100', 7), 'C100 must connect to CV_OUT_P'
assert net('R105', 2) == net('C106', 1) == net('U100', 5), 'R105 and C106 connect at U100B non-inverting input'
assert net('C106', 2) == net('R114', 1), 'C106 and R114 must connect in series'
assert net('R114', 2) == net('U1', 7), 'R114 must terminate at quiet VBIAS'
assert net('R206', 2) == net('C200', 2) == net('U200', 6), 'R206 and C200 form integrator at U200B inverting input'
assert net('C200', 1) == net('U200', 7), 'C200 must connect to CV_OUT_T'
assert net('R205', 2) == net('C206', 1) == net('U200', 5), 'R205 and C206 connect at U200B non-inverting input'
assert net('C206', 2) == net('U1', 7), 'C206 filter must terminate at quiet VBIAS'

components = root.findall('./components/comp')
try:
    kicad_ver = subprocess.check_output([CLI, 'version'], text=True).strip()
except Exception:
    kicad_ver = 'KiCad 10 (CLI)'

report = {
    'status': 'pass' if not failures else 'fail',
    'kicad_version': kicad_ver,
    'schematic_sheets': len(root.findall('./design/sheet')),
    'physical_components': len(components),
    'checked_net_groups': len(expected),
    'checked_pin_assignments': sum(map(len, expected.values())),
    'connectivity_failures': failures,
    'erc_violations': sum(len(s['violations']) for s in json.loads((OUT / 'erc.json').read_text())['sheets']),
    'limitations': [
        'No SPICE, settling, accuracy, thermal, power-off or hardware validation',
        'No PCB layout or DRC; load MOSFETs and Kelvin shunts are unselected',
        'ERC uses KiCad default ignored checks listed in erc.json',
    ],
}
if report['erc_violations']:
    report['status'] = 'fail'
(OUT / 'connectivity.json').write_text(json.dumps(report, indent=2) + '\n')
with (OUT / 'draft-bom.csv').open('w', newline='') as f:
    writer = csv.writer(f)
    writer.writerow(['Reference', 'Value', 'Symbol', 'Footprint', 'Status'])
    for c in components:
        writer.writerow([c.attrib['ref'], c.findtext('value'),
                         c.find('libsource').attrib['part'], c.findtext('footprint', ''),
                         'DRAFT - sourcing and physical footprint audit pending'])
print(json.dumps(report, indent=2))
if failures or report['erc_violations']:
    raise SystemExit(1)
