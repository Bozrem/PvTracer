import sys
import os
import math
import cmath
from pathlib import Path
import tempfile
import shutil
import re
import subprocess
import json

ROOT = Path(__file__).resolve().parents[2]
SIM_ROOT = ROOT / "simulation"
sys.path.insert(0, str(ROOT))

from simulation.pvtracer_sim.screening.contracts import normalize_experiment
from simulation.pvtracer_sim.screening.protocol import build_schedule
from simulation.pvtracer_sim.screening.adapters import render_deck
from simulation.diagnostics.channel_loop_gain import (
    capture_channel_operating_point,
    parse_op_output,
    parse_wrdata,
    validate_bias,
    dual_injection_loop_gain,
    analyze_loop,
)

NGSPICE = "/opt/homebrew/bin/ngspice"

def test_tandem_hardware(
    vcmd=4.471,
    iph=0.017,
    cj=100e-9,
    rs=0.5,
    rsh=200e3,
    temp=25.0,
    vdd=3.3,
    rz=0.0,
    rz_plus=0.0,
    r_source=2.0,
    c_plus=22e-9,
    sweep_en=0, # 0 = hold mode, 1 = sweep mode
):
    # Construct experiment without RZ in condition parameters to avoid adapter validation bug
    exp = {
        "schema_version": 1,
        "id": "ac_point",
        "adapter": "pvtracer-tandem",
        "source": {
            "kind": "single_diode",
            "iph_a": max(1e-6, iph),
            "rsh_ohm": rsh,
            "rs_ohm": rs,
            "capacitance_f": cj,
            "is_a": 1e-11,
            "n": 9.466,
        },
        "protocol": {
            "initial_voltage_v": vcmd,
            "commands_v": [vcmd],
            "precondition_s": 0.0,
            "point_period_s": 0.02,
            "transition_s": 1e-4,
            "sample_offsets_s": [0.0],
        },
        "conditions": [{
            "id": "c",
            "temperature_c": temp,
            "supply_v": vdd,
            "settle_s": 0.01,
            "max_timestep_s": 1e-4,
            "parameters": {"SWEEP_EN": sweep_en, "INITIALIZE_OP": 1, "R_SOURCE": r_source, "C_PLUS": c_plus},
        }],
        "limits": {
            "voltage_readout_v": {"absolute": 0.005, "relative": 0.0},
            "current_readout_a": {"absolute": 0.001, "relative": 0.0},
            "command_v": {"absolute": 0.005, "relative": 0.0},
        },
    }

    norm = normalize_experiment(exp)
    sched = build_schedule(norm, norm["conditions"][0])

    with tempfile.TemporaryDirectory() as td:
        root = Path(td) / "root"
        root.mkdir()
        for sub in ("circuits", "config", "models", "subcircuits"):
            shutil.copytree(SIM_ROOT / sub, root / sub)
        deck = render_deck(norm, norm["conditions"][0], sched, root)
        
        # Inject the true hardware parameters RZ, RZ_PLUS, R_SOURCE, C_PLUS directly into the X_CHANNEL instantiation
        # Replace X_CHANNEL invocation in deck:
        rz_val = f"{rz:g}" if rz > 0 else "1e-6"
        rzp_val = f"{rz_plus:g}" if rz_plus > 0 else "1e-6"
        
        deck = re.sub(
            r"(X_CHANNEL .*?PVTRACER_CHANNEL [^\n]+)",
            rf"\1 R_SOURCE={r_source} C_PLUS={c_plus} RZ={rz_val} RZ_PLUS={rzp_val}",
            deck
        )

        node_dict, nodeset_str, tran_reasons = capture_channel_operating_point(deck, root, ngspice_bin=NGSPICE)
        if not node_dict:
            return {"status": "TRAN_FAIL", "reasons": tran_reasons}

        def run_ac(inj_v, inj_i):
            ac_deck = deck.replace("VAC_INJ=0", f"VAC_INJ={inj_v}") + f"\nI_INJ 0 GATE_INJ DC 0 AC {inj_i}\n"
            ctrl = """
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
            cir_path = root / f"ac_{inj_v}_{inj_i}.cir"
            cir_path.write_text(full_deck)
            p_ac = subprocess.run([NGSPICE, "-n", "-D", "ngbehavior=psa", "-b", cir_path.name],
                                  cwd=root, capture_output=True, text=True, timeout=30)
            data_file = root / "ac.dat"
            if not data_file.is_file():
                return None
            data = parse_wrdata(data_file.read_text())
            data_file.unlink()
            return data

        dv = run_ac(1, 0)
        di = run_ac(0, 1)
        if not dv or not di:
            return {"status": "AC_FAIL"}

        Tv = [complex(r, i) for r, i in zip(dv["lre"], dv["lim"])]
        Ip = [complex(r, i) for r, i in zip(di["ire"], di["iim"])]
        T_dual, _, z_ratio = dual_injection_loop_gain(Tv, Ip)
        analysis = analyze_loop(dv["frequency"], [x.real for x in T_dual], [x.imag for x in T_dual])
        
        vcell = node_dict.get("dut_plus", 0) - node_dict.get("cell_n", 0)
        analysis["vcell"] = vcell
        analysis["vgate"] = node_dict.get("gate", 0)
        analysis["vservo"] = node_dict.get("servo_out", 0)
        analysis["vdrain"] = node_dict.get("drain", 0)
        analysis["vsource"] = node_dict.get("source", 0)
        analysis["vds"] = analysis["vdrain"] - analysis["vsource"]
        analysis["max_za_zb"] = max(z_ratio)
        return analysis

if __name__ == "__main__":
    cases = [
        ("Nominal MPP (Vcell=4.471V, Cj=100n, Iph=17mA, RZ=0)", dict(vcmd=4.471, iph=0.017, cj=100e-9, rz=0)),
        ("Low Bias (Vcell=2.0V, Cj=100n, Iph=17mA, RZ=0)", dict(vcmd=2.0, iph=0.017, cj=100e-9, rz=0)),
        ("Low Bias (Vcell=1.0V, Cj=100n, Iph=17mA, RZ=0)", dict(vcmd=1.0, iph=0.017, cj=100e-9, rz=0)),
        ("Cj=1nF at MPP", dict(vcmd=4.471, iph=0.017, cj=1e-9, rz=0)),
        ("Cj=10nF at MPP", dict(vcmd=4.471, iph=0.017, cj=10e-9, rz=0)),
        ("Cj=1uF at MPP", dict(vcmd=4.471, iph=0.017, cj=1e-6, rz=0)),
        ("Cj=10uF at MPP", dict(vcmd=4.471, iph=0.017, cj=10e-6, rz=0)),
        ("Cj=1nF at Low Bias (2.0V)", dict(vcmd=2.0, iph=0.017, cj=1e-9, rz=0)),
        ("Cj=10nF at Low Bias (2.0V)", dict(vcmd=2.0, iph=0.017, cj=10e-9, rz=0)),
        ("Cj=1uF at Low Bias (2.0V)", dict(vcmd=2.0, iph=0.017, cj=1e-6, rz=0)),
        ("Cj=10uF at Low Bias (2.0V)", dict(vcmd=2.0, iph=0.017, cj=10e-6, rz=0)),
        ("Iph=0 (Dark) at 4.0V", dict(vcmd=4.0, iph=0.0, cj=100e-9, rz=0)),
        ("Iph=1.7mA (10%) at MPP", dict(vcmd=4.471, iph=0.0017, cj=100e-9, rz=0)),
        ("Iph=8.5mA (50%) at MPP", dict(vcmd=4.471, iph=0.0085, cj=100e-9, rz=0)),
        ("Iph=20mA (FS) at MPP", dict(vcmd=4.471, iph=0.020, cj=100e-9, rz=0)),
        ("Cold corner (-15C, Vdd=3.135V, Rs=5, Rsh=10k, MPP)", dict(vcmd=4.471, iph=0.017, cj=100e-9, temp=-15, vdd=3.135, rs=5.0, rsh=10e3, rz=0)),
        ("Hot corner (+65C, Vdd=3.465V, Rs=0.1, Rsh=1M, MPP)", dict(vcmd=4.471, iph=0.017, cj=100e-9, temp=65, vdd=3.465, rs=0.1, rsh=1e6, rz=0)),
        ("Cold corner at Low Bias (2.0V)", dict(vcmd=2.0, iph=0.017, cj=100e-9, temp=-15, vdd=3.135, rs=5.0, rsh=10e3, rz=0)),
        ("Hot corner at Low Bias (2.0V)", dict(vcmd=2.0, iph=0.017, cj=100e-9, temp=65, vdd=3.465, rs=0.1, rsh=1e6, rz=0)),
    ]

    for label, params in cases:
        print(f"\n--- {label} ---")
        try:
            res = test_tandem_hardware(**params)
            status = res.get("status")
            pm = res.get("phase_margin_deg")
            fc = res.get("crossover_hz")
            n_cross = len(res.get("all_unity_crossings", []))
            vcell = res.get("vcell")
            vgate = res.get("vgate")
            vds = res.get("vds")
            gm_pts = res.get("gain_margin_points", [])
            gm_str = f"{gm_pts[0]['gm_db']:.1f} dB @ {gm_pts[0]['f_hz']:.1f} Hz" if gm_pts else "N/A"
            pm_str = f"{pm:.1f} deg" if pm is not None else "None"
            fc_str = f"{fc:.1f} Hz" if fc is not None else "None"
            vcell_str = f"{vcell:.4f} V" if vcell is not None else "None"
            vgate_str = f"{vgate:.4f} V" if vgate is not None else "None"
            vds_str = f"{vds:.4f} V" if vds is not None else "None"
            print(f"Status: {status} | PM: {pm_str} | GM: {gm_str} | fc: {fc_str} | Crossings: {n_cross}")
            print(f"Vcell: {vcell_str} | Vgate: {vgate_str} | Vds: {vds_str}")
            if res.get("reasons"):
                print(f"Reasons: {res.get('reasons')}")
        except Exception as e:
            print(f"EXCEPTION: {e}")
