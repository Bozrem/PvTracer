"""MOSFET Suitability Diagnostic & Comparative Analysis (Track B Package B4).

Surveys candidate N-channel MOSFETs (DMN2024, 2N7002, BSS138, FDV301N) for milliampere
operating currents (3 to 20 mA), analyzes Safe Operating Area (SOA) and thermal dissipation
against specification limits (PWR-02, PWR-03, ENV-03), and performs comparative SPICE
simulations to determine whether device choice improves loop stability or transient settling.

Traceability:
- Specification: docs/specification.md (ARCH-04, PWR-02, PWR-03, ENV-03, DYN-01, DYN-02)
- Iteration Plan: docs/iteration-plan-2026-10-25.md (Track B Package B4)
- Central Limits: simulation/pvtracer_sim/screening/limits.py
"""
from __future__ import annotations

import argparse
import copy
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from simulation.pvtracer_sim.measurements import MeasurementError, _read_wrdata
from simulation.pvtracer_sim.screening.adapters import render_deck
from simulation.pvtracer_sim.screening.contracts import normalize_experiment
from simulation.pvtracer_sim.screening.engine import run_experiment
from simulation.pvtracer_sim.screening.limits import CHANNELS, get_requirement_limit
from simulation.pvtracer_sim.screening.protocol import build_schedule
from simulation.diagnostics.channel_loop_gain import run_channel_loop_gain

SIM_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_NGSPICE = "/opt/homebrew/bin/ngspice" if Path("/opt/homebrew/bin/ngspice").is_file() else "ngspice"


# -----------------------------------------------------------------------------
# Device Survey Catalog
# -----------------------------------------------------------------------------

SURVEY_CANDIDATES: list[dict[str, Any]] = [
    {
        "part": "DMN2024UFDF",
        "family": "DMN2024",
        "manufacturer": "Diodes Inc.",
        "type": "Power Trench N-channel MOSFET",
        "package": "U-DFN2020-6",
        "vds_max_v": 20.0,
        "id_continuous_a": 4.5,
        "vth_min_v": 0.5,
        "vth_typ_v": 0.8,
        "vth_max_v": 1.0,
        "ciss_typ_pf": 410.0,
        "coss_typ_pf": 65.0,
        "crss_typ_pf": 45.0,
        "qg_typ_nc": 5.0,
        "rds_on_typ_ohm": 0.024,
        "rds_on_max_ohm": 0.033,
        "pd_rating_25c_w": 0.600,
        "rth_ja_c_per_w": 208.0,
        "tj_max_c": 150.0,
        "availability": "Production / Active",
        "typical_price_usd": 0.35,
        "notes": "Current baseline simulation model; low Rds(on) preserves headroom, large capacitances.",
    },
    {
        "part": "2N7002",
        "family": "2N7002",
        "manufacturer": "onsemi / Fairchild",
        "type": "Small Signal DMOS N-channel MOSFET",
        "package": "SOT-23 (TO-236AB)",
        "vds_max_v": 60.0,
        "id_continuous_a": 0.115,
        "vth_min_v": 1.0,
        "vth_typ_v": 1.8,
        "vth_max_v": 2.5,
        "ciss_typ_pf": 25.0,
        "coss_typ_pf": 11.0,
        "crss_typ_pf": 5.0,
        "qg_typ_nc": 0.8,
        "rds_on_typ_ohm": 1.8,
        "rds_on_max_ohm": 5.0,
        "pd_rating_25c_w": 0.350,
        "rth_ja_c_per_w": 357.0,  # typical SOT-23 on FR-4 (350 to 417 C/W range)
        "tj_max_c": 150.0,
        "availability": "Industry Standard / Multi-source",
        "typical_price_usd": 0.05,
        "notes": "Low gate capacitance (~25 pF); higher Vth (up to 2.5V) and higher Rds(on) (1.8 - 5.0 Ohm).",
    },
    {
        "part": "BSS138",
        "family": "BSS138",
        "manufacturer": "onsemi / Nexperia",
        "type": "Small Signal DMOS N-channel MOSFET",
        "package": "SOT-23",
        "vds_max_v": 50.0,
        "id_continuous_a": 0.220,
        "vth_min_v": 0.8,
        "vth_typ_v": 1.3,
        "vth_max_v": 1.5,
        "ciss_typ_pf": 27.0,
        "coss_typ_pf": 13.0,
        "crss_typ_pf": 6.0,
        "qg_typ_nc": 0.85,
        "rds_on_typ_ohm": 1.6,
        "rds_on_max_ohm": 3.5,
        "pd_rating_25c_w": 0.360,
        "rth_ja_c_per_w": 350.0,
        "tj_max_c": 150.0,
        "availability": "Industry Standard / Multi-source",
        "typical_price_usd": 0.06,
        "notes": "Moderate Vth (0.8 - 1.5V), low gate capacitance, common small-signal logic interface switch.",
    },
    {
        "part": "FDV301N",
        "family": "FDV301N",
        "manufacturer": "onsemi",
        "type": "Digital FET N-channel MOSFET",
        "package": "SOT-23 (SuperSOT-3)",
        "vds_max_v": 25.0,
        "id_continuous_a": 0.220,
        "vth_min_v": 0.7,
        "vth_typ_v": 0.85,
        "vth_max_v": 1.05,
        "ciss_typ_pf": 10.5,
        "coss_typ_pf": 6.5,
        "crss_typ_pf": 2.2,
        "qg_typ_nc": 0.50,
        "rds_on_typ_ohm": 3.0,
        "rds_on_max_ohm": 4.0,
        "pd_rating_25c_w": 0.350,
        "rth_ja_c_per_w": 357.0,
        "tj_max_c": 150.0,
        "availability": "Active / Single-source",
        "typical_price_usd": 0.12,
        "notes": "Sub-miniature logic level; ultralow Ciss (~10.5 pF), low Vth, but Rds(on) is 3-4 Ohm.",
    },
]


