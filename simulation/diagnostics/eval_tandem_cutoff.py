import sys
from pathlib import Path
import subprocess
import tempfile
import re

ROOT = Path(__file__).resolve().parents[2]
NGSPICE = "/opt/homebrew/bin/ngspice"

def run_cutoff_test(target_v=4.471, rz=0.0, rz_plus=0.0):
    rfb_eff = 348e3 / 2.0
    alpha = rfb_eff / 499e3
    vset = 0.250 + alpha * target_v

    rz_val = f"{rz:g}" if rz > 0 else "1e-12"
    rzp_val = f"{rz_plus:g}" if rz_plus > 0 else "1e-12"

    deck = f"""* Tandem Cutoff Recovery Test (REG-03)
.include "{ROOT}/simulation/models/OPAx333.LIB"
.include "{ROOT}/simulation/models/dmn2024.lib"
.include "{ROOT}/simulation/subcircuits/harness.cir"
.include "{ROOT}/simulation/circuits/channel.cir"

.options method=gear reltol=1e-3
.temp 25

V_3V3 3V3 0 DC 3.3
V_BIAS VBIAS 0 DC 0.250
V_COMP VCOMP 0 DC 0.250
V_SWEEP_EN SWEEP_EN 0 DC 0
V_SET VSET 0 DC {vset:.6f}

* Photocurrent: 0 for 5 ms, then step to 17 mA in 10 us
I_PH CELL_M CELL_P PWL(0 0 5.0m 0 5.01m 17.0m 25.0m 17.0m)
R_SH CELL_P CELL_M 200k
D_CELL CELL_P CELL_M D_PV
.model D_PV D (IS=1e-11 N=9.466)
C_CELL CELL_P CELL_M 100n

X_HARNESS FORCE_P VCOMP SENSE_P SENSE_N CELL_P CELL_M CELL_P CELL_M HARNESS_KELVIN
+ R_FORCE_LEAD=0.25 R_CONN=0.025 L_LEAD=50n C_LEAD=25p
+ R_SENSE_LEAD=0.25 R_SENSE_CONN=0.025

X_CHANNEL FORCE_P VCOMP SENSE_P SENSE_N VSET SWEEP_EN 3V3 VBIAS VMEAS SERVO_OUT GATE_INJ GATE SOURCE DRAIN PVTRACER_CHANNEL
+ RSHUNT=0.511 RDIFF_IN=499k RFB=348k RFB_PAR=348k CDIFF=100p
+ RMEAS_IN=20k RINT=20k CINT=22n RGATE=100 RGS=100k RSW_PD=100k VAC_INJ=0
+ R_SOURCE=2.0 C_PLUS=22n RZ={rz_val} RZ_PLUS={rzp_val} SW_RON=1.2 SW_ROFF=100MEG

.control
set noaskquit
set wr_vecnames
set wr_singlescale
tran 10u 25m uic
linearize v(CELL_P) v(CELL_M) v(SERVO_OUT) v(GATE)
let v_cell = v(CELL_P) - v(CELL_M)
let v_servo = v(SERVO_OUT)
let v_gate = v(GATE)
wrdata cutoff.dat v_cell v_servo v_gate
quit
.endc
.end
"""
    with tempfile.TemporaryDirectory() as td:
        p = Path(td)
        (p / "c.cir").write_text(deck)
        res = subprocess.run([NGSPICE, "-n", "-D", "ngbehavior=psa", "-b", "c.cir"],
                             cwd=p, capture_output=True, text=True, timeout=30)
        dat = p / "cutoff.dat"
        if not dat.is_file():
            err_msg = re.search(r"(timestep too small|error:|fatal|aborted)", res.stdout + res.stderr, re.I)
            reason = err_msg.group(0) if err_msg else f"ngspice exit {res.returncode}"
            return {"status": "FAIL", "reason": reason}

        lines = dat.read_text().splitlines()
        data = [[float(x) for x in l.split()] for l in lines[1:] if l.strip()]
        times = [d[0] for d in data]
        vcells = [d[1] for d in data]
        vservos = [d[2] for d in data]
        vgates = [d[3] for d in data]

        # 1. Check cutoff state during 0..5ms
        idx_dark = [i for i, t in enumerate(times) if 0.001 <= t <= 0.0049]
        vservo_dark_min = min(vservos[i] for i in idx_dark)
        vservo_dark_max = max(vservos[i] for i in idx_dark)
        vcell_dark_min = min(vcells[i] for i in idx_dark)

        # 2. Desaturation time: time after 5.0ms when vservo exceeds 0.3V (linear range)
        idx_post = [i for i, t in enumerate(times) if t >= 0.005]
        desat_time_s = None
        for i in idx_post:
            if vservos[i] >= 0.3:
                desat_time_s = times[i] - 0.005
                break

        # 3. Recovery settling to +-20 mV of target_v:
        settled_20mv_s = None
        for i in idx_post:
            if all(abs(vcells[k] - target_v) <= 0.020 for k in range(i, len(times))):
                settled_20mv_s = times[i] - 0.005
                break

        # 4. Recovery settling to +-0.5 mV of target_v:
        settled_0p5mv_s = None
        for i in idx_post:
            if all(abs(vcells[k] - target_v) <= 0.0005 for k in range(i, len(times))):
                settled_0p5mv_s = times[i] - 0.005
                break

        # 5. Reverse voltage floor: minimum vcell across entire 0..25ms
        min_vcell = min(vcells)

        return {
            "status": "PASS",
            "vservo_dark_v": (vservo_dark_min + vservo_dark_max) / 2.0,
            "railed_in_dark": vservo_dark_min < 0.05,
            "min_vcell_v": min_vcell,
            "desat_time_us": desat_time_s * 1e6 if desat_time_s else None,
            "settled_20mv_ms": settled_20mv_s * 1e3 if settled_20mv_s else None,
            "settled_0p5mv_ms": settled_0p5mv_s * 1e3 if settled_0p5mv_s else None,
            "end_vcell": vcells[-1],
        }

if __name__ == "__main__":
    print("Testing Cutoff & Recovery for Tandem at MPP (4.471 V):")
    res_rz0 = run_cutoff_test(target_v=4.471, rz=0.0)
    print("  With RZ = 0:", res_rz0)
    res_rz1k = run_cutoff_test(target_v=4.471, rz=1000.0, rz_plus=1000.0)
    print("  With RZ = 1k:", res_rz1k)
