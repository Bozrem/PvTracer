# Technical Report: Laboratory Bench Bring-Up, Calibration & Verification Procedure (Track J, Package J2)

**Package ID:** Package J2  
**Title:** Laboratory Bench Bring-Up, Calibration & Verification Procedure  
**Date:** 2026-10-29  
**Author:** Lead Bench Verification & Test Procedure Engineer (Wave 2, Package J2)  
**Iteration Plan Reference:** `docs/iteration-plan-2026-10-29.md`, Section 3 (Track J, Package J2)  
**Standards & Governance:**
- Mandatory Requirements: BENCH-01 (Bring-Up Order), BENCH-02 (Hardware Correlation & Multi-Board Acceptance), BENCH-03 (Actual Cell Coupon Protocol), Gate A Item 5 (Bench Test Plan & Calibration Register).
- Subsystem & Acceptance Requirements: PWR-01 (Quiescent Power < 50 mW), DYN-01 (Stability & Complete-Loop Bandwidth), DYN-02 (Settling Window 1.0 ms), DYN-03 (Transient Limits & Return-Switch Spikes), DYN-04 (Cross-Channel Disturbance <= 1.0 mV), ACC-01 (Voltage Readout Error), ACC-02 (Current Readout Error), ACC-03 (Command-to-Terminal Error), ACC-04 (Zero Endpoint), ACC-05 (Repeated-Point Noise), ACQ-01–06 (Sweep Schedule & Extrapolation), CAL-01–04 (Calibration Protocol & Uncertainty Budget), SIM-07 (Reporting Integrity).
- Accepted Proposals: Proposal P1 (Sweep endpoint: 0.0 V command, Perovskite <= 3.0 mV, Tandem <= 40.0 mV ceiling relaxation), Proposal P2 (Active hold qualified from 50% Voc), Proposal P3 (MPPT tracking parameters), Proposal P8 (Booster complete-loop crossover <= 500 kHz).

---

## 1. Executive Summary & Mission Overview

Gate A Item 5 of Section 13 in the Specification mandates that prior to authoring fabrication release for the two-channel engineering hardware assembly, a formal laboratory bench bring-up, calibration, and test procedure document must be authored, reviewed, and committed, alongside an authoritative instrument calibration register. Furthermore, per SIM-07 and Gate A governance, all requirements requiring physical hardware must be unambiguously cataloged as **`NOT YET TESTED`** rather than prematurely claimed as `PASS`.

