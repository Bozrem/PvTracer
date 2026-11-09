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
V_CMD_VALUES = [4.471, 2.0]

def evaluate_candidate(
    rint=100e3,
    rmeas_in=100e3,
    cint=470e-9,
    c_plus=470e-9,
    rz=3300.0,
    rz_plus=3300.0,
    r_source=2.0,
    r_shunt=0.511,
    timeout_s=30,
    verbose=False,
):
    results = []
    all_pass = True

    for vcmd in V_CMD_VALUES:
        for cj in C_J_VALUES:
            rfb_eff = 348e3 / 2.0
            alpha = rfb_eff / 499e3
            vset = 0.250 + alpha * vcmd
            rz_val = f"{rz:g}" if rz > 0 else "1e-12"
            rzp_val = f"{rz_plus:g}" if rz_plus > 0 else "1e-12"

            # Set settling time based on Cj and time constant
            # For 10uF or large Cint, settling needs 60-100 ms
            stop_s = 0.12 if cj >= 1e-6 or cint >= 470e-9 else 0.08

            with tempfile.TemporaryDirectory() as td:
                td_path = Path(td)
                deck = f"""* Stability Test
.include "{ROOT}/simulation/models/OPAx333.LIB"
.include "{ROOT}/simulation/models/dmn2024.lib"
.include "{ROOT}/simulation/subcircuits/harness.cir"

.subckt PVTRACER_CHANNEL_TEST FORCE_P VCOMP SENSE_P SENSE_N VSET SWEEP_EN 3V3 VBIAS VMEAS SERVO_OUT GATE_INJ GATE SOURCE DRAIN
+ PARAMS: RSHUNT=0.511 RDIFF_IN=499k RFB=348k RFB_PAR=348k CDIFF=100p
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
R102 VBIAS DIFF_P 348k
R210 VBIAS DIFF_P 348k
C104 VBIAS DIFF_P 100p
R103 SENSE_N DIFF_N 499k
R104 VMEAS DIFF_N 348k
R211 VMEAS DIFF_N 348k
C105 VMEAS DIFF_N 100p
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

I_PH CM CP_INT DC 17m
C_CELL CP_INT CM {cj}
R_SH CP_INT CM 200k
R_S CP CP_INT 0.5
D_CELL CP_INT CM D_TANDEM
.model D_TANDEM D (IS=1e-11 N=9.466)

X_HARNESS FORCE_P VCOMP SENSE_P SENSE_N CP CM CP CM HARNESS_KELVIN
+ R_FORCE_LEAD=0.25 R_CONN=0.025 L_LEAD=50n C_LEAD=25p
+ R_SENSE_LEAD=0.25 R_SENSE_CONN=0.025

X_CHANNEL FORCE_P VCOMP SENSE_P SENSE_N VSET SWEEP_EN 3V3 VBIAS VMEAS SERVO_OUT GATE_INJ GATE SOURCE DRAIN PVTRACER_CHANNEL_TEST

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
                try:
                    p = subprocess.run([NGSPICE, "-n", "-D", "ngbehavior=psa", "-b", "tran.cir"],
                                       cwd=td_path, capture_output=True, text=True, timeout=timeout_s)
                except subprocess.TimeoutExpired:
                    all_pass = False
                    results.append({"vcmd": vcmd, "cj": cj, "status": "TRAN_TIMEOUT"})
                    continue

                state_file = td_path / "state.raw"
                if not state_file.is_file() or p.returncode != 0:
                    all_pass = False
                    results.append({"vcmd": vcmd, "cj": cj, "status": "TRAN_FAIL"})
                    continue

                raw_text = state_file.read_text().splitlines()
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
                    all_pass = False
                    results.append({"vcmd": vcmd, "cj": cj, "status": "BIAS_ERR", "v_cell": v_cell, "v_err": v_err})
                    continue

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
                                          cwd=td_path, capture_output=True, text=True, timeout=timeout_s)
                    data_file = td_path / "ac.dat"
                    if not data_file.is_file():
                        return None
                    data = parse_wrdata(data_file.read_text())
                    data_file.unlink()
                    return data

                dv = run_ac(1, 0)
                di = run_ac(0, 1)
                if not dv or not di or "frequency" not in dv:
                    all_pass = False
                    results.append({"vcmd": vcmd, "cj": cj, "status": "AC_FAIL"})
                    continue

                Tv = [complex(r, i) for r, i in zip(dv["lre"], dv["lim"])]
                Ip = [complex(r, i) for r, i in zip(di["ire"], di["iim"])]
                T_dual, _, z_ratio = dual_injection_loop_gain(Tv, Ip)
                analysis = analyze_loop(dv["frequency"], [x.real for x in T_dual], [x.imag for x in T_dual])

                pm = analysis.get("phase_margin_deg")
                fc = analysis.get("crossover_hz")
                gm_pts = analysis.get("gain_margin_points", [])
                gm = gm_pts[0]["gm_db"] if gm_pts else 999.0

                # DYN-01 check: PM >= 60.0 deg, GM >= 10.0 dB, fc <= 1000.0 Hz
                pm_ok = (pm is not None) and (pm >= 60.0)
                gm_ok = (gm >= 10.0)
                fc_ok = (fc is not None) and (fc <= 1000.0)
                pass_dyn01 = pm_ok and gm_ok and fc_ok

                if not pass_dyn01:
                    all_pass = False

                res_pt = {
                    "vcmd": vcmd,
                    "cj": cj,
                    "status": "PASS" if pass_dyn01 else "FAIL",
                    "pm": pm,
                    "gm": gm,
                    "fc": fc,
                    "v_cell": v_cell,
                }
                results.append(res_pt)
                if verbose:
                    pm_s = f"{pm:.1f} deg" if pm else "None"
                    gm_s = f"{gm:.1f} dB" if gm < 900 else "N/A"
                    fc_s = f"{fc:.1f} Hz" if fc else "None"
                    print(f"  Vcmd={vcmd:g}V, Cj={cj*1e9:.0f}n: PM={pm_s}, GM={gm_s}, fc={fc_s} -> {'PASS' if pass_dyn01 else 'FAIL'}")

    return all_pass, results

if __name__ == "__main__":
    # Test combinations
    candidates = [
        # (rint, cint, rz)
        (20e3, 470e-9, 100.0),
        (20e3, 470e-9, 200.0),
        (20e3, 470e-9, 330.0),
        (20e3, 470e-9, 500.0),
        (20e3, 1.0e-6, 100.0),
        (20e3, 1.0e-6, 200.0),
        (20e3, 1.0e-6, 330.0),
        (50e3, 470e-9, 200.0),
        (50e3, 470e-9, 500.0),
        (50e3, 470e-9, 1000.0),
        (50e3, 1.0e-6, 330.0),
        (50e3, 1.0e-6, 500.0),
        (100e3, 470e-9, 500.0),
        (100e3, 470e-9, 1000.0),
        (100e3, 470e-9, 1500.0),
        (100e3, 470e-9, 2200.0),
        (100e3, 1.0e-6, 1000.0),
        (100e3, 1.0e-6, 1500.0),
        (100e3, 1.0e-6, 2200.0),
        (100e3, 1.0e-6, 3300.0),
    ]

    for rint, cint, rz in candidates:
        print(f"\nEvaluating RINT={rint/1e3:.0f}k, CINT={cint*1e9:.0f}n, RZ={rz:.0f} Ohm:")
        all_ok, res = evaluate_candidate(
            rint=rint, rmeas_in=rint,
            cint=cint, c_plus=cint,
            rz=rz, rz_plus=rz,
            verbose=True,
        )
        print(f"Overall candidate status: {'ALL PASS' if all_ok else 'SOME FAILED'}")
        if all_ok:
            print(">>> SUCCESSFUL CANDIDATE FOUND! <<<")
