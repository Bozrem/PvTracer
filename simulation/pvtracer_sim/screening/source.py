"""Physically shaped solar cell source models, analytic solvers, and SIM-03 validation.

Provides single-diode (1D2R) solar cell physics, analytic open-circuit voltage,
short-circuit current, transcendental current-voltage curve solvers, derivative
evaluation, analytic Maximum Power Point (MPP) determination, and SIM-03
physical compliance verification.
"""
from __future__ import annotations

import math
from typing import Any, Mapping

# Physical constants (CODATA exact SI)
K_BOLTZMANN = 1.380649e-23   # Boltzmann constant (J/K)
Q_ELEM = 1.602176634e-19     # Elementary charge (C)
T_NOMINAL_C = 27.0           # Standard SPICE reference calibration temperature (degC)
T_NOMINAL_K = 300.15         # Standard reference temperature in Kelvin (27 + 273.15)


def thermal_voltage_v(temperature_c: float = T_NOMINAL_C) -> float:
    """Compute thermal voltage Vt = k * T / q (V) at the specified temperature."""
    if isinstance(temperature_c, bool) or not isinstance(temperature_c, (int, float)) or not math.isfinite(temperature_c):
        raise ValueError("temperature_c must be a finite number")
    t_k = float(temperature_c) + 273.15
    if t_k <= 0:
        raise ValueError(f"temperature must be above absolute zero (-273.15 C): {temperature_c}")
    return K_BOLTZMANN * t_k / Q_ELEM


def derive_is_a(
    iph_a: float,
    voc_v: float,
    rsh_ohm: float,
    n: float = 1.0,
    temperature_c: float = T_NOMINAL_C,
) -> float:
    """Derive diode reverse saturation current Is (A) from open-circuit voltage Voc."""
    for name, val in (("iph_a", iph_a), ("voc_v", voc_v), ("rsh_ohm", rsh_ohm), ("n", n)):
        if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
            raise ValueError(f"{name} must be a finite number")
    iph = float(iph_a)
    voc = float(voc_v)
    rsh = float(rsh_ohm)
    ideality = float(n)
    if iph <= 0 or voc <= 0 or rsh <= 0 or ideality <= 0:
        raise ValueError("iph_a, voc_v, rsh_ohm, and n must be positive")
    if iph <= voc / rsh:
        raise ValueError(
            f"unphysical cell parameters: iph_a ({iph:g} A) must exceed voc_v/rsh_ohm ({voc/rsh:g} A)"
        )
    vt = thermal_voltage_v(temperature_c)
    arg = voc / (ideality * vt)
    if arg > 700:
        raise ValueError("unphysical cell parameters: exponential argument exceeds floating point limit")
    exp_term = math.exp(arg) - 1.0
    if exp_term <= 0 or not math.isfinite(exp_term):
        raise ValueError("unphysical cell parameters: nonpositive or nonfinite diode exponential")
    is_a = (iph - voc / rsh) / exp_term
    if is_a <= 0 or not math.isfinite(is_a):
        raise ValueError("unphysical cell parameters: derived is_a must be positive and finite")
    return is_a


def single_diode_voc_v(
    source: Mapping[str, Any],
    temperature_c: float = T_NOMINAL_C,
) -> float:
    """Analytic open-circuit voltage Voc (V) where terminal current I(Voc) = 0."""
    iph = float(source["iph_a"])
    is_a = float(source["is_a"])
    n = float(source["n"])
    rsh = float(source["rsh_ohm"])
    vt = thermal_voltage_v(temperature_c)

    # Solve iph - is_a * (exp(voc / (n * vt)) - 1) - voc / rsh = 0
    voc_ideal = n * vt * math.log(max(1.0, iph / is_a + 1.0))
    low = 0.0
    high = max(10.0, voc_ideal * 2.0)

    for _ in range(100):
        mid = 0.5 * (low + high)
        arg = mid / (n * vt)
        if arg > 700:
            f_val = -math.inf
        else:
            f_val = iph - is_a * (math.exp(arg) - 1.0) - mid / rsh
        if f_val < 0:
            high = mid
        else:
            low = mid
        if (high - low) < 1e-12:
            break
    return 0.5 * (low + high)


