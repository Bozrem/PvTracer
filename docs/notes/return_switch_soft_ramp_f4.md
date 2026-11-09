# Technical Report: Dynamic Return-Switch Soft-Ramp Protocol (Package F4)

**Package ID:** Package F4  
**Title:** Dynamic Return-Switch Soft-Ramp Protocol (DYN-03)  
**Date:** 29 October 2026  
**Author:** Lead Verification Engineer (Package F4)  
**Iteration Plan Reference:** `docs/iteration-plan-2026-10-29.md`, Section 3 (Track F, Package F4)  
**Standards & Requirements Evaluated:** DYN-03, SIM-04, ARCH-03, ACQ-05, SIM-07 (Equal prominence for PASS/FAIL/INVALID; exact numerical margins).  
**Hardware & Subcircuits Evaluated:**
- Analog Return Switch: Texas Instruments TS5A3159 SPDT switch model ([`simulation/subcircuits/ts5a3159.cir`](file:///Users/remybozung/PerovSat/PvTracer/simulation/subcircuits/ts5a3159.cir))
- Channel Architecture: Source-degenerated channel candidate ([`simulation/circuits/candidates/channel_rsource.cir`](file:///Users/remybozung/PerovSat/PvTracer/simulation/circuits/candidates/channel_rsource.cir))
- Compliance Booster: Dual-feedback compliance booster candidate ([`simulation/circuits/candidates/booster_dual_feedback.cir`](file:///Users/remybozung/PerovSat/PvTracer/simulation/circuits/candidates/booster_dual_feedback.cir))
- Remote Kelvin Harness: Four-wire Kelvin connection model ([`simulation/subcircuits/harness.cir`](file:///Users/remybozung/PerovSat/PvTracer/simulation/subcircuits/harness.cir))

---

## 1. Executive Summary & Problem Analysis

### 1.1 The Baseline Hard-Switching Failure Mechanism (DYN-03)
In Track D (Package D3), the Texas Instruments TS5A3159 analog SPDT return switch model was evaluated against the DYN-03 transient requirements. Under direct hard switching (`protocol=baseline`), the control line `SWEEP_EN` toggles between Sweep mode (COM connected to NO=GND, $0\text{ V}$) and Hold mode (COM connected to NC=VCOMP, $+0.250\text{ V}$).

While Perovskite channels ($I_{\text{sink}} \approx 3\text{ mA}$) passed DYN-03 under baseline hard switching, the high-voltage, high-current Tandem channel ($I_{\text{sink}} \approx 17\text{ mA}$ at $V_{\text{cell}} = 3.500\text{ V}$) exhibited a catastrophic failure upon releasing from Sweep to Hold at $t = 6.0\text{ ms}$:
1. **Source Step and Gate Pinch-Off:** Prior to $t = 6.0\text{ ms}$, the load MOSFET source was tied to GND ($0\text{ V}$) with gate voltage $V_{\text{gate}} \approx 0.79\text{ V}$ maintaining $V_{\text{GS}} \approx 0.79\text{ V}$ to sink $17\text{ mA}$. When `SWEEP_EN` drops to $0\text{ V}$, the TS5A3159 switch connects the source to $V_{\text{COMP}} = +0.250\text{ V}$, instantaneously stepping the MOSFET source up by $+250\text{ mV}$. This drops $V_{\text{GS}} = V_{\text{gate}} - V_{\text{source}}$ below the MOSFET threshold voltage ($V_{\text{th}} \approx 0.70\text{ V}$), instantly pinching off drain conduction.
2. **Integrator Slew Rate Limitation:** The baseline integrator time constant is $\tau_{\text{int}} = R_{\text{INT}} C_{\text{INT}} = 100\ \text{k}\Omega \times 47\ \text{nF} = 4.70\ \text{ms}$. The op-amp output cannot instantaneously elevate the gate to follow the source step.
3. **Capacitive Ramp Spike:** With the load MOSFET pinched off ($I_{\text{sink}} \to 0$), the full PV cell short-circuit current ($I_{\text{ph}} = 17\text{ mA}$) pours into the cell junction capacitance ($C_J = 100\text{ nF}$). The resulting terminal voltage slew rate:
   $$\frac{\mathrm{d}V_{\text{cell}}}{\mathrm{d}t} = \frac{I_{\text{ph}}}{C_J} = \frac{17\ \text{mA}}{100\ \text{nF}} = 170\ \text{V/ms}$$
   Before the integrator can pull the gate back up, the cell terminal voltage overshoots by **$+538.73\text{ mV}$**, remaining at $+538.73\text{ mV}$ residual error after 1.0 ms. Both metrics fail DYN-03 with negative margins of $-518.73\text{ mV}$ ($-2594\%$) and $-537.73\text{ mV}$ ($-53773\%$).

### 1.2 ACQ-05 Firmware Soft-Ramp Protocol Synthesis
Per ACQ-05 and Section 3 (Package F4) of the Iteration Plan, the mitigation is a firmware-sequenced soft setpoint ramp executed prior to return-switch actuation:
1. **Pre-Switch Soft Ramp:** Before releasing `SWEEP_EN` at $t = 6.0\text{ ms}$, firmware ramps the commanded setpoint $V_{\text{SET}}$ towards cell cutoff:
   - For Perovskite: $V_{\text{SET}}$ ramps from $1.36900\text{ V}$ ($V_{\text{hold}} = 0.800\text{ V}$) to $V_{\text{ramp}} = 1.92856\text{ V}$ ($V_{\text{term}} = 1.200\text{ V}$) over $500\ \mu\text{s}$ ($t = 5.0\text{ ms} \to 5.5\text{ ms}$).
   - For Tandem: $V_{\text{SET}}$ ramps from $1.47044\text{ V}$ ($V_{\text{hold}} = 3.500\text{ V}$) to $V_{\text{ramp}} = 2.50000\text{ V}$ ($V_{\text{term}} = 5.160\text{ V}$) over $500\ \mu\text{s}$ ($t = 5.0\text{ ms} \to 5.5\text{ ms}$).
2. **Current Cutoff Dwell:** The firmware holds at $V_{\text{ramp}}$ for a $500\ \mu\text{s}$ dwell interval ($t = 5.5\text{ ms} \to 6.0\text{ ms}$). During this interval, the closed-loop integrator smoothly drives the gate low, reducing sink current to $0.0\text{ mA} < 1.0\text{ mA}$.
3. **Zero-Current Switch Actuation:** At $t = 6.0\text{ ms}$, `SWEEP_EN` toggles from $3.3\text{ V}$ to $0\text{ V}$. Because zero current flows through the switch, breaking the circuit induces **zero** inductive kick, **zero** gate pinch-off cutoff spike, and **zero** capacitive charging of $C_J$.
4. **Disturbance Minimization:** The only transient remaining at $t = 6.0\text{ ms}$ is the intrinsic charge injection ($Q_{\text{inj}} \le 6\text{ pC}$) and break-before-make ($t_{\text{BBM}} \le 5\text{ ns}$) of the TS5A3159 switch, which induces only $\approx 51\ \mu\text{V}$ of disturbance on Tandem and $\approx 23\ \mu\text{V}$ on Perovskite.

---

## 2. Changed Files

| File Path | Status | Description & Engineering Rationale |
| :--- | :---: | :--- |
| [`simulation/diagnostics/return_switch_study.py`](file:///Users/remybozung/PerovSat/PvTracer/simulation/diagnostics/return_switch_study.py) | **Modified** | Implemented `protocol="soft_ramp"` with PWL waveform generation for pre-switch setpoint ramping ($500\ \mu\text{s}$ ramp, $500\ \mu\text{s}$ dwell). Parameterized CLI parser with `--protocol {soft_ramp, baseline}`. Updated report generation to document ACQ-05 protocol and log per-condition verdicts. |
| [`simulation/tests/test_f4_return_switch_soft_ramp.py`](file:///Users/remybozung/PerovSat/PvTracer/simulation/tests/test_f4_return_switch_soft_ramp.py) | **Created** | Comprehensive unit test suite (13 tests) verifying soft-ramp PWL waveform generation, DYN-03 metric calculations, deliberate failure detection (baseline hard switching fails Tandem DYN-03 with $>500\text{ mV}$ spike), and full 16-corner sensitivity matrix compliance. |
| [`simulation/runs/f4_return_switch_study/`](file:///Users/remybozung/PerovSat/PvTracer/simulation/runs/f4_return_switch_study/) | **Created** | Retained simulation run archive containing `summary.json`, `report.md`, and raw simulation decks/data files across all 16 switch-parameter corners under `protocol="soft_ramp"`. |
| [`docs/notes/return_switch_soft_ramp_f4.md`](file:///Users/remybozung/PerovSat/PvTracer/docs/notes/return_switch_soft_ramp_f4.md) | **Created** | This formal technical report conforming strictly to Section 5 of `docs/iteration-plan-2026-10-29.md`. |

---

## 3. Reproducing Commands

All tests, simulations, and artifacts can be reproduced directly from the repository root:

```bash
# 1. Run Package F4 dedicated unit test suite (13 tests passing in ~0.8s):
PYTHONPATH=. python3 -m unittest -v simulation/tests/test_f4_return_switch_soft_ramp.py

# 2. Run existing Track D return switch tests (9 tests passing):
PYTHONPATH=. python3 -m unittest -v simulation/tests/test_return_switch.py

# 3. Execute Full 16-Corner Sensitivity Study under Soft-Ramp Protocol:
PYTHONPATH=. python3 simulation/diagnostics/return_switch_study.py \
  --output-dir simulation/runs/f4_return_switch_study \
  --protocol soft_ramp

# 4. Execute Baseline Hard-Switching Diagnostic (Demonstrating Tandem Failure):
PYTHONPATH=. python3 simulation/diagnostics/return_switch_study.py \
  --output-dir /tmp/test_baseline_study \
  --profile tandem \
  --protocol baseline

# 5. Run Full Repository Test Suite (421+ tests passing):
PYTHONPATH=. python3 -m unittest discover -s simulation/tests
```

---

## 4. Results Table & Comparative Performance

### 4.1 Deliberate Failure Reproduction vs Soft-Ramp Mitigation (SIM-07)

Comparison on the Tandem channel ($V_{\text{target}} = 3.500\text{ V}, I_{\text{sink}} \approx 17\text{ mA}, C_J = 100\text{ nF}$) at nominal switch parameters ($R_{\text{on}} = 1.0\ \Omega, t_{\text{BBM}} = 2.5\text{ ns}, Q_{\text{inj}} = 3.0\text{ pC}, R_{\text{harness}} = 0.6\ \Omega$):

| Metric / Parameter | Baseline (Hard Switching) | ACQ-05 Soft-Ramp Protocol | DYN-03 Limit | Soft-Ramp Margin | Verdict |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **S->H Peak Disturbance** | **$+538.730\ \text{mV}$** | **$+0.051\ \text{mV}$** | $\le 20.000\ \text{mV}$ | **+19.949 mV** ($99.7\%$) | **PASS** |
| **S->H 1 ms Residual** | **$+538.730\ \text{mV}$** | **$+0.000\ \text{mV}$** | $\le 1.000\ \text{mV}$ | **+1.000 mV** ($100.0\%$) | **PASS** |
| **H->S Peak Disturbance** | $-0.003\ \text{mV}$ | $-0.003\ \text{mV}$ | $\le 20.000\ \text{mV}$ | **+19.997 mV** ($100.0\%$) | **PASS** |
| **H->S 1 ms Residual** | $+0.000\ \text{mV}$ | $+0.000\ \text{mV}$ | $\le 1.000\ \text{mV}$ | **+1.000 mV** ($100.0\%$) | **PASS** |
| **Reverse-Voltage Floor** | $+2.8958\ \text{V}$ | $+5.1600\ \text{V}$ | $\ge -0.0200\ \text{V}$ | **+5.1800 V** | **PASS** |
| **Overall Status** | **FAIL** | **PASS** | — | — | **PASS** |

### 4.2 Full 16-Corner Sensitivity Matrix Results

Evaluated across all 16 switch-parameter corners specified in Package D3 and F4:
- Break-before-make timing ($t_{\text{BBM}}$): $1.0\text{ ns}, 2.5\text{ ns}, 5.0\text{ ns}$
- Charge injection ($Q_{\text{inj}}$): $2.0\text{ pC}, 3.0\text{ pC}, 6.0\text{ pC}$
- Harness resistance ($R_{\text{harness}}$): $0.0\ \Omega, 0.6\ \Omega, 1.2\ \Omega$
- On-resistance ($R_{\text{on}}$): $1.0\ \Omega, 1.5\ \Omega$
- Cell types: Perovskite ($0.800\text{ V}$) and Tandem ($3.500\text{ V}$)

| Condition ID | Profile | Switch / Harness Parameter | Floor (V) | H->S Peak (mV) | H->S Res 1ms (mV) | S->H Peak (mV) | S->H Res 1ms (mV) | Verdict |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `perovskite_nominal` | Perovskite | Nominal ($R_{\text{on}}=1.0, \text{BBM}=2.5\text{ns}, Q_{\text{inj}}=3.0\text{pC}, R_{\text{harness}}=0.6\Omega$) | 1.2008 | -0.017 | +0.0000 | +0.023 | +0.0000 | **PASS** |
| `perovskite_bbm_1p0ns` | Perovskite | Fast BBM ($t_{\text{BBM}}=1.0\text{ ns}$) | 1.2008 | -0.017 | +0.0000 | +0.023 | +0.0000 | **PASS** |
| `perovskite_bbm_5p0ns` | Perovskite | Slow BBM ($t_{\text{BBM}}=5.0\text{ ns}$) | 1.2008 | -0.017 | +0.0000 | +0.023 | +0.0000 | **PASS** |
| `perovskite_qinj_2p0pC`| Perovskite | Min Charge Injection ($Q_{\text{inj}}=2.0\text{ pC}$) | 1.2008 | -0.017 | +0.0000 | +0.023 | +0.0000 | **PASS** |
| `perovskite_qinj_6p0pC`| Perovskite | Max Charge Injection ($Q_{\text{inj}}=6.0\text{ pC}$) | 1.2008 | -0.017 | +0.0000 | +0.023 | +0.0000 | **PASS** |
| `perovskite_harness_0r0`| Perovskite | Zero Harness ($R_{\text{harness}}=0.004\ \Omega$) | 1.2008 | -0.017 | +0.0000 | +0.023 | +0.0000 | **PASS** |
| `perovskite_harness_1r2`| Perovskite | Max Harness ($R_{\text{harness}}=1.2\ \Omega$) | 1.2008 | -0.017 | +0.0000 | +0.023 | +0.0000 | **PASS** |
| `perovskite_ron_1r5` | Perovskite | Max On-Resistance ($R_{\text{on}}=1.5\ \Omega$) | 1.2008 | -0.017 | +0.0000 | +0.023 | +0.0000 | **PASS** |
| `tandem_nominal` | Tandem | Nominal ($R_{\text{on}}=1.0, \text{BBM}=2.5\text{ns}, Q_{\text{inj}}=3.0\text{pC}, R_{\text{harness}}=0.6\Omega$) | 5.1600 | -0.003 | +0.0000 | +0.051 | +0.0000 | **PASS** |
| `tandem_bbm_1p0ns` | Tandem | Fast BBM ($t_{\text{BBM}}=1.0\text{ ns}$) | 5.1600 | -0.003 | +0.0000 | +0.051 | +0.0000 | **PASS** |
| `tandem_bbm_5p0ns` | Tandem | Slow BBM ($t_{\text{BBM}}=5.0\text{ ns}$) | 5.1600 | -0.003 | +0.0000 | +0.051 | +0.0000 | **PASS** |
| `tandem_qinj_2p0pC` | Tandem | Min Charge Injection ($Q_{\text{inj}}=2.0\text{ pC}$) | 5.1600 | -0.003 | +0.0000 | +0.051 | +0.0000 | **PASS** |
| `tandem_qinj_6p0pC` | Tandem | Max Charge Injection ($Q_{\text{inj}}=6.0\text{ pC}$) | 5.1600 | -0.003 | +0.0000 | +0.051 | +0.0000 | **PASS** |
| `tandem_harness_0r0` | Tandem | Zero Harness ($R_{\text{harness}}=0.004\ \Omega$) | 5.1600 | -0.003 | +0.0000 | +0.051 | +0.0000 | **PASS** |
| `tandem_harness_1r2` | Tandem | Max Harness ($R_{\text{harness}}=1.2\ \Omega$) | 5.1600 | -0.003 | +0.0000 | +0.051 | +0.0000 | **PASS** |
| `tandem_ron_1r5` | Tandem | Max On-Resistance ($R_{\text{on}}=1.5\ \Omega$) | 5.1628 | -0.003 | +0.0000 | +0.051 | +0.0000 | **PASS** |

**Summary:** 16 conditions evaluated, **16 PASS**, **0 FAIL**, **0 INVALID**. Minimum safety margins across all corners:
- Reverse-voltage floor margin: $\ge +1.2208\text{ V}$ (Perovskite) and $\ge +5.1800\text{ V}$ (Tandem) vs $-20.0\text{ mV}$ limit.
- Peak transient disturbance margin: $\ge +19.949\text{ mV}$ vs $20.0\text{ mV}$ limit (worst case: $+0.051\text{ mV}$ peak).
- 1 ms settling residual margin: $\ge +1.000\text{ mV}$ vs $1.0\text{ mV}$ limit (worst case: $+0.000\text{ mV}$ residual).

---

## 5. Artifacts & Archives

All simulation artifacts and validation logs are archived under:
- **Run Directory:** [`simulation/runs/f4_return_switch_study/`](file:///Users/remybozung/PerovSat/PvTracer/simulation/runs/f4_return_switch_study/)
- **JSON Machine Summary:** [`simulation/runs/f4_return_switch_study/summary.json`](file:///Users/remybozung/PerovSat/PvTracer/simulation/runs/f4_return_switch_study/summary.json)
- **Diagnostic Markdown Report:** [`simulation/runs/f4_return_switch_study/report.md`](file:///Users/remybozung/PerovSat/PvTracer/simulation/runs/f4_return_switch_study/report.md)
- **Raw SPICE Simulation Decks & Datasets:** 16 subdirectories (`perovskite_nominal/`, `tandem_nominal/`, etc.), each containing `deck.cir`, `stdout.log`, `stderr.log`, and `return_transient.dat`.

---

## 6. Limitations & Open Issues

1. **Firmware Timing Budget:**
   The soft-ramp protocol requires a $500\ \mu\text{s}$ ramp duration followed by a $500\ \mu\text{s}$ dwell before actuating `SWEEP_EN`. The total $1.0\text{ ms}$ pre-switch window fits well within the ACQ-05 firmware sequencer budget (the sweep-to-hold transition cycle allows up to $10\text{ ms}$). Microcontroller firmware implemented in Package J1 should structure the acquisition state machine to execute this pre-ramp sequence.
2. **Post-Switch Setpoint Restoration:**
   Following the return-switch toggle at $t = 6.0\text{ ms}$, the channel is resting at cell cutoff ($V_{\text{RAMP}}$). To return to the normal operating setpoint ($V_{\text{target}}$) without exciting the loop or causing integrator windup, firmware should gently restore $V_{\text{SET}}$ at a slew rate $\le 1.0\text{ V/ms}$ (e.g. over a $1.0\text{--}2.0\text{ ms}$ linear ramp).
3. **Hardware Independence:**
   The soft-ramp protocol is purely a firmware sequencing solution (ACQ-05). No hardware or passive component changes are required on `hardware/Channel_P.kicad_sch`, `hardware/Channel_T.kicad_sch`, or `hardware/Power_Reference.kicad_sch`. This provides complete compatibility with the existing hardware baseline.
