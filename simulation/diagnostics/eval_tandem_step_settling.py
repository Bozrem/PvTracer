import sys
import os
import math
from pathlib import Path
import tempfile
import shutil
import re
import subprocess
import json

ROOT = Path(__file__).resolve().parents[2]
SIM_ROOT = ROOT / "simulation"
sys.path.insert(0, str(ROOT))

NGSPICE = "/opt/homebrew/bin/ngspice"

def run_step_transient(
    v_start=4.471,
    v_end=4.491,
    t_step=0.005,
    t_stop=0.012,
    cj=100e-9,
    iph=0.017,
    rs=0.5,
    rsh=200e3,
    r_source=2.0,
    rz=0.0,
    rz_plus=0.0,
    sweep_en=0.0, # 0 = hold mode, 1 = sweep mode
):
    # Calculate VSET values
    rfb_eff = 348e3 / 2.0
    alpha = rfb_eff / 499e3
    vset_start = 0.250 + alpha * v_start
    vset_end = 0.250 + alpha * v_end

    rz_val = f"{rz:g}" if rz > 0 else "1e-12"
    rzp_val = f"{rz_plus:g}" if rz_plus > 0 else "1e-12"

    deck = f"""* Tandem Step Settling Evaluation Deck
.include "{ROOT}/simulation/models/OPAx333.LIB"
.include "{ROOT}/simulation/models/dmn2024.lib"
.include "{ROOT}/simulation/subcircuits/harness.cir"
.include "{ROOT}/simulation/circuits/channel.cir"

.options method=gear reltol=1e-3
.temp 25

V_3V3 3V3 0 DC 3.3
V_BIAS VBIAS 0 DC 0.250
V_COMP VCOMP 0 DC 0.250
V_SWEEP_EN SWEEP_EN 0 DC {sweep_en * 3.3}

* Stepped command setpoint: transition in 10 us
V_SET VSET 0 PWL(0 {vset_start:.6f} {t_step} {vset_start:.6f} {t_step + 10e-6} {vset_end:.6f})

* Cell model: single diode tandem stack
I_PH CM CP_INT DC {iph}
C_CELL CP_INT CM {cj}
R_SH CP_INT CM {rsh}
R_S CP CP_INT {rs}
D_CELL CP_INT CM D_TANDEM
.model D_TANDEM D (IS=1e-11 N=9.466)

* 4-wire Kelvin harness
X_HARNESS FORCE_P VCOMP SENSE_P SENSE_N CP CM CP CM HARNESS_KELVIN
+ R_FORCE_LEAD=0.25 R_CONN=0.025 L_LEAD=50n C_LEAD=25p
+ R_SENSE_LEAD=0.25 R_SENSE_CONN=0.025

* Channel instance
X_CHANNEL FORCE_P VCOMP SENSE_P SENSE_N VSET SWEEP_EN 3V3 VBIAS VMEAS SERVO_OUT GATE_INJ GATE SOURCE DRAIN PVTRACER_CHANNEL
+ RSHUNT=0.511 RDIFF_IN=499k RFB=348k RFB_PAR=348k CDIFF=100p
+ RMEAS_IN=20k RINT=20k CINT=22n RGATE=100 RGS=100k RSW_PD=100k VAC_INJ=0
+ R_SOURCE={r_source} C_PLUS=22n RZ={rz_val} RZ_PLUS={rzp_val} SW_RON=1.2 SW_ROFF=100MEG

.control
set noaskquit
set wr_vecnames
set wr_singlescale
tran 5u {t_stop} 0 5u
linearize v(CP) v(CM) v.x_channel.v_am#branch v(GATE) v(SERVO_OUT)
let vcell = v(CP) - v(CM)
let icell = -v.x_channel.v_am#branch
let vgate = v(GATE)
let vservo = v(SERVO_OUT)
wrdata step.dat vcell icell vgate vservo
quit
.endc
.end
"""
    with tempfile.TemporaryDirectory() as td:
        p = Path(td)
        (p / "step.cir").write_text(deck)
        res = subprocess.run([NGSPICE, "-n", "-D", "ngbehavior=psa", "-b", "step.cir"],
                             cwd=p, capture_output=True, text=True, timeout=45)
        
        dat = p / "step.dat"
        if not dat.is_file():
            err_msg = re.search(r"(timestep too small|error:|fatal|aborted)", res.stdout + res.stderr, re.I)
            reason = err_msg.group(0) if err_msg else f"ngspice exit {res.returncode}"
            return {"status": "FAIL", "reason": f"Simulation failed: {reason}"}

        lines = dat.read_text().splitlines()
        header = lines[0].split()
        data = [[float(x) for x in l.split()] for l in lines[1:] if l.strip()]
        times = [d[0] for d in data]
        vcells = [d[1] for d in data]
        icells = [d[2] for d in data]
        vgates = [d[3] for d in data]

        # Target final voltage: v_end
        # Find target final current from last 1ms average:
        tail_idx = [i for i, t in enumerate(times) if t >= t_stop - 0.001]
        i_final = sum(icells[i] for i in tail_idx) / len(tail_idx)
        v_final = sum(vcells[i] for i in tail_idx) / len(tail_idx)

        # Voltage band: +-0.5 mV around v_final (and check offset from v_end)
        v_band_mv = 0.5
        v_offset_mv = (v_final - v_end) * 1000.0

        # Current band: +-0.05% of 17mA FS = +-8.5 uA
        i_band_a = 0.0005 * 0.017 # 8.5 uA

        # Evaluate settling time after t_step:
        # Find earliest time t >= t_step such that for all subsequent samples through t_stop,
        # |vcell - v_final| <= v_band_mv / 1000.0 and |icell - i_final| <= i_band_a
        v_settled_time = None
        i_settled_time = None
        combined_settled_time = None

        post_step_indices = [i for i, t in enumerate(times) if t >= t_step + 10e-6]
        
        # Voltage settling:
        for i in post_step_indices:
            subsequent = vcells[i:]
            if all(abs(v - v_final) <= (v_band_mv * 1e-3) for v in subsequent):
                v_settled_time = times[i] - t_step
                break

        # Current settling:
        for i in post_step_indices:
            subsequent = icells[i:]
            if all(abs(c - i_final) <= i_band_a for c in subsequent):
                i_settled_time = times[i] - t_step
                break

        # Combined settling:
        for i in post_step_indices:
            sub_v = vcells[i:]
            sub_i = icells[i:]
            if (all(abs(v - v_final) <= (v_band_mv * 1e-3) for v in sub_v) and
                all(abs(c - i_final) <= i_band_a for c in sub_i)):
                combined_settled_time = times[i] - t_step
                break

        # Check for sustained oscillation or ringing:
        # Calculate peak-to-peak ripple in last 1ms:
        v_tail_ripple_mv = (max(vcells[i] for i in tail_idx) - min(vcells[i] for i in tail_idx)) * 1000.0
        i_tail_ripple_ua = (max(icells[i] for i in tail_idx) - min(icells[i] for i in tail_idx)) * 1e6

        return {
            "status": "PASS" if combined_settled_time is not None and combined_settled_time <= 0.001 else "FAIL",
            "v_settled_ms": v_settled_time * 1000.0 if v_settled_time else None,
            "i_settled_ms": i_settled_time * 1000.0 if i_settled_time else None,
            "combined_settled_ms": combined_settled_time * 1000.0 if combined_settled_time else None,
            "v_offset_mv": v_offset_mv,
            "v_final": v_final,
            "i_final_ma": i_final * 1000.0,
            "v_tail_ripple_mv": v_tail_ripple_mv,
            "i_tail_ripple_ua": i_tail_ripple_ua,
        }