def get_survey_catalog() -> list[dict[str, Any]]:
    """Return a deep copy of the device survey catalog."""
    return copy.deepcopy(SURVEY_CANDIDATES)


# -----------------------------------------------------------------------------
# Thermal & Safe Operating Area (SOA) Calculations
# -----------------------------------------------------------------------------

def calculate_thermal_and_soa(
    power_w: float,
    tamb_c: float = 65.0,
    rth_ja_c_per_w: float = 357.0,
    tj_max_c: float = 150.0,
    pd_rating_25c_w: float = 0.350,
) -> dict[str, Any]:
    """Calculate junction temperature, derated dissipation limit, and SOA margin.

    Args:
        power_w: Continuous power dissipation in the device (W).
        tamb_c: Ambient temperature (°C), default 65.0 °C (ENV-03 upper bound).
        rth_ja_c_per_w: Package junction-to-ambient thermal resistance (°C/W).
        tj_max_c: Maximum silicon junction temperature rating (°C), typically 150.0 °C.
        pd_rating_25c_w: Total package power dissipation rating at 25 °C (W).

    Returns:
        Dictionary containing delta_t_c, tj_c, pd_derated_w, tj_margin_c, and status.
    """
    if any(isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x)
           for x in (power_w, tamb_c, rth_ja_c_per_w, tj_max_c, pd_rating_25c_w)):
        return {
            "status": "INVALID",
            "reason": "All thermal arguments must be finite numeric values",
        }

    if power_w < 0.0 or rth_ja_c_per_w <= 0.0 or pd_rating_25c_w <= 0.0:
        return {
            "status": "INVALID",
            "reason": "Power must be nonnegative; Rth_ja and Pd_rating must be positive",
        }

    if tamb_c >= tj_max_c:
        return {
            "status": "FAIL",
            "reason": f"Ambient temperature {tamb_c:.1f}C exceeds or equals Tj_max {tj_max_c:.1f}C",
            "tj_c": tamb_c,
            "tj_margin_c": tj_max_c - tamb_c,
        }

    delta_t_c = power_w * rth_ja_c_per_w
    tj_c = tamb_c + delta_t_c
    tj_margin_c = tj_max_c - tj_c

    # Standard linear derating factor (W/°C)
    derating_w_per_c = pd_rating_25c_w / (tj_max_c - 25.0)
    if tamb_c > 25.0:
        pd_derated_w = max(0.0, pd_rating_25c_w - (tamb_c - 25.0) * derating_w_per_c)
    else:
        pd_derated_w = pd_rating_25c_w

    power_margin_w = pd_derated_w - power_w

    passed = (tj_c <= tj_max_c) and (power_w <= pd_derated_w)

    return {
        "status": "PASS" if passed else "FAIL",
        "power_w": power_w,
        "tamb_c": tamb_c,
        "rth_ja_c_per_w": rth_ja_c_per_w,
        "delta_t_c": delta_t_c,
        "tj_c": tj_c,
        "tj_max_c": tj_max_c,
        "tj_margin_c": tj_margin_c,
        "pd_derated_w": pd_derated_w,
        "power_margin_w": power_margin_w,
    }


