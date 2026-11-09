"""Dual-injection return-ratio measurement for an explicitly split loop.

The candidate must expose a single series break a,b; all other feedback paths
remain present.  The zero-volt source restores the DC operating point.  In the
voltage run it injects +1 V from a to b; in the current run the source is an AC
short and +1 A is injected from ground into b.  ngspice source current is
positive from a to b.  The reported return ratio uses the negative-feedback
convention: a positive real low-frequency value denotes negative feedback.

This scalar return ratio describes the chosen break, not every mode in a
multi-loop system. The circuit must have a valid, matching DC operating point
in both runs, linearize around that point, and have a well-defined series
break and nonzero measurement denominators. A local probe need not reveal
other loops or hidden unstable modes. AC sources elsewhere must be zero.
"""
from __future__ import annotations

import math
import re
from typing import Sequence

_NODE = re.compile(r"^[A-Za-z0-9_.$:#-]+$")


def probe_decks(a: str, b: str, other_pairs: Sequence[tuple[str, str]] = ()) -> dict:
    """Return element text and named ngspice expressions for two AC runs.

    Add elements at the top level, before .end. After `ac`, create each named
    vector with `let <name> = <expression>` and write those vectors with
    `set wr_singlescale`, `set wr_vecnames`, and sufficient `numdgt`. The
    expressions explicitly return real vectors; do not infer complex wrdata
    column layouts. Names beginning V_LG and I_LG are reserved by this probe.
    Other exposed split pairs may be closed with zero-volt sources.
    """
    pairs = [(a, b), *other_pairs]
    if any(not isinstance(n, str) or not _NODE.fullmatch(n) for pair in pairs for n in pair):
        raise ValueError("probe node names must be simple ngspice node names")
    if any(x.lower() == y.lower() for x, y in pairs):
        raise ValueError("each probe pair must contain distinct nodes")
    closures = ''.join(f'V_LG_CLOSE_{i} {x} {y} DC 0 AC 0\n' for i, (x, y) in enumerate(other_pairs))
    def deck(voltage: int, current: int) -> str:
        return f'V_LG_PROBE {a} {b} DC 0 AC {voltage}\nI_LG_PROBE 0 {b} DC 0 AC {current}\n' + closures
    tv = f'(-v({a})/v({b}))'
    return {
        'voltage': {'elements': deck(1, 0), 'expressions': {'tv_re': f'real({tv})', 'tv_im': f'imag({tv})'}},
        'current': {'elements': deck(0, 1), 'expressions': {'ip_re': 'real(v_lg_probe#branch)', 'ip_im': 'imag(v_lg_probe#branch)'}},
    }


def _crossings(xs: list[float], ys: list[float], level: float):
    """Sampled crossings, counting exact endpoints once; flat segments ignored."""
    result = []
    for i in range(len(xs) - 1):
        y0, y1 = ys[i] - level, ys[i + 1] - level
        if y0 == y1 or not (y0 * y1 < 0 or y0 == 0 or (i == len(xs) - 2 and y1 == 0)):
            continue
        t = -y0 / (y1 - y0)
        result.append((i, t, math.exp(math.log(xs[i]) + t * math.log(xs[i + 1] / xs[i])), 'rising' if y1 > y0 else 'falling'))
    return result


def analyze_dual(freq_hz: Sequence[float], tv_re: Sequence[float], tv_im: Sequence[float], ip_re: Sequence[float], ip_im: Sequence[float]) -> dict:
    """Compute return ratio and all sampled unity and odd-180° crossings.

    tv = -Va/Vb in the voltage run; ip is source current in the current
    run, in amperes for the 1 A injection. Algebraically the ratio is
    (-tv*ip - 1 - ip)/((tv+2)*(1+ip)-ip). The equivalent Tian form is
    (tv*ti-1)/(tv+ti+2), ti=-ip/(1+ip). Interpolate in log frequency,
    log magnitude and unwrapped phase. Crossing lists can be empty; absence
    is not a stability verdict. Phase starts on the principal branch and is
    unwrapped continuously; phase_margin_deg is the signed angular distance
    to the negative-real axis modulo one full turn.
    Odd-180 phase crossings retain their winding level. These measurements
    alone do not establish Nyquist stability. Singular and nonfinite inputs
    are rejected.
    """
    arrays = [list(map(float, x)) for x in (freq_hz, tv_re, tv_im, ip_re, ip_im)]
    n = len(arrays[0])
    if n < 2 or any(len(x) != n for x in arrays) or any(not math.isfinite(v) for x in arrays for v in x):
        raise ValueError('AC arrays must be finite, equally sized, and contain at least two samples')
    freq, vr, vi, ir, ii = arrays
    if any(f <= 0 for f in freq) or any(x >= y for x, y in zip(freq, freq[1:])):
        raise ValueError('frequencies must be positive and strictly increasing')
    gains = []
    for v_r, v_i, i_r, i_i in zip(vr, vi, ir, ii):
        tv, ip = complex(v_r, v_i), complex(i_r, i_i)
        den = (tv + 2) * (1 + ip) - ip
        if abs(den) <= 1e-14 * max(1, abs((tv + 2) * (1 + ip)), abs(ip)):
            raise ValueError('singular or ill-conditioned dual-injection return ratio')
        gain = (-tv * ip - 1 - ip) / den
        if not (math.isfinite(gain.real) and math.isfinite(gain.imag)) or abs(gain) == 0:
            raise ValueError('zero or nonfinite return ratio prevents phase analysis')
        gains.append(gain)
    maglog = [math.log(abs(g)) for g in gains]
    phase = []
    for gain in gains:
        p = math.degrees(math.atan2(gain.imag, gain.real))
        if phase:
            p += 360 * round((phase[-1] - p) / 360)
        phase.append(p)
    unity = []
    for i, t, f, direction in _crossings(freq, maglog, 0):
        p = phase[i] + t * (phase[i + 1] - phase[i])
        # Signed angular margin to the negative-real axis, modulo one turn.
        # The separately reported phase retains the full unwrapped branch.
        margin = p % 360 - 180
        unity.append({'frequency_hz': f, 'phase_deg': p,
                      'phase_margin_deg': 180 if margin == -180 else margin,
                      'direction': direction})
    phase_cross = []
    lo, hi = min(phase), max(phase)
    for k in range(math.ceil((lo - 180) / 360), math.floor((hi - 180) / 360) + 1):
        level = 180 + 360 * k
        for i, t, f, direction in _crossings(freq, phase, level):
            lm = maglog[i] + t * (maglog[i + 1] - maglog[i])
            phase_cross.append({'frequency_hz': f, 'phase_deg': level, 'gain_margin_db': -20 * lm / math.log(10), 'direction': direction})
    phase_cross.sort(key=lambda x: x['frequency_hz'])
    return {'frequency_hz': freq, 'gain_re': [g.real for g in gains], 'gain_im': [g.imag for g in gains], 'unity_crossings': unity, 'phase_crossings': phase_cross}