if __name__ == "__main__":
    steps = [
        ("Small MPPT Step (+20 mV @ MPP, Cj=100n, RZ=0)", dict(v_start=4.471, v_end=4.491, cj=100e-9, rz=0.0)),
        ("Small MPPT Step (-20 mV @ MPP, Cj=100n, RZ=0)", dict(v_start=4.471, v_end=4.451, cj=100e-9, rz=0.0)),
        ("Small MPPT Step (+20 mV @ MPP, Cj=1uF, RZ=0)", dict(v_start=4.471, v_end=4.491, cj=1e-6, rz=0.0)),
        ("Small MPPT Step (+20 mV @ MPP, Cj=10uF, RZ=0)", dict(v_start=4.471, v_end=4.491, cj=10e-6, rz=0.0)),
        ("Large Step (5.2V -> 4.0V, Cj=100n, RZ=0)", dict(v_start=5.20, v_end=4.00, cj=100e-9, rz=0.0)),
        ("Large Step (5.2V -> 4.0V, Cj=1uF, RZ=0)", dict(v_start=5.20, v_end=4.00, cj=1e-6, rz=0.0)),
        ("Large Step (5.2V -> 4.0V, Cj=10uF, RZ=0)", dict(v_start=5.20, v_end=4.00, cj=10e-6, rz=0.0)),
        ("Large Step (1.0V -> 0.8V, Cj=100n, SWEEP_EN=1, RZ=0)", dict(v_start=1.00, v_end=0.80, cj=100e-9, sweep_en=1.0, rz=0.0)),
        ("Large Step (1.0V -> 3.0V, Cj=100n, SWEEP_EN=1, RZ=0)", dict(v_start=1.00, v_end=3.00, cj=100e-9, sweep_en=1.0, rz=0.0)),
        ("Large Step (1.0V -> 3.0V, Cj=1uF, SWEEP_EN=1, RZ=0)", dict(v_start=1.00, v_end=3.00, cj=1e-6, sweep_en=1.0, rz=0.0)),
        ("Large Step (1.0V -> 3.0V, Cj=10uF, SWEEP_EN=1, RZ=0)", dict(v_start=1.00, v_end=3.00, cj=10e-6, sweep_en=1.0, rz=0.0)),
        # Compare with lead-lag damped (RZ = 1000 Ohm)
        ("Small MPPT Step (+20 mV @ MPP, Cj=100n, RZ=1k)", dict(v_start=4.471, v_end=4.491, cj=100e-9, rz=1000.0, rz_plus=1000.0)),
        ("Large Step (5.2V -> 4.0V, Cj=10uF, RZ=1k)", dict(v_start=5.20, v_end=4.00, cj=10e-6, rz=1000.0, rz_plus=1000.0)),
    ]

    for label, kwargs in steps:
        print(f"\n--- {label} ---")
        res = run_step_transient(**kwargs)
        status = res.get("status")
        v_settle = res.get("v_settled_ms")
        i_settle = res.get("i_settled_ms")
        comb_settle = res.get("combined_settled_ms")
        ripple_v = res.get("v_tail_ripple_mv")
        ripple_i = res.get("i_tail_ripple_ua")
        v_offset = res.get("v_offset_mv")
        print(f"Status: {status} | Combined Settle: {comb_settle} ms (V: {v_settle} ms, I: {i_settle} ms)")
        print(f"End Vcell: {res.get('v_final')} V (offset: {v_offset} mV) | Icell: {res.get('i_final_ma')} mA")
        print(f"Tail ripple (last 1ms): V: {ripple_v} mV, I: {ripple_i} uA")
        if res.get("reason"):
            print(f"Reason: {res.get('reason')}")
