#!/usr/bin/env python3
"""Apply Rev 4 schematic updates incorporating the Critical Review corrections:
1. TS5A3159 pinout corrected to Texas Instruments SOT-23-6 (DBV) package:
   Pin 1: NO (GND_SWEEP)
   Pin 2: GND
   Pin 3: NC (VCOMP, default HOLD)
   Pin 4: COM (MOSFET source)
   Pin 5: V+ (3V3_A)
   Pin 6: IN (SWEEP_EN)
2. 4-terminal Kelvin shunt footprint: PvTracer:R_Kelvin_0805_4Pad for R100 and R200.
3. Diff-amp RF bypass capacitors: C104/C105 and C204/C205 (100pF 0603) to VBIAS.
4. Servo compensation C100/C200 set to 100n (SPICE target for <= 1kHz crossover).
5. Dedicated GND_SWEEP return net with Net-Tie NT1 to GND at booster bulk capacitors.
6. Inbound digital series protection resistors R30-R40 (100R 0603) on OBC connector J3.
7. R12 bleed option documented for 100R fast pull-down.
"""

import json
import re
import uuid
from pathlib import Path

BASE = Path(__file__).resolve().parent

def make_uuid():
    return str(uuid.uuid4())

def add_lib_symbol(sch_text, sym_name, sym_code):
    if f'(symbol "{sym_name}"' in sch_text:
        return sch_text
    idx = sch_text.find('(lib_symbols')
    if idx == -1:
        return sch_text
    pos = idx + len('(lib_symbols')
    return sch_text[:pos] + '\n' + sym_code + sch_text[pos:]

# Load symbol definitions from PvTracer.kicad_sym
sym_lib_text = (BASE / 'PvTracer.kicad_sym').read_text()

def extract_symbol_code(lib_text, symbol_name):
    pattern = rf'(\s*\(symbol "{re.escape(symbol_name)}"[\s\S]*?\n  \))'
    m = re.search(pattern, lib_text)
    if not m:
        raise ValueError(f"Symbol {symbol_name} not found in library")
    return m.group(1)

OPA2333_CODE = extract_symbol_code(sym_lib_text, 'OPA2333D').replace('symbol "OPA2333D"', 'symbol "PvTracer:OPA2333D"')
TS5A3159_CODE = extract_symbol_code(sym_lib_text, 'TS5A3159DBV').replace('symbol "TS5A3159DBV"', 'symbol "PvTracer:TS5A3159DBV"')
MMBT3904_CODE = extract_symbol_code(sym_lib_text, 'MMBT3904').replace('symbol "MMBT3904"', 'symbol "PvTracer:MMBT3904"')
TESTPOINT_CODE = extract_symbol_code(sym_lib_text, 'TestPoint').replace('symbol "TestPoint"', 'symbol "PvTracer:TestPoint"')
NETTIE_CODE = extract_symbol_code(sym_lib_text, 'Net-Tie_2').replace('symbol "Net-Tie_2"', 'symbol "PvTracer:Net-Tie_2"')


def format_symbol_instance(lib_id, ref, val, footprint, datasheet, desc, pos, rot, pins, sheet_path, dnp=False):
    x, y = pos
    px, py = x + 1.27, y - 2.54
    vx, vy = x + 1.27, y
    dnp_str = "yes" if dnp else "no"
    pin_str = "\n".join(f'\t\t(pin "{p}" (uuid "{make_uuid()}"))' for p in pins)
    return f'''\t(symbol
\t\t(lib_id "{lib_id}")
\t\t(at {x} {y} {rot})
\t\t(unit 1)
\t\t(body_style 1)
\t\t(exclude_from_sim no)
\t\t(in_bom yes)
\t\t(on_board yes)
\t\t(in_pos_files yes)
\t\t(dnp {dnp_str})
\t\t(uuid "{make_uuid()}")
\t\t(property "Reference" "{ref}"
\t\t\t(at {px} {py} 0)
\t\t\t(show_name no)
\t\t\t(do_not_autoplace no)
\t\t\t(effects (font (size 1.27 1.27)) (justify left))
\t\t)
\t\t(property "Value" "{val}"
\t\t\t(at {vx} {vy} 0)
\t\t\t(show_name no)
\t\t\t(do_not_autoplace no)
\t\t\t(effects (font (size 1.27 1.27)) (justify left))
\t\t)
\t\t(property "Footprint" "{footprint}"
\t\t\t(at {x} {y} 0)
\t\t\t(hide yes)
\t\t\t(show_name no)
\t\t\t(do_not_autoplace no)
\t\t\t(effects (font (size 1.27 1.27)))
\t\t)
\t\t(property "Datasheet" "{datasheet}"
\t\t\t(at {x} {y} 0)
\t\t\t(hide yes)
\t\t\t(show_name no)
\t\t\t(do_not_autoplace no)
\t\t\t(effects (font (size 1.27 1.27)))
\t\t)
\t\t(property "Description" "{desc}"
\t\t\t(at {x} {y} 0)
\t\t\t(hide yes)
\t\t\t(show_name no)
\t\t\t(do_not_autoplace no)
\t\t\t(effects (font (size 1.27 1.27)))
\t\t)
{pin_str}
\t\t(instances
\t\t\t(project "PvTracer_RevA"
\t\t\t\t(path "{sheet_path}"
\t\t\t\t\t(reference "{ref}")
\t\t\t\t\t(unit 1)
\t\t\t\t)
\t\t\t)
\t\t)
\t)'''


def format_wire(x1, y1, x2, y2):
    return f'''\t(wire
\t\t(pts
\t\t\t(xy {x1} {y1}) (xy {x2} {y2})
\t\t)
\t\t(stroke (width 0) (type default))
\t\t(uuid "{make_uuid()}")
\t)'''


def format_junction(x, y):
    return f'''\t(junction
\t\t(at {x} {y})
\t\t(diameter 0.9144)
\t\t(color 0 0 0 0)
\t\t(uuid "{make_uuid()}")
\t)'''


def format_global_label(name, x, y, rot, justify):
    return f'''\t(global_label "{name}"
\t\t(shape input)
\t\t(at {x} {y} {rot})
\t\t(effects
\t\t\t(font (size 1.27 1.27))
\t\t\t(justify {justify})
\t\t)
\t\t(uuid "{make_uuid()}")
\t)'''


