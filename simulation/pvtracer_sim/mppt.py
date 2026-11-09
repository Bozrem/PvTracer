"""Maximum Power Point Tracking (MPPT) simulation prototype and algorithms.

Provides:
- SingleDiodeCell: Behavioral single-diode (1D2R) solar cell model with exact
  analytic open-circuit voltage, short-circuit current, transcendental I-V curve
  solving, dynamic conductance (dI/dV), and true analytic MPP power/voltage/current.
- Orbital illumination profiles:
  * SteadyIllumination: constant 1-Sun irradiance.
  * TumblingIllumination: tumbling spacecraft at configurable rotation frequencies
    (0.05 Hz, 0.1 Hz, 0.5 Hz, 1.0 Hz) with half-cosine, rectified-cosine, or smooth
    sinusoidal projections.
  * EclipseIllumination: orbital eclipse entry/exit with realistic penumbra ramps
    (1 s to 10 s) and umbra darkness.
  * PartialShadingIllumination: step irradiance fluctuations (10% to 50% albedo steps).
  * CompositeIllumination: combined tumbling, eclipse, and albedo profiles.
- MPPT Algorithms:
  * ClassicPandOMPPT: Classical Perturb & Observe with fixed voltage step size.
  * AdaptivePandOMPPT: Variable-step and dual-rate (Proposal P3) adaptive P&O
    triggering fast mode on irradiance/current change thresholds.
  * IncrementalConductanceMPPT: Classical and variable-step Incremental Conductance
    with zero-division protection and deadband.
- MPPTSimulator: Dynamic closed-loop time-domain simulation engine with finite channel
  settling (DYN-02) and comprehensive quantitative tracking metrics (eta_MPPT,
  T99%, T95%, steady-state ripple, ramp divergence, settling budget).
- MPPTSensitivitySweeper: Parameter sweep and optimization engine for replacing
  Proposal P3 placeholders with concrete, justified values for Perovskite and Tandem.
"""
from __future__ import annotations

import copy
import dataclasses
import math
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

# Physical constants (CODATA exact SI)
K_BOLTZMANN = 1.380649e-23   # Boltzmann constant (J/K)
Q_ELEM = 1.602176634e-19     # Elementary charge (C)
T_NOMINAL_C = 25.0           # Standard test condition temperature (degC)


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


@dataclasses.dataclass(frozen=True)
class CellParameters:
    """Physical parameters of a single-diode solar cell."""
    name: str
    iph_1sun_a: float
    is_a: float
    n: float
    rs_ohm: float
    rsh_ohm: float
    capacitance_f: float = 0.0
    temperature_c: float = T_NOMINAL_C


