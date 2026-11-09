import sys
import os
import math
import cmath
import subprocess
import tempfile
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from simulation.diagnostics.channel_loop_gain import dual_injection_loop_gain, analyze_loop, parse_wrdata

NGSPICE = "/opt/homebrew/bin/ngspice"

C_J_VALUES = [1e-9, 100e-9, 1e-6, 10e-6]
V_CMD_VALUES = [1.054, 0.400]

def test_point(
    vcmd=0.400,
    cj=100e-9,
    iph=0.003,
    rs=0.5,
    rsh=100e3,
    is_a=1e-14,
    n_diode=1.757,
    r_source=30.0,
    rint=100e3,
    rmeas_in=100e3,
    cint=47e-9,
    c_plus=47e-9,
    rz=3300.0,
    rz_plus=3300.0,
    cdiff=100e-12,
    stop_s=0.02,
    timeout_s=15,
):
    rfb_eff = 698e3
    alpha = rfb_eff / 499e3 # 1.3988
    vset = 0.250 + alpha * vcmd

    rz_val = f"{rz:g}" if rz > 0 else "1e-12"
    rzp_val = f"{rz_plus:g}" if rz_plus > 0 else "1e-12"

    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        
        deck = f"""* Stability Test Perovskite
.include "{ROOT}/simulation/models/OPAx333.LIB"
.include "{ROOT}/simulation/models/dmn2024.lib"
.include "{ROOT}/simulation/subcircuits/harness.cir"

.subckt PVTRACER_CHANNEL_TEST FORCE_P VCOMP SENSE_P SENSE_N VSET SWEEP_EN 3V3 VBIAS VMEAS SERVO_OUT GATE_INJ GATE SOURCE DRAIN
+ PARAMS: RSHUNT=3.01 RDIFF_IN=499k RFB=698k RFB_PAR=1e15 CDIFF={cdiff:g}
+ RMEAS_IN={rmeas_in:g} RINT={rint:g} CINT={cint:g} RGATE=100 RGS=100k RSW_PD=100k VAC_INJ=0
+ R_SOURCE={r_source:g} C_PLUS={c_plus:g} RZ={rz_val} RZ_PLUS={rzp_val} SW_RON=1.2 SW_ROFF=100MEG

S_NC SOURCE VCOMP SWEEP_EN 0 SW_NC
S_NO SOURCE 0 SWEEP_EN 0 SW_NO
.model SW_NC VSWITCH (VON=0.8 VOFF=1.4 RON=1.2 ROFF=100MEG)
.model SW_NO VSWITCH (VON=1.4 VOFF=0.8 RON=1.2 ROFF=100MEG)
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
C104 VBIAS DIFF_P {{CDIFF}}
R103 SENSE_N DIFF_N 499k
R104 VMEAS DIFF_N 698k
R211 VMEAS DIFF_N 1e15
C105 VMEAS DIFF_N {{CDIFF}}
X_U100A DIFF_P DIFF_N 3V3 0 VMEAS OPAx333

R105 VMEAS CV_PLUS {{RMEAS_IN}}
R106 VSET CV_MINUS {{RINT}}
R_Z SERVO_OUT SERVO_FB {{RZ}}
C100 SERVO_FB CV_MINUS {{CINT}}
R_Z_PLUS CV_PLUS CV_PLUS_FB {{RZ_PLUS}}
C_PLUS CV_PLUS_FB VBIAS {{C_PLUS}}
X_U100B CV_PLUS CV_MINUS 3V3 0 SERVO_OUT OPAx333
V_TEST SERVO_OUT GATE_INJ DC 0 AC {{VAC_INJ}}
.ends PVTRACER_CHANNEL_TEST

.options method=gear reltol=1e-4 abstol=1e-12 vntol=1e-8
.temp 25

V_3V3 3V3 0 DC 3.3
V_BIAS VBIAS 0 DC 0.250
V_COMP VCOMP 0 DC 0.250
V_SWEEP_EN SWEEP_EN 0 DC 0
V_SET VSET 0 DC {vset:.6f}

I_PH CM CP_INT DC {iph}
C_CELL CP_INT CM {cj}
R_SH CP_INT CM {rsh}
R_S CP CP_INT {rs}
D_CELL CP_INT CM D_PEROV
.model D_PEROV D (IS={is_a} N={n_diode})

X_HARNESS FORCE_P VCOMP SENSE_P SENSE_N CP CM CP CM HARNESS_KELVIN
+ R_FORCE_LEAD=0.25 R_CONN=0.025 L_LEAD=50n C_LEAD=25p
+ R_SENSE_LEAD=0.25 R_SENSE_CONN=0.025

X_CHANNEL FORCE_P VCOMP SENSE_P SENSE_N VSET SWEEP_EN 3V3 VBIAS VMEAS SERVO_OUT GATE_INJ GATE SOURCE DRAIN PVTRACER_CHANNEL_TEST

.control
set noaskquit
tran 10u {stop_s}
set filetype=ascii
write state.raw
quit
.endc
.end
"""
        (td_path / "tran.cir").write_text(deck)
        try:
            p = subprocess.run([NGSPICE, "-n", "-D", "ngbehavior=psa", "-b", "tran.cir"],
                               cwd=td_path, capture_output=True, text=True, timeout=timeout_s)
        except subprocess.TimeoutExpired:
            return {"status": "TRAN_TIMEOUT", "vcmd": vcmd, "cj": cj}

        state_file = td_path / "state.raw"
        if not state_file.is_file() or p.returncode != 0:
            return {"status": "TRAN_FAIL", "error": p.stderr[-500:] if p.stderr else p.stdout[-500:], "vcmd": vcmd, "cj": cj}

        raw_text = state_file.read_text().splitlines()
        try:
            i_var = raw_text.index("Variables:")
            i_val = raw_text.index("Values:")
            names = [line.split()[1] for line in raw_text[i_var + 1 : i_val]]
            nvar = len(names)
            vals = raw_text[i_val + 1 :]
            starts = [k for k, line in enumerate(vals) if line and not line.startswith("\t")]
            last = vals[starts[-1] : starts[-1] + nvar]
            voltages = [float(line.split()[-1]) for line in last]
            node_dict = {re.fullmatch(r"v\((.*)\)", n, re.I).group(1): x
                         for n, x in zip(names, voltages) if re.fullmatch(r"v\((.*)\)", n, re.I)}
        except Exception as e:
            return {"status": "PARSE_FAIL", "error": str(e), "vcmd": vcmd, "cj": cj}

        skip_nodes = {"vset", "vcomp", "3v3", "vbias", "sweep_en", "time"}
        nodeset_lines = [
            f".nodeset v({n})={x:.12g}"
            for n, x in node_dict.items()
            if n.lower() not in skip_nodes and not n.endswith("#branch") and "#" not in n and not n.startswith("@")
        ]
        nodeset_str = "\n".join(nodeset_lines)
        v_cell = node_dict.get("cp", 0.0) - node_dict.get("cm", 0.0)
        v_err = abs(v_cell - vcmd)

        if v_err > 0.05:
            return {"status": "BIAS_ERR", "v_cell": v_cell, "v_err": v_err, "vcmd": vcmd, "cj": cj}

        def run_ac(inj_v, inj_i):
            ac_deck = deck.replace("VAC_INJ=0", f"VAC_INJ={inj_v}") + f"\nI_INJ 0 GATE_INJ DC 0 AC {inj_i}\n"
            ctrl = f"""
.control
set numdgt=15
set wr_singlescale
{nodeset_str}
op
ac dec 50 1 100k
wrdata ac.dat v(GATE_INJ) v(SERVO_OUT)
quit
.endc
"""
            ac_deck = re.sub(r"\.control.*?\.\s*endc", ctrl, ac_deck, flags=re.DOTALL)
            (td_path / "ac.cir").write_text(ac_deck)
            p_ac = subprocess.run([NGSPICE, "-n", "-D", "ngbehavior=psa", "-b", "ac.cir"],
                                  cwd=td_path, capture_output=True, text=True, timeout=timeout_s)
            if p_ac.returncode != 0 or not (td_path / "ac.dat").is_file():
                return None
            try:
                freqs, v_gate_inj, v_servo_out = parse_wrdata(td_path / "ac.dat")
                return freqs, v_gate_inj, v_servo_out
            except Exception:
                return None

        # V-inj
        ac_v = run_ac(1.0, 0.0)
        # I-inj
        ac_i = run_ac(0.0, 1.0)

        if not ac_v or not ac_i:
            return {"status": "AC_FAIL", "vcmd": vcmd, "cj": cj}

        freqs, vg_v, vs_v = ac_v
        _, vg_i, vs_i = ac_i

        Tv_list = [vsv / vgv for vgv, vsv in zip(vg_v, vs_v)]
        Ti_list = [vgi / vsi for vgi, vsi in zip(vg_i, vs_i)]

        T_dual_list, _, _ = dual_injection_loop_gain(Tv_list, Ti_list)
        loop_res = analyze_loop(freqs, T_dual_list)

        return {
            "status": "PASS",
            "vcmd": vcmd,
            "cj": cj,
            "fc": loop_res.get("crossover_hz"),
            "pm": loop_res.get("phase_margin_deg"),
            "gm": loop_res.get("gain_margin_points", [{}])[0].get("gm_db", 999.0) if loop_res.get("gain_margin_points") else 999.0,
        }