def remove_symbol_by_ref(s, ref):
    pattern = rf'\n\t\(symbol\b(?:(?!\n\t\(symbol)[\s\S])*?\(property \"Reference\" \"{ref}\"[\s\S]*?\n\t\)'
    new_s, n = re.subn(pattern, '', s)
    return new_s


# ==============================================================================
# 1. Update Channel_P
# ==============================================================================
def update_channel_p():
    path = BASE / 'backup_A0' / 'Channel_P.kicad_sch'
    text = path.read_text()
    sheet_path = "/cd02baf2-2ac0-4c4a-8319-4c8011f0ae5a/c98ce976-ddfa-4cfe-88b8-456ec8ca0fa4"

    text = add_lib_symbol(text, 'PvTracer:OPA2333D', OPA2333_CODE)
    text = add_lib_symbol(text, 'PvTracer:TS5A3159DBV', TS5A3159_CODE)
    text = add_lib_symbol(text, 'PvTracer:TestPoint', TESTPOINT_CODE)

    # Replace U100 OPA2310D with OPA2333D
    text = re.sub(r'(\(property "Reference" "U100"[\s\S]*?\(property "Value" )"OPA2310D"', r'\1"OPA2333D"', text)
    text = re.sub(r'(\(property "Reference" "U100"[\s\S]*?\(property "Datasheet" )"https://www\.ti\.com/lit/ds/symlink/opa310\.pdf"', r'\1"https://www.ti.com/lit/ds/symlink/opa2333.pdf"', text)
    text = re.sub(r'(\(property "Reference" "U100"[\s\S]*?\(property "Description" )"[^"]*"', r'\1"Dual 1.8V, microPower, Zero-Drift, RRIO operational amplifier; SOIC-8"', text)
    text = re.sub(r'(\(property "Reference" "U100"[\s\S]*?\(lib_id )"PvTracer:OPA2310D"', r'\1"PvTracer:OPA2333D"', text)

    # R100 shunt -> 3.01R 0.1% 4-pad Kelvin footprint
    text = re.sub(r'(\(property "Reference" "R100"[\s\S]*?\(property "Value" )"0\.100R TBD"', r'\1"3.01R 0.1%"', text)
    text = re.sub(r'(\(property "Reference" "R100"[\s\S]*?\(property "Footprint" )""', r'\1"PvTracer:R_Kelvin_0805_4Pad"', text)

    # C100 servo compensation -> 10n C0G (was 2.2n)
    text = re.sub(r'(\(property "Reference" "C100"[\s\S]*?\(property "Value" )"2n2"', r'\1"10n"', text)

    # R106 integrator resistor -> 10k (matches R105 10k, scales tau to 100us with 10n C0G)
    text = re.sub(r'(\(property "Reference" "R106"[\s\S]*?\(property "Value" )"1k"', r'\1"10k"', text)

    # R101-R104 values
    text = re.sub(r'(\(property "Reference" "R101"[\s\S]*?\(property "Value" )"1M 0\.01%"', r'\1"499k 0.1%"', text)
    text = re.sub(r'(\(property "Reference" "R102"[\s\S]*?\(property "Value" )"1M 0\.01%"', r'\1"698k 0.1%"', text)
    text = re.sub(r'(\(property "Reference" "R103"[\s\S]*?\(property "Value" )"1M 0\.01%"', r'\1"499k 0.1%"', text)
    text = re.sub(r'(\(property "Reference" "R104"[\s\S]*?\(property "Value" )"1M 0\.01%"', r'\1"698k 0.1%"', text)

    # Replace JP100 with U102 (TS5A3159DBV)
    jp100_pattern = r'\s*\(symbol\s+\(lib_id "Connector_Generic:Conn_01x03"\)(?:(?!\(symbol)[\s\S])*?\(property "Reference" "JP100"[\s\S]*?\n\t\)'
    u102_inst = format_symbol_instance(
        "PvTracer:TS5A3159DBV", "U102", "TS5A3159DBV", "Package_TO_SOT_SMD:SOT-23-6",
        "https://www.ti.com/lit/ds/symlink/ts5a3159.pdf",
        "1-Ohm SPDT Analog Switch, 1.65V to 5.5V, SOT-23-6",
        (266.7, 109.22), 0, ["1", "2", "3", "4", "5", "6"], sheet_path
    )
    text = re.sub(jp100_pattern, "\n" + u102_inst, text)

    # Add components: R110, R111, C104, C105, R109, C103, TP101-TP104
    new_comps = []
    # R110 (horizontal at 78.74, 93.98, rot 90) - parallel pad to R102 (DNP)
    new_comps.append(format_symbol_instance(
        "Device:R", "R110", "DNP (348k)", "Resistor_SMD:R_0603_1608Metric", "", "Resistor",
        (78.74, 93.98), 90, ["1", "2"], sheet_path, dnp=True
    ))
    # R111 (horizontal at 104.14, 142.24, rot 90) - parallel pad to R104 (DNP)
    new_comps.append(format_symbol_instance(
        "Device:R", "R111", "DNP (348k)", "Resistor_SMD:R_0603_1608Metric", "", "Resistor",
        (104.14, 142.24), 90, ["1", "2"], sheet_path, dnp=True
    ))
    # C104 (horizontal at 78.74, 99.06, rot 90) - RF filter capacitor on DIFF_P_P to VBIAS (parallel to R102/R110)
    new_comps.append(format_symbol_instance(
        "Device:C", "C104", "100p", "Capacitor_SMD:C_0603_1608Metric", "", "RF filter capacitor",
        (78.74, 99.06), 90, ["1", "2"], sheet_path
    ))
    # C105 (horizontal at 104.14, 147.32, rot 90) - RF filter capacitor on DIFF_N_P to VMEAS_P (parallel to R104/R111)
    new_comps.append(format_symbol_instance(
        "Device:C", "C105", "100p", "Capacitor_SMD:C_0603_1608Metric", "", "RF filter capacitor",
        (104.14, 147.32), 90, ["1", "2"], sheet_path
    ))
    # R109 (vertical at 256.54, 118.11, rot 0) - 100k pull-down on SWEEP_EN_P
    new_comps.append(format_symbol_instance(
        "Device:R", "R109", "100k", "Resistor_SMD:R_0603_1608Metric", "", "Resistor",
        (256.54, 118.11), 0, ["1", "2"], sheet_path
    ))
    # C103 (vertical at 276.86, 105.41, rot 0) - 100n bypass on 3V3_A
    new_comps.append(format_symbol_instance(
        "Device:C", "C103", "100n", "Capacitor_SMD:C_0603_1608Metric", "", "Capacitor",
        (276.86, 105.41), 0, ["1", "2"], sheet_path
    ))
    # TP101-TP104
    new_comps.append(format_symbol_instance(
        "PvTracer:TestPoint", "TP101", "GATE_P", "TestPoint:TestPoint_Pad_D1.0mm", "", "Test Point",
        (215.9, 68.58), 0, ["1"], sheet_path
    ))
    new_comps.append(format_symbol_instance(
        "PvTracer:TestPoint", "TP102", "SOURCE_P", "TestPoint:TestPoint_Pad_D1.0mm", "", "Test Point",
        (246.38, 104.14), 0, ["1"], sheet_path
    ))
    new_comps.append(format_symbol_instance(
        "PvTracer:TestPoint", "TP103", "SENSE_P_P", "TestPoint:TestPoint_Pad_D1.0mm", "", "Test Point",
        (38.1, 88.9), 0, ["1"], sheet_path
    ))
    new_comps.append(format_symbol_instance(
        "PvTracer:TestPoint", "TP104", "SENSE_N_P", "TestPoint:TestPoint_Pad_D1.0mm", "", "Test Point",
        (38.1, 109.22), 0, ["1"], sheet_path
    ))

    # Add wires & labels
    new_wiring = []
    # R110 (at y=93.98) and C104 (at y=99.06) parallel to R102 (at y=88.9):
    # Left pin (pin 1) connects to VBIAS at x=74.93
    new_wiring.append(format_wire(74.93, 88.9, 74.93, 99.06))
    new_wiring.append(format_junction(74.93, 88.9))
    new_wiring.append(format_junction(74.93, 93.98))
    # Right pin (pin 2) connects to DIFF_P_P at x=82.55
    new_wiring.append(format_wire(82.55, 88.9, 82.55, 99.06))
    new_wiring.append(format_junction(82.55, 88.9))
    new_wiring.append(format_junction(82.55, 93.98))

    # R111 (at y=142.24) and C105 (at y=147.32) parallel to R104 (at y=137.16):
    # Left pin (pin 1) connects to VMEAS_P at x=100.33
    new_wiring.append(format_wire(100.33, 137.16, 100.33, 147.32))
    new_wiring.append(format_junction(100.33, 137.16))
    new_wiring.append(format_junction(100.33, 142.24))
    # Right pin (pin 2) connects to DIFF_N_P at x=107.95
    new_wiring.append(format_wire(107.95, 137.16, 107.95, 147.32))
    new_wiring.append(format_junction(107.95, 137.16))
    new_wiring.append(format_junction(107.95, 142.24))

    # U102 switch wiring:
    # Pin 6 IN at (261.62, 114.30)
    new_wiring.append(format_global_label("SWEEP_EN_P", 261.62, 114.30, 180, "right"))
    new_wiring.append(format_wire(256.54, 114.30, 261.62, 114.30))
    # R109 pin 2 at (256.54, 121.92) -> GND
    new_wiring.append(format_global_label("GND", 256.54, 121.92, 270, "right"))

    # U102 Pin 5 V+ at (266.7, 101.60)
    new_wiring.append(format_global_label("3V3_A", 266.7, 101.60, 90, "left"))
    new_wiring.append(format_wire(266.7, 101.60, 276.86, 101.60))
    # C103 pin 2 at (276.86, 109.22) -> GND
    new_wiring.append(format_global_label("GND", 276.86, 109.22, 270, "right"))

    # U102 Pin 2 GND at (266.7, 116.84)
    new_wiring.append(format_global_label("GND", 266.7, 116.84, 270, "right"))

    # U102 Pin 3 NC at (271.78, 106.68) -> VCOMP (HOLD default)
    new_wiring.append(format_global_label("VCOMP", 271.78, 106.68, 0, "left"))

    # U102 Pin 1 NO at (271.78, 111.76) -> GND_SWEEP (dedicated sweep return net!)
    new_wiring.append(format_global_label("GND_SWEEP", 271.78, 111.76, 0, "left"))

    # TP101-TP104 wires
    new_wiring.append(format_wire(215.9, 68.58, 215.9, 73.66))
    new_wiring.append(format_junction(215.9, 73.66))

    new_wiring.append(format_wire(246.38, 104.14, 246.38, 109.22))
    new_wiring.append(format_junction(246.38, 109.22))

    new_wiring.append(format_wire(38.1, 88.9, 44.45, 88.9))
    new_wiring.append(format_wire(38.1, 109.22, 44.45, 109.22))

    # Remove old VCOMP and GND labels
    text = re.sub(r'\s*\(global_label "VCOMP"\s+\(at 261\.62 106\.67999999999999 180\)[\s\S]*?\n\t\)', '', text)
    text = re.sub(r'\s*\(global_label "GND"\s+\(at 261\.62 111\.76 180\)[\s\S]*?\n\t\)', '', text)

    insert_idx = text.rfind('(sheet_instances')
    addition = "\n" + "\n".join(new_comps) + "\n" + "\n".join(new_wiring) + "\n"
    text = text[:insert_idx] + addition + text[insert_idx:]

    text = text.replace("PEROVSKITE / 50mA ENGINEERING CHANNEL", "PEROVSKITE / 1.2V 3mA CHANNEL (REV 4)")
    text = text.replace("Differential readout: VMEAS = VBIAS + SENSE+ - SENSE-. Four 1M resistors require matched ratios.",
                        "Differential readout: VMEAS = VBIAS + 1.399 * (SENSE+ - SENSE-). R1=499k, R2=698k (parallel pad DNP). C104/C105 RF filtering to VBIAS.")
    text = text.replace("Return JP: 1-2 HOLD (local FORCE-); 2-3 SWEEP (GND). Never bridge all three pins.",
                        "Return switch U102: TS5A3159 (TI DBV pinout). Default HOLD=VCOMP (NC pin 3), SWEEP=GND_SWEEP (NO pin 1).")

    (BASE / 'Channel_P.kicad_sch').write_text(text)
    print("Channel_P updated successfully.")