class SingleDiodeCell:
    """Behavioral single-diode (1D2R) solar cell model.

    Equations:
        I(V, G) = G * Iph0 - Is * (exp((V + I*Rs) / (n*Vt)) - 1) - (V + I*Rs) / Rsh
    where:
        G is relative irradiance (1.0 = 1-Sun),
        Vt = k * T / q is the thermal voltage.
    """

    def __init__(
        self,
        name: str,
        iph_1sun_a: float,
        is_a: float,
        n: float,
        rs_ohm: float = 0.5,
        rsh_ohm: float = 100_000.0,
        capacitance_f: float = 0.0,
        temperature_c: float = T_NOMINAL_C,
    ) -> None:
        if isinstance(iph_1sun_a, bool) or not isinstance(iph_1sun_a, (int, float)) or iph_1sun_a <= 0:
            raise ValueError("iph_1sun_a must be a positive finite number")
        if isinstance(is_a, bool) or not isinstance(is_a, (int, float)) or is_a <= 0:
            raise ValueError("is_a must be a positive finite number")
        if isinstance(n, bool) or not isinstance(n, (int, float)) or n <= 0:
            raise ValueError("n must be a positive finite number")
        if isinstance(rs_ohm, bool) or not isinstance(rs_ohm, (int, float)) or rs_ohm < 0:
            raise ValueError("rs_ohm must be a non-negative finite number")
        if isinstance(rsh_ohm, bool) or not isinstance(rsh_ohm, (int, float)) or rsh_ohm <= 0:
            raise ValueError("rsh_ohm must be a positive finite number")
        if isinstance(capacitance_f, bool) or not isinstance(capacitance_f, (int, float)) or capacitance_f < 0:
            raise ValueError("capacitance_f must be a non-negative finite number")

        self.name = str(name)
        self.iph_1sun_a = float(iph_1sun_a)
        self.is_a = float(is_a)
        self.n = float(n)
        self.rs_ohm = float(rs_ohm)
        self.rsh_ohm = float(rsh_ohm)
        self.capacitance_f = float(capacitance_f)
        self.temperature_c = float(temperature_c)
        self.vt = thermal_voltage_v(self.temperature_c)
        self._mpp_cache: Dict[float, Dict[str, float]] = {}

    @classmethod
    def perovskite(
        cls,
        voc_v: float = 1.10,
        isc_a: float = 3.0e-3,
        rs_ohm: float = 0.5,
        rsh_ohm: float = 100_000.0,
        n: float = 1.757,
        capacitance_f: float = 1.0e-6,
        temperature_c: float = T_NOMINAL_C,
        name: str = "Perovskite_1.1V",
    ) -> SingleDiodeCell:
        """Create a calibrated Perovskite single-junction cell (nominal Voc~1.1V, Isc~3mA)."""
        is_a = derive_is_a(isc_a, voc_v, rsh_ohm, n=n, temperature_c=temperature_c)
        return cls(
            name=name,
            iph_1sun_a=isc_a,
            is_a=is_a,
            n=n,
            rs_ohm=rs_ohm,
            rsh_ohm=rsh_ohm,
            capacitance_f=capacitance_f,
            temperature_c=temperature_c,
        )

    @classmethod
    def perovskite_1v2(
        cls,
        temperature_c: float = T_NOMINAL_C,
        name: str = "Perovskite_1.2V",
    ) -> SingleDiodeCell:
        """Create a Perovskite cell matching simulation/subcircuits/pv_cell.cir (Voc~1.2V)."""
        return cls(
            name=name,
            iph_1sun_a=3.0e-3,
            is_a=1.0e-14,
            n=1.757,
            rs_ohm=0.5,
            rsh_ohm=100_000.0,
            capacitance_f=1.0e-6,
            temperature_c=temperature_c,
        )

    @classmethod
    def tandem(
        cls,
        voc_v: float = 4.80,
        isc_a: float = 17.0e-3,
        rs_ohm: float = 0.5,
        rsh_ohm: float = 200_000.0,
        n: float = 9.466,
        capacitance_f: float = 100.0e-9,
        temperature_c: float = T_NOMINAL_C,
        name: str = "Tandem_4.8V",
    ) -> SingleDiodeCell:
        """Create a calibrated Tandem multi-junction cell (nominal Voc~4.8V, Isc~17mA)."""
        is_a = derive_is_a(isc_a, voc_v, rsh_ohm, n=n, temperature_c=temperature_c)
        return cls(
            name=name,
            iph_1sun_a=isc_a,
            is_a=is_a,
            n=n,
            rs_ohm=rs_ohm,
            rsh_ohm=rsh_ohm,
            capacitance_f=capacitance_f,
            temperature_c=temperature_c,
        )

    @classmethod
    def tandem_5v2(
        cls,
        temperature_c: float = T_NOMINAL_C,
        name: str = "Tandem_5.2V",
    ) -> SingleDiodeCell:
        """Create a Tandem cell matching simulation/subcircuits/pv_cell.cir (Voc~5.2V)."""
        return cls(
            name=name,
            iph_1sun_a=17.0e-3,
            is_a=1.0e-11,
            n=9.466,
            rs_ohm=0.5,
            rsh_ohm=200_000.0,
            capacitance_f=100.0e-9,
            temperature_c=temperature_c,
        )

    def voc_at(self, irradiance: float = 1.0) -> float:
        """Analytic open-circuit voltage Voc (V) where terminal current I(Voc) = 0."""
        if irradiance <= 0:
            return 0.0
        g = float(irradiance)
        iph = g * self.iph_1sun_a
        nvt = self.n * self.vt

        # Fast bisection solver on iph - is*(exp(v/nvt)-1) - v/rsh = 0
        voc_ideal = nvt * math.log(max(1.0, iph / self.is_a + 1.0))
        low = 0.0
        high = max(10.0, voc_ideal * 2.0)

        for _ in range(100):
            mid = 0.5 * (low + high)
            arg = mid / nvt
            if arg > 700:
                f_val = -math.inf
            else:
                f_val = iph - self.is_a * (math.exp(arg) - 1.0) - mid / self.rsh_ohm
            if f_val < 0:
                high = mid
            else:
                low = mid
            if (high - low) < 1e-12:
                break
        return 0.5 * (low + high)

    def isc_at(self, irradiance: float = 1.0) -> float:
        """Analytic short-circuit current Isc (A) at terminal voltage V = 0."""
        if irradiance <= 0:
            return 0.0
        return self.current_at(voltage_v=0.0, irradiance=irradiance)

    def current_at(
        self,
        voltage_v: float,
        irradiance: float = 1.0,
        initial_i: Optional[float] = None,
    ) -> float:
        """Solve terminal current I (A) leaving positive terminal at voltage_v and irradiance."""
        v = float(voltage_v)
        g = max(0.0, float(irradiance))
        iph = g * self.iph_1sun_a
        nvt = self.n * self.vt

        if g == 0.0:
            # Dark condition: I = -Is*(exp((V+I*Rs)/nvt) - 1) - (V+I*Rs)/Rsh
            # In reverse or zero bias, current is negligible (~0); in forward bias, cell sinks current.
            if v <= 0:
                return 0.0
            # Solve with iph=0
            i = float(initial_i) if initial_i is not None else 0.0
            for _ in range(50):
                vd = v + i * self.rs_ohm
                arg = vd / nvt
                exp_term = math.exp(arg) if arg <= 700 else 1e300
                f = i + self.is_a * (exp_term - 1.0) + vd / self.rsh_ohm
                df_di = 1.0 + (self.is_a * self.rs_ohm / nvt) * exp_term + self.rs_ohm / self.rsh_ohm
                step = f / df_di
                i -= step
                if abs(step) < 1e-15:
                    break
            return i

        if self.rs_ohm == 0.0:
            arg = v / nvt
            exp_term = math.inf if arg > 700 else (0.0 if arg < -700 else math.exp(arg))
            return iph - self.is_a * (exp_term - 1.0) - v / self.rsh_ohm

        # Initial guess
        if initial_i is not None:
            i = float(initial_i)
        elif v <= 0:
            i = iph
        else:
            voc_approx = nvt * math.log(max(1.0, iph / self.is_a + 1.0))
            i = iph * max(0.0, 1.0 - v / max(0.01, voc_approx))

        for _ in range(100):
            vd = v + i * self.rs_ohm
            arg = vd / nvt
            if arg > 700:
                exp_term = 1e300
            elif arg < -700:
                exp_term = 0.0
            else:
                exp_term = math.exp(arg)

            f = i - (iph - self.is_a * (exp_term - 1.0) - vd / self.rsh_ohm)
            df_di = 1.0 + (self.is_a * self.rs_ohm / nvt) * exp_term + self.rs_ohm / self.rsh_ohm
            step = f / df_di
            i -= step
            if abs(step) < 1e-15:
                break
        return i

    def power_at(self, voltage_v: float, irradiance: float = 1.0) -> float:
        """Compute electrical power output P = V * I (W)."""
        i = self.current_at(voltage_v, irradiance)
        return voltage_v * i

    def di_dv_at(
        self,
        voltage_v: float,
        irradiance: float = 1.0,
        current_a: Optional[float] = None,
    ) -> float:
        """Analytical dynamic conductance dI/dV (A/V)."""
        v = float(voltage_v)
        if current_a is None:
            current_a = self.current_at(v, irradiance)
        i = float(current_a)

        vd = v + i * self.rs_ohm
        nvt = self.n * self.vt
        arg = vd / nvt
        if arg > 700:
            exp_term = 1e300
        elif arg < -700:
            exp_term = 0.0
        else:
            exp_term = math.exp(arg)

        g_diode = (self.is_a / nvt) * exp_term + 1.0 / self.rsh_ohm
        return -g_diode / (1.0 + self.rs_ohm * g_diode)

    def mpp_at(
        self,
        irradiance: float = 1.0,
        tolerance_v: float = 1e-9,
    ) -> Dict[str, float]:
        """Compute true analytic Maximum Power Point (Vmpp, Impp, Pmpp, fill factor).

        Finds the root of dP/dV = I(V) + V * (dI/dV) = 0 on [0, Voc].
        """
        g = max(0.0, float(irradiance))
        if g <= 1e-6:
            return {
                "vmpp_v": 0.0,
                "impp_a": 0.0,
                "pmpp_w": 0.0,
                "fill_factor": 0.0,
                "voc_v": 0.0,
                "isc_a": 0.0,
            }

        g_key = round(g, 5)
        if g_key in self._mpp_cache:
            return self._mpp_cache[g_key]

        voc = self.voc_at(g)
        isc = self.isc_at(g)

        def dp_dv(v: float) -> float:
            i = self.current_at(v, g)
            di = self.di_dv_at(v, g, i)
            return i + v * di

        low = 0.0
        high = voc
        for _ in range(100):
            mid = 0.5 * (low + high)
            if (high - low) < tolerance_v:
                break
            val = dp_dv(mid)
            if val > 0:
                low = mid
            else:
                high = mid

        vmpp = 0.5 * (low + high)
        impp = self.current_at(vmpp, g)
        pmpp = max(0.0, vmpp * impp)
        ff = pmpp / (voc * isc) if (voc * isc) > 0 else 0.0

        res = {
            "vmpp_v": vmpp,
            "impp_a": impp,
            "pmpp_w": pmpp,
            "fill_factor": ff,
            "voc_v": voc,
            "isc_a": isc,
        }
        self._mpp_cache[g_key] = res
        return res


