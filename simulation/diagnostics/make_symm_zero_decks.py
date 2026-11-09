import sys
from pathlib import Path

SIM_ROOT = Path("/Users/remybozung/PerovSat/PvTracer/simulation")
BASE_CIR = (SIM_ROOT / "circuits/candidates/channel_rsource.cir").read_text()

# Symmetrical damping zero network
# Inverting side: R_Z in series with C100
# Non-inverting side: R_Z_PLUS in series with C_PLUS
# Let's test R_Z = 1k, 1.5k, 2.2k, 3.3k, 4.7k
for rz in [1000, 1500, 2200, 3300, 4700]:
    deck = BASE_CIR.replace(
        "C100 SERVO_OUT CV_MINUS {CINT}",
        f"R_Z SERVO_OUT SERVO_FB {rz}\n"
        f"C100 SERVO_FB CV_MINUS {{CINT}}"
    ).replace(
        "C_PLUS CV_PLUS VBIAS {C_PLUS}",
        f"R_Z_PLUS CV_PLUS CV_PLUS_FB {rz}\n"
        f"C_PLUS CV_PLUS_FB VBIAS {{C_PLUS}}"
    )
    name = f"channel_symm_rz_{rz}"
    path = SIM_ROOT / f"circuits/candidates/{name}.cir"
    path.write_text(deck)
    print(f"Created {name}.cir")
