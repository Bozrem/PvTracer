import subprocess
import tempfile
import re
import math
from pathlib import Path

ROOT = Path("/Users/remybozung/PerovSat/PvTracer")
NGSPICE = "/opt/homebrew/bin/ngspice"

def run_seeded_ac_vbias(
    rint=100e3,
    cint=47e-9,
    rz=3300.0,
    r_source=30.0,
    c_plus=47e-9,
    rz_plus=3300.0,
    ref_node="VBIAS",
    vcmd=1.054,
    cj=1e-6,
    stop_s=0.08,
):
    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        
        rz_val = f"{rz:g}" if rz > 0 else "1e-12"
        rzp_val = f"{rz_plus:g}" if rz_plus > 0 else "1e-12"
        vset = 0.250 + (698.0 / 499.0) * vcmd
        
        tran_deck = f"""* Operating Point Capture
.include "{ROOT}/simulation/models/OPAx333.LIB"
.include "{ROOT}/simulation/models/dmn2024.lib"
.include "{ROOT}/simulation/subcircuits/harness.cir"

.subckt PVTRACER_CHANNEL FORCE_P VCOMP SENSE_P SENSE_N VSET SWEEP_EN 3V3 VBIAS VMEAS SERVO_OUT GATE_INJ GATE SOURCE DRAIN
+ PARAMS: RSHUNT=3.01 RDIFF_IN=499k RFB=698k RFB_PAR=1e15 CDIFF=100p RMEAS_IN={rint:g} RINT={rint:g} CINT={cint:g} RGATE=100 RGS=100k RSW_PD=100k VAC_INJ=0 R_SOURCE={r_source:g} C_PLUS={c_plus:g} RZ={rz_val} RZ_PLUS={rzp_val} SW_RON=1 SW_ROFF=100MEG

S_NC SOURCE VCOMP SWEEP_EN 0 SW_NC
S_NO SOURCE 0 SWEEP_EN 0 SW_NO
.model SW_NC VSWITCH (VON=0.8 VOFF=1.4 RON=1 ROFF=100MEG)
.model SW_NO VSWITCH (VON=1.4 VOFF=0.8 RON=1 ROFF=100MEG)
R109 SWEEP_EN 0 100k

R100_FORCE FORCE_P DRAIN {{RSHUNT}}
V_AM DRAIN DRAIN_MOS DC 0
X_Q100 DRAIN_MOS GATE SOURCE_INT DMN2024
R_SOURCE SOURCE_INT SOURCE {{R_SOURCE}}
R107 GATE_INJ GATE 100
R108 GATE SOURCE 100k

R101 SENSE_P DIFF_P 499k
R102 VBIAS DIFF_P 698k
R210 VBIAS DIFF_P 1e15
C104 VBIAS DIFF_P 100p
R103 SENSE_N DIFF_N 499k
R104 VMEAS DIFF_N 698k
R211 VMEAS DIFF_N 1e15
C105 VMEAS DIFF_N 100p
X_U100A DIFF_P DIFF_N 3V3 0 VMEAS OPAx333

R105 VMEAS CV_PLUS {{RMEAS_IN}}
R106 VSET CV_MINUS {{RINT}}
R_Z SERVO_OUT SERVO_FB {{RZ}}
C100 SERVO_FB CV_MINUS {{CINT}}
R_Z_PLUS CV_PLUS CV_PLUS_FB {{RZ_PLUS}}
C_PLUS CV_PLUS_FB {ref_node} {{C_PLUS}}
X_U100B CV_PLUS CV_MINUS 3V3 0 SERVO_OUT OPAx333
V_TEST SERVO_OUT GATE_INJ DC 0 AC 0
.ends PVTRACER_CHANNEL

.options method=gear reltol=1e-3
.temp 25

V_3V3 3V3 0 DC 3.3
V_BIAS VBIAS 0 DC 0.250
V_COMP VCOMP 0 DC 0.250
V_SWEEP_EN SWEEP_EN 0 DC 0
V_SET VSET 0 DC {vset:.7f}

I_PH CM CP_INT DC 0.003
C_CELL CP_INT CM {cj}
R_SH CP_INT CM 100k
R_S CP CP_INT 0.5
D_CELL CP_INT CM D_PEROV
.model D_PEROV D (IS=1e-14 N=1.757)

X_HARNESS FORCE_P VCOMP SENSE_P SENSE_N CP CM CP CM HARNESS_KELVIN
+ R_FORCE_LEAD=0.25 R_CONN=0.025 L_LEAD=50n C_LEAD=25p
+ R_SENSE_LEAD=0.25 R_SENSE_CONN=0.025

X_CHANNEL FORCE_P VCOMP SENSE_P SENSE_N VSET SWEEP_EN 3V3 VBIAS VMEAS SERVO_OUT GATE_INJ GATE SOURCE DRAIN PVTRACER_CHANNEL

.control
set noaskquit
tran 10u {stop_s} uic
set filetype=ascii
write state.raw
quit
.endc
.end
"""
        (td_path / "tran.cir").write_text(tran_deck)
        p = subprocess.run([NGSPICE, "-n", "-D", "ngbehavior=psa", "-b", "tran.cir"],
                           cwd=td_path, capture_output=True, text=True)
        if p.returncode != 0 or not (td_path / "state.raw").is_file():
            print("Transient capture failed:", p.stderr[:300])
            return None

        raw = (td_path / "state.raw").read_text().splitlines()
        i_var = raw.index("Variables:")
        i_val = raw.index("Values:")
        names = [l.split()[1] for l in raw[i_var+1:i_val]]
        nvar = len(names)
        vals = raw[i_val+1:]
        starts = [k for k, line in enumerate(vals) if line and not line.startswith("\t")]
        last = vals[starts[-1] : starts[-1] + nvar]
        voltages = [float(line.split()[-1]) for line in last]
        node_dict = {re.fullmatch(r"v\((.*)\)", n, re.I).group(1): x
                     for n, x in zip(names, voltages) if re.fullmatch(r"v\((.*)\)", n, re.I)}

        skip_nodes = {"vset", "vcomp", "3v3", "vbias", "sweep_en", "time"}
        nodeset_lines = [
            f".nodeset v({n})={x:.12g}"
            for n, x in node_dict.items()
            if n.lower() not in skip_nodes and not n.endswith("#branch") and "#" not in n and not n.startswith("@")
        ]
        nodeset_str = "\n".join(nodeset_lines)
        
        vcell_settled = node_dict.get("cp", 0.0) - node_dict.get("cm", 0.0)
        
        # Now run AC deck with AC 1.0 on VBIAS
        ac_deck = tran_deck.replace(
            "V_BIAS VBIAS 0 DC 0.250",
            "V_BIAS VBIAS 0 DC 0.250 AC 1.0"
        )
        ctrl_ac = f"""
.control
set noaskquit
set numdgt=15
set wr_singlescale
{nodeset_str}
op
ac dec 20 10 100k
let vcell_mag = abs(v(CP) - v(CM))
let vcell_db = 20 * log10(vcell_mag)
wrdata vbias_ac.dat vcell_mag vcell_db
quit
.endc
"""
        ac_deck = re.sub(r"\.control.*?\.\s*endc", ctrl_ac, ac_deck, flags=re.DOTALL)
        (td_path / "ac.cir").write_text(ac_deck)
        
        p_ac = subprocess.run([NGSPICE, "-n", "-D", "ngbehavior=psa", "-b", "ac.cir"],
                              cwd=td_path, capture_output=True, text=True)
        if p_ac.returncode != 0 or not (td_path / "vbias_ac.dat").is_file():
            print("AC simulation failed:", p_ac.stderr[:300])
            return None

        lines = (td_path / "vbias_ac.dat").read_text().splitlines()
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

        return {
            "vcell_settled": vcell_settled,
            "freqs": freqs,
            "mags": mags,
            "dbs": dbs,
            "max_db": max(dbs) if dbs else -999,
            "max_mag": max(mags) if mags else 0,
        }

if __name__ == "__main__":
    print("Running Seeded AC VBIAS Ripple on Baseline (ref_node=VBIAS):")
    res = run_seeded_ac_vbias(ref_node="VBIAS")
    if res:
        print(f"  Vcell Settled: {res['vcell_settled']:.4f} V")
        print(f"  Peak Gain: {res['max_db']:+.2f} dB (mag = {res['max_mag']:.3f} V/V)")
        print(f"  At 20 mVpp injected, peak cell ripple = {res['max_mag']*20:.2f} mVpp")
        for target_f in [10, 50, 100, 200, 485, 1000, 2000, 5000, 10000, 50000, 100000]:
            idx = min(range(len(res['freqs'])), key=lambda i: abs(res['freqs'][i] - target_f))
            print(f"    f={res['freqs'][idx]:7.1f} Hz: Gain={res['dbs'][idx]:+6.2f} dB, 20mVpp -> {res['mags'][idx]*20:6.2f} mVpp")
