"""Systematic evaluation of Options A, B, and C on the 60-point sweep."""
from pathlib import Path
import json
import sys

from simulation.diagnostics.full_curve_sweep import execute_sweep_configuration

SIM_ROOT = Path("/Users/remybozung/PerovSat/PvTracer/simulation")
BASE_CIR = (SIM_ROOT / "circuits/candidates/channel_rsource.cir").read_text()

def test_circuit(name: str, deck_content: str) -> dict:
    cir_path = SIM_ROOT / f"circuits/candidates/{name}.cir"
    cir_path.write_text(deck_content)
    
    out_dir = SIM_ROOT / f"runs/f1_test_{name}"
    out_dir.mkdir(parents=True, exist_ok=True)
    
    res = execute_sweep_configuration(
        profile="perovskite",
        r_source=30.0,
        label=name,
        corner_ids=["nominal"],
        output_base_dir=out_dir,
        simulation_root=SIM_ROOT,
        channel_circuit=f"circuits/candidates/{name}.cir",
        booster_circuit="circuits/candidates/booster_dual_feedback.cir",
        timeout_s=120.0,
        max_workers=1,
    )
    cond = res["conditions"][0]
    settling = cond.get("settling", {})
    p1 = cond.get("p1_endpoint", {})
    summary = {
        "name": name,
        "status": cond.get("status"),
        "settled_rate_pct": settling.get("settled_rate_pct", 0.0),
        "settled_count": settling.get("settled_count", 0),
        "total_steps": settling.get("total_steps", 60),
        "worst_ts_s": settling.get("worst_settling_time_s"),
        "p1_terminal_mv": p1.get("terminal_voltage_v", 0.0) * 1000.0 if p1.get("terminal_voltage_v") is not None else None,
        "p1_status": p1.get("status"),
        "reasons": cond.get("reasons", [])[:4],
    }
    p1_str = f"{summary['p1_terminal_mv']:.2f}mV" if summary['p1_terminal_mv'] is not None else "N/A"
    print(f"[{name}] status={summary['status']}, settled={summary['settled_count']}/60 ({summary['settled_rate_pct']:.1f}%), P1={p1_str}")
    if summary['reasons']:
        print(f"   reasons: {summary['reasons']}")
    return summary

if __name__ == "__main__":
    results = []

    # -------------------------------------------------------------
    # Option C: Diode / Schottky clamp across C_int
    # In channel_rsource.cir:
    # C100 SERVO_OUT CV_MINUS {CINT}
    # Add clamp across C100: D_CL1 SERVO_OUT CV_MINUS ... D_CL2 CV_MINUS SERVO_OUT ...
    # -------------------------------------------------------------
    # Let's test Schottky clamp with high Vf (e.g. 0.8V or 1.0V) or standard diode
    opt_c_deck = BASE_CIR.replace(
        "C100 SERVO_OUT CV_MINUS {CINT}",
        "C100 SERVO_OUT CV_MINUS {CINT}\n"
        "D_CL1 CV_MINUS SERVO_OUT D_CLAMP_FWD\n"
        "D_CL2 SERVO_OUT CV_MINUS D_CLAMP_REV\n"
        ".model D_CLAMP_FWD D (IS=1e-12 N=1.5 BV=1.2 IBV=1e-6)\n"
        ".model D_CLAMP_REV D (IS=1e-12 N=1.5 BV=1.2 IBV=1e-6)"
    )
    results.append(test_circuit("opt_c_diode_clamp", opt_c_deck))

    # -------------------------------------------------------------
    # Option B1: Retuned tau = RINT * CINT (e.g. RINT=50k, CINT=100n, or RINT=20k, CINT=47n)
    # + R_damp across gate-source
    # -------------------------------------------------------------
    opt_b1_deck = BASE_CIR.replace(
        "R108 GATE SOURCE {RGS}",
        "R108 GATE SOURCE 1k\n"  # R_damp = 1k across gate-source
    ).replace(
        "C100 SERVO_OUT CV_MINUS {CINT}",
        "C100 SERVO_OUT CV_MINUS 100n"
    ).replace(
        "C_PLUS CV_PLUS VBIAS {C_PLUS}",
        "C_PLUS CV_PLUS VBIAS 100n"
    )
    results.append(test_circuit("opt_b_rdamp_1k_c100n", opt_b1_deck))

    # -------------------------------------------------------------
    # Option B2: RC damping across Gate-Source (e.g. 100 ohm + 10nF)
    # -------------------------------------------------------------
    opt_b2_deck = BASE_CIR.replace(
        "R108 GATE SOURCE {RGS}",
        "R108 GATE SOURCE {RGS}\n"
        "C_DAMP GATE DAMP_N 10n\n"
        "R_DAMP DAMP_N SOURCE 100"
    )
    results.append(test_circuit("opt_b_rc_gate_source", opt_b2_deck))

    # -------------------------------------------------------------
    # Option B3: Local Drain-Gate feedback (Miller damping):
    # C_GD_DAMP Drain to Gate (e.g. 100p - 1n in series with 1k)
    # -------------------------------------------------------------
    for c_val in ["100p", "470p", "1n", "4.7n"]:
        opt_miller_deck = BASE_CIR.replace(
            "R107 GATE_INJ GATE {RGATE}",
            f"R107 GATE_INJ GATE {{RGATE}}\n"
            f"C_MILLER DRAIN GATE_DAMP {c_val}\n"
            f"R_MILLER GATE_DAMP GATE 100"
        )
        results.append(test_circuit(f"opt_miller_{c_val}", opt_miller_deck))

    # -------------------------------------------------------------
    # Option A2: Lead-Lag damping zero across U100B (balanced on both inputs!)
    # To keep DC cancellation:
    # On inverting side: R_Z in series with C100 (or C_Z in parallel with RINT)
    # If C_Z is across RINT: Z_in(s) = RINT / (1 + s RINT C_Z)
    # Then integrator transfer function:
    # H(s) = (1 + s RINT C_Z) / (s RINT CINT) = 1/(s RINT CINT) + C_Z / CINT!
    # This is a Proportional + Integral (PI) controller!
    # -------------------------------------------------------------
    for cz_val in ["1n", "4.7n", "10n", "22n", "47n"]:
        opt_pi_deck = BASE_CIR.replace(
            "R106 VSET CV_MINUS {RINT}",
            f"R106 VSET CV_MINUS {{RINT}}\n"
            f"C_LEAD_MINUS VSET CV_MINUS {cz_val}"
        ).replace(
            "R105 VMEAS CV_PLUS {RMEAS_IN}",
            f"R105 VMEAS CV_PLUS {{RMEAS_IN}}\n"
            f"C_LEAD_PLUS VMEAS CV_PLUS {cz_val}"
        )
        results.append(test_circuit(f"opt_a_pi_{cz_val}", opt_pi_deck))

    print("\n=== All Exploration Tests Complete ===")