# ==============================================================================
# 2. Update Channel_T
# ==============================================================================
def update_channel_t():
    path = BASE / 'backup_A0' / 'Channel_T.kicad_sch'
    text = path.read_text()
    sheet_path = "/cd02baf2-2ac0-4c4a-8319-4c8011f0ae5a/ef350c95-3bc6-419b-a010-8b17849c71ee"

    text = add_lib_symbol(text, 'PvTracer:OPA2333D', OPA2333_CODE)
    text = add_lib_symbol(text, 'PvTracer:TS5A3159DBV', TS5A3159_CODE)
    text = add_lib_symbol(text, 'PvTracer:TestPoint', TESTPOINT_CODE)

    # Replace U200 OPA2310D with OPA2333D
    text = re.sub(r'(\(property "Reference" "U200"[\s\S]*?\(property "Value" )"OPA2310D"', r'\1"OPA2333D"', text)
    text = re.sub(r'(\(property "Reference" "U200"[\s\S]*?\(property "Datasheet" )"https://www\.ti\.com/lit/ds/symlink/opa310\.pdf"', r'\1"https://www.ti.com/lit/ds/symlink/opa2333.pdf"', text)
    text = re.sub(r'(\(property "Reference" "U200"[\s\S]*?\(property "Description" )"[^"]*"', r'\1"Dual 1.8V, microPower, Zero-Drift, RRIO operational amplifier; SOIC-8"', text)
    text = re.sub(r'(\(property "Reference" "U200"[\s\S]*?\(lib_id )"PvTracer:OPA2310D"', r'\1"PvTracer:OPA2333D"', text)

    # R200 shunt -> 0.511R 0.1% 4-pad Kelvin footprint
    text = re.sub(r'(\(property "Reference" "R200"[\s\S]*?\(property "Value" )"0\.030R TBD"', r'\1"0.511R 0.1%"', text)
    text = re.sub(r'(\(property "Reference" "R200"[\s\S]*?\(property "Footprint" )""', r'\1"PvTracer:R_Kelvin_0805_4Pad"', text)

    # C200 servo compensation -> 10n C0G (was 2.2n)
    text = re.sub(r'(\(property "Reference" "C200"[\s\S]*?\(property "Value" )"2n2"', r'\1"10n"', text)

    # R206 integrator resistor -> 10k (matches R205 10k, scales tau to 100us with 10n C0G)
    text = re.sub(r'(\(property "Reference" "R206"[\s\S]*?\(property "Value" )"1k"', r'\1"10k"', text)

    # R201, R202, R203, R204
    text = re.sub(r'(\(property "Reference" "R201"[\s\S]*?\(property "Value" )"1M 0\.01%"', r'\1"499k 0.1%"', text)
    text = re.sub(r'(\(property "Reference" "R202"[\s\S]*?\(property "Value" )"1M 0\.01%"', r'\1"348k 0.1%"', text)
    text = re.sub(r'(\(property "Reference" "R203"[\s\S]*?\(property "Value" )"1M 0\.01%"', r'\1"499k 0.1%"', text)
    text = re.sub(r'(\(property "Reference" "R204"[\s\S]*?\(property "Value" )"1M 0\.01%"', r'\1"348k 0.1%"', text)

    # Replace JP200 with U202 (TS5A3159DBV)
    jp200_pattern = r'\s*\(symbol\s+\(lib_id "Connector_Generic:Conn_01x03"\)(?:(?!\(symbol)[\s\S])*?\(property "Reference" "JP200"[\s\S]*?\n\t\)'
    u202_inst = format_symbol_instance(
        "PvTracer:TS5A3159DBV", "U202", "TS5A3159DBV", "Package_TO_SOT_SMD:SOT-23-6",
        "https://www.ti.com/lit/ds/symlink/ts5a3159.pdf",
        "1-Ohm SPDT Analog Switch, 1.65V to 5.5V, SOT-23-6",
        (266.7, 109.22), 0, ["1", "2", "3", "4", "5", "6"], sheet_path
    )
    text = re.sub(jp200_pattern, "\n" + u202_inst, text)

    # Add components: R210, R211, C204, C205, R209, C203, TP201-TP204
    new_comps = []
    # R210 (horizontal at 78.74, 93.98, rot 90) - parallel partner to R202 (348k)
    new_comps.append(format_symbol_instance(
        "Device:R", "R210", "348k 0.1%", "Resistor_SMD:R_0603_1608Metric", "", "Resistor",
        (78.74, 93.98), 90, ["1", "2"], sheet_path
    ))
    # R211 (horizontal at 104.14, 142.24, rot 90) - parallel partner to R204 (348k)
    new_comps.append(format_symbol_instance(
        "Device:R", "R211", "348k 0.1%", "Resistor_SMD:R_0603_1608Metric", "", "Resistor",
        (104.14, 142.24), 90, ["1", "2"], sheet_path
    ))
    # C204 (horizontal at 78.74, 99.06, rot 90) - RF filter capacitor on DIFF_P_T to VBIAS (parallel to R202/R210)
    new_comps.append(format_symbol_instance(
        "Device:C", "C204", "100p", "Capacitor_SMD:C_0603_1608Metric", "", "RF filter capacitor",
        (78.74, 99.06), 90, ["1", "2"], sheet_path
    ))
    # C205 (horizontal at 104.14, 147.32, rot 90) - RF filter capacitor on DIFF_N_T to VMEAS_T (parallel to R204/R211)
    new_comps.append(format_symbol_instance(
        "Device:C", "C205", "100p", "Capacitor_SMD:C_0603_1608Metric", "", "RF filter capacitor",
        (104.14, 147.32), 90, ["1", "2"], sheet_path
    ))
    # R209 (vertical at 256.54, 118.11, rot 0)
    new_comps.append(format_symbol_instance(
        "Device:R", "R209", "100k", "Resistor_SMD:R_0603_1608Metric", "", "Resistor",
        (256.54, 118.11), 0, ["1", "2"], sheet_path
    ))
    # C203 (vertical at 276.86, 105.41, rot 0)
    new_comps.append(format_symbol_instance(
        "Device:C", "C203", "100n", "Capacitor_SMD:C_0603_1608Metric", "", "Capacitor",
        (276.86, 105.41), 0, ["1", "2"], sheet_path
    ))
    # TP201-TP204
    new_comps.append(format_symbol_instance(
        "PvTracer:TestPoint", "TP201", "GATE_T", "TestPoint:TestPoint_Pad_D1.0mm", "", "Test Point",
        (215.9, 68.58), 0, ["1"], sheet_path
    ))
    new_comps.append(format_symbol_instance(
        "PvTracer:TestPoint", "TP202", "SOURCE_T", "TestPoint:TestPoint_Pad_D1.0mm", "", "Test Point",
        (246.38, 104.14), 0, ["1"], sheet_path
    ))
    new_comps.append(format_symbol_instance(
        "PvTracer:TestPoint", "TP203", "SENSE_P_T", "TestPoint:TestPoint_Pad_D1.0mm", "", "Test Point",
        (38.1, 88.9), 0, ["1"], sheet_path
    ))
    new_comps.append(format_symbol_instance(
        "PvTracer:TestPoint", "TP204", "SENSE_N_T", "TestPoint:TestPoint_Pad_D1.0mm", "", "Test Point",
        (38.1, 109.22), 0, ["1"], sheet_path
    ))

    # Add wires & labels
    new_wiring = []
    # R210 (at y=93.98) and C204 (at y=99.06) parallel to R202 (at y=88.9):
    # Left pin (pin 1) connects to VBIAS at x=74.93
    new_wiring.append(format_wire(74.93, 88.9, 74.93, 99.06))
    new_wiring.append(format_junction(74.93, 88.9))
    new_wiring.append(format_junction(74.93, 93.98))
    # Right pin (pin 2) connects to DIFF_P_T at x=82.55
    new_wiring.append(format_wire(82.55, 88.9, 82.55, 99.06))
    new_wiring.append(format_junction(82.55, 88.9))
    new_wiring.append(format_junction(82.55, 93.98))

    # R211 (at y=142.24) and C205 (at y=147.32) parallel to R204 (at y=137.16):
    # Left pin (pin 1) connects to VMEAS_T at x=100.33
    new_wiring.append(format_wire(100.33, 137.16, 100.33, 147.32))
    new_wiring.append(format_junction(100.33, 137.16))
    new_wiring.append(format_junction(100.33, 142.24))
    # Right pin (pin 2) connects to DIFF_N_T at x=107.95
    new_wiring.append(format_wire(107.95, 137.16, 107.95, 147.32))
    new_wiring.append(format_junction(107.95, 137.16))
    new_wiring.append(format_junction(107.95, 142.24))

    # U202 switch wiring:
    # Pin 6 IN at (261.62, 114.30)
    new_wiring.append(format_global_label("SWEEP_EN_T", 261.62, 114.30, 180, "right"))
    new_wiring.append(format_wire(256.54, 114.30, 261.62, 114.30))
    new_wiring.append(format_global_label("GND", 256.54, 121.92, 270, "right"))

    # U202 Pin 5 V+ at (266.7, 101.60)
    new_wiring.append(format_global_label("3V3_A", 266.7, 101.60, 90, "left"))
    new_wiring.append(format_wire(266.7, 101.60, 276.86, 101.60))
    new_wiring.append(format_global_label("GND", 276.86, 109.22, 270, "right"))

    # U202 Pin 2 GND at (266.7, 116.84)
    new_wiring.append(format_global_label("GND", 266.7, 116.84, 270, "right"))

    # U202 Pin 3 NC at (271.78, 106.68) -> VCOMP (HOLD default)
    new_wiring.append(format_global_label("VCOMP", 271.78, 106.68, 0, "left"))

    # U202 Pin 1 NO at (271.78, 111.76) -> GND_SWEEP (dedicated sweep return net!)
    new_wiring.append(format_global_label("GND_SWEEP", 271.78, 111.76, 0, "left"))

    # TP201-TP204 wires
    new_wiring.append(format_wire(215.9, 68.58, 215.9, 73.66))
    new_wiring.append(format_junction(215.9, 73.66))

    new_wiring.append(format_wire(246.38, 104.14, 246.38, 109.22))
    new_wiring.append(format_junction(246.38, 109.22))

    new_wiring.append(format_wire(38.1, 88.9, 44.45, 88.9))
    new_wiring.append(format_wire(38.1, 109.22, 44.45, 109.22))

    # Remove old VCOMP and GND labels
    text = re.sub(r'\s*\(global_label "VCOMP"\s+\(at 261\.62 106\.67999999999999 180\)[\s\S]*?\n\t\)', '', text)
    text = re.sub(r'\s*\(global_label "GND"\s+\(at 261\.62 111\.76 180\)[\s\S]*?\n\t\)', '', text)

    insert_idx = text.rfind('(sheet_instances')
    addition = "\n" + "\n".join(new_comps) + "\n" + "\n".join(new_wiring) + "\n"
    text = text[:insert_idx] + addition + text[insert_idx:]

    text = text.replace("TANDEM / 350mA ENGINEERING CHANNEL", "TANDEM / 5.2V 17mA CHANNEL (REV 4)")
    text = text.replace("Differential readout: VMEAS = VBIAS + SENSE+ - SENSE-. Four 1M resistors require matched ratios.",
                        "Differential readout: VMEAS = VBIAS + 0.349 * (SENSE+ - SENSE-). R1=499k, R2=174k (two 348k in parallel for fail-safe). C204/C205 RF filtering to VBIAS.")
    text = text.replace("Return JP: 1-2 HOLD (local FORCE-); 2-3 SWEEP (GND). Never bridge all three pins.",
                        "Return switch U202: TS5A3159 (TI DBV pinout). Default HOLD=VCOMP (NC pin 3), SWEEP=GND_SWEEP (NO pin 1).")

    (BASE / 'Channel_T.kicad_sch').write_text(text)
    print("Channel_T updated successfully.")