# =============================================================================
# Orbital Illumination Profiles
# =============================================================================

class IlluminationProfile:
    """Base class for dynamic orbital solar illumination profiles."""

    def irradiance(self, t_s: float) -> float:
        """Return relative solar irradiance G(t) in Suns (1.0 = 1-Sun AM0/STC)."""
        raise NotImplementedError


class SteadyIllumination(IlluminationProfile):
    """Steady 1-Sun (or constant G0) solar illumination."""

    def __init__(self, g0: float = 1.0) -> None:
        if isinstance(g0, bool) or not isinstance(g0, (int, float)) or g0 < 0:
            raise ValueError("g0 must be a non-negative finite number")
        self.g0 = float(g0)

    def irradiance(self, t_s: float) -> float:
        return self.g0


class TumblingIllumination(IlluminationProfile):
    """Spacecraft tumbling at a defined rotation frequency.

    Modes:
        - 'half_cosine': G(t) = max(0, cos(2*pi*f*t + phi)) * (g_max - g_min) + g_min
          (represents a single-sided flat solar panel rotating in the sun).
        - 'rectified_cosine': G(t) = |cos(2*pi*f*t + phi)| * (g_max - g_min) + g_min
          (represents a double-sided panel).
        - 'sinusoidal': G(t) = 0.5 * (1 + cos(2*pi*f*t + phi)) * (g_max - g_min) + g_min
          (smooth periodic illumination).
    """

    def __init__(
        self,
        frequency_hz: float = 0.1,
        g_max: float = 1.0,
        g_min: float = 0.0,
        mode: str = "half_cosine",
        phase_rad: float = 0.0,
    ) -> None:
        if isinstance(frequency_hz, bool) or not isinstance(frequency_hz, (int, float)) or frequency_hz <= 0:
            raise ValueError("frequency_hz must be a positive finite number")
        if isinstance(g_max, bool) or not isinstance(g_max, (int, float)) or g_max < 0:
            raise ValueError("g_max must be a non-negative finite number")
        if isinstance(g_min, bool) or not isinstance(g_min, (int, float)) or g_min < 0 or g_min > g_max:
            raise ValueError("g_min must be non-negative and <= g_max")
        if mode not in ("half_cosine", "rectified_cosine", "sinusoidal"):
            raise ValueError(f"unsupported tumbling mode: {mode!r}")

        self.frequency_hz = float(frequency_hz)
        self.g_max = float(g_max)
        self.g_min = float(g_min)
        self.mode = mode
        self.phase_rad = float(phase_rad)

    def irradiance(self, t_s: float) -> float:
        angle = 2.0 * math.pi * self.frequency_hz * t_s + self.phase_rad
        cos_val = math.cos(angle)
        span = self.g_max - self.g_min

        if self.mode == "half_cosine":
            factor = max(0.0, cos_val)
        elif self.mode == "rectified_cosine":
            factor = abs(cos_val)
        else:  # sinusoidal
            factor = 0.5 * (1.0 + cos_val)

        return self.g_min + factor * span


