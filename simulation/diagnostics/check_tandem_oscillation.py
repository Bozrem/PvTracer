import sys
from pathlib import Path
import subprocess
import tempfile
import re

ROOT = Path(__file__).resolve().parents[2]
NGSPICE = "/opt/homebrew/bin/ngspice"

deck = f"""* Check Tandem Transient Oscillation
.include "{ROOT}/simulation/models/OPAx333.LIB"
.include "{ROOT}/simulation/models/dmn2024.lib"
.include "{ROOT}/simulation/subcircuits/harness.cir"
.include "{ROOT}/simulation/circuits/channel.cir"

.options method=gear reltol=1e-4
.temp 25

V_3V3 3V3 0 DC 3.3
V_BIAS VBIAS 0 DC 0.250
V_COMP VCOMP 0 DC 0.250
V_SWEEP_EN SWEEP_EN 0 DC 0

* VSET for 4.471V: 0.250 + (174/499)*4.471 = 1.8090V
* VSET for 2.0V: 0.250 + (174/499)*2.0 = 0.9474V
V_SET VSET 0 DC 1.809026

* Real Tandem Cell: Iph=17mA, Cj=100n, Rs=0.5, Rsh=200k
I_PH CM CP_INT DC 17m
C_CELL CP_INT CM 100n
R_SH CP_INT CM 200k
R_S CP CP_INT 0.5
D_CELL CP_INT CM D_TANDEM
.model D_TANDEM D (IS=1e-11 N=9.466)

* 4-wire Kelvin harness
X_HARNESS FORCE_P VCOMP SENSE_P SENSE_N CP CM CP CM HARNESS_KELVIN
+ R_FORCE_LEAD=0.25 R_CONN=0.025 L_LEAD=50n C_LEAD=25p
+ R_SENSE_LEAD=0.25 R_SENSE_CONN=0.025

* Tandem Channel: RZ=0, RZ_PLUS=0, R_SOURCE=2.0
X_CHANNEL FORCE_P VCOMP SENSE_P SENSE_N VSET SWEEP_EN 3V3 VBIAS VMEAS SERVO_OUT GATE_INJ GATE SOURCE DRAIN PVTRACER_CHANNEL
+ RSHUNT=0.511 RDIFF_IN=499k RFB=348k RFB_PAR=348k CDIFF=100p
+ RMEAS_IN=20k RINT=20k CINT=22n RGATE=100 RGS=100k RSW_PD=100k VAC_INJ=0
+ R_SOURCE=2.0 C_PLUS=22n RZ=0 RZ_PLUS=0 SW_RON=1.2 SW_ROFF=100MEG

.control
set noaskquit
set wr_vecnames
set wr_singlescale
tran 10u 20m 0 10u
let vcell = v(CP) - v(CM)
let vgate = v(GATE)
let vservo = v(SERVO_OUT)
wrdata tran_tandem_mpp.dat vcell vgate vservo
quit
.endc
.end
"""

with tempfile.TemporaryDirectory() as td:
    p = Path(td)
    (p / "deck.cir").write_text(deck)
    res = subprocess.run([NGSPICE, "-n", "-D", "ngbehavior=psa", "-b", "deck.cir"],
                         cwd=p, capture_output=True, text=True, timeout=30)
    
    dat = p / "tran_tandem_mpp.dat"
    if dat.is_file():
        lines = dat.read_text().splitlines()
        header = lines[0].split()
        data = [[float(x) for x in l.split()] for l in lines[1:] if l.strip()]
        times = [d[0] for d in data]
        vcells = [d[1] for d in data]
        vgates = [d[2] for d in data]
        
        # Check last 5 ms (15ms to 20ms)
        idx_5ms = [i for i, t in enumerate(times) if t >= 0.015]
        v_tail = [vcells[i] for i in idx_5ms]
        v_min = min(v_tail)
        v_max = max(v_tail)
        ripple_mv = (v_max - v_min) * 1000.0
        v_mean = sum(v_tail) / len(v_tail)
        print(f"MPP Hold: Vcell mean = {v_mean:.4f} V, min = {v_min:.4f} V, max = {v_max:.4f} V")
        print(f"Peak-to-peak ripple in last 5ms: {ripple_mv:.3f} mV")