def single_diode_current_a(
    source: Mapping[str, Any],
    voltage_v: float,
    temperature_c: float = T_NOMINAL_C,
) -> float:
    """Solve implicit terminal current I (A) leaving positive terminal cell_p at voltage_v.

    Terminal KCL:
        I = Iph - Is * (exp((V + I*Rs)/(n*Vt)) - 1) - (V + I*Rs)/Rsh
    """
    iph = float(source["iph_a"])
    is_a = float(source["is_a"])
    n = float(source["n"])
    rs = float(source.get("rs_ohm", 0.0))
    rsh = float(source["rsh_ohm"])
    vt = thermal_voltage_v(temperature_c)
    v = float(voltage_v)

    if rs == 0.0:
        arg = v / (n * vt)
        exp_term = math.inf if arg > 700 else (0.0 if arg < -700 else math.exp(arg))
        return iph - is_a * (exp_term - 1.0) - v / rsh

    # Newton-Raphson root finding on f(i) = i - (Iph - Id - Ish) = 0
    if v <= 0:
        i = iph
    else:
        voc_approx = n * vt * math.log(max(1.0, iph / is_a + 1.0))
        i = iph * max(0.0, 1.0 - v / max(0.01, voc_approx))

    for _ in range(100):
        vd = v + i * rs
        arg = vd / (n * vt)
        if arg > 700:
            exp_term = 1e300
        elif arg < -700:
            exp_term = 0.0
        else:
            exp_term = math.exp(arg)

        f = i - (iph - is_a * (exp_term - 1.0) - vd / rsh)
        df_di = 1.0 + (is_a * rs / (n * vt)) * exp_term + rs / rsh
        step = f / df_di
        i -= step
        if abs(step) < 1e-15:
            break
    return i


def single_diode_di_dv(
    source: Mapping[str, Any],
    voltage_v: float,
    current_a: float | None = None,
    temperature_c: float = T_NOMINAL_C,
) -> float:
    """Compute exact analytical derivative dI/dV (A/V) of the single-diode model."""
    is_a = float(source["is_a"])
    n = float(source["n"])
    rs = float(source.get("rs_ohm", 0.0))
    rsh = float(source["rsh_ohm"])
    vt = thermal_voltage_v(temperature_c)
    v = float(voltage_v)

    if current_a is None:
        current_a = single_diode_current_a(source, v, temperature_c)
    i = float(current_a)

    vd = v + i * rs
    arg = vd / (n * vt)
    if arg > 700:
        exp_term = 1e300
    elif arg < -700:
        exp_term = 0.0
    else:
        exp_term = math.exp(arg)

    g_diode = (is_a / (n * vt)) * exp_term + 1.0 / rsh
    return -g_diode / (1.0 + rs * g_diode)


def single_diode_isc_a(
    source: Mapping[str, Any],
    temperature_c: float = T_NOMINAL_C,
) -> float:
    """Analytic short-circuit current Isc (A) at terminal voltage V = 0."""
    return single_diode_current_a(source, 0.0, temperature_c)


def single_diode_mpp(
    source: Mapping[str, Any],
    temperature_c: float = T_NOMINAL_C,
    tolerance_v: float = 1e-9,
) -> dict[str, float]:
    """Compute analytic Maximum Power Point (Vmpp, Impp, Pmpp, fill factor).

    Finds the root of dP/dV = I(V) + V * (dI/dV) = 0 on [0, Voc].
    """
    voc = single_diode_voc_v(source, temperature_c)
    isc = single_diode_isc_a(source, temperature_c)

    def g(v: float) -> float:
        i = single_diode_current_a(source, v, temperature_c)
        di = single_diode_di_dv(source, v, i, temperature_c)
        return i + v * di

    low = 0.0
    high = voc
    for _ in range(100):
        mid = 0.5 * (low + high)
        if (high - low) < tolerance_v:
            break
        val = g(mid)
        if val > 0:
            low = mid
        else:
            high = mid

    vmpp = 0.5 * (low + high)
    impp = single_diode_current_a(source, vmpp, temperature_c)
    pmpp = vmpp * impp
    ff = pmpp / (voc * isc) if (voc * isc) > 0 else 0.0

    return {
        "vmpp_v": vmpp,
        "impp_a": impp,
        "pmpp_w": pmpp,
        "fill_factor": ff,
        "voc_v": voc,
        "isc_a": isc,
    }


def norton_mpp(source: Mapping[str, Any]) -> dict[str, float]:
    """Analytic Maximum Power Point for a linear Norton source."""
    isc = float(source["isc_a"])
    r = float(source["resistance_ohm"])
    voc = isc * r
    vmpp = 0.5 * voc
    impp = 0.5 * isc
    pmpp = vmpp * impp
    return {
        "vmpp_v": vmpp,
        "impp_a": impp,
        "pmpp_w": pmpp,
        "fill_factor": 0.25,
        "voc_v": voc,
        "isc_a": isc,
    }