def evaluate_spec_power_bounds(
    tamb_c: float = 65.0,
    rth_ja_typical: float = 350.0,
    rth_ja_max: float = 417.0,
    tj_max_c: float = 150.0,
    pd_rating_25c_w: float = 0.350,
) -> dict[str, Any]:
    """Evaluate 2N7002 against PWR-02 (88.4 mW) and PWR-03 (120 mW) limits at 65 °C.

    Returns comparison dictionary for both typical and worst-case thermal pads.
    """
    pwr02 = get_requirement_limit("PWR-02")["parameters"]
    p_tandem = pwr02["tandem_rectangular_power_bound_w"]  # 0.0884 W
    p_fixture = pwr02["electronics_full_scale_fixture_bound_w"]  # 0.120 W

    results: dict[str, Any] = {
        "pwr02_tandem_88p4mw_typical": calculate_thermal_and_soa(
            p_tandem, tamb_c=tamb_c, rth_ja_c_per_w=rth_ja_typical, tj_max_c=tj_max_c, pd_rating_25c_w=pd_rating_25c_w
        ),
        "pwr02_tandem_88p4mw_worst": calculate_thermal_and_soa(
            p_tandem, tamb_c=tamb_c, rth_ja_c_per_w=rth_ja_max, tj_max_c=tj_max_c, pd_rating_25c_w=pd_rating_25c_w
        ),
        "pwr03_fixture_120mw_typical": calculate_thermal_and_soa(
            p_fixture, tamb_c=tamb_c, rth_ja_c_per_w=rth_ja_typical, tj_max_c=tj_max_c, pd_rating_25c_w=pd_rating_25c_w
        ),
        "pwr03_fixture_120mw_worst": calculate_thermal_and_soa(
            p_fixture, tamb_c=tamb_c, rth_ja_c_per_w=rth_ja_max, tj_max_c=tj_max_c, pd_rating_25c_w=pd_rating_25c_w
        ),
    }

    all_passed = all(v["status"] == "PASS" for v in results.values())
    return {
        "status": "PASS" if all_passed else "FAIL",
        "conditions": {
            "tamb_c": tamb_c,
            "rth_ja_typical": rth_ja_typical,
            "rth_ja_max": rth_ja_max,
            "p_tandem_bound_w": p_tandem,
            "p_fixture_bound_w": p_fixture,
        },
        "cases": results,
    }


# -----------------------------------------------------------------------------
# Transconductance (gm) Analytical and SPICE Extraction
# -----------------------------------------------------------------------------

def analytical_transconductance(
    id_a: float,
    vgs_v: float,
    vth_v: float,
    kp_a_per_v2: float,
    temp_c: float = 25.0,
    n_subthreshold: float = 1.5,
) -> dict[str, float]:
    """Calculate analytical transconductance in weak and strong inversion.

    In weak inversion (subthreshold):
        gm_weak = Id / (n * Vt), independent of device width / size.
    In strong inversion (saturation):
        gm_strong = sqrt(2 * kp * Id) = 2 * Id / (Vgs - Vth).
    """
    vt = (1.380649e-23 * (temp_c + 273.15)) / 1.602176634e-19
    gm_weak = id_a / (n_subthreshold * vt)
    gm_strong = math.sqrt(max(0.0, 2.0 * kp_a_per_v2 * id_a))
    vov = vgs_v - vth_v
    gm_from_vov = (2.0 * id_a / vov) if vov > 1e-4 else 0.0

    return {
        "id_a": id_a,
        "vt_v": vt,
        "gm_weak_s": gm_weak,
        "gm_strong_s": gm_strong,
        "gm_from_vov_s": gm_from_vov,
    }