class EclipseIllumination(IlluminationProfile):
    """Orbital eclipse entry and exit with realistic penumbra ramps.

    Timeline:
        0 -> t_sun: Full sun (g_sun)
        t_sun -> t_sun + t_ramp_down: Penumbra sunset ramp down to g_dark
        t_sun + t_ramp_down -> t_sun + t_ramp_down + t_dark: Umbra darkness (g_dark)
        t_dark_end -> t_dark_end + t_ramp_up: Penumbra sunrise ramp up to g_sun
        after: Full sun (g_sun)
    """

    def __init__(
        self,
        t_sun: float = 5.0,
        t_ramp_down: float = 2.0,
        t_dark: float = 5.0,
        t_ramp_up: float = 2.0,
        g_sun: float = 1.0,
        g_dark: float = 0.0,
    ) -> None:
        for name, val in (
            ("t_sun", t_sun),
            ("t_ramp_down", t_ramp_down),
            ("t_dark", t_dark),
            ("t_ramp_up", t_ramp_up),
            ("g_sun", g_sun),
            ("g_dark", g_dark),
        ):
            if isinstance(val, bool) or not isinstance(val, (int, float)) or val < 0:
                raise ValueError(f"{name} must be a non-negative finite number")

        if t_ramp_down <= 0 or t_ramp_up <= 0:
            raise ValueError("ramp durations must be strictly positive")

        self.t_sun = float(t_sun)
        self.t_ramp_down = float(t_ramp_down)
        self.t_dark = float(t_dark)
        self.t_ramp_up = float(t_ramp_up)
        self.g_sun = float(g_sun)
        self.g_dark = float(g_dark)

        self.t_entry_start = self.t_sun
        self.t_entry_end = self.t_entry_start + self.t_ramp_down
        self.t_exit_start = self.t_entry_end + self.t_dark
        self.t_exit_end = self.t_exit_start + self.t_ramp_up

    def irradiance(self, t_s: float) -> float:
        t = float(t_s)
        if t < self.t_entry_start:
            return self.g_sun
        elif t < self.t_entry_end:
            # Linear penumbra descent
            alpha = (t - self.t_entry_start) / self.t_ramp_down
            return self.g_sun + alpha * (self.g_dark - self.g_sun)
        elif t < self.t_exit_start:
            return self.g_dark
        elif t < self.t_exit_end:
            # Linear penumbra ascent
            alpha = (t - self.t_exit_start) / self.t_ramp_up
            return self.g_dark + alpha * (self.g_sun - self.g_dark)
        else:
            return self.g_sun


class PartialShadingIllumination(IlluminationProfile):
    """Partial shading or albedo fluctuations with step changes (e.g. 10% to 50%)."""

    def __init__(
        self,
        schedule: Sequence[Tuple[float, float]],
        default_g: float = 1.0,
    ) -> None:
        """Schedule is a sequence of (start_time_s, irradiance_g) pairs sorted by time."""
        if not schedule:
            raise ValueError("schedule must not be empty")
        for item in schedule:
            if len(item) != 2 or item[0] < 0 or item[1] < 0:
                raise ValueError(f"invalid schedule item: {item!r}")

        self.schedule = sorted(schedule, key=lambda x: x[0])
        self.default_g = float(default_g)

    def irradiance(self, t_s: float) -> float:
        t = float(t_s)
        curr_g = self.default_g
        for start_t, g in self.schedule:
            if t >= start_t:
                curr_g = g
            else:
                break
        return curr_g


class CompositeIllumination(IlluminationProfile):
    """Composite illumination combining a base profile with an optional secondary factor."""

    def __init__(
        self,
        base_profile: IlluminationProfile,
        secondary_profile: Optional[IlluminationProfile] = None,
        scale: float = 1.0,
    ) -> None:
        self.base_profile = base_profile
        self.secondary_profile = secondary_profile
        self.scale = float(scale)

    def irradiance(self, t_s: float) -> float:
        val = self.base_profile.irradiance(t_s)
        if self.secondary_profile is not None:
            val *= self.secondary_profile.irradiance(t_s)
        return max(0.0, val * self.scale)


# =============================================================================
# MPPT Algorithms
# =============================================================================

class MPPTAlgorithm:
    """Abstract base class for MPPT tracking algorithms."""

    def reset(self, initial_voltage_v: Optional[float] = None) -> None:
        """Reset internal algorithm state."""
        raise NotImplementedError

    def update(
        self,
        v_meas: float,
        i_meas: float,
        t_s: float,
    ) -> float:
        """Process new sensor measurement and return next commanded voltage (V)."""
        raise NotImplementedError

    def get_state(self) -> Dict[str, Any]:
        """Return diagnostic dictionary of current state."""
        raise NotImplementedError

    def current_interval_s(self) -> float:
        """Return the desired update interval (s) for the next step."""
        return 0.1


class ClassicPandOMPPT(MPPTAlgorithm):
    """Classical Perturb & Observe (P&O) with fixed voltage step size."""

    def __init__(
        self,
        step_size_v: float = 0.010,
        vmin_v: float = 0.0,
        vmax_v: float = 6.0,
        initial_v: float = 0.8,
        update_interval_s: float = 0.1,
    ) -> None:
        if isinstance(step_size_v, bool) or not isinstance(step_size_v, (int, float)) or step_size_v <= 0:
            raise ValueError("step_size_v must be a positive finite number")
        if isinstance(vmin_v, bool) or not isinstance(vmin_v, (int, float)) or vmin_v < 0:
            raise ValueError("vmin_v must be non-negative")
        if isinstance(vmax_v, bool) or not isinstance(vmax_v, (int, float)) or vmax_v <= vmin_v:
            raise ValueError("vmax_v must be strictly greater than vmin_v")

        self.step_size_v = float(step_size_v)
        self.vmin_v = float(vmin_v)
        self.vmax_v = float(vmax_v)
        self.initial_v = float(initial_v)
        self.interval_s = float(update_interval_s)

        self.v_last: Optional[float] = None
        self.p_last: Optional[float] = None
        self.i_last: Optional[float] = None
        self.direction: int = 1
        self.v_cmd: float = self.initial_v

    def reset(self, initial_voltage_v: Optional[float] = None) -> None:
        self.v_cmd = float(initial_voltage_v if initial_voltage_v is not None else self.initial_v)
        self.v_last = None
        self.p_last = None
        self.i_last = None
        self.direction = 1

    def update(self, v_meas: float, i_meas: float, t_s: float) -> float:
        p_curr = v_meas * i_meas

        if self.v_last is None or self.p_last is None:
            # First observation: perturb in initial direction
            self.v_last = v_meas
            self.p_last = p_curr
            self.i_last = i_meas
            self.v_cmd = max(self.vmin_v, min(self.vmax_v, self.v_cmd + self.direction * self.step_size_v))
            return self.v_cmd

        delta_p = p_curr - self.p_last
        delta_v = v_meas - self.v_last

        # Classical P&O update rule:
        # If power increased and voltage increased -> keep going (+).
        # If power increased and voltage decreased -> keep going (-).
        # If power decreased and voltage increased -> reverse (-).
        # If power decreased and voltage decreased -> reverse (+).
        if delta_p > 0:
            if delta_v > 0:
                self.direction = 1
            elif delta_v < 0:
                self.direction = -1
        elif delta_p < 0:
            if delta_v > 0:
                self.direction = -1
            elif delta_v < 0:
                self.direction = 1

        self.v_cmd = max(self.vmin_v, min(self.vmax_v, v_meas + self.direction * self.step_size_v))
        self.v_last = v_meas
        self.p_last = p_curr
        self.i_last = i_meas
        return self.v_cmd

    def get_state(self) -> Dict[str, Any]:
        return {
            "algorithm": "ClassicPandO",
            "v_cmd": self.v_cmd,
            "step_size_v": self.step_size_v,
            "direction": self.direction,
        }

    def current_interval_s(self) -> float:
        return self.interval_s