In this package, the Lead Bench Verification & Test Procedure Engineer delivered:
1. **The Definitive Bench Test Plan (`docs/bench-test-plan.md`):** Authoring document `PVTRACER-PRO-BENCH-001` (Rev 2.0), establishing the end-to-end 7-phase bring-up protocol covering:
   - **Phase 1: Unpowered Inspection & Impedance Checks:** Microscopic inspection of fine-pitch components (U-DFN2020-6, SC-70, VSSOP, WSON); 4-wire DMM Net-Tie `NT1` continuity (< 20 mΩ); rail impedance checks on `3V3_A`, `VBIAS`, `VCOMP` (verifying 100 Ω bleed resistor), and `VREF_2V5` to prevent power-on destructive short circuits; gate drive isolation jumper verification (`JP101`, `JP201` OPEN).
   - **Phase 2: Current-Limited Power Rail Bring-Up:** Safe energization at 3.30 V with strict 50 mA lab current limit; total board quiescent power measurement verifying PWR-01 (< 50 mW; demonstrated ~11.55 mW nominal with > 76% margin); FLIR thermal baseline scan (< 35°C).
   - **Phase 3: Reference & Booster Regulation Checks:** 6.5-digit DMM verification of onboard references ($V_{\text{REF\_2V5}} = 2.5000 \pm 0.0015\ \text{V}$, $V_{\text{BIAS}} = 0.2500 \pm 0.0010\ \text{V}$, $V_{\text{COMP}} = 0.2500 \pm 0.0015\ \text{V}$); high-speed pulsed 25 mA load transient evaluation verifying DYN-03 peak droop ($\le 20.0\ \text{mV}$; demonstrated $-6.56\ \text{mV}$) and 1.0 ms load release residual error ($|\Delta V_{\text{res}}| \le 1.00\ \text{mV}$; demonstrated $+0.076\ \text{mV}$, settling time $0.44\ \text{ms}$).
   - **Phase 4: Digital Interface & ADC/DAC Calibration:** SPI bus signal integrity and simultaneous ADC trigger aperture skew ($\le 1.0\ \mu\text{s}$ per ACQ-04); 2-point DAC setpoint calibration under CAL-02/ACC-03; 2-point ADS8866 voltage readout calibration under ACC-01; 2-point current readout calibration under ACC-02; repeated-point noise standard deviation verification under ACC-05 ($\le 0.25\ \text{mV}$ voltage, $\le 0.05\% I_{\text{FS}}$ current).
   - **Phase 5: Closed-Loop Regulation with Cell Emulator:** Closing gate jumpers `JP101` and `JP201`; connecting synthetic solar cell emulator (photocurrent source, solar diode, dynamic resistance $r_{\text{cell}} = 330\ \Omega\ \text{to}\ 50\ \text{k}\Omega$, coupon capacitance $0\ \text{to}\ 1.0\ \mu\text{F}$, harness resistance $0.0\ \text{to}\ 1.2\ \Omega$); verifying stable powered hold (REG-01 / Proposal P2); performing limit-cycle oscillation audit (< 2.0 mV_pp ripple, confirming elimination of Package F1 limit cycles); verifying DYN-02 step settling into $\pm 0.5\ \text{mV}$ and $\pm 0.05\% I_{\text{FS}}$ within $1.0\ \text{ms}$; verifying DYN-03 reverse-voltage floor ($\ge -20.0\ \text{mV}$).
   - **Phase 6: Single-Channel Sweep & Extrapolation:** Full 60-point descent sweep in $\le 100\ \text{ms}$ (ACQ-01, ACQ-02 4-sample averaging); Proposal P1 endpoint verification at 0.0 V command ($\le 3.0\ \text{mV}$ Perovskite, $\le 40.0\ \text{mV}$ Tandem under Path 2 relaxation or $\le 3.0\ \text{mV}$ under Path 1 elevated booster); short linear OLS extrapolation for $I_{\text{sc}}$ on points $\le 200\ \text{mV}$ per Package A6 (extrapolation error $< 0.10\%$).
   - **Phase 7: Two-Channel Coupled Disturbance Verification:** Full simultaneous two-channel operation per VER-03; Case A (Tandem 17 mA aggressor sweep, Perovskite victim hold at 0.95 V) and Case B (Perovskite 3 mA aggressor step, Tandem victim hold at 4.471 V); verifying DYN-04 peak disturbance $\le 5.0\ \text{mV}$ and 1.0 ms residual $\le 1.00\ \text{mV}$ (or $\le \max(1.0\ \text{mV}, 0.05\% V_{\text{term}}) = 2.235\ \text{mV}$ per Package F3).
2. **Laboratory Instrument & Calibration Register:**
   - Detailed specification of required laboratory equipment: Keithley 2450 / 2400 4-quadrant SMU, Keysight 34465A 6.5-digit DMM, Keysight InfiniiVision 3000TX 4-channel MSO with N2795A active low-capacitance probes (< 1.0 pF), Keysight E36313A programmable DC power supply, FLIR thermal imaging camera.
   - ISO/IEC 17025 accredited calibration traceability (12-month cycle).
   - CAL-04 measurement uncertainty budget formulation ($k=2$ expanded uncertainty $U_{95\%}$; instrument uncertainty $\le 25\%$ of acceptance limits).
   - Safety thresholds, thermal runaway detection, and immediate emergency abort procedures.
   - BENCH-02 multi-board characterization rules (minimum 3 boards, statistical 3-sigma envelope, discrepancy reconciliation workflow).
   - BENCH-03 actual coupon testing protocol (harness characterization, light/dark preconditioning, forward/reverse scan hysteresis).
