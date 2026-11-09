import sys
import os
import math
import cmath
import subprocess
import tempfile
import re
from pathlib import Path

# Add project root to path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from simulation.diagnostics.channel_loop_gain import dual_injection_loop_gain, analyze_loop, parse_op_output, parse_wrdata

NGSPICE = "/opt/homebrew/bin/ngspice"

def run_loop_gain_point(
    v_cell_target=4.471,
    iph=0.017,
    cj=100e-9,
    rs=0.5,
    rsh=200e3,
    supply_v=3.3,
    temp_c=25.0,
    rz=0.0,
    rz_plus=0.0,
    r_source=2.0,
    sweep_en=0.0, # 0 = hold mode, 1 = sweep mode
    stop_s=0.015,
):
    # Calculate VSET
    rfb_eff = 348e3 / 2.0 # 174k
    alpha = rfb_eff / 499e3
    vset = 0.250 + alpha * v_cell_target

    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        
        # Deck template
        deck = f"""* Tandem Channel Stability Evaluation Deck
.include "{ROOT}/simulation/models/OPAx333.LIB"
.include "{ROOT}/simulation/models/dmn2024.lib"
.include "{ROOT}/simulation/subcircuits/harness.cir"
.include "{ROOT}/simulation/circuits/channel.cir"

.options method=gear reltol=1e-4 abstol=1e-12 vntol=1e-8
.temp {temp_c}

V_3V3 3V3 0 DC {supply_v}
V_BIAS VBIAS 0 DC 0.250
V_COMP VCOMP 0 DC 0.250
V_SWEEP_EN SWEEP_EN 0 DC {sweep_en * supply_v}
V_SET VSET 0 DC {vset:.6f}

* Cell model: single diode tandem stack
I_PH CM CP_INT DC {iph}
C_CELL CP_INT CM {cj}
R_SH CP_INT CM {rsh}
R_S CP CP_INT {rs}
D_CELL CP_INT CM D_TANDEM
.model D_TANDEM D (IS=1e-11 N=9.466)

* 4-wire Kelvin harness (nominal harness parasitics)
X_HARNESS FORCE_P VCOMP SENSE_P SENSE_N CP CM CP CM HARNESS_KELVIN
+ R_FORCE_LEAD=0.25 R_CONN=0.025 L_LEAD=50n C_LEAD=25p
+ R_SENSE_LEAD=0.25 R_SENSE_CONN=0.025

* Channel instance
X_CHANNEL FORCE_P VCOMP SENSE_P SENSE_N VSET SWEEP_EN 3V3 VBIAS VMEAS SERVO_OUT GATE_INJ GATE SOURCE DRAIN PVTRACER_CHANNEL
+ RSHUNT=0.511 RDIFF_IN=499k RFB=348k RFB_PAR=348k CDIFF=100p
+ RMEAS_IN=20k RINT=20k CINT=22n RGATE=100 RGS=100k RSW_PD=100k VAC_INJ=0
+ R_SOURCE={r_source} C_PLUS=22n RZ={rz} RZ_PLUS={rz_plus} SW_RON=1.2 SW_ROFF=100MEG

.control
set noaskquit
tran 10u {stop_s} uic
set filetype=ascii
write state.raw
quit
.endc
.end
"""
        (td_path / "tran.cir").write_text(deck)
        p = subprocess.run([NGSPICE, "-n", "-D", "ngbehavior=psa", "-b", "tran.cir"],
                           cwd=td_path, capture_output=True, text=True, timeout=30)
        
        state_file = td_path / "state.raw"
        if not state_file.is_file() or p.returncode != 0:
            return {"status": "TRAN_FAIL", "error": p.stderr + p.stdout}
            
        raw_text = state_file.read_text().splitlines()
        i_var = raw_text.index("Variables:")
        i_val = raw_text.index("Values:")
        names = [line.split()[1] for line in raw_text[i_var + 1 : i_val]]
        nvar = len(names)
        vals = raw_text[i_val + 1 :]
        starts = [k for k, line in enumerate(vals) if line and not line.startswith("\t")]
        last = vals[starts[-1] : starts[-1] + nvar]
        voltages = [float(line.split()[-1]) for line in last]
        
        node_dict = {}
        for n, x in zip(names, voltages):
            m = re.fullmatch(r"v\((.*)\)", n, re.I)
            if m:
                node_dict[m.group(1)] = x
                
        # Nodeset string
        skip_nodes = {"vset", "vcomp", "3v3", "vbias", "sweep_en", "time"}
        nodeset_lines = [
            f".nodeset v({n})={x:.12g}"
            for n, x in node_dict.items()
            if n.lower() not in skip_nodes and not n.endswith("#branch") and "#" not in n and not n.startswith("@")
        ]
        nodeset_str = "\n".join(nodeset_lines)
        
        # Check settled DC bias:
        v_cell_meas = node_dict.get("cp", 0.0) - node_dict.get("cm", 0.0)
        v_servo = node_dict.get("servo_out", 0.0)
        v_gate = node_dict.get("gate", 0.0)
        v_drain = node_dict.get("drain", 0.0)
        v_source = node_dict.get("source", 0.0)
        v_meas = node_dict.get("vmeas", 0.0)
        v_ds = v_drain - v_source
        
        def run_ac(inj_v, inj_i):
            ac_deck = deck.replace("VAC_INJ=0", f"VAC_INJ={inj_v}") + f"\nI_INJ 0 GATE_INJ DC 0 AC {inj_i}\n"
            ctrl = f"""
.control
set numdgt=15
set wr_vecnames
set wr_singlescale
op
ac dec 60 1 1e9
let tr = -v(SERVO_OUT)/v(GATE_INJ)
let ip = v.x_channel.v_test#branch
let lre = real(tr)
let lim = imag(tr)
let ire = real(ip)
let iim = imag(ip)
wrdata ac.dat lre lim ire iim
quit
.endc
"""
            full_deck = re.sub(r"\.control.*?\.endc", lambda m: nodeset_str + "\n" + ctrl, ac_deck, flags=re.S)
            cir_path = td_path / f"ac_{inj_v}_{inj_i}.cir"
            cir_path.write_text(full_deck)
            p_ac = subprocess.run([NGSPICE, "-n", "-D", "ngbehavior=psa", "-b", cir_path.name],
                                  cwd=td_path, capture_output=True, text=True, timeout=30)
            data_file = td_path / "ac.dat"
            if not data_file.is_file():
                return None
            data = parse_wrdata(data_file.read_text())
            data_file.unlink()
            return data

        dv = run_ac(1, 0)
        di = run_ac(0, 1)
        if not dv or not di or "frequency" not in dv:
            return {"status": "AC_FAIL"}
            
        Tv = [complex(r, i) for r, i in zip(dv["lre"], dv["lim"])]
        Ip = [complex(r, i) for r, i in zip(di["ire"], di["iim"])]
        T_dual, _, z_ratio = dual_injection_loop_gain(Tv, Ip)
        
        res = analyze_loop(dv["frequency"], [x.real for x in T_dual], [x.imag for x in T_dual])
        res["v_cell_meas"] = v_cell_meas
        res["v_cell_err_mv"] = (v_cell_meas - v_cell_target) * 1000.0
        res["v_servo"] = v_servo
        res["v_gate"] = v_gate
        res["v_ds"] = v_ds
        res["max_za_zb"] = max(z_ratio)
        return res

if __name__ == "__main__":
    print("Testing Nominal Baseline MPP (Vcell=4.471V, Cj=100n, Iph=17mA, RZ=0):")
    res = run_loop_gain_point(v_cell_target=4.471, iph=0.017, cj=100e-9, rz=0.0)
    print(f"  Status: {res['status']}")
    print(f"  PM: {res.get('phase_margin_deg')} deg, fc: {res.get('crossover_hz')} Hz")
    print(f"  Vcell: {res.get('v_cell_meas'):.4f} V (err: {res.get('v_cell_err_mv'):.2f} mV)")
    print(f"  Vds: {res.get('v_ds'):.4f} V, Vgate: {res.get('v_gate'):.4f} V")