class AdaptivePandOMPPT(MPPTAlgorithm):
    """Adaptive / Variable step-size and dual-rate (Proposal P3) P&O algorithm.

    Features:
    - Dual update rate:
      * Baseline interval (e.g. 1.0 s) during quiet / steady conditions.
      * Fast interval (e.g. 100 ms) triggered when relative current change |dI|/I
        exceeds current_change_threshold (e.g. 5%).
    - Variable step size:
      * Scales step size with power slope |dP/dV| to take large steps far from MPP
        and tiny steps near MPP, bounded by [min_step_v, max_step_v].
    """

    def __init__(
        self,
        base_step_v: float = 0.010,
        min_step_v: float = 0.002,
        max_step_v: float = 0.050,
        k_adapt: float = 5.0,
        variable_step: bool = True,
        baseline_interval_s: float = 1.0,
        fast_interval_s: float = 0.1,
        current_change_threshold: float = 0.05,
        fast_mode_dwell_steps: int = 5,
        vmin_v: float = 0.0,
        vmax_v: float = 6.0,
        initial_v: float = 0.8,
    ) -> None:
        if min_step_v <= 0 or max_step_v < min_step_v:
            raise ValueError("min_step_v must be positive and <= max_step_v")
        if baseline_interval_s <= 0 or fast_interval_s <= 0:
            raise ValueError("intervals must be positive")
        if current_change_threshold <= 0:
            raise ValueError("current_change_threshold must be positive")

        self.base_step_v = float(base_step_v)
        self.min_step_v = float(min_step_v)
        self.max_step_v = float(max_step_v)
        self.k_adapt = float(k_adapt)
        self.variable_step = bool(variable_step)
        self.baseline_interval_s = float(baseline_interval_s)
        self.fast_interval_s = float(fast_interval_s)
        self.current_change_threshold = float(current_change_threshold)
        self.fast_mode_dwell_steps = int(fast_mode_dwell_steps)
        self.vmin_v = float(vmin_v)
        self.vmax_v = float(vmax_v)
        self.initial_v = float(initial_v)

        self.v_last: Optional[float] = None
        self.p_last: Optional[float] = None
        self.i_last: Optional[float] = None
        self.direction: int = 1
        self.v_cmd: float = self.initial_v
        self.in_fast_mode: bool = False
        self.dwell_counter: int = 0
        self.current_step_v: float = self.base_step_v

    def reset(self, initial_voltage_v: Optional[float] = None) -> None:
        self.v_cmd = float(initial_voltage_v if initial_voltage_v is not None else self.initial_v)
        self.v_last = None
        self.p_last = None
        self.i_last = None
        self.direction = 1
        self.in_fast_mode = False
        self.dwell_counter = 0
        self.current_step_v = self.base_step_v

    def update(self, v_meas: float, i_meas: float, t_s: float) -> float:
        p_curr = v_meas * i_meas

        if self.i_last is not None and self.i_last > 1e-6:
            # Check relative current change to trigger or maintain fast mode
            rel_i_change = abs(i_meas - self.i_last) / self.i_last
            if rel_i_change >= self.current_change_threshold:
                self.in_fast_mode = True
                self.dwell_counter = self.fast_mode_dwell_steps
            elif self.dwell_counter > 0:
                self.dwell_counter -= 1
                if self.dwell_counter == 0:
                    self.in_fast_mode = False
        elif self.i_last is not None and i_meas > 1e-5:
            # Transition out of deep darkness into light
            self.in_fast_mode = True
            self.dwell_counter = self.fast_mode_dwell_steps

        if self.v_last is None or self.p_last is None:
            self.v_last = v_meas
            self.p_last = p_curr
            self.i_last = i_meas
            self.v_cmd = max(self.vmin_v, min(self.vmax_v, self.v_cmd + self.direction * self.base_step_v))
            return self.v_cmd

        delta_p = p_curr - self.p_last
        delta_v = v_meas - self.v_last

        # Compute adaptive step size if enabled
        if self.variable_step and abs(delta_v) > 1e-5:
            slope = abs(delta_p / delta_v)
            adaptive_step = self.k_adapt * slope
            step = max(self.min_step_v, min(self.max_step_v, adaptive_step))
        else:
            step = self.base_step_v

        self.current_step_v = step

        # P&O directional decision
        if delta_p > 0:
            if delta_v > 0:
                self.direction = 1
            elif delta_v < 0:
                self.direction = -1
        elif delta_p < 0:
            if delta_v > 0:
                self.direction = -1
            elif delta_v < 0:
                self.direction = 1

        self.v_cmd = max(self.vmin_v, min(self.vmax_v, v_meas + self.direction * step))
        self.v_last = v_meas
        self.p_last = p_curr
        self.i_last = i_meas
        return self.v_cmd

    def get_state(self) -> Dict[str, Any]:
        return {
            "algorithm": "AdaptivePandO",
            "v_cmd": self.v_cmd,
            "current_step_v": self.current_step_v,
            "in_fast_mode": self.in_fast_mode,
            "dwell_counter": self.dwell_counter,
            "interval_s": self.current_interval_s(),
        }

    def current_interval_s(self) -> float:
        return self.fast_interval_s if self.in_fast_mode else self.baseline_interval_s


