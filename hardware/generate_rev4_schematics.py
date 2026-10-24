#!/usr/bin/env python3
"""Transform A0 schematics to Rev 4 in full compliance with PvTracerPlanRev4.md."""

import re
import uuid
from pathlib import Path

BASE = Path(__file__).resolve().parent

def uid():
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

print("Extracted symbol codes successfully.")