def evaluate_candidate(rint, cint, rz, label=""):
    print(f"\n--- Testing Candidate: RINT={rint/1e3:.0f}k, CINT={cint*1e9:.0f}n, RZ={rz:.0f} ({label}) ---")
    all_ok = True
    for vcmd in V_CMD_VALUES:
        for cj in C_J_VALUES:
            res = test_point(
                vcmd=vcmd,
                cj=cj,
                rint=rint,
                rmeas_in=rint,
                cint=cint,
                c_plus=cint,
                rz=rz,
                rz_plus=rz,
            )
            st = res.get("status")
            fc = res.get("fc")
            pm = res.get("pm")
            gm = res.get("gm", 999.0)

            pm_ok = (pm is not None) and (pm >= 60.0)
            fc_ok = (fc is not None) and (fc <= 1000.0)
            gm_ok = (gm >= 10.0)
            passed = (st == "PASS") and pm_ok and fc_ok and gm_ok

            if not passed:
                all_ok = False

            pm_str = f"{pm:.1f} deg" if pm is not None else "None"
            fc_str = f"{fc:.1f} Hz" if fc is not None else "None"
            gm_str = f"{gm:.1f} dB" if gm < 900 else ">30 dB"
            tag = "PASS" if passed else "FAIL"
            print(f"  Vcmd={vcmd:g}V, Cj={cj*1e9:7.0f}n: PM={pm_str:>9}, GM={gm_str:>8}, fc={fc_str:>9} -> {tag} ({st})")

    print(f"Outcome: {'*** PASSES ALL 8 CORNERS ***' if all_ok else 'FAILED'}")
    return all_ok

if __name__ == "__main__":
    # Test baseline first
    evaluate_candidate(100e3, 47e-9, 3300.0, "Baseline")