def extract_mosfet_transconductance(
    ngspice_bin: str = DEFAULT_NGSPICE,
    simulation_root: Path = SIM_ROOT,
    temp_c: float = 25.0,
) -> dict[str, Any]:
    """Execute DC sweep in ngspice to extract exact Id-Vgs and gm curves.

    Extracts operating points for both DMN2024 and 2N7002 at:
    - 3.0 mA (perovskite nominal)
    - 3.5 mA (perovskite full scale)
    - 17.0 mA (tandem nominal)
    - 20.0 mA (tandem full scale)
    """
    dmn_lib = simulation_root / "models/dmn2024.lib"
    n7002_lib = simulation_root / "models/2n7002.lib"

    deck = f"""* MOSFET Transconductance Extraction Deck
.include "{dmn_lib}"
.include "{n7002_lib}"

.options method=gear reltol=1e-5 abstol=1e-12 vntol=1e-8
.temp {temp_c:.12g}

V_DD D_DMN 0 DC 2.5
V_GG G_DMN 0 DC 1.0
X_DMN D_DMN G_DMN 0 DMN2024

V_DD2 D_2N 0 DC 2.5
V_GG2 G_2N 0 DC 2.0
X_2N D_2N G_2N 0 2N7002

.control
set numdgt=15
set noaskquit
set wr_vecnames
set wr_singlescale

dc V_GG 0.5 1.5 0.0005
let id_dmn = -v_dd#branch
let gm_dmn = deriv(id_dmn)
wrdata dmn_iv.dat id_dmn gm_dmn

dc V_GG2 1.5 3.5 0.0005
let id_2n = -v_dd2#branch
let gm_2n = deriv(id_2n)
wrdata 2n_iv.dat id_2n gm_2n

quit
.endc
.end
"""
    with tempfile.TemporaryDirectory() as td:
        p_dir = Path(td)
        (p_dir / "sim.cir").write_text(deck, encoding="utf-8")
        proc = subprocess.run(
            [ngspice_bin, "-n", "-D", "ngbehavior=psa", "-b", "sim.cir"],
            cwd=p_dir, capture_output=True, text=True, timeout=30.0,
        )
        if proc.returncode != 0:
            return {"status": "INVALID", "reason": f"ngspice exit {proc.returncode}: {proc.stderr[:200]}"}

        def parse_file(fname: str) -> tuple[list[float], list[float], list[float]]:
            fpath = p_dir / fname
            if not fpath.is_file():
                return [], [], []
            vgs_list: list[float] = []
            id_list: list[float] = []
            gm_list: list[float] = []
            for line in fpath.read_text(encoding="utf-8").splitlines():
                parts = line.strip().split()
                if len(parts) >= 4:
                    try:
                        vgs_list.append(float(parts[0]))
                        id_list.append(float(parts[1]))
                        gm_list.append(float(parts[3]))
                    except ValueError:
                        continue
            return vgs_list, id_list, gm_list

        v_dmn, i_dmn, g_dmn = parse_file("dmn_iv.dat")
        v_2n, i_2n, g_2n = parse_file("2n_iv.dat")

    if not v_dmn or not v_2n:
        return {"status": "INVALID", "reason": "Failed to parse simulation output tables"}

    def find_operating_point(target_i: float, vgs: list[float], ids: list[float], gms: list[float]) -> dict[str, float]:
        for k in range(len(ids) - 1):
            if (ids[k] <= target_i <= ids[k + 1]) or (ids[k] >= target_i >= ids[k + 1]):
                denom = ids[k + 1] - ids[k]
                frac = (target_i - ids[k]) / denom if denom != 0 else 0.0
                v_val = vgs[k] + frac * (vgs[k + 1] - vgs[k])
                gm_val = gms[k] + frac * (gms[k + 1] - gms[k])
                r_int = (1.0 / gm_val) if gm_val > 1e-9 else float("inf")
                return {
                    "target_current_a": target_i,
                    "vgs_v": v_val,
                    "gm_s": gm_val,
                    "gm_ms": gm_val * 1000.0,
                    "r_intrinsic_ohm": r_int,
                }
        return {"target_current_a": target_i, "vgs_v": 0.0, "gm_s": 0.0, "gm_ms": 0.0, "r_intrinsic_ohm": float("inf")}

    targets = [0.003, 0.0035, 0.017, 0.020]
    comparison: list[dict[str, Any]] = []

    for t_i in targets:
        d_pt = find_operating_point(t_i, v_dmn, i_dmn, g_dmn)
        n_pt = find_operating_point(t_i, v_2n, i_2n, g_2n)
        ratio = (d_pt["gm_s"] / n_pt["gm_s"]) if n_pt["gm_s"] > 0 else float("inf")
        comparison.append({
            "current_ma": t_i * 1000.0,
            "dmn2024": d_pt,
            "n7002": n_pt,
            "gm_ratio_dmn_over_2n": ratio,
        })

    return {
        "status": "PASS",
        "operating_points": comparison,
    }