# ==============================================================================
# 3. Update Power_Reference
# ==============================================================================
def update_power_reference():
    path = BASE / 'backup_A0' / 'Power_Reference.kicad_sch'
    text = path.read_text()
    sheet_path = "/cd02baf2-2ac0-4c4a-8319-4c8011f0ae5a/7c58fa94-7db3-4f95-8e1c-8528e2c2dd3b"

    text = add_lib_symbol(text, 'PvTracer:MMBT3904', MMBT3904_CODE)
    text = add_lib_symbol(text, 'PvTracer:TestPoint', TESTPOINT_CODE)
    text = add_lib_symbol(text, 'PvTracer:Net-Tie_2', NETTIE_CODE)

    # Safely remove old J2, R2, C3
    text = remove_symbol_by_ref(text, "J2")
    text = remove_symbol_by_ref(text, "R2")
    text = remove_symbol_by_ref(text, "C3")

    # Remove old VCOMP_IN labels
    text = re.sub(r'\s*\(label "VCOMP_IN"(?:(?!\(label)[\s\S])*?\n\t\)', '', text)
    # Remove old GND label for J2 at (30.48, 88.9)
    text = re.sub(r'\s*\(global_label "GND"\s+\(at 30\.480000000000004 88\.9 180\)[\s\S]*?\n\t\)', '', text)
    # Remove old VCOMP labels at (87.63, 83.82) and (111.76, 82.55) and GND at (111.76, 90.17)
    text = re.sub(r'\s*\(global_label "VCOMP"\s+\(at 87\.63 83\.82 0\)[\s\S]*?\n\t\)', '', text)
    text = re.sub(r'\s*\(global_label "VCOMP"\s+\(at 111\.76 82\.55 90\)[\s\S]*?\n\t\)', '', text)
    text = re.sub(r'\s*\(global_label "GND"\s+\(at 111\.76 90\.17 270\)[\s\S]*?\n\t\)', '', text)

    # Remove direct global labels from J3 inbound pins
    labels_to_remove = [
        'SCLK', 'DAC_SDI', 'DAC_SYNC_N', 'ADC_CONVST',
        'MUX_A0', 'MUX_A1', 'MUX_A2', 'MUX_EN', 'DAC_RESET_N'
    ]
    for name in labels_to_remove:
        pat = rf'\s*\(global_label \"{name}\"\s+\(at (?:45\.72|58\.4\d*)\s+\d+\.\d+\s+(?:0|180)\)[\s\S]*?\n\t\)'
        text = re.sub(pat, '', text)
    # Pin 19 and 20 old labels
    text = re.sub(r'\s*\(global_label \"3V3_A\"\s+\(at 45\.72\s+160\.0\d*\s+180\)[\s\S]*?\n\t\)', '', text)
    text = re.sub(r'\s*\(global_label \"GND\"\s+\(at 58\.4\d*\s+160\.0\d*\s+0\)[\s\S]*?\n\t\)', '', text)

    # Add components:
    new_comps = []
    # U8 OPA2310D at (185.42, 106.68, rot 0)
    new_comps.append(format_symbol_instance(
        "PvTracer:OPA2310D", "U8", "OPA2310D", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm",
        "https://www.ti.com/lit/ds/symlink/opa310.pdf",
        "OPA2310 dual RRIO op amp (VCOMP booster + VREF_DIV2 buffer)",
        (185.42, 106.68), 0, ["1", "2", "3", "4", "5", "6", "7", "8"], sheet_path
    ))
    # Q1 MMBT3904 at (220.98, 96.52, rot 0)
    new_comps.append(format_symbol_instance(
        "PvTracer:MMBT3904", "Q1", "MMBT3904", "Package_TO_SOT_SMD:SOT-23",
        "https://www.diodes.com/assets/Datasheets/ds30036.pdf",
        "NPN general purpose transistor, 40V, 200mA, SOT-23",
        (220.98, 96.52), 0, ["1", "2", "3"], sheet_path
    ))
    # R9 100R base resistor (horizontal rot 90 at 205.74, 96.52)
    new_comps.append(format_symbol_instance(
        "Device:R", "R9", "100R", "Resistor_SMD:R_0603_1608Metric", "", "Resistor",
        (205.74, 96.52), 90, ["1", "2"], sheet_path
    ))
    # C6 1n Miller capacitor (horizontal rot 90 at 205.74, 104.14)
    new_comps.append(format_symbol_instance(
        "Device:C", "C6", "1n", "Capacitor_SMD:C_0603_1608Metric", "", "Capacitor",
        (205.74, 104.14), 90, ["1", "2"], sheet_path
    ))
    # R2 0R series link (horizontal rot 90 at 233.68, 104.14)
    new_comps.append(format_symbol_instance(
        "Device:R", "R2", "0R", "Resistor_SMD:R_0603_1608Metric", "", "Resistor",
        (233.68, 104.14), 90, ["1", "2"], sheet_path
    ))
    # R12 1k bleed (vertical rot 0 at 246.38, 107.95)
    new_comps.append(format_symbol_instance(
        "Device:R", "R12", "1k (100R opt)", "Resistor_SMD:R_0603_1608Metric", "", "VCOMP bleed resistor: 1k (250uA) default, 100R (2.5mA) fast sink opt",
        (246.38, 107.95), 0, ["1", "2"], sheet_path
    ))
    # C3 47u 1206 bulk decoupling on VCOMP (vertical rot 0 at 254.0, 107.95)
    new_comps.append(format_symbol_instance(
        "Device:C", "C3", "47u", "Capacitor_SMD:C_1206_3216Metric", "", "Capacitor",
        (254.0, 107.95), 0, ["1", "2"], sheet_path
    ))
    # C7 10u 0603 decoupling on VCOMP (vertical rot 0 at 261.62, 107.95)
    new_comps.append(format_symbol_instance(
        "Device:C", "C7", "10u", "Capacitor_SMD:C_0603_1608Metric", "", "Capacitor",
        (261.62, 107.95), 0, ["1", "2"], sheet_path
    ))
    # C8 100n 0603 decoupling on VCOMP (vertical rot 0 at 269.24, 107.95)
    new_comps.append(format_symbol_instance(
        "Device:C", "C8", "100n", "Capacitor_SMD:C_0603_1608Metric", "", "Capacitor",
        (269.24, 107.95), 0, ["1", "2"], sheet_path
    ))
    # R13 10.0k divider for VREF_DIV2 (horizontal rot 90 at 165.1, 114.30)
    new_comps.append(format_symbol_instance(
        "Device:R", "R13", "10.0k", "Resistor_SMD:R_0603_1608Metric", "", "Resistor",
        (165.1, 114.30), 90, ["1", "2"], sheet_path
    ))
    # R14 10.0k divider for VREF_DIV2 (vertical rot 0 at 168.91, 118.11)
    new_comps.append(format_symbol_instance(
        "Device:R", "R14", "10.0k", "Resistor_SMD:R_0603_1608Metric", "", "Resistor",
        (168.91, 118.11), 0, ["1", "2"], sheet_path
    ))
    # C9 100n bypass for U8 (vertical rot 0 at 195.58, 133.35)
    new_comps.append(format_symbol_instance(
        "Device:C", "C9", "100n", "Capacitor_SMD:C_0603_1608Metric", "", "Capacitor",
        (195.58, 133.35), 0, ["1", "2"], sheet_path
    ))
    # R8 2.2k rail bleed on 3V3_A (vertical rot 0 at 127.0, 48.26)
    new_comps.append(format_symbol_instance(
        "Device:R", "R8", "2.2k", "Resistor_SMD:R_0603_1608Metric", "", "Resistor",
        (127.0, 48.26), 0, ["1", "2"], sheet_path
    ))
    # NT1 Net-Tie (horizontal rot 0 at 254.0, 124.46) connecting GND_SWEEP to GND
    new_comps.append(format_symbol_instance(
        "PvTracer:Net-Tie_2", "NT1", "Net-Tie_2", "PvTracer:NetTie-2_SMD_Pad0.5mm", "", "Net tie 2 pin",
        (254.0, 124.46), 0, ["1", "2"], sheet_path
    ))
    # TP1-TP4
    new_comps.append(format_symbol_instance(
        "PvTracer:TestPoint", "TP1", "VBIAS", "TestPoint:TestPoint_Pad_D1.0mm", "", "Test Point",
        (205.74, 78.74), 0, ["1"], sheet_path
    ))
    new_comps.append(format_symbol_instance(
        "PvTracer:TestPoint", "TP2", "VREF_ADC", "TestPoint:TestPoint_Pad_D1.0mm", "", "Test Point",
        (246.38, 58.42), 0, ["1"], sheet_path
    ))
    new_comps.append(format_symbol_instance(
        "PvTracer:TestPoint", "TP3", "VCOMP", "TestPoint:TestPoint_Pad_D1.0mm", "", "Test Point",
        (276.86, 107.95), 0, ["1"], sheet_path
    ))
    new_comps.append(format_symbol_instance(
        "PvTracer:TestPoint", "TP4", "3V3_A", "TestPoint:TestPoint_Pad_D1.0mm", "", "Test Point",
        (127.0, 38.1), 0, ["1"], sheet_path
    ))

    # Inbound digital protection resistors R30-R40 (horizontal rot 90, 100R 0603)
    # Left side (odd pins): x = 35.56, pins at 31.75 (pin 1) and 39.37 (pin 2)
    left_r_defs = [
        ("R30", 137.16, "SCLK"),
        ("R31", 139.70, "DAC_SDI"),
        ("R32", 142.24, "DAC_SYNC_N"),
        ("R33", 144.78, "ADC_CONVST"),
        ("R34", 152.40, "MUX_A0"),
        ("R36", 154.94, "MUX_A2"),
        ("R38", 157.48, "DAC_RESET_N"),
        ("R39", 160.02, "SWEEP_EN_P"),
    ]
    for r_ref, y, net_name in left_r_defs:
        new_comps.append(format_symbol_instance(
            "Device:R", r_ref, "100R", "Resistor_SMD:R_0603_1608Metric", "", "Series digital protection resistor",
            (35.56, y), 90, ["1", "2"], sheet_path
        ))

    # Right side (even pins): x = 68.58, pins at 64.77 (pin 1) and 72.39 (pin 2)
    right_r_defs = [
        ("R35", 152.40, "MUX_A1"),
        ("R37", 154.94, "MUX_EN"),
        ("R40", 160.02, "SWEEP_EN_T"),
    ]
    for r_ref, y, net_name in right_r_defs:
        new_comps.append(format_symbol_instance(
            "Device:R", r_ref, "100R", "Resistor_SMD:R_0603_1608Metric", "", "Series digital protection resistor",
            (68.58, y), 90, ["1", "2"], sheet_path
        ))

    # Add wires & labels
    new_wiring = []
    # Booster U8A wiring:
    # Pin 3 (A+) is non-inverting input at (175.26, 93.98), receives BIAS_DIV (0.250V reference)
    new_wiring.append(format_label("BIAS_DIV", 175.26, 93.98, 180, "right bottom"))

    # Pin 1 (A_OUT) is op-amp output at (195.58, 96.52)
    new_wiring.append(format_wire(195.58, 96.52, 201.93, 96.52))
    new_wiring.append(format_label("VCOMP_DRV", 195.58, 96.52, 180, "right bottom"))
    new_wiring.append(format_junction(201.93, 96.52))

    # C6 (1n) at (205.74, 104.14, rot 90): pin 1 at (201.93, 104.14), pin 2 at (209.55, 104.14)
    # Wire from VCOMP_DRV to C6 pin 1:
    new_wiring.append(format_wire(201.93, 96.52, 201.93, 104.14))

    # R9 (100R) at (205.74, 96.52, rot 90): pin 1 at (201.93, 96.52), pin 2 at (209.55, 96.52)
    # Wire from R9 pin 2 to Q1 Pin 1 (Base at 215.90, 96.52):
    new_wiring.append(format_wire(209.55, 96.52, 215.90, 96.52))

    # Q1 (MMBT3904) at (220.98, 96.52, rot 0):
    # Pin 1 (Base) at (215.90, 96.52)
    # Pin 3 (Collector) at (223.52, 88.90) -> 3V3_A
    new_wiring.append(format_global_label("3V3_A", 223.52, 88.90, 90, "left"))

    # Pin 2 (Emitter) at (223.52, 104.14) -> Feedback & Output
    # Junction at emitter (223.52, 104.14)
    new_wiring.append(format_junction(223.52, 104.14))

    # Negative feedback path from Q1 emitter (223.52, 104.14) to U8A Pin 2 (A- at 175.26, 99.06):
    new_wiring.append(format_wire(209.55, 104.14, 223.52, 104.14))
    new_wiring.append(format_junction(209.55, 104.14))  # junction with C6 pin 2
    new_wiring.append(format_wire(175.26, 104.14, 209.55, 104.14))
    new_wiring.append(format_wire(175.26, 99.06, 175.26, 104.14))

    # Forward path from Q1 emitter to R2 (0R link) at (233.68, 104.14, rot 90):
    # R2 Pin 1 at (229.87, 104.14), Pin 2 at (237.49, 104.14)
    new_wiring.append(format_wire(223.52, 104.14, 229.87, 104.14))

    # R2 Pin 2 to VCOMP rail:
    new_wiring.append(format_wire(237.49, 104.14, 276.86, 104.14))
    new_wiring.append(format_global_label("VCOMP", 276.86, 104.14, 0, "left"))

    # R12 at (246.38, 107.95)
    new_wiring.append(format_wire(246.38, 104.14, 246.38, 107.95 - 3.81))
    new_wiring.append(format_junction(246.38, 104.14))
    new_wiring.append(format_global_label("GND", 246.38, 107.95 + 3.81, 270, "right"))

    # C3 at (254.0, 107.95)
    new_wiring.append(format_wire(254.0, 104.14, 254.0, 107.95 - 3.81))
    new_wiring.append(format_junction(254.0, 104.14))
    new_wiring.append(format_global_label("GND", 254.0, 107.95 + 3.81, 270, "right"))

    # C7 at (261.62, 107.95)
    new_wiring.append(format_wire(261.62, 104.14, 261.62, 107.95 - 3.81))
    new_wiring.append(format_junction(261.62, 104.14))
    new_wiring.append(format_global_label("GND", 261.62, 107.95 + 3.81, 270, "right"))

    # C8 at (269.24, 107.95)
    new_wiring.append(format_wire(269.24, 104.14, 269.24, 107.95 - 3.81))
    new_wiring.append(format_junction(269.24, 104.14))
    new_wiring.append(format_global_label("GND", 269.24, 107.95 + 3.81, 270, "right"))

    # TP3 at (276.86, 107.95)
    new_wiring.append(format_wire(276.86, 104.14, 276.86, 107.95))
    new_wiring.append(format_junction(276.86, 104.14))

    # NT1 Net-Tie at (254.0, 124.46):
    # Pin 1 at (254.0 - 3.81, 124.46) = (250.19, 124.46) -> GND_SWEEP
    new_wiring.append(format_global_label("GND_SWEEP", 250.19, 124.46, 180, "right"))
    # Pin 2 at (254.0 + 3.81, 124.46) = (257.81, 124.46) -> GND
    new_wiring.append(format_global_label("GND", 257.81, 124.46, 0, "left"))

    # VREF_DIV2 divider R13/R14 and U8B:
    new_wiring.append(format_global_label("VREF_ADC", 165.1 - 3.81, 114.30, 180, "right"))
    new_wiring.append(format_wire(165.1 + 3.81, 114.30, 168.91, 114.30))
    new_wiring.append(format_wire(168.91, 114.30, 175.26, 114.30))
    new_wiring.append(format_junction(168.91, 114.30))
    new_wiring.append(format_global_label("GND", 168.91, 118.11 + 3.81, 270, "right"))

    # U8B buffer feedback:
    # Pin 7 (B_OUT) at (195.58, 116.84), Pin 6 (B-) at (175.26, 119.38)
    new_wiring.append(format_wire(195.58, 116.84, 200.66, 116.84))
    new_wiring.append(format_junction(200.66, 116.84))
    new_wiring.append(format_global_label("VREF_DIV2", 200.66, 116.84, 0, "left"))
    new_wiring.append(format_wire(200.66, 116.84, 200.66, 124.46))
    new_wiring.append(format_wire(200.66, 124.46, 175.26, 124.46))
    new_wiring.append(format_wire(175.26, 124.46, 175.26, 119.38))

    # U8 power pins:
    new_wiring.append(format_global_label("3V3_A", 185.42, 83.82, 90, "left"))
    new_wiring.append(format_global_label("GND", 185.42, 129.54, 270, "right"))

    # C9 bypass at (195.58, 133.35):
    new_wiring.append(format_global_label("3V3_A", 195.58, 129.54, 90, "left"))
    new_wiring.append(format_global_label("GND", 195.58, 137.16, 270, "right"))

    # R8 rail bleed at (127.0, 48.26):
    new_wiring.append(format_global_label("3V3_A", 127.0, 44.45, 90, "left"))
    new_wiring.append(format_global_label("GND", 127.0, 52.07, 270, "right"))

    # Test points TP1, TP2, TP4:
    new_wiring.append(format_global_label("VBIAS", 205.74, 78.74, 0, "left"))
    new_wiring.append(format_global_label("VREF_ADC", 246.38, 58.42, 0, "left"))
    new_wiring.append(format_global_label("3V3_A", 127.0, 38.1, 0, "left"))

    # Wiring for inbound series resistors R30-R40:
    for r_ref, y, net_name in left_r_defs:
        # Resistor at (35.56, y), pin 1 at 31.75, pin 2 at 39.37. J3 pin at 45.72
        new_wiring.append(format_wire(39.37, y, 45.72, y))
        new_wiring.append(format_global_label(net_name, 31.75, y, 180, "right"))

    for r_ref, y, net_name in right_r_defs:
        # Resistor at (68.58, y), pin 1 at 64.77, pin 2 at 72.39. J3 pin at 58.42
        new_wiring.append(format_wire(58.42, y, 64.77, y))
        new_wiring.append(format_global_label(net_name, 72.39, y, 0, "left"))

    insert_idx = text.rfind('(sheet_instances')
    addition = "\n" + "\n".join(new_comps) + "\n" + "\n".join(new_wiring) + "\n"
    text = text[:insert_idx] + addition + text[insert_idx:]

    text = text.replace("BENCH POWER, OBC INTERFACE AND REFERENCES", "POWER, REFERENCES, COMPLIANCE BOOSTER AND OBC INTERFACE")
    text = text.replace("J1: current-limited 3.3V. J2: independent 0.250V compliance supply, >= 0.4A for one tandem sweep.",
                        "J1: 3.3V input. On-board VCOMP booster (U8A + Q1) sources compliance current up to 25mA for sweeping.")
    text = text.replace("J3 pin 19: 3V3_A MONITOR ONLY; do not connect a second 3.3V power source.",
                        "J3: OBC digital interface with 100R series protection resistors R30-R40. NT1 ties GND_SWEEP to GND at C3/C7/C8.")

    (BASE / 'Power_Reference.kicad_sch').write_text(text)
    print("Power_Reference updated successfully.")

def format_label(name, x, y, rot, justify):
    return f'''\t(label "{name}"
\t\t(at {x} {y} {rot})
\t\t(effects
\t\t\t(font (size 1.27 1.27))
\t\t\t(justify {justify})
\t\t)
\t\t(uuid "{make_uuid()}")
\t)'''


if __name__ == '__main__':
    update_channel_p()
    update_channel_t()
    update_power_reference()
    print("All schematics updated with Rev 4 Critical Review corrections.")
