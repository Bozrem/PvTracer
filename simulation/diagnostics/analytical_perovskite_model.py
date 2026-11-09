import cmath
import math

def loop_gain(
    freq_hz: float,
    vcmd: float,
    cj: float,
    r_source: float = 30.0,
    rint: float = 100e3,
    cint: float = 47e-9,
    rz: float = 3300.0,
    cdiff: float = 100e-12,
) -> complex:
    s = 2j * math.pi * freq_hz

    # 1. Cell dynamic impedance
    iph = 0.003
    n = 1.757
    vt = 0.02569
    rsh = 100e3
    rs = 0.5
    if vcmd > 0.9:
        # MPP: Vcmd=1.054V, Icell ~ 2.7 mA -> Idiode ~ 0.3 mA
        i_diode = 0.0003
        r_diode = n * vt / i_diode # ~150 Ohm
        r_dyn = (r_diode * rsh) / (r_diode + rsh)
        gm_mos = 0.015 # ~15 mA/V at 0.3 mA
    else:
        # Low bias: 0.4V, Idiode ~ 0
        r_dyn = rsh # 100 kOhm
        gm_mos = 0.050 # ~50 mA/V at 3.0 mA

    z_cell = rs + r_dyn / (1.0 + s * r_dyn * cj)

    # 2. Degenerated MOSFET Gm
    r_sw = 1.2
    gm_eff = gm_mos / (1.0 + gm_mos * (r_source + r_sw))

    # 3. Difference amplifier H_DIFF
    k_diff = 698.0 / 499.0
    tau_diff = 698e3 * cdiff
    h_diff = k_diff / (1.0 + s * tau_diff)

    # 4. Error amplifier H_EA with OPA333 finite GBW
    z_fb = rz + 1.0 / (s * cint) if abs(s) > 0 else 1e12
    h_ea_ideal = z_fb / rint
    gbw = 2 * math.pi * 350e3
    beta = rint / (rint + z_fb)
    h_ea = h_ea_ideal / (1.0 + s * (1.0 / (gbw * beta)))

    # Total loop gain T(s)
    T = gm_eff * z_cell * h_diff * h_ea
    return T

def analyze_loop_analytical(vcmd, cj, **kwargs):
    # Search for crossover frequency fc where |T(fc)| = 1.0
    freqs = [10.0 * (10.0 ** (i / 100.0)) for i in range(500)] # 10 Hz to 1 MHz
    mags = [abs(loop_gain(f, vcmd, cj, **kwargs)) for f in freqs]
    
    # Find 0 dB crossings
    fc = None
    pm = None
    for i in range(len(freqs) - 1):
        if (mags[i] >= 1.0 and mags[i+1] < 1.0) or (mags[i] <= 1.0 and mags[i+1] > 1.0):
            # linear log interp
            f1, f2 = freqs[i], freqs[i+1]
            m1, m2 = mags[i], mags[i+1]
            log_f = math.log10(f1) + (0.0 - math.log10(m1)) / (math.log10(m2) - math.log10(m1)) * (math.log10(f2) - math.log10(f1))
            fc = 10.0 ** log_f
            t_cross = loop_gain(fc, vcmd, cj, **kwargs)
            phase_rad = cmath.phase(t_cross)
            phase_deg = math.degrees(phase_rad)
            # Loop gain convention: T(s) phase margin = 180 + phase
            # If T is defined with negative feedback: loop phase is -180 + PM
            # phase_rad is in [-pi, pi]
            pm = 180.0 + phase_deg
            if pm > 180.0:
                pm -= 360.0
            break

    return fc, pm

if __name__ == "__main__":
    print("Testing Baseline Perovskite analytical model against SPICE:")
    spice_ref = {
        (1.054, 1e-9): (649.0, 105.6),
        (1.054, 100e-9): (639.4, 97.1),
        (1.054, 1e-6): (429.8, 56.9),
        (1.054, 10e-6): (154.7, 20.5),
        (0.400, 1e-9): (4891.3, 16.3),
        (0.400, 100e-9): (1798.2, 23.3),
        (0.400, 1e-6): (513.0, 14.6),
        (0.400, 10e-6): (157.5, 5.3),
    }
    for (vcmd, cj), (sp_fc, sp_pm) in spice_ref.items():
        fc, pm = analyze_loop_analytical(vcmd, cj)
        fc_s = f"{fc:6.1f}" if fc else "  None"
        pm_s = f"{pm:5.1f}" if pm else " None"
        print(f"  Vcmd={vcmd:5.3f}V, Cj={cj*1e9:7.0f}n: SPICE (fc={sp_fc:6.1f}, PM={sp_pm:5.1f}) vs Model (fc={fc_s}, PM={pm_s})")
