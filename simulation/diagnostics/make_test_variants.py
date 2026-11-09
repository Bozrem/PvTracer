import subprocess
import sys
from pathlib import Path

SIM_ROOT = Path("/Users/remybozung/PerovSat/PvTracer/simulation")
BASE_CIR = (SIM_ROOT / "circuits/candidates/channel_rsource.cir").read_text()

def make_variant(name: str, replacements: dict[str, str]) -> Path:
    text = BASE_CIR
    for k, v in replacements.items():
        text = text.replace(k, v)
    path = SIM_ROOT / f"circuits/candidates/{name}.cir"
    path.write_text(text)
    return path

# Test 1: CINT and CPLUS = 220n
make_variant("channel_test_cint220n", {
    "C100 SERVO_OUT CV_MINUS {CINT}": "C100 SERVO_OUT CV_MINUS 220n",
    "C_PLUS CV_PLUS VBIAS {C_PLUS}": "C_PLUS CV_PLUS VBIAS 220n",
})

# Test 2: CINT and CPLUS = 470n
make_variant("channel_test_cint470n", {
    "C100 SERVO_OUT CV_MINUS {CINT}": "C100 SERVO_OUT CV_MINUS 470n",
    "C_PLUS CV_PLUS VBIAS {C_PLUS}": "C_PLUS CV_PLUS VBIAS 470n",
})

# Test 3: CINT and CPLUS = 1u
make_variant("channel_test_cint1u", {
    "C100 SERVO_OUT CV_MINUS {CINT}": "C100 SERVO_OUT CV_MINUS 1u",
    "C_PLUS CV_PLUS VBIAS {C_PLUS}": "C_PLUS CV_PLUS VBIAS 1u",
})

# Test 4: CINT/CPLUS = 220n + Gate-Source snubber / damping R_damp (100 ohm + 10nF)
make_variant("channel_test_opt_b_snubber", {
    "C100 SERVO_OUT CV_MINUS {CINT}": "C100 SERVO_OUT CV_MINUS 220n",
    "C_PLUS CV_PLUS VBIAS {C_PLUS}": "C_PLUS CV_PLUS VBIAS 220n",
    "R108 GATE SOURCE {RGS}": "R108 GATE SOURCE {RGS}\nC_DAMP GATE DAMP_NODE 10n\nR_DAMP DAMP_NODE SOURCE 100",
})

print("Created test variants.")