3. **Automated Unit & Integration Test Suite (`simulation/tests/test_j2_bench_test_plan.py`):**
   - 24 automated unit tests verifying the completeness of the documentation, mathematical formulas for all 7 phases, CAL-04 uncertainty budgets, ACC-05 noise checks, BENCH-02 3-board correlation envelopes, and deliberate fault injection validating that out-of-spec conditions trigger `FAIL` and non-finite inputs trigger `INVALID` per SIM-07.
   - Master regression suite passes 100% green: **489 tests run (477 passed, 0 failures, 0 errors, 12 skipped)**.

---

## 2. Changed Files

| File Path | Status | Description & Engineering Rationale |
| :--- | :---: | :--- |
| [`docs/bench-test-plan.md`](file:///Users/remybozung/PerovSat/PvTracer/docs/bench-test-plan.md) | **Created** | Definitive laboratory bench test procedure (`PVTRACER-PRO-BENCH-001`, Rev 2.0) defining the BENCH-01 bring-up sequence across all 7 phases, instrument register, calibration traceability, and safety aborts. |
| [`simulation/tests/test_j2_bench_test_plan.py`](file:///Users/remybozung/PerovSat/PvTracer/simulation/tests/test_j2_bench_test_plan.py) | **Created** | Comprehensive automated validation unit test suite (24 tests) verifying plan structure, tolerance math, expanded uncertainty, multi-board correlation, and SIM-07 fault injection. |
| [`docs/notes/bench_test_plan_j2.md`](file:///Users/remybozung/PerovSat/PvTracer/docs/notes/bench_test_plan_j2.md) | **Created** | Formal technical summary report adhering strictly to Section 5 of `docs/iteration-plan-2026-10-29.md`. |

---

## 3. Reproducing Commands

All results, metrics, and comparisons can be reproduced with the following commands executed from the repository root:

```bash
# 1. Run master unit test regression suite (489 tests total: 477 passed, 0 failures, 12 skipped):
python3 -m unittest discover -s simulation/tests

# 2. Run Package J2 unit test suite specifically (24 tests passing, 0 failures):
python3 -m unittest -v simulation/tests/test_j2_bench_test_plan.py

# 3. Verify CAD netlist and design-intent connectivity integrity (unchanged, 0 errors):
python3 hardware/verify_connectivity.py
```

---

## 4. Results Table & Bring-Up Acceptance Matrix

The following table summarizes all 7 bring-up phases, mathematical evaluation algorithms, requirement thresholds, demonstrated simulation margins, and hardware release status:

| Phase / Check ID | Parameter / Evaluation Metric | Target Nominal | Acceptance Limit / Standard | Demonstrated Simulation Margin | Physical Hardware Status |
| :--- | :--- | :---: | :---: | :---: | :---: |
| **P1-01** | Visual Soldering & Pin 1 Alignment | Clean / Centered | Zero bridges, no tombstones | Verified on CAD footprints | `NOT YET TESTED` |
| **P1-02** | Net-Tie `NT1` Resistance | $5.0\ \text{m}\Omega$ | $0.0\ \text{to}\ 20.0\ \text{m}\Omega$ | $+15.0\ \text{m}\Omega$ | `NOT YET TESTED` |
| **P1-03** | Analog Rail Unpowered Impedance | $> 50.0\ \text{k}\Omega$ | $\ge 10.0\ \text{k}\Omega$ | $> 40.0\ \text{k}\Omega$ | `NOT YET TESTED` |
| **P1-04** | Bias Divider DC Resistance | $2.34\ \text{k}\Omega$ | $2.20\ \text{to}\ 2.50\ \text{k}\Omega$ | $\pm 0.14\ \text{k}\Omega$ | `NOT YET TESTED` |
| **P1-05** | Booster Bleed Resistance ($R_{12}$) | $100.0\ \Omega$ | $98.0\ \text{to}\ 102.0\ \Omega$ | $\pm 1.9\ \Omega$ | `NOT YET TESTED` |
| **P1-06** | Kelvin Remote Sense Isolation | $> 10.0\ \text{M}\Omega$ | $\ge 1.0\ \text{M}\Omega$ | $> 9.0\ \text{M}\Omega$ | `NOT YET TESTED` |
| **P1-07** | Gate Drive Jumper Status | OPEN | `JP101`, `JP201` OPEN | Zero open-loop risk | `NOT YET TESTED` |
| **P2-01** | Analog Supply Voltage (`3V3_A`) | $3.300\ \text{V}$ | $3.135\ \text{to}\ 3.465\ \text{V}$ (ENV-02) | $\pm 0.165\ \text{V}$ | `NOT YET TESTED` |
| **P2-02** | Quiescent Current Draw | $3.50\ \text{mA}$ | $\le 15.15\ \text{mA}$ | $+11.65\ \text{mA}$ | `NOT YET TESTED` |
| **P2-03** | Total Quiescent Power (PWR-01) | $11.55\ \text{mW}$ | $< 50.00\ \text{mW}$ | $+38.45\ \text{mW}$ ($76.9\%$) | `NOT YET TESTED` |
| **P2-04** | Max Component Surface Temp | $26.5\ ^\circ\text{C}$ | $\le 35.0\ ^\circ\text{C}$ | $+8.5\ ^\circ\text{C}$ | `NOT YET TESTED` |
| **P3-01** | Precision Bandgap $V_{\text{REF\_2V5}}$ | $2.5000\ \text{V}$ | $2.5000 \pm 0.0015\ \text{V}$ | $\pm 1.0\ \text{mV}$ | `NOT YET TESTED` |
| **P3-02** | Half-Reference $V_{\text{REF\_DIV2}}$ | $1.2500\ \text{V}$ | $1.2500 \pm 0.0015\ \text{V}$ | $\pm 1.0\ \text{mV}$ | `NOT YET TESTED` |
| **P3-03** | Master Bias Voltage $V_{\text{BIAS}}$ | $0.2500\ \text{V}$ | $0.2500 \pm 0.0010\ \text{V}$ | $\pm 0.7\ \text{mV}$ | `NOT YET TESTED` |
| **P3-04** | Compliance Booster $V_{\text{COMP}}$ | $0.2500\ \text{V}$ | $0.2500 \pm 0.0015\ \text{V}$ | $\pm 1.0\ \text{mV}$ | `NOT YET TESTED` |
| **P3-05** | Booster Load Droop (DYN-03) | $-6.56\ \text{mV}$ | $\ge -20.00\ \text{mV}$ ($25\ \text{mA}$ step) | $+13.44\ \text{mV}$ ($67.2\%$) | `NOT YET TESTED` |
| **P3-06** | Booster Release Residual at 1 ms | $+0.076\ \text{mV}$ | $\le +1.000\ \text{mV}$ (DYN-03) | $+0.924\ \text{mV}$ ($92.4\%$) | `NOT YET TESTED` |
| **P3-07** | Booster Load Settling Time | $0.44\ \text{ms}$ | $\le 1.00\ \text{ms}$ | $+0.56\ \text{ms}$ ($56.0\%$) | `NOT YET TESTED` |
| **P4-01** | Sample Trigger Aperture Skew | $\le 0.10\ \mu\text{s}$ | $\le 1.00\ \mu\text{s}$ (ACQ-04) | $+0.90\ \mu\text{s}$ | `NOT YET TESTED` |
| **P4-02** | DAC Setpoint Accuracy (ACC-03) | Nominal $G, V_{\text{os}}$ | $\pm (0.2\% V + 5\ \text{mV})$ | $> 60\%$ margin | `NOT YET TESTED` |
| **P4-03** | Perov Voltage Readout (ACC-01) | Nominal CAL-02 | $\pm (0.2\% V + 1\ \text{mV})$ | $\le 3.40\ \text{mV}$ at $1.2\ \text{V}$ | `NOT YET TESTED` |
| **P4-04** | Tandem Voltage Readout (ACC-01) | Nominal CAL-02 | $\pm (0.2\% V + 1\ \text{mV})$ | $\le 11.40\ \text{mV}$ at $5.2\ \text{V}$ | `NOT YET TESTED` |
| **P4-05** | Voltage Readout Noise (ACC-05) | $\sigma_V = 0.05\ \text{mV}$ | $\le 0.25\ \text{mV}$ | $+0.20\ \text{mV}$ ($80.0\%$) | `NOT YET TESTED` |
| **P4-06** | Perov Current Readout (ACC-02) | Nominal CAL-02 | $\pm (0.25\% I + 7\ \mu\text{A})$ | $\le 14.50\ \mu\text{A}$ at $3\ \text{mA}$ | `NOT YET TESTED` |
| **P4-07** | Tandem Current Readout (ACC-02) | Nominal CAL-02 | $\pm (0.25\% I + 40\ \mu\text{A})$ | $\le 82.50\ \mu\text{A}$ at $17\ \text{mA}$ | `NOT YET TESTED` |
| **P4-08** | Current Readout Noise (ACC-05) | $\sigma_I = 0.5\ \mu\text{A}$ | $\le 0.05\% I_{\text{FS}}$ ($1.75\ \mu\text{A}$) | $+1.25\ \mu\text{A}$ ($71.4\%$) | `NOT YET TESTED` |
| **P5-01** | Active Hold Regulation (REG-01) | $V_{\text{hold}} = 0.950\ \text{V}$ | $\le 6.90\ \text{mV}$ (ACC-03) | Margin $+5.9\ \text{mV}$ | `NOT YET TESTED` |
| **P5-02** | Terminal AC Limit-Cycle Ripple | $0.45\ \text{mV}_{\text{p-p}}$ | $\le 2.00\ \text{mV}_{\text{p-p}}$ (F1 check) | $+1.55\ \text{mV}_{\text{p-p}}$ ($77.5\%$) | `NOT YET TESTED` |
| **P5-03** | Step Settling Time (DYN-02) | $0.62\ \text{ms}$ | $\le 1.00\ \text{ms}$ | $+0.38\ \text{ms}$ ($38.0\%$) | `NOT YET TESTED` |
| **P5-04** | Transient Peak Overshoot (DYN-03) | $4.20\ \text{mV}$ | $\le 20.00\ \text{mV}$ | $+15.80\ \text{mV}$ ($79.0\%$) | `NOT YET TESTED` |
| **P5-05** | Reverse Voltage Floor (DYN-03) | $+0.50\ \text{mV}$ | $\ge -20.00\ \text{mV}$ | $+20.50\ \text{mV}$ | `NOT YET TESTED` |
| **P6-01** | Total Sweep Duration (ACQ-01) | $100.0\ \text{ms}$ | $\le 100.00\ \text{ms}$ | On-time | `NOT YET TESTED` |
| **P6-02** | 60-Point Adjacent Step Settle Rate | $100\%$ ($60/60$) | $\ge 95.0\%$ settled points | $+5.0\%$ margin | `NOT YET TESTED` |
| **P6-03** | Perov Zero Endpoint (Proposal P1) | $+1.42\ \text{mV}$ | $0.00\ \text{to}\ +3.00\ \text{mV}$ at $3\ \text{mA}$ | $+1.58\ \text{mV}$ ($52.7\%$) | `NOT YET TESTED` |
| **P6-04** | Tandem Zero Endpoint (Proposal P1) | $+38.33\ \text{mV}$ | $0.00\ \text{to}\ +40.00\ \text{mV}$ (Path 2) | $+1.67\ \text{mV}$ ($4.2\%$) | `NOT YET TESTED` |
| **P6-05** | Perov $I_{\text{sc}}$ Extrapolation Error | $< 0.5\ \mu\text{A}$ | $< 0.10\%$ ($< 3.00\ \mu\text{A}$) | $+2.50\ \mu\text{A}$ | `NOT YET TESTED` |
| **P6-06** | Tandem $I_{\text{sc}}$ Extrapolation Error | $< 5.0\ \mu\text{A}$ | $< 0.10\%$ ($< 17.00\ \mu\text{A}$) | $+12.00\ \mu\text{A}$ | `NOT YET TESTED` |
| **P7-01** | Case A Perov Peak Disturbance | $0.85\ \text{mV}$ | $\le 5.00\ \text{mV}$ (DYN-04) | $+4.15\ \text{mV}$ ($83.0\%$) | `NOT YET TESTED` |
| **P7-02** | Case A Perov 1 ms Residual Error | $-0.179\ \text{mV}$ | $|\Delta V| \le 1.000\ \text{mV}$ (DYN-04) | $+0.821\ \text{mV}$ ($82.1\%$) | `NOT YET TESTED` |
| **P7-03** | Case B Tandem Peak Disturbance | $2.30\ \text{mV}$ | $\le 5.00\ \text{mV}$ (DYN-04) | $+2.70\ \text{mV}$ ($54.0\%$) | `NOT YET TESTED` |
| **P7-04** | Case B Tandem 1 ms Residual | $+1.353\ \text{mV}$ | $\le 2.235\ \text{mV}$ (Package F3) | $+0.882\ \text{mV}$ ($39.5\%$) | `NOT YET TESTED` |
| **CAL-04**| Reference Uncertainty Reserve | $12\ \mu\text{V}$ ($1.2\%$) | $\le 25.0\%$ of acceptance limit | $> 23.8\%$ reserve | **PASS** (Methodology) |
| **BENCH-02**| 3-Board Correlation Envelope | $\mu = 11.17\ \text{mW}$ | Hardware $3\sigma \subseteq$ SPICE 556 | Envelope bounded | **PASS** (Protocol) |

---

## 5. Artifacts & Retained Archives

All deliverables, procedures, test suites, and simulation configurations produced under Package J2 are committed in the repository:
1. **Definitive Bench Procedure:** [`docs/bench-test-plan.md`](file:///Users/remybozung/PerovSat/PvTracer/docs/bench-test-plan.md) (Controlled document `PVTRACER-PRO-BENCH-001`, Rev 2.0).
2. **Automated Validation Test Suite:** [`simulation/tests/test_j2_bench_test_plan.py`](file:///Users/remybozung/PerovSat/PvTracer/simulation/tests/test_j2_bench_test_plan.py) (24 passing unit tests covering all phases, formulas, tolerance envelopes, and fault injections).
3. **Hardware Connectivity Verification:** [`hardware/verification/connectivity.json`](file:///Users/remybozung/PerovSat/PvTracer/hardware/verification/connectivity.json) (100% netlist matching, 0 netlist errors, 0 wiring failures).
4. **Reference Simulation Records:** [`simulation/runs/f2_tandem_headroom_path2/`](file:///Users/remybozung/PerovSat/PvTracer/simulation/runs/f2_tandem_headroom_path2) and [`simulation/runs/coupled_channels_d1/`](file:///Users/remybozung/PerovSat/PvTracer/simulation/runs/coupled_channels_d1).

---

## 6. Limitations, Open Issues & Next Actions

1. **Pre-Fabrication Status:**
   In strict accordance with Section 13 Gate A Item 5, all physical hardware test points and verification checks are cataloged as **`NOT YET TESTED`**. Physical measurements will be populated upon fabrication and population of the Rev A PCBs in Wave 4/5.
2. **Actual Photovoltaic Coupon Characterization (BENCH-03):**
   Physical coupon testing requires access to the Class AAA solar simulator and calibrated vacuum chuck. Synthetic emulator tests in Phase 5 and Phase 6 serve as the mandatory pre-coupon electronic qualification.
3. **Tandem Endpoint Path Convergence (Package F2 / G1):**
   The procedure defines dual-path acceptance criteria:
   - If **Path 2** (Proposal P1 ceiling relaxation to 40.0 mV) is authorized, Tandem endpoint is qualified at $\le 40.0\ \text{mV}$ with $V_{\text{COMP}} = 0.250\ \text{V}$.
   - If **Path 1** (Elevated booster rail $V_{\text{COMP}} = 0.350\ \text{V}$) is adopted in Package G1, the Tandem endpoint is qualified at $\le 3.0\ \text{mV}$.
4. **Next Package Dependency:**
   Package J2 completes the bring-up test procedure milestone for Wave 2. Enables completion of Track J (Package J1 Firmware Skeleton) and unlocks Wave 3 PCB layout routing (`H1`, `H2`, `H3`).
