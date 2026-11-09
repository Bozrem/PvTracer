import subprocess
import tempfile
import re
import math
from pathlib import Path

ROOT = Path("/Users/remybozung/PerovSat/PvTracer")
NGSPICE = "/opt/homebrew/bin/ngspice"

def run_vbias_ripple_test(ref_node="VBIAS", freq_hz=1000.0, ripple_vpp=0.020):
    # ripple_vpp = 0.020 (20 mVpp -> amplitude 0.010 V)
    amp = ripple_vpp / 2.0
    
    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        
        deck = f"""* VBIAS Ripple Injection Test
.include "{ROOT}/simulation/models/OPAx333.LIB"
.include "{ROOT}/simulation/models/dmn2024.lib"
.include "{ROOT}/simulation/subcircuits/harness.cir"

.subckt PVTRACER_CHANNEL FORCE_P VCOMP SENSE_P SENSE_N VSET SWEEP_EN 3V3 VBIAS VMEAS SERVO_OUT GATE_INJ GATE SOURCE DRAIN
+ PARAMS: RSHUNT=3.01 RDIFF_IN=499k RFB=698k RFB_PAR=1e15 CDIFF=100p RMEAS_IN=100k RINT=100k CINT=47n RGATE=100 RGS=100k RSW_PD=100k VAC_INJ=0 R_SOURCE=30 C_PLUS=47n RZ=3.3k SW_RON=1 SW_ROFF=100MEG

S_NC SOURCE VCOMP SWEEP_EN 0 SW_NC
S_NO SOURCE 0 SWEEP_EN 0 SW_NO
.model SW_NC VSWITCH (VON=0.8 VOFF=1.4 RON=1 ROFF=100MEG)
.model SW_NO VSWITCH (VON=1.4 VOFF=0.8 RON=1 ROFF=100MEG)
R109 SWEEP_EN 0 100k

R100_FORCE FORCE_P DRAIN {{RSHUNT}}
V_AM DRAIN DRAIN_MOS DC 0
X_Q100 DRAIN_MOS GATE SOURCE_INT DMN2024
R_SOURCE SOURCE_INT SOURCE {{R_SOURCE}}
R107 GATE_INJ GATE 100
R108 GATE SOURCE 100k

R101 SENSE_P DIFF_P 499k
R102 VBIAS DIFF_P 698k
R210 VBIAS DIFF_P 1e15
C104 VBIAS DIFF_P 100p
R103 SENSE_N DIFF_N 499k
R104 VMEAS DIFF_N 698k
R211 VMEAS DIFF_N 1e15
C105 VMEAS DIFF_N 100p
X_U100A DIFF_P DIFF_N 3V3 0 VMEAS OPAx333

R105 VMEAS CV_PLUS {{RMEAS_IN}}
R106 VSET CV_MINUS {{RINT}}
R_Z SERVO_OUT SERVO_FB {{RZ}}
C100 SERVO_FB CV_MINUS {{CINT}}
R_Z_PLUS CV_PLUS CV_PLUS_FB {{RZ}}
C_PLUS CV_PLUS_FB {ref_node} {{C_PLUS}}
X_U100B CV_PLUS CV_MINUS 3V3 0 SERVO_OUT OPAx333
V_TEST SERVO_OUT GATE_INJ DC 0 AC 0
.ends PVTRACER_CHANNEL

.options method=gear reltol=1e-3
.temp 25

V_3V3 3V3 0 DC 3.3
* VBIAS with DC 0.250 + AC ripple at freq_hz
V_BIAS VBIAS 0 SIN(0.250 {amp} {freq_hz})
V_COMP VCOMP 0 DC 0.250
V_SWEEP_EN SWEEP_EN 0 DC 0
* VSET for 1.054 V MPP: 0.250 + 1.3987976 * 1.054 = 1.72433 V
V_SET VSET 0 DC 1.7243327

I_PH CM CP_INT DC 0.003
C_CELL CP_INT CM 1u
R_SH CP_INT CM 100k
R_S CP CP_INT 0.5
D_CELL CP_INT CM D_PEROV
.model D_PEROV D (IS=1e-14 N=1.757)

X_HARNESS FORCE_P VCOMP SENSE_P SENSE_N CP CM CP CM HARNESS_KELVIN
+ R_FORCE_LEAD=0.25 R_CONN=0.025 L_LEAD=50n C_LEAD=25p
+ R_SENSE_LEAD=0.25 R_SENSE_CONN=0.025

X_CHANNEL FORCE_P VCOMP SENSE_P SENSE_N VSET SWEEP_EN 3V3 VBIAS VMEAS SERVO_OUT GATE_INJ GATE SOURCE DRAIN PVTRACER_CHANNEL

.control
set noaskquit
* Run transient long enough to settle DC and observe several ripple cycles
* Period = 1 / freq_hz. For 1 kHz, period = 1 ms.
* Run 40 ms, sample last 5 ms (5 cycles)
tran 10u 40m uic
set wr_singlescale
set wr_vecnames
let vcell = v(CP) - v(CM)
let vbias = v(VBIAS)
wrdata ripple.dat vcell vbias
quit
.endc
.end
"""
        (td_path / "deck.cir").write_text(deck)
        p = subprocess.run([NGSPICE, "-n", "-D", "ngbehavior=psa", "-b", "deck.cir"],
                           cwd=td_path, capture_output=True, text=True)
        if p.returncode != 0 or not (td_path / "ripple.dat").is_file():
            print("Simulation failed exit code", p.returncode)
            print("stderr:", p.stderr[:300])
            print("stdout:", p.stdout[:300])
            return None

        # Parse ripple.dat
        raw = (td_path / "ripple.dat").read_text()
        lines = raw.splitlines()
        if len(lines) < 10:
            print(f"File too short ({len(lines)} lines):\n{raw}")
            return None
        times = []
        vcell_vals = []
        vbias_vals = []
        for line in lines:
            parts = line.split()
            if len(parts) >= 3:
                try:
                    t = float(parts[0])
                    vc = float(parts[1])
                    vb = float(parts[2])
                    # Consider last 5 ms: t >= 0.035
                    if t >= 0.035:
                        times.append(t)
                        vcell_vals.append(vc)
                        vbias_vals.append(vb)
                except ValueError:
                    pass

        if not vcell_vals:
            print(f"No samples with t >= 0.035. Total lines: {len(lines)}. Last 3 lines:\n" + "\n".join(lines[-3:]))
            return None
        vcell_pp = (max(vcell_vals) - min(vcell_vals)) * 1000.0 # mVpp
        vbias_pp = (max(vbias_vals) - min(vbias_vals)) * 1000.0 # mVpp
        gain_db = 20.0 * math.log10(vcell_pp / vbias_pp) if (vbias_pp > 0 and vcell_pp > 0) else -999.0

        return {
            "ref_node": ref_node,
            "freq_hz": freq_hz,
            "vbias_pp_mv": vbias_pp,
            "vcell_pp_mv": vcell_pp,
            "gain_db": gain_db,
        }

if __name__ == "__main__":
    print("Testing 1 kHz ripple injection (20 mVpp on VBIAS):")
    res_vbias = run_vbias_ripple_test(ref_node="VBIAS", freq_hz=1000.0)
    print(f"Ref=VBIAS: Vcell_pp = {res_vbias['vcell_pp_mv']:.2f} mVpp, Vbias_pp = {res_vbias['vbias_pp_mv']:.2f} mVpp, Gain = {res_vbias['gain_db']:+.2f} dB")
    
    res_gnd = run_vbias_ripple_test(ref_node="0", freq_hz=1000.0)
    print(f"Ref=GND:   Vcell_pp = {res_gnd['vcell_pp_mv']:.2f} mVpp, Vbias_pp = {res_gnd['vbias_pp_mv']:.2f} mVpp, Gain = {res_gnd['gain_db']:+.2f} dB")