# -----------------------------------------------------------------------------
# Comparative Stability Analysis
# -----------------------------------------------------------------------------

def run_stability_comparison(
    ngspice_bin: str = DEFAULT_NGSPICE,
    simulation_root: Path = SIM_ROOT,
) -> dict[str, Any]:
    """Execute Middlebrook/Tian dual loop gain AC analysis for 4 channel configurations.

    Configurations:
    1. Perovskite Baseline: circuits/channel.cir (DMN2024, undegenerated)
    2. Perovskite Candidate: circuits/candidates/channel_2n7002.cir (2N7002, undegenerated)
    3. Perovskite Candidate: circuits/candidates/channel_rsource.cir (DMN2024, Rs=30)
    4. Perovskite Candidate: circuits/candidates/channel_rsource_2n7002.cir (2N7002, Rs=30)
    5. Tandem Baseline: circuits/channel.cir (DMN2024, undegenerated)
    6. Tandem Candidate: circuits/candidates/channel_2n7002.cir (2N7002, undegenerated)
    7. Tandem Candidate: circuits/candidates/channel_rsource.cir (DMN2024, Rs=5.1)
    8. Tandem Candidate: circuits/candidates/channel_rsource_2n7002.cir (2N7002, Rs=5.1)
    """
    tests = [
        {
            "id": "perovskite_undegenerated_dmn2024",
            "profile": "perovskite",
            "device": "DMN2024",
            "circuit": "circuits/channel.cir",
            "cmd_v": 0.400,
            "isc_a": 3.0e-3,
            "resistance_ohm": 400.0,
            "params": {},
        },
        {
            "id": "perovskite_undegenerated_2n7002",
            "profile": "perovskite",
            "device": "2N7002",
            "circuit": "circuits/candidates/channel_2n7002.cir",
            "cmd_v": 0.400,
            "isc_a": 3.0e-3,
            "resistance_ohm": 400.0,
            "params": {},
        },
        {
            "id": "perovskite_rsource_dmn2024",
            "profile": "perovskite",
            "device": "DMN2024",
            "circuit": "circuits/candidates/channel_rsource.cir",
            "cmd_v": 0.400,
            "isc_a": 3.0e-3,
            "resistance_ohm": 400.0,
            "params": {"R_SOURCE": 30.0, "C_PLUS": 47e-9, "RMEAS_IN": 100e3, "RINT": 100e3, "CINT": 47e-9, "RGATE": 100},
        },
        {
            "id": "perovskite_rsource_2n7002",
            "profile": "perovskite",
            "device": "2N7002",
            "circuit": "circuits/candidates/channel_rsource_2n7002.cir",
            "cmd_v": 0.400,
            "isc_a": 3.0e-3,
            "resistance_ohm": 400.0,
            "params": {"R_SOURCE": 30.0, "C_PLUS": 47e-9, "RMEAS_IN": 100e3, "RINT": 100e3, "CINT": 47e-9, "RGATE": 100},
        },
        {
            "id": "tandem_undegenerated_dmn2024",
            "profile": "tandem",
            "device": "DMN2024",
            "circuit": "circuits/channel.cir",
            "cmd_v": 2.000,
            "isc_a": 17.0e-3,
            "resistance_ohm": 300.0,
            "params": {},
        },
        {
            "id": "tandem_undegenerated_2n7002",
            "profile": "tandem",
            "device": "2N7002",
            "circuit": "circuits/candidates/channel_2n7002.cir",
            "cmd_v": 2.000,
            "isc_a": 17.0e-3,
            "resistance_ohm": 300.0,
            "params": {},
        },
        {
            "id": "tandem_rsource_dmn2024",
            "profile": "tandem",
            "device": "DMN2024",
            "circuit": "circuits/candidates/channel_rsource.cir",
            "cmd_v": 2.000,
            "isc_a": 17.0e-3,
            "resistance_ohm": 300.0,
            "params": {"R_SOURCE": 5.1, "C_PLUS": 47e-9, "RMEAS_IN": 100e3, "RINT": 100e3, "CINT": 47e-9, "RGATE": 100},
        },
        {
            "id": "tandem_rsource_2n7002",
            "profile": "tandem",
            "device": "2N7002",
            "circuit": "circuits/candidates/channel_rsource_2n7002.cir",
            "cmd_v": 2.000,
            "isc_a": 17.0e-3,
            "resistance_ohm": 300.0,
            "params": {"R_SOURCE": 5.1, "C_PLUS": 47e-9, "RMEAS_IN": 100e3, "RINT": 100e3, "CINT": 47e-9, "RGATE": 100},
        },
    ]

    out_records: list[dict[str, Any]] = []

    for item in tests:
        res = run_channel_loop_gain(
            channel_circuit=item["circuit"],
            profile=item["profile"],
            cmd_v=item["cmd_v"],
            isc_a=item["isc_a"],
            resistance_ohm=item["resistance_ohm"],
            parameters=item["params"],
            timeout_s=30.0,
            simulation_root=simulation_root,
            ngspice_bin=ngspice_bin,
        )
        rec = {
            "id": item["id"],
            "profile": item["profile"],
            "device": item["device"],
            "circuit": item["circuit"],
            "status": res.get("status", "INVALID"),
            "reasons": res.get("reasons", []),
            "phase_margin_deg": res.get("dual", {}).get("phase_margin_deg"),
            "crossover_hz": res.get("dual", {}).get("crossover_hz"),
        }
        out_records.append(rec)

    return {
        "status": "PASS",
        "results": out_records,
    }


