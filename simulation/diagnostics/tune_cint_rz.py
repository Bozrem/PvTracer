"""Test combinations of CINT and RZ for optimal settling rate."""
from pathlib import Path
import json

from simulation.diagnostics.full_curve_sweep import execute_sweep_configuration

SIM_ROOT = Path("/Users/remybozung/PerovSat/PvTracer/simulation")
BASE_CIR = (SIM_ROOT / "circuits/candidates/channel_rsource.cir").read_text()

def run_test(c_val: str, rz_val: int):
    name = f"channel_opt_c{c_val}_rz{rz_val}"
    deck = BASE_CIR.replace(
        "C100 SERVO_OUT CV_MINUS {CINT}",
        f"R_Z SERVO_OUT SERVO_FB {rz_val}\n"
        f"C100 SERVO_FB CV_MINUS {c_val}"
    ).replace(
        "C_PLUS CV_PLUS VBIAS {C_PLUS}",
        f"R_Z_PLUS CV_PLUS CV_PLUS_FB {rz_val}\n"
        f"C_PLUS CV_PLUS_FB VBIAS {c_val}"
    )
    cir_path = SIM_ROOT / f"circuits/candidates/{name}.cir"
    cir_path.write_text(deck)

    out_dir = SIM_ROOT / f"runs/f1_tuning_{name}"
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
    p1_str = f"{p1.get('terminal_voltage_mv'):.2f}mV" if p1.get('terminal_voltage_mv') is not None else "N/A"
    reasons = cond.get("reasons", [])[:3]
    rate = settling.get("settled_rate_pct", 0.0)
    count = settling.get("settled_count", 0)
    print(f"[{name}] status={cond.get('status')}, settled={count}/60 ({rate:.1f}%), P1={p1_str}")
    if reasons:
        print(f"   reasons: {reasons}")
    return {"name": name, "rate": rate, "count": count, "status": cond.get("status")}

if __name__ == "__main__":
    configs = [
        ("33n", 2200),
        ("33n", 2700),
        ("33n", 3300),
        ("22n", 2200),
        ("22n", 3300),
        ("47n", 2700),
        ("47n", 3000),
        ("47n", 3300),
    ]
    for c, r in configs:
        run_test(c, r)