class IncrementalConductanceMPPT(MPPTAlgorithm):
    """Incremental Conductance (IncCond) MPPT algorithm.

    Based on the condition:
        dP/dV = I + V * (dI/dV) = 0
        dI/dV = -I/V  at MPP
        dI/dV > -I/V  left of MPP  (increase V)
        dI/dV < -I/V  right of MPP (decrease V)
    """

    def __init__(
        self,
        step_size_v: float = 0.010,
        min_step_v: float = 0.002,
        max_step_v: float = 0.050,
        variable_step: bool = False,
        k_adapt: float = 5.0,
        conductance_deadband: float = 1e-4,
        vmin_v: float = 0.0,
        vmax_v: float = 6.0,
        initial_v: float = 0.8,
        update_interval_s: float = 0.1,
    ) -> None:
        if step_size_v <= 0 or min_step_v <= 0:
            raise ValueError("step sizes must be positive")
        if conductance_deadband < 0:
            raise ValueError("conductance_deadband must be non-negative")

        self.step_size_v = float(step_size_v)
        self.min_step_v = float(min_step_v)
        self.max_step_v = float(max_step_v)
        self.variable_step = bool(variable_step)
        self.k_adapt = float(k_adapt)
        self.conductance_deadband = float(conductance_deadband)
        self.vmin_v = float(vmin_v)
        self.vmax_v = float(vmax_v)
        self.initial_v = float(initial_v)
        self.interval_s = float(update_interval_s)

        self.v_last: Optional[float] = None
        self.i_last: Optional[float] = None
        self.v_cmd: float = self.initial_v
        self.current_step_v: float = self.step_size_v

    def reset(self, initial_voltage_v: Optional[float] = None) -> None:
        self.v_cmd = float(initial_voltage_v if initial_voltage_v is not None else self.initial_v)
        self.v_last = None
        self.i_last = None
        self.current_step_v = self.step_size_v

    def update(self, v_meas: float, i_meas: float, t_s: float) -> float:
        if self.v_last is None or self.i_last is None:
            self.v_last = v_meas
            self.i_last = i_meas
            self.v_cmd = max(self.vmin_v, min(self.vmax_v, self.v_cmd + self.step_size_v))
            return self.v_cmd

        delta_v = v_meas - self.v_last
        delta_i = i_meas - self.i_last

        # Step size calculation
        step = self.step_size_v

        # IncCond rules
        if abs(delta_v) < 1e-6:
            # Voltage didn't change
            if abs(delta_i) < 1e-8:
                # Atmospheric condition unchanged; do nothing
                pass
            elif delta_i > 0:
                # Sunlight increased; move towards MPP (increase V)
                self.v_cmd += step
            else:
                # Sunlight decreased; decrease V
                self.v_cmd -= step
        else:
            # Compute conductances
            inc_g = delta_i / delta_v
            inst_g = -i_meas / max(1e-6, v_meas)
            diff = inc_g - inst_g

            if self.variable_step:
                step = max(self.min_step_v, min(self.max_step_v, self.k_adapt * abs(diff)))
                self.current_step_v = step

            if abs(diff) <= self.conductance_deadband:
                # At MPP within deadband; hold setpoint
                pass
            elif diff > 0:
                # Left of MPP (dP/dV > 0) -> increase V
                self.v_cmd += step
            else:
                # Right of MPP (dP/dV < 0) -> decrease V
                self.v_cmd -= step

        self.v_cmd = max(self.vmin_v, min(self.vmax_v, self.v_cmd))
        self.v_last = v_meas
        self.i_last = i_meas
        return self.v_cmd

    def get_state(self) -> Dict[str, Any]:
        return {
            "algorithm": "IncrementalConductance",
            "v_cmd": self.v_cmd,
            "step_size_v": self.current_step_v,
        }

    def current_interval_s(self) -> float:
        return self.interval_s


# =============================================================================
# Closed-Loop Simulation Engine & Metrics
# =============================================================================

@dataclasses.dataclass
class SimulationResults:
    """Complete time-domain trace and scalar evaluation metrics."""
    # Summary scalar metrics
    tracking_efficiency_pct: float       # eta_MPPT = (Total Energy Extracted) / (Total Available MPP Energy) * 100%
    energy_extracted_j: float            # Total energy extracted (Joules)
    energy_available_j: float            # Total available true MPP energy (Joules)
    time_within_99pct_pct: float         # Time spent within 99% of Pmax (% of illuminated time)
    time_within_95pct_pct: float         # Time spent within 95% of Pmax (% of illuminated time)
    steady_state_oscillation_pct: float  # Steady-state oscillation ripple loss (%)
    ramp_divergence_loss_pct: float      # Power tracking loss during rapid ramps (%)
    settling_overhead_ratio: float       # Fraction of update interval spent in DYN-02 settling (1 ms / interval)
    fast_mode_time_pct: float            # Fraction of time spent in fast mode (%)
    total_steps: int                     # Total number of MPPT updates executed

    # Time series traces
    time_s: List[float]
    voltage_v: List[float]
    current_a: List[float]
    power_w: List[float]
    true_vmpp_v: List[float]
    true_impp_a: List[float]
    true_pmpp_w: List[float]
    irradiance_g: List[float]
    step_size_v: List[float]

    def to_dict(self) -> Dict[str, Any]:
        """Convert metrics to dictionary (omitting large time-series for compact JSON)."""
        return {
            "tracking_efficiency_pct": self.tracking_efficiency_pct,
            "energy_extracted_j": self.energy_extracted_j,
            "energy_available_j": self.energy_available_j,
            "time_within_99pct_pct": self.time_within_99pct_pct,
            "time_within_95pct_pct": self.time_within_95pct_pct,
            "steady_state_oscillation_pct": self.steady_state_oscillation_pct,
            "ramp_divergence_loss_pct": self.ramp_divergence_loss_pct,
            "settling_overhead_ratio": self.settling_overhead_ratio,
            "fast_mode_time_pct": self.fast_mode_time_pct,
            "total_steps": self.total_steps,
        }