# -----------------------------------------------------------------------------
# Comparative Transient Settling Analysis
# -----------------------------------------------------------------------------

def run_transient_settling_comparison(
    simulation_root: Path = SIM_ROOT,
) -> dict[str, Any]:
    """Compare transient step settling for DMN2024 vs 2N7002 in source-degenerated channels.

    Evaluates:
    - Perovskite channel with R_SOURCE=30 ohm on 21 mV step (0.400 V -> 0.421 V)
    - Measures settling time into +/- 0.5 mV band (DYN-02) and final-ms ripple.
    """
    archived_exp_path = (
        simulation_root
        / "runs/stab_rs30_cint_47n-575mwxhw/runs/20261024T032340Z-stab_rs30_cint_47n-pqb554qe/experiment.json"
    )
    if not archived_exp_path.is_file():
        return {"status": "INVALID", "reason": f"Archived experiment missing: {archived_exp_path}"}

    base_exp = json.loads(archived_exp_path.read_text(encoding="utf-8"))

    results: list[dict[str, Any]] = []

    for mos_name, circ_file in [
        ("DMN2024", "circuits/candidates/channel_rsource.cir"),
        ("2N7002", "circuits/candidates/channel_rsource_2n7002.cir"),
    ]:
        exp = copy.deepcopy(base_exp)
        exp["channel_circuit"] = circ_file
        exp["conditions"][0]["parameters"]["R_SOURCE"] = 30.0
        exp["conditions"][0]["parameters"]["C_PLUS"] = 47.0e-9

        with tempfile.TemporaryDirectory() as td:
            run_res = run_experiment(exp, output_root=Path(td), simulation_root=simulation_root)
            cond = run_res["conditions"][0]
            trace_path = Path(run_res["run_dir"]) / cond["trace_file"]
            if not trace_path.is_file():
                results.append({"device": mos_name, "status": "INVALID", "reason": "Trace file missing"})
                continue

            data, _ = _read_wrdata(trace_path)
            times = data["time"]
            truth_v = data["truth_v"]

            # Final millisecond peak-to-peak
            t_end = times[-1]
            tail = [v for t, v in zip(times, truth_v) if t >= (t_end - 0.001)]
            pk_pk_mv = (max(tail) - min(tail)) * 1000.0 if len(tail) >= 2 else float("nan")

            # Settling time into +/- 0.5 mV of 0.35 V
            target_v = 0.350
            band_v = 0.0005
            t_step_start = 0.013
            t_step_end = 0.016
            step_times = [t for t in times if t_step_start <= t <= t_step_end]
            step_v = [v for t, v in zip(times, truth_v) if t_step_start <= t <= t_step_end]

            # Find latest entry into band
            last_outside = t_step_start
            for t, v in zip(step_times, step_v):
                if abs(v - target_v) > band_v:
                    last_outside = t
            settling_time_ms = (last_outside - t_step_start) * 1000.0
            settling_pass = settling_time_ms <= 1.0  # DYN-02 limit: 1.0 ms

            results.append({
                "device": mos_name,
                "circuit": circ_file,
                "status": "PASS" if settling_pass else "FAIL",
                "final_ms_pk_pk_mv": pk_pk_mv,
                "settling_time_ms": settling_time_ms,
                "settling_pass": settling_pass,
            })

    return {
        "status": "PASS",
        "results": results,
    }


