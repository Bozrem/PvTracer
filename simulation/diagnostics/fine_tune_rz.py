"""Fine tuning R_Z around 3.3k to 4.0k."""
from pathlib import Path
import json

from simulation.diagnostics.full_curve_sweep import execute_sweep_configuration

SIM_ROOT = Path("/Users/remybozung/PerovSat/PvTracer/simulation")
BASE_CIR = (SIM_ROOT / "circuits/candidates/channel_rsource.cir").read_text()

def run_test(rz_val: int):
    name = f"channel_fine_rz_{rz_val}"
    deck = BASE_CIR.replace(
        "C100 SERVO_OUT CV_MINUS {CINT}",
        f"R_Z SERVO_OUT SERVO_FB {rz_val}\n"
        f"C100 SERVO_FB CV_MINUS {{CINT}}"
    ).replace(
        "C_PLUS CV_PLUS VBIAS {C_PLUS}",
        f"R_Z_PLUS CV_PLUS CV_PLUS_FB {rz_val}\n"
        f"C_PLUS CV_PLUS_FB VBIAS {{C_PLUS}}"
    )
    cir_path = SIM_ROOT / f"circuits/candidates/{name}.cir"
    cir_path.write_text(deck)

    out_dir = SIM_ROOT / f"runs/f1_fine_{name}"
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
    rate = settling.get("settled_rate_pct", 0.0)
    count = settling.get("settled_count", 0)
    ts = settling.get("worst_settling_time_s")
    reasons = cond.get("reasons", [])[:3]
    print(f"[{rz_val} ohm] status={cond.get('status')}, settled={count}/60 ({rate:.1f}%), worst_ts={ts*1000 if ts else None:.2f}ms")
    if reasons:
        print(f"   reasons: {reasons}")
    return count

if __name__ == "__main__":
    for rz in [3300, 3400, 3500, 3600, 3700, 3800, 3900]:
        run_test(rz)