class MPPTSimulator:
    """Dynamic closed-loop time-domain simulation engine with finite channel settling (DYN-02)."""

    def __init__(
        self,
        cell: SingleDiodeCell,
        profile: IlluminationProfile,
        algorithm: MPPTAlgorithm,
        t_span_s: Tuple[float, float] = (0.0, 20.0),
        dt_s: float = 0.005,
        settling_tau_s: float = 0.00015,  # 150 µs time constant -> settles to 0.1% within 1 ms per DYN-02
    ) -> None:
        if t_span_s[1] <= t_span_s[0]:
            raise ValueError("t_span_s end time must be greater than start time")
        if dt_s <= 0:
            raise ValueError("dt_s must be positive")

        self.cell = cell
        self.profile = profile
        self.algorithm = algorithm
        self.t_start = float(t_span_s[0])
        self.t_end = float(t_span_s[1])
        self.dt = float(dt_s)
        self.settling_tau = float(settling_tau_s)

    def run(self) -> SimulationResults:
        """Execute the dynamic closed-loop simulation."""
        t = self.t_start
        g0 = self.profile.irradiance(t)
        mpp0 = self.cell.mpp_at(g0)
        initial_v = mpp0["vmpp_v"] if mpp0["vmpp_v"] > 0 else 0.5 * self.cell.voc_nominal if hasattr(self.cell, "voc_nominal") else 0.8

        self.algorithm.reset(initial_v)
        v_cmd = initial_v
        v_actual = v_cmd
        prev_i: Optional[float] = None

        # Time series buffers
        times: List[float] = []
        voltages: List[float] = []
        currents: List[float] = []
        powers: List[float] = []
        true_vmpps: List[float] = []
        true_impps: List[float] = []
        true_pmpps: List[float] = []
        irradiances: List[float] = []
        step_sizes: List[float] = []

        time_last_update = t
        next_interval = self.algorithm.current_interval_s()
        total_steps = 0
        fast_mode_steps = 0

        # Run loop
        while t <= self.t_end + 1e-9:
            g = self.profile.irradiance(t)
            mpp = self.cell.mpp_at(g)

            # Dynamic channel hold settling: dv/dt = (v_cmd - v_actual) / tau
            if self.settling_tau > 0:
                alpha = min(1.0, self.dt / self.settling_tau)
                v_actual += alpha * (v_cmd - v_actual)
            else:
                v_actual = v_cmd

            # Measure electrical response
            i_actual = self.cell.current_at(v_actual, g, initial_i=prev_i)
            prev_i = i_actual
            p_actual = max(0.0, v_actual * i_actual)

            # Check if MPPT update is due
            if (t - time_last_update) >= next_interval - 1e-9:
                v_cmd = self.algorithm.update(v_actual, i_actual, t)
                time_last_update = t
                next_interval = self.algorithm.current_interval_s()
                total_steps += 1
                state = self.algorithm.get_state()
                if state.get("in_fast_mode", False):
                    fast_mode_steps += 1

            # Record sample
            times.append(t)
            voltages.append(v_actual)
            currents.append(i_actual)
            powers.append(p_actual)
            true_vmpps.append(mpp["vmpp_v"])
            true_impps.append(mpp["impp_a"])
            true_pmpps.append(mpp["pmpp_w"])
            irradiances.append(g)
            step_sizes.append(self.algorithm.get_state().get("step_size_v", self.algorithm.get_state().get("current_step_v", 0.010)))

            t += self.dt

        # Compute quantitative metrics
        energy_ext = sum(powers) * self.dt
        energy_avail = sum(true_pmpps) * self.dt
        eta_mppt = (energy_ext / energy_avail * 100.0) if energy_avail > 1e-12 else 0.0

        # Time within 99% and 95% of true Pmax during illuminated periods (Pmax > 1 uW)
        illuminated_points = 0
        pts_99 = 0
        pts_95 = 0
        ramp_losses: List[float] = []

        for p_act, p_true in zip(powers, true_pmpps):
            if p_true > 1.0e-6:
                illuminated_points += 1
                ratio = p_act / p_true
                if ratio >= 0.99:
                    pts_99 += 1
                if ratio >= 0.95:
                    pts_95 += 1
                ramp_losses.append(max(0.0, 1.0 - ratio))

        pct_99 = (pts_99 / illuminated_points * 100.0) if illuminated_points > 0 else 0.0
        pct_95 = (pts_95 / illuminated_points * 100.0) if illuminated_points > 0 else 0.0

        # Steady-state oscillation ripple: examine last 25% of simulation
        n_ss = max(10, len(powers) // 4)
        ss_powers = powers[-n_ss:]
        ss_true = true_pmpps[-n_ss:]
        avg_ss_p = sum(ss_powers) / len(ss_powers)
        avg_true_p = sum(ss_true) / len(ss_true)
        ss_osc_pct = (max(0.0, (avg_true_p - avg_ss_p) / avg_true_p * 100.0)) if avg_true_p > 1e-6 else 0.0

        # Ramp divergence loss: average loss during transient periods
        ramp_loss_pct = (sum(ramp_losses) / len(ramp_losses) * 100.0) if ramp_losses else 0.0

        # Settling overhead: ratio of 1 ms DYN-02 settling to average update interval
        avg_interval = (self.t_end - self.t_start) / max(1, total_steps)
        settling_overhead = 0.001 / avg_interval if avg_interval > 0 else 0.0

        fast_mode_time_pct = (fast_mode_steps / max(1, total_steps) * 100.0)

        return SimulationResults(
            tracking_efficiency_pct=eta_mppt,
            energy_extracted_j=energy_ext,
            energy_available_j=energy_avail,
            time_within_99pct_pct=pct_99,
            time_within_95pct_pct=pct_95,
            steady_state_oscillation_pct=ss_osc_pct,
            ramp_divergence_loss_pct=ramp_loss_pct,
            settling_overhead_ratio=settling_overhead,
            fast_mode_time_pct=fast_mode_time_pct,
            total_steps=total_steps,
            time_s=times,
            voltage_v=voltages,
            current_a=currents,
            power_w=powers,
            true_vmpp_v=true_vmpps,
            true_impp_a=true_impps,
            true_pmpp_w=true_pmpps,
            irradiance_g=irradiances,
            step_size_v=step_sizes,
        )


# =============================================================================
# Parameter Sensitivity Sweep Engine
# =============================================================================

class MPPTSensitivitySweeper:
    """Performs systematic sensitivity sweeps across step sizes, update intervals,
    change thresholds, and tumble rotation rates to establish recommended parameters.
    """

    @staticmethod
    def sweep_step_size(
        cell: SingleDiodeCell,
        profile: IlluminationProfile,
        step_sizes_v: Sequence[float] = (0.002, 0.005, 0.010, 0.015, 0.020, 0.030, 0.050),
        interval_s: float = 0.1,
        t_span_s: Tuple[float, float] = (0.0, 15.0),
    ) -> List[Dict[str, Any]]:
        """Sweep fixed step sizes on Classic P&O."""
        results: List[Dict[str, Any]] = []
        for step in step_sizes_v:
            algo = ClassicPandOMPPT(
                step_size_v=step,
                vmin_v=0.0,
                vmax_v=cell.voc_at(1.0) * 1.05,
                update_interval_s=interval_s,
            )
            sim = MPPTSimulator(cell=cell, profile=profile, algorithm=algo, t_span_s=t_span_s)
            res = sim.run()
            res_dict = res.to_dict()
            res_dict["step_size_mv"] = step * 1000.0
            res_dict["interval_ms"] = interval_s * 1000.0
            results.append(res_dict)
        return results

    @staticmethod
    def sweep_baseline_interval(
        cell: SingleDiodeCell,
        profile: IlluminationProfile,
        baseline_intervals_s: Sequence[float] = (0.1, 0.2, 0.5, 1.0, 2.0, 5.0),
        step_size_v: float = 0.010,
        t_span_s: Tuple[float, float] = (0.0, 20.0),
    ) -> List[Dict[str, Any]]:
        """Sweep baseline update intervals on steady/slow illumination."""
        results: List[Dict[str, Any]] = []
        for interval in baseline_intervals_s:
            algo = ClassicPandOMPPT(
                step_size_v=step_size_v,
                vmin_v=0.0,
                vmax_v=cell.voc_at(1.0) * 1.05,
                update_interval_s=interval,
            )
            sim = MPPTSimulator(cell=cell, profile=profile, algorithm=algo, t_span_s=t_span_s)
            res = sim.run()
            res_dict = res.to_dict()
            res_dict["interval_s"] = interval
            results.append(res_dict)
        return results

    @staticmethod
    def sweep_fast_interval(
        cell: SingleDiodeCell,
        profile: IlluminationProfile,
        fast_intervals_s: Sequence[float] = (0.02, 0.05, 0.1, 0.2, 0.5),
        baseline_interval_s: float = 1.0,
        step_size_v: float = 0.010,
        threshold: float = 0.05,
        t_span_s: Tuple[float, float] = (0.0, 20.0),
    ) -> List[Dict[str, Any]]:
        """Sweep fast mode update intervals on dynamic tumbling illumination."""
        results: List[Dict[str, Any]] = []
        for fast_int in fast_intervals_s:
            algo = AdaptivePandOMPPT(
                base_step_v=step_size_v,
                variable_step=False,
                baseline_interval_s=baseline_interval_s,
                fast_interval_s=fast_int,
                current_change_threshold=threshold,
                vmin_v=0.0,
                vmax_v=cell.voc_at(1.0) * 1.05,
            )
            sim = MPPTSimulator(cell=cell, profile=profile, algorithm=algo, t_span_s=t_span_s)
            res = sim.run()
            res_dict = res.to_dict()
            res_dict["fast_interval_ms"] = fast_int * 1000.0
            results.append(res_dict)
        return results

    @staticmethod
    def sweep_threshold(
        cell: SingleDiodeCell,
        profile: IlluminationProfile,
        thresholds: Sequence[float] = (0.01, 0.02, 0.05, 0.10, 0.20),
        step_size_v: float = 0.010,
        baseline_interval_s: float = 1.0,
        fast_interval_s: float = 0.1,
        t_span_s: Tuple[float, float] = (0.0, 20.0),
    ) -> List[Dict[str, Any]]:
        """Sweep current change detection thresholds."""
        results: List[Dict[str, Any]] = []
        for thresh in thresholds:
            algo = AdaptivePandOMPPT(
                base_step_v=step_size_v,
                variable_step=False,
                baseline_interval_s=baseline_interval_s,
                fast_interval_s=fast_interval_s,
                current_change_threshold=thresh,
                vmin_v=0.0,
                vmax_v=cell.voc_at(1.0) * 1.05,
            )
            sim = MPPTSimulator(cell=cell, profile=profile, algorithm=algo, t_span_s=t_span_s)
            res = sim.run()
            res_dict = res.to_dict()
            res_dict["threshold_pct"] = thresh * 100.0
            results.append(res_dict)
        return results

    @staticmethod
    def compare_algorithms(
        cell: SingleDiodeCell,
        profile: IlluminationProfile,
        t_span_s: Tuple[float, float] = (0.0, 20.0),
        step_size_v: float = 0.010,
    ) -> Dict[str, SimulationResults]:
        """Run and compare Classic P&O, Adaptive P&O, and Incremental Conductance."""
        vmax = cell.voc_at(1.0) * 1.05
        algos = {
            "Classic_PandO_100ms": ClassicPandOMPPT(
                step_size_v=step_size_v,
                vmin_v=0.0,
                vmax_v=vmax,
                update_interval_s=0.1,
            ),
            "Adaptive_PandO_DualRate": AdaptivePandOMPPT(
                base_step_v=step_size_v,
                min_step_v=0.002,
                max_step_v=0.040,
                variable_step=True,
                baseline_interval_s=1.0,
                fast_interval_s=0.1,
                current_change_threshold=0.05,
                vmin_v=0.0,
                vmax_v=vmax,
            ),
            "Incremental_Conductance": IncrementalConductanceMPPT(
                step_size_v=step_size_v,
                conductance_deadband=1e-4,
                vmin_v=0.0,
                vmax_v=vmax,
                update_interval_s=0.1,
            ),
        }
        res = {}
        for name, algo in algos.items():
            sim = MPPTSimulator(cell=cell, profile=profile, algorithm=algo, t_span_s=t_span_s)
            res[name] = sim.run()
        return res
