import cmath
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path("/Users/remybozung/PerovSat/PvTracer")
sys.path.insert(0, str(ROOT))

from simulation.diagnostics.channel_loop_gain import (
    capture_channel_operating_point,
    parse_wrdata,
    DEFAULT_NGSPICE,
    SIM_ROOT,
)
from simulation.pvtracer_sim.screening.contracts import normalize_experiment
from simulation.pvtracer_sim.screening.protocol import build_schedule
from simulation.pvtracer_sim.screening.adapters import render_deck

def measure_vbias_rejection(
    channel_circuit=None,
    parameters=None,
    profile="perovskite",
    cmd_v=1.054,
    cj=1e-6,
    stop_s=0.08,
):
    """Measure closed-loop AC transfer function from VBIAS to differential cell voltage."""
    cand_params = {
        "SWEEP_EN": 0,
        "INITIALIZE_OP": 0,
        **(parameters or {}),
    }

    exp = {
        "schema_version": 1,
        "id": f"vbias_{profile}_{cmd_v:g}v",
        "adapter": f"pvtracer-{profile}",
        "channel_circuit": str(channel_circuit) if channel_circuit else "circuits/channel.cir",
        "source": {
            "kind": "single_diode",
            "iph_a": 0.003,
            "is_a": 1e-14,
            "n": 1.757,
            "rsh_ohm": 100e3,
            "rs_ohm": 0.5,
            "capacitance_f": float(cj),
        },
        "protocol": {
            "initial_voltage_v": cmd_v,
            "commands_v": [cmd_v],
            "precondition_s": 0.0,
            "point_period_s": stop_s,
            "transition_s": 1e-4,
            "sample_offsets_s": [0.0],
        },
        "conditions": [{
            "id": "c",
            "temperature_c": 25,
            "supply_v": 3.3,
            "settle_s": stop_s * 0.5,
            "max_timestep_s": 1e-4,
            "parameters": cand_params,
        }],
        "limits": {
            "voltage_readout_v": {"absolute": 0.005, "relative": 0.0},
            "current_readout_a": {"absolute": 0.001, "relative": 0.0},
            "command_v": {"absolute": 0.005, "relative": 0.0},
        },
    }

    norm = normalize_experiment(exp)
    cond = norm["conditions"][0]
    sched = build_schedule(norm, cond)

    with tempfile.TemporaryDirectory() as td:
        root = Path(td) / "root"
        root.mkdir()
        for sub in ("circuits", "config", "models", "subcircuits"):
            shutil.copytree(SIM_ROOT / sub, root / sub)

        if channel_circuit is not None:
            circ_path = Path(channel_circuit)
            if not circ_path.is_absolute():
                circ_path = (SIM_ROOT / circ_path).resolve()
            (root / "circuits/channel.cir").write_text(circ_path.read_text(encoding="utf-8"), encoding="utf-8")

        deck = render_deck(norm, cond, sched, root)
        deck = re.sub(r"^(X_INA190 .*)$", r"E_INA190 IMEAS 0 VALUE={V(VBIAS) + 200 * (V(FORCE_P) - V(DRAIN))}", deck, flags=re.M)

        # 1. Capture operating point
        node_dict, nodeset_str, reasons = capture_channel_operating_point(deck, root)
        if node_dict is None or nodeset_str is None:
            return {"status": "INVALID", "reasons": reasons}

        vcell_dc = node_dict.get("dut_plus", 0.0) - node_dict.get("cell_n", 0.0)
        vbias_dc = node_dict.get("vbias", 0.0)

        # 2. Add AC 1.0 to V_BIAS
        ac_deck = deck.replace("V_BIAS VBIAS 0 DC 0.250", "V_BIAS VBIAS 0 DC 0.250 AC 1.0")
        
        # In AC control block: run AC dec 20 10 100k, write v(dut_plus)-v(cell_n)
        ctrl = f"""
.options itl1=500
{nodeset_str}
.control
set noaskquit
set numdgt=15
set wr_singlescale
op
print v(VMEAS) v(VSET) v(SERVO_OUT) v(dut_plus) v(cell_n)
ac dec 20 10 100k
let vcell_diff = v(dut_plus) - v(cell_n)
let vcell_mag = abs(vcell_diff)
let vcell_db = 20 * log10(vcell_mag)
wrdata vbias_rejection.dat vcell_mag vcell_db
quit
.endc
"""
        ac_deck = re.sub(r"\.control.*?\.\s*endc", ctrl, ac_deck, flags=re.DOTALL)
        (root / "ac_run.cir").write_text(ac_deck, encoding="utf-8")

        p = subprocess.run([DEFAULT_NGSPICE, "-n", "-D", "ngbehavior=psa", "-b", "ac_run.cir"],
                           cwd=root, capture_output=True, text=True)
        dat_path = root / "vbias_rejection.dat"
        if p.returncode != 0 or not dat_path.is_file():
            return {"status": "AC_FAIL", "stderr": p.stderr[:300]}

        lines = dat_path.read_text().splitlines()
        freqs, mags, dbs = [], [], []
        for line in lines:
            parts = line.split()
            if len(parts) >= 3:
                try:
                    f = float(parts[0])
                    mag = float(parts[1])
                    db = float(parts[2])
                    freqs.append(f)
                    mags.append(mag)
                    dbs.append(db)
                except ValueError:
                    pass

        max_db = max(dbs) if dbs else -999.0
        max_mag = max(mags) if mags else 0.0
        # Peak ripple for 20 mVpp injected
        peak_ripple_mv = max_mag * 20.0

        return {
            "status": "PASS",
            "vcell_dc": vcell_dc,
            "vbias_dc": vbias_dc,
            "freqs": freqs,
            "mags": mags,
            "dbs": dbs,
            "max_db": max_db,
            "max_mag": max_mag,
            "peak_ripple_mv": peak_ripple_mv,
        }

if __name__ == "__main__":
    print("Evaluating Baseline Perovskite (channel_f1_perovskite.cir):")
    res = measure_vbias_rejection(
        channel_circuit="circuits/candidates/channel_f1_perovskite.cir",
        cmd_v=1.054,
        cj=1e-6,
    )
    if res.get("status") == "PASS":
        print(f"  Vcell DC: {res['vcell_dc']:.4f} V")
        print(f"  Peak Transfer: {res['max_db']:+.2f} dB (mag = {res['max_mag']:.4f} V/V)")
        print(f"  Max Terminal Ripple for 20 mVpp injected: {res['peak_ripple_mv']:.2f} mVpp")
        for tf in [10, 50, 100, 200, 485, 1000, 2000, 5000, 10000, 50000, 100000]:
            idx = min(range(len(res['freqs'])), key=lambda i: abs(res['freqs'][i] - tf))
            f = res['freqs'][idx]
            db = res['dbs'][idx]
            mag = res['mags'][idx]
            print(f"    f={f:7.1f} Hz: Gain={db:+6.2f} dB, 20mVpp -> {mag*20:6.2f} mVpp")
    else:
        print("Failed:", res)
