import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from simulation.diagnostics.channel_loop_gain import run_channel_loop_gain

deck = """* Symmetrical Stepped Damping Perovskite Candidate with CDIFF=10pF
* CANDIDATE_PARAMS: R_SOURCE C_PLUS RMEAS_IN RINT CINT RGATE RZ1 RZ2 CZ CDIFF
.subckt PVTRACER_CHANNEL FORCE_P VCOMP SENSE_P SENSE_N VSET SWEEP_EN 3V3 VBIAS VMEAS SERVO_OUT GATE_INJ GATE SOURCE DRAIN
+ PARAMS: RSHUNT=3.01 RDIFF_IN=499k RFB=698k RFB_PAR=1e15 RFB_P_PAR={RFB_PAR} RFB_N_PAR={RFB_PAR} CDIFF=10p RMEAS_IN=100k RINT=100k CINT=1u RGATE=100 RGS=100k RSW_PD=100k VAC_INJ=0 R_SOURCE=30 C_PLUS=1u RZ1=250 RZ2=10k CZ=47n SW_RON=1 SW_ROFF=100MEG

S_NC SOURCE VCOMP SWEEP_EN 0 SW_NC
S_NO SOURCE 0 SWEEP_EN 0 SW_NO
.model SW_NC VSWITCH (VON=0.8 VOFF=1.4 RON={SW_RON} ROFF={SW_ROFF})
.model SW_NO VSWITCH (VON=1.4 VOFF=0.8 RON={SW_RON} ROFF={SW_ROFF})
R109 SWEEP_EN 0 {RSW_PD}

R100_FORCE FORCE_P DRAIN {RSHUNT}
V_AM DRAIN DRAIN_MOS DC 0
X_Q100 DRAIN_MOS GATE SOURCE_INT DMN2024
R_SOURCE SOURCE_INT SOURCE {R_SOURCE}
R107 GATE_INJ GATE {RGATE}
R108 GATE SOURCE {RGS}

R101 SENSE_P DIFF_P {RDIFF_IN}
R102 VBIAS DIFF_P {RFB}
R210 VBIAS DIFF_P {RFB_P_PAR}
C104 VBIAS DIFF_P {CDIFF}
R103 SENSE_N DIFF_N {RDIFF_IN}
R104 VMEAS DIFF_N {RFB}
R211 VMEAS DIFF_N {RFB_N_PAR}
C105 VMEAS DIFF_N {CDIFF}
X_U100A DIFF_P DIFF_N 3V3 0 VMEAS OPAx333

R105 VMEAS CV_PLUS {RMEAS_IN}
R106 VSET CV_MINUS {RINT}

* Symmetrical Stepped Damping:
R_Z1 SERVO_OUT SERVO_MID {RZ1}
R_Z2 SERVO_MID SERVO_FB {RZ2}
C_Z SERVO_MID SERVO_FB {CZ}
C100 SERVO_FB CV_MINUS {CINT}

R_Z1_PLUS CV_PLUS CV_PLUS_MID {RZ1}
R_Z2_PLUS CV_PLUS_MID CV_PLUS_FB {RZ2}
C_Z_PLUS CV_PLUS_MID CV_PLUS_FB {CZ}
C_PLUS CV_PLUS_FB 0 {C_PLUS}

X_U100B CV_PLUS CV_MINUS 3V3 0 SERVO_OUT OPAx333
V_TEST SERVO_OUT GATE_INJ DC 0 AC {VAC_INJ}
.ends PVTRACER_CHANNEL
"""

test_path = Path("simulation/circuits/candidates/channel_stepped_cdiff10p.cir")
test_path.write_text(deck)

corners = [
    (1.054, 1e-9),
    (1.054, 100e-9),
    (1.054, 1e-6),
    (1.054, 10e-6),
    (0.400, 1e-9),
    (0.400, 100e-9),
    (0.400, 1e-6),
    (0.400, 10e-6),
]

for rz1 in [200.0, 250.0, 300.0]:
    for cz in [47e-9, 100e-9]:
        print(f"\n=======================================================")
        print(f"Testing: RZ1={rz1:.0f} Ohm, RZ2=10k, CZ={cz*1e9:.0f}nF, CDIFF=10pF, CINT=1u")
        print(f"=======================================================")
        all_ok = True
        for vcmd, cj in corners:
            res = run_channel_loop_gain(
                channel_circuit="circuits/candidates/channel_stepped_cdiff10p.cir",
                profile="perovskite",
                cmd_v=vcmd,
                cj=cj,
                cell_model="realistic",
                stop_s=0.8,
                parameters={
                    "RZ1": rz1,
                    "RZ2": 10e3,
                    "CZ": cz,
                    "CINT": 1e-6,
                    "C_PLUS": 1e-6,
                    "CDIFF": 10e-12,
                },
            )
            st = res.get("status")
            dual = res.get("dual", {})
            pm = dual.get("phase_margin_deg")
            fc = dual.get("crossover_hz")
            gm_pts = dual.get("gain_margin_points", [])
            gm = gm_pts[0]["gm_db"] if gm_pts else 999.0
            reasons = res.get("reasons", [])
            ok = (st == "PASS") and (pm is not None and pm >= 60.0) and (fc is not None and fc <= 1000.0) and (gm >= 10.0)
            if not ok:
                all_ok = False
            pm_s = f"{pm:5.1f} deg" if pm else "  None  "
            fc_s = f"{fc:6.1f} Hz" if fc else "  None  "
            gm_s = f"{gm:5.1f} dB" if gm < 900 else "  >30 dB"
            tag = "PASS" if ok else "FAIL"
            print(f"  Vcmd={vcmd:5.3f}V, Cj={cj*1e9:7.0f}nF -> {tag:4s} | PM={pm_s}, fc={fc_s}, GM={gm_s} | reasons: {reasons}")
        if all_ok:
            print(f"*** ALL 8 CORNERS PASSED FOR RZ1={rz1:.0f} Ohm, CZ={cz*1e9:.0f}nF! ***")
            sys.exit(0)