# -----------------------------------------------------------------------------
# Comparative Sweep Endpoint Compliance Analysis
# -----------------------------------------------------------------------------

def run_endpoint_compliance_comparison(
    simulation_root: Path = SIM_ROOT,
    ngspice_bin: str = DEFAULT_NGSPICE,
) -> dict[str, Any]:
    """Evaluate terminal voltage at 0 V sweep endpoint against proposal P1 ([0, +3 mV]).

    Compares DMN2024 vs 2N7002 at:
    - Perovskite at 3.0 mA (stated max) and 3.5 mA (electronics FS)
    - Tandem at 17.0 mA (stated max) and 20.0 mA (electronics FS)
    """
    cases = [
        {"profile": "perovskite", "isc_a": 3.0e-3, "r_s": 30.0, "label": "3.0 mA nominal"},
        {"profile": "perovskite", "isc_a": 3.5e-3, "r_s": 30.0, "label": "3.5 mA FS"},
        {"profile": "tandem", "isc_a": 17.0e-3, "r_s": 5.1, "label": "17.0 mA nominal"},
        {"profile": "tandem", "isc_a": 20.0e-3, "r_s": 5.1, "label": "20.0 mA FS"},
    ]

    out_records: list[dict[str, Any]] = []

    for c in cases:
        prof = c["profile"]
        isc = c["isc_a"]
        rs = c["r_s"]

        for mos_name, circ_file in [
            ("DMN2024", "circuits/candidates/channel_rsource.cir"),
            ("2N7002", "circuits/candidates/channel_rsource_2n7002.cir"),
        ]:
            exp = {
                "schema_version": 1,
                "id": f"end_{prof}_{int(isc * 1e6)}ua_{mos_name}",
                "adapter": f"pvtracer-{prof}",
                "source": {
                    "isc_a": isc,
                    "resistance_ohm": 400.0 if prof == "perovskite" else 300.0,
                    "capacitance_f": 0.0,
                },
                "channel_circuit": circ_file,
                "protocol": {
                    "initial_voltage_v": 0.05,
                    "commands_v": [0.0],
                    "precondition_s": 0.005,
                    "point_period_s": 0.010,
                    "transition_s": 0.0001,
                    "sample_offsets_s": [0.0001],
                },
                "conditions": [{
                    "id": "c",
                    "temperature_c": 25,
                    "supply_v": 3.3,
                    "settle_s": 0.005,
                    "max_timestep_s": 10e-6,
                    "parameters": {
                        "SWEEP_EN": 1,
                        "INITIALIZE_OP": 1,
                        "R_SOURCE": rs,
                        "C_PLUS": 47e-9,
                        "RMEAS_IN": 100e3,
                        "RINT": 100e3,
                        "CINT": 47e-9,
                        "RGATE": 100,
                    },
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
                root = Path(td)
                for sub in ("circuits", "config", "models", "subcircuits"):
                    shutil.copytree(simulation_root / sub, root / sub)
                deck = render_deck(norm, cond, sched, root)
                (root / "run.cir").write_text(deck, encoding="utf-8")
                proc = subprocess.run(
                    [ngspice_bin, "-n", "-D", "ngbehavior=psa", "-b", "run.cir"],
                    cwd=root, capture_output=True, text=True, timeout=30.0,
                )
                trace = root / "trace.dat"
                if not trace.is_file() or proc.returncode != 0:
                    out_records.append({
                        "profile": prof,
                        "current_ma": isc * 1000.0,
                        "device": mos_name,
                        "circuit": circ_file,
                        "status": "INVALID",
                        "reason": f"Simulation failure (exit {proc.returncode})",
                    })
                    continue

                data, _ = _read_wrdata(trace)
                v_final_mv = data["truth_v"][-1] * 1000.0
                v_servo = data["diag_servo"][-1] if "diag_servo" in data else None
                v_gate = data["diag_gate"][-1] if "diag_gate" in data else None
                v_drain_mv = (data["diag_drain"][-1] * 1000.0) if "diag_drain" in data else None

                p1_pass = (0.0 <= v_final_mv <= 3.0)

                out_records.append({
                    "profile": prof,
                    "current_ma": isc * 1000.0,
                    "device": mos_name,
                    "circuit": circ_file,
                    "v_final_mv": v_final_mv,
                    "v_servo": v_servo,
                    "v_gate": v_gate,
                    "v_drain_mv": v_drain_mv,
                    "p1_pass": p1_pass,
                    "status": "PASS" if p1_pass else "FAIL",
                })

    return {
        "status": "PASS",
        "results": out_records,
    }


# -----------------------------------------------------------------------------
# Top-Level Diagnostic Suite & Reporting
# -----------------------------------------------------------------------------

def run_full_mosfet_diagnostic(
    simulation_root: Path = SIM_ROOT,
    ngspice_bin: str = DEFAULT_NGSPICE,
    run_live_simulations: bool = True,
) -> dict[str, Any]:
    """Execute complete MOSFET suitability diagnostic."""
    catalog = get_survey_catalog()
    thermal_report = evaluate_spec_power_bounds()

    out: dict[str, Any] = {
        "survey_catalog": catalog,
        "thermal_soa_analysis": thermal_report,
    }

    if run_live_simulations:
        out["transconductance"] = extract_mosfet_transconductance(ngspice_bin=ngspice_bin, simulation_root=simulation_root)
        out["stability"] = run_stability_comparison(ngspice_bin=ngspice_bin, simulation_root=simulation_root)
        out["transient_settling"] = run_transient_settling_comparison(simulation_root=simulation_root)
        out["endpoint_compliance"] = run_endpoint_compliance_comparison(simulation_root=simulation_root, ngspice_bin=ngspice_bin)

    return out


def main() -> None:
    parser = argparse.ArgumentParser(description="MOSFET Suitability Diagnostic Runner (Package B4)")
    parser.add_argument("--output-json", type=Path, default=None, help="Save diagnostic report JSON")
    parser.add_argument("--skip-live-sim", action="store_true", help="Skip long live SPICE simulations")
    args = parser.parse_args()

    print("Running MOSFET suitability diagnostic...")
    report = run_full_mosfet_diagnostic(run_live_simulations=not args.skip_live_sim)

    if args.output_json:
        args.output_json.parent.mkdir(parents=True, exist_ok=True)
        args.output_json.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(f"Report written to {args.output_json}")

    print("\n=== Thermal & SOA Summary ===")
    print(f"Overall status: {report['thermal_soa_analysis']['status']}")
    for k, v in report['thermal_soa_analysis']['cases'].items():
        print(f"  {k:30s}: status={v['status']}, P={v['power_w']*1000:6.2f}mW, Tj={v['tj_c']:5.1f}C (margin {v['tj_margin_c']:4.1f}C)")

    if "stability" in report:
        print("\n=== Stability Summary ===")
        for r in report["stability"]["results"]:
            pm = f"{r['phase_margin_deg']:.1f} deg" if r.get("phase_margin_deg") is not None else "N/A"
            fc = f"{r['crossover_hz']:.1f} Hz" if r.get("crossover_hz") is not None else "N/A"
            print(f"  {r['id']:35s}: {r['status']:7s} (PM: {pm}, Crossover: {fc})")

    if "transient_settling" in report:
        print("\n=== Transient Settling Summary ===")
        for r in report["transient_settling"]["results"]:
            print(f"  {r['device']:8s}: status={r['status']}, settling={r.get('settling_time_ms', 0.0):.3f} ms, pk-pk={r.get('final_ms_pk_pk_mv', 0.0):.6f} mV")

    if "endpoint_compliance" in report:
        print("\n=== Sweep Endpoint Compliance Summary ===")
        for r in report["endpoint_compliance"]["results"]:
            vf = f"{r.get('v_final_mv', 0.0):7.3f} mV"
            print(f"  {r['profile']:10s} {r['current_ma']:4.1f}mA {r['device']:8s}: status={r['status']}, V_final={vf}")


if __name__ == "__main__":
    main()