def compute_source_mpp(
    source: Mapping[str, Any],
    temperature_c: float = T_NOMINAL_C,
) -> dict[str, float]:
    """Compute analytic maximum power point for any supported source kind."""
    kind = source.get("kind", "norton")
    if kind == "norton":
        return norton_mpp(source)
    elif kind == "single_diode":
        return single_diode_mpp(source, temperature_c=temperature_c)
    else:
        raise ValueError(f"unsupported source kind: {kind!r}")


def validate_cell_sim03(
    source: Mapping[str, Any],
    temperature_c: float = T_NOMINAL_C,
    num_points: int = 100,
) -> dict[str, Any]:
    """Validate cell per SIM-03: KCL, Voc, Isc, monotonic I-V, and polarity.

    Returns a comprehensive validation report dictionary.
    """
    kind = source.get("kind", "norton")
    reasons: list[str] = []

    if kind not in ("norton", "single_diode"):
        return {
            "status": "INVALID",
            "reasons": [f"unsupported source kind: {kind!r}"],
            "kind": kind,
        }

    if kind == "norton":
        isc = source.get("isc_a")
        r = source.get("resistance_ohm")
        cap = source.get("capacitance_f", 0.0)
        for name, val in (("isc_a", isc), ("resistance_ohm", r), ("capacitance_f", cap)):
            if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
                return {"status": "INVALID", "reasons": [f"norton source {name} must be finite"], "kind": kind}
        if isc < 0 or r <= 0 or cap < 0:
            return {"status": "INVALID", "reasons": ["norton source requires nonnegative Isc, positive R, nonnegative C"], "kind": kind}
        mpp = norton_mpp(source)
        return {
            "status": "PASS",
            "kind": "norton",
            "voc_v": mpp["voc_v"],
            "isc_a": mpp["isc_a"],
            "vmpp_v": mpp["vmpp_v"],
            "impp_a": mpp["impp_a"],
            "pmpp_w": mpp["pmpp_w"],
            "fill_factor": mpp["fill_factor"],
            "kcl_max_residual_a": 0.0,
            "monotonic": True,
            "polarity_valid": True,
            "temperature_c": temperature_c,
        }

    # Single-diode cell validation
    iph = source.get("iph_a")
    rsh = source.get("rsh_ohm")
    rs = source.get("rs_ohm", 0.0)
    cap = source.get("capacitance_f", 0.0)
    is_a = source.get("is_a")
    n = source.get("n", 1.0)
    voc_decl = source.get("voc_v")

    for name, val in (("iph_a", iph), ("rsh_ohm", rsh), ("rs_ohm", rs), ("capacitance_f", cap)):
        if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
            return {"status": "INVALID", "reasons": [f"source {name} must be finite"], "kind": kind}

    if iph <= 0 or rsh <= 0 or rs < 0 or cap < 0:
        return {"status": "INVALID", "reasons": ["source requires Iph>0, Rsh>0, Rs>=0, C>=0"], "kind": kind}

    if is_a is None and voc_decl is None:
        return {"status": "INVALID", "reasons": ["source requires either 'is_a' and 'n' or 'voc_v'"], "kind": kind}

    if n is not None and (isinstance(n, bool) or not isinstance(n, (int, float)) or not math.isfinite(n) or n <= 0):
        return {"status": "INVALID", "reasons": ["source n must be positive and finite"], "kind": kind}

    try:
        if is_a is not None:
            if isinstance(is_a, bool) or not isinstance(is_a, (int, float)) or not math.isfinite(is_a) or is_a <= 0:
                return {"status": "INVALID", "reasons": ["source is_a must be positive and finite"], "kind": kind}
            resolved_is = float(is_a)
        else:
            resolved_is = derive_is_a(iph, voc_decl, rsh, n=n, temperature_c=temperature_c)
    except ValueError as exc:
        return {"status": "INVALID", "reasons": [str(exc)], "kind": kind}

    resolved_source = {
        "kind": "single_diode",
        "iph_a": float(iph),
        "is_a": resolved_is,
        "n": float(n),
        "rs_ohm": float(rs),
        "rsh_ohm": float(rsh),
        "capacitance_f": float(cap),
    }

    try:
        voc = single_diode_voc_v(resolved_source, temperature_c)
        isc = single_diode_isc_a(resolved_source, temperature_c)
    except Exception as exc:
        return {"status": "INVALID", "reasons": [f"failed to solve Voc/Isc: {exc}"], "kind": kind}

    if voc <= 0 or isc <= 0:
        return {"status": "FAIL", "reasons": [f"unphysical cell endpoints: Voc={voc:g} V, Isc={isc:g} A"], "kind": kind}

    # Verify open-circuit residual
    i_at_voc = single_diode_current_a(resolved_source, voc, temperature_c)
    if abs(i_at_voc) > 1e-9:
        reasons.append(f"open-circuit current residual {i_at_voc:g} A exceeds 1 nA")

    # Verify short-circuit residual
    i_at_zero = single_diode_current_a(resolved_source, 0.0, temperature_c)
    if abs(i_at_zero - isc) > 1e-12:
        reasons.append(f"short-circuit current discrepancy: I(0)={i_at_zero:g} != Isc={isc:g}")

    # Sweep IV points to check KCL, monotonicity, and polarity
    vt = thermal_voltage_v(temperature_c)
    max_kcl_residual = 0.0
    monotonic = True
    polarity_valid = True

    voltages = [voc * idx / max(1, num_points - 1) for idx in range(num_points)]
    prev_i = None

    for v in voltages:
        i = single_diode_current_a(resolved_source, v, temperature_c)
        di_dv = single_diode_di_dv(resolved_source, v, i, temperature_c)

        # Monotonicity: dI/dV must be strictly negative everywhere
        if di_dv >= 0:
            monotonic = False
            reasons.append(f"non-negative dynamic conductance dI/dV={di_dv:g} at V={v:g}")
        if prev_i is not None and i > prev_i:
            monotonic = False
            reasons.append(f"non-monotonic current increase from {prev_i:g} to {i:g} at V={v:g}")
        prev_i = i

        # Polarity: Quadrant 1 (V >= 0, I >= 0, P >= 0)
        if v >= 0 and v <= voc:
            if i < -1e-9:
                polarity_valid = False
                reasons.append(f"negative current {i:g} A in generation quadrant at V={v:g} V")
            power = v * i
            if power < -1e-9:
                polarity_valid = False
                reasons.append(f"negative power {power:g} W in generation quadrant at V={v:g} V")

        # KCL at internal node: Iph - Id - Ish - I == 0
        v_int = v + i * float(rs)
        arg = v_int / (float(n) * vt)
        exp_val = math.exp(arg) - 1.0 if arg <= 700 else math.inf
        i_diode = resolved_is * exp_val
        i_shunt = v_int / float(rsh)
        kcl_residual = abs(float(iph) - i_diode - i_shunt - i)
        if kcl_residual > max_kcl_residual:
            max_kcl_residual = kcl_residual

    if max_kcl_residual > 1e-9:
        reasons.append(f"maximum KCL residual {max_kcl_residual:g} A exceeds 1 nA")

    # Boundary checks:
    # Reverse bias (V < 0): cell delivers current, P < 0
    i_rev = single_diode_current_a(resolved_source, -0.5, temperature_c)
    if i_rev <= 0:
        polarity_valid = False
        reasons.append(f"reverse-bias current {i_rev:g} A is not positive")

    # Forward bias beyond Voc: cell absorbs power (I < 0)
    i_fwd = single_diode_current_a(resolved_source, voc + 0.1, temperature_c)
    if i_fwd >= 0:
        polarity_valid = False
        reasons.append(f"forward-bias current {i_fwd:g} A beyond Voc is not negative")

    mpp = single_diode_mpp(resolved_source, temperature_c)
    if not (0 < mpp["vmpp_v"] < voc):
        reasons.append(f"Vmpp ({mpp['vmpp_v']:g} V) is not strictly between 0 and Voc ({voc:g} V)")
    if not (0 < mpp["impp_a"] < isc):
        reasons.append(f"Impp ({mpp['impp_a']:g} A) is not strictly between 0 and Isc ({isc:g} A)")
    if not (0 < mpp["fill_factor"] < 1.0):
        reasons.append(f"fill factor ({mpp['fill_factor']:g}) is not strictly between 0 and 1.0")

    status = "FAIL" if reasons else "PASS"
    return {
        "status": status,
        "kind": "single_diode",
        "voc_v": voc,
        "isc_a": isc,
        "vmpp_v": mpp["vmpp_v"],
        "impp_a": mpp["impp_a"],
        "pmpp_w": mpp["pmpp_w"],
        "fill_factor": mpp["fill_factor"],
        "kcl_max_residual_a": max_kcl_residual,
        "monotonic": monotonic,
        "polarity_valid": polarity_valid,
        "temperature_c": temperature_c,
        "reasons": reasons,
    }
