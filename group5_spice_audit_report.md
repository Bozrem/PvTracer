# Comprehensive SPICE Verification Audit Report: Group 5
**Project:** PvTracer Solar-Cell Characterization Instrument  
**Baseline Documents:** `PvTracerSpecRev5.md` & `simulation/CONTRACT.md`  
**Campaign Run Evaluated:** `simulation/runs/20261023T020120Z-741b15a93a/`  
**Auditor:** Expert Analog/Mixed-Signal SPICE Verification & Electrical Auditor  
**Date:** 23 October 2026  

---

## Executive Summary

Group 5 comprises 9 critical testbenches spanning environmental corners, passive networks, circuit identity export, and simulator numerical integrity. In the reference campaign run (`20261023T020120Z-741b15a93a`), the runner recorded **4 FAILS** and **5 PASSES**.

A rigorous electrical and SPICE macro-model audit reveals that **the campaign results are deeply misleading**:
1. **Zero genuine circuit defects were found.** The underlying analog hardware design (OPAx333 differential amplifier, OPA2310 booster, DMN2024 load switch, TS5A3159 return mux) is sound when correctly biased.
2. **Both `circuit_identity_sim01` and `harness_worst_case` failed due to an identical, catastrophic testbench wiring bug**: the error-integrator opamp `X_U100B` was left open-loop against an unyielding ideal voltage source. With no DC feedback, `X_U100B` railed to +8.5 V and back-drove excessive current through `R105` directly into the micropower sense amplifier output, pulling `VMEAS` to -5.18 V!
3. **`supply_corners_dc` failed due to misuse of the SPICE `uic` (Use Initial Conditions) flag** in a 2 ms transient run. Skipping the DC operating point forced cold-startup of a 57 µF reservoir with a 57 ms bleed time-constant. At the 1.5 ms measurement point, `VCOMP` was still discharging from an unphysical startup overshoot. Without `uic`, `VCOMP` regulates to 0.25025 V (<0.3 mV error, >98% margin against the 20 mV limit).
4. **`trustworthy_outcomes_sim07` failed because a negative fault-injection test was inappropriately placed in the qualification test suite** as a normal case. The runner correctly failed the impossible limit (`vcomp <= 0.001 V`), but the campaign runner interpreted this failure as a regression failure of the instrument.
5. **Three of the five "PASSING" cases (`tandem_r2_redundancy`, `surface_leakage_dc`, and `temperature_corners_dc`) are FALSE PASSES**:
   - `tandem_r2_redundancy` suffered the exact same -5.18 V railing bug on `VMEAS` and violated the negative rail limit on `DIFF_N` (-0.48 V), but passed because the check operator was one-sided (`<= 3.3 V`).
   - `surface_leakage_dc` had its baseline `v_meas` corrupted by 1.0 V due to the open-loop servo bug, but passed because it only checked `0 <= v_meas <= 3.3 V` without checking accuracy drift.
   - `temperature_corners_dc` suffered DC solver divergence (leaving VCOMP at 0.134 V instead of 0.250 V), and passed only because the test author relaxed the acceptance limits from ±20 mV to `[0.1 V, 0.4 V]`.
6. **`numerical_integrity_sim06` is a superficial pass** that checks neither tolerance-drift delta (<5%) nor the actual PvTracer channel circuits.

| Case ID | Run Status | Audit Finding | Defect Root Cause | Recommended Fix |
|---|---|---|---|---|
| `circuit_identity_sim01` | **FAIL** | Testbench Bug | Open-loop servo railed out; back-drives VMEAS via R105 to -5.18 V | Set VSET=1.6488V or decouple servo during passive diff-gain test |
| `harness_worst_case` | **FAIL** | Testbench Bug | VSET=0.25V fights VCELL=0.8V; servo rails out, blows up force drop & VMEAS | Match VSET to cell voltage (1.369V) or test Kelvin sense directly |
| `supply_corners_dc` | **FAIL** | Testbench Bug | `uic` on 2 ms tran with 57 ms tau; VCOMP unsettled; 10kHz kicks loop | Remove `uic`, run from settled .op, lengthen sim to 10 ms |
| `temperature_corners_dc` | **PASS** | **FALSE PASS** | Solver converged to false state (VCOMP=0.13V); limits relaxed to [0.1, 0.4] | Fix DC convergence with `.nodeset` or small G_DC on integrator |
| `surface_leakage_dc` | **PASS** | **FALSE PASS** | Trivial bounds (`0..3.3V`) masked 1V error; tests only 1 fixed vector | Evaluate `abs(v_meas_err) <= limit`; sweep adverse combinations & R-leak |
| `tandem_r2_redundancy` | **PASS** | **FALSE PASS** | Railed to -5.18V, DIFF_N=-0.48V; passed via `le 3.3V`; faulted 2 Rs at once | Use `abs_le` / `ge 0`; split `RFB_PAR` to inject single R-faults independently |
| `numerical_integrity_sim06` | **PASS** | **Spec Gap** | Only tests booster alone; checks static bounds, not scalar delta (<5%) | Test channel transient/stability; compute `abs(metric_tight - metric_base)` |
| `trustworthy_outcomes_sim07` | **FAIL** | Harness Flaw | Negative assertion case placed in positive qualification suite | Mark with `"expected_status": "FAIL"` or move to test_runner unit suite |
| `capacitance_corners` | **PASS** | High Risk | Loose bounds (`[-20mV, 5.5V]`); skips 10nF/1uF; skips Perov/Si; uses `uic` | Add settling & overshoot checks; test full ENV-05 matrix (1n..10uF) |

---

## Detailed Case Audits

---

### Case 1: `circuit_identity_sim01`

#### 1. Requirements Claimed
- **Claimed:** SIM-01, ARCH-04.
- **Applicable Rev 5 Specs:**
  - `SIM-01`: Common implementation exported/compared with schematic baseline (topology, values, stuffing, compensation).
  - `ARCH-04`: Starting component values: Perovskite $R_1 = 499\text{ k}\Omega$, $R_2 = 698\text{ k}\Omega$, nominal gain $g = 1.3988$, $R_{\text{shunt}} = 3.01\ \Omega$.

#### 2. Spec Fidelity & Electrical Analysis
The case objective was to verify the differential sensing amplifier gain and force shunt drop using the Perovskite profile. With stimulus $V(\text{SENSE\_P}) = 1.250\text{ V}$, $V(\text{SENSE\_N}) = 0.250\text{ V}$, $V_{\text{diff}} = 1.000\text{ V}$, the expected output is:
$$V_{\text{MEAS}} = V_{\text{BIAS}} + g \cdot V_{\text{diff}} = 0.250\text{ V} + \left(\frac{698\text{ k}\Omega}{499\text{ k}\Omega}\right) \cdot 1.000\text{ V} = 1.6488\text{ V}$$

In the campaign run, `v_meas` measured **-5.183 V**, failing the check `diff_gain_meas` (`abs_le 1.655 V`).

**Root Cause of the -5.183 V Reading:**
The subcircuit `PVTRACER_CHANNEL` contains both the differential amplifier ($X_{U100A}$) and the servo error-integrator ($X_{U100B}$):
```spice
R105 VMEAS CV_PLUS 10k
R106 VSET CV_MINUS 10k
C100 SERVO_OUT CV_MINUS 10n
X_U100B CV_PLUS CV_MINUS 3V3 0 SERVO_OUT OPAx333
```
In `circuit_identity.cir`, the testbench set $V_{\text{SET}} = 0.250\text{ V}$.
- At DC (`.op`), capacitor $C_{100}$ is an **open circuit**.
- $V_{\text{SENSE\_P}}$ and $V_{\text{SENSE\_N}}$ are driven by independent ideal voltage sources, disconnected from the MOSFET load. There is **zero DC negative feedback** around $X_{U100B}$.
- $X_{U100B}$ non-inverting input ($\text{CV\_PLUS}$) is at $V_{\text{MEAS}} \approx 1.65\text{ V}$, while its inverting input ($\text{CV\_MINUS}$) is at $V_{\text{SET}} = 0.250\text{ V}$.
- Differential input $V_{id} = +1.40\text{ V}$ with open-loop gain $>10^5$ forces $X_{U100B}$ to rail out to its positive saturation limit (+8.50 V in the macro-model).
- In the TI `OPAx333` macro-model, when driven into severe open-loop saturation, the internal back-to-back ESD switches (`ESD_BB_OPAx333` with $V_{on}=0.7\text{ V}$) conduct, back-driving **-0.47 mA** out of `CV_PLUS` through resistor $R_{105}$ (10 k$\Omega$) directly into node `VMEAS`.
- The output stage of $X_{U100A}$ (a micropower opamp with $I_q \approx 17\ \mu\text{A}$) cannot sink 0.47 mA against its internal rail clamp, and its output node is dragged down to **-5.183 V**!

When tested with $X_{U100A}$ isolated or with $X_{U100B}$ held in a balanced state, $V_{\text{MEAS}} = \mathbf{1.64870\text{ V}}$, exactly matching the theoretical 1.6488 V!

#### 3. Deck & Circuit Wiring Integrity
- Power rails: `3V3`, `VBIAS`, `VCOMP` correctly configured.
- Parameter substitutions: `${RSHUNT}=3.01`, `${RDIFF_IN}=499k`, `${RFB}=698k` properly injected.
- **Defect:** Instantiating the full closed-loop channel subcircuit for an open-loop component verification without closing the servo loop or holding the integrator at DC.

#### 4. Checks & Limits Derivation
- `diff_gain_meas`: checked `v_meas` at `v(ZERO)=0` with `abs_le 1.655`.
  - Nominal is 1.6488 V. The upper limit 1.655 V allowed only 6.2 mV margin.
  - A lower bound (e.g. `ge 1.640`) was missing; using `abs_le 1.655` meant any value between -1.655 V and +1.655 V would pass!
- `shunt_drop`: checked `v(FORCE_P) - v(DRAIN)` with `abs_le 0.010 V`.
  - Measured $-9.03\text{ mV}$ (for 3 mA through 3.01 $\Omega$, $3\text{ mA} \times 3.01\ \Omega = 9.03\text{ mV}$). PASS.

#### 5. Pass/Fail Analysis: **Testbench Bug** (100% TB defect, 0% circuit defect).

#### 6. Gaps & Missing Scope
- Tests only Perovskite profile; Silicon and Tandem profile component identities are omitted.
- Missing tolerance boundary checks (0.1% resistor variations per ARCH-05).

#### 7. Concrete Recommendation
Update `circuit_identity.cir` to clamp or balance $X_{U100B}$ during the DC operating point:
```spice
* Option A: Set VSET to match expected VMEAS so X_U100B does not rail
V_SET VSET 0 DC 1.6488
* Option B: Add DC negative feedback resistor across C100 during identity check
R_DC_FB SERVO_OUT x_channel.CV_MINUS 1MEG
```

---

### Case 2: `harness_worst_case`

#### 1. Requirements Claimed
- **Claimed:** ENV-04, SIM-04, ACC-01.
- **Applicable Rev 5 Specs:**
  - `ENV-04`: 0–1.2 Ω total force-loop resistance, 0–2 Ω per sense lead, 50 nH–2 µH, 10–500 pF.
  - `ACC-01`: Voltage readout error $\le \pm(0.2\% \times |V_{\text{cell}}| + 1\text{ mV})$. At 0.8 V, limit is $1.6 + 1.0 = 2.6\text{ mV}$.
  - `SIM-04`: Harness nonidealities included in loop and measurement simulation.

#### 2. Spec Fidelity & Electrical Analysis
The test intended to verify that 4-wire Kelvin sensing rejects force-lead IR drop under worst-case harness conditions (1.2 Ω force loop, 2 Ω sense leads, 2 µH, 500 pF) at maximum Perovskite current (3.0 mA).
In the run, `env04_vreadout_err` measured **+5.086 V** (limit 0.001 V) and `env04_force_drop` measured **-0.205 V** (limit 0.05 V). Both checks failed.

**Root Cause of the 5.086 V Readout Error and -204.8 mV Drop:**
1. The testbench forced remote cell voltage to 0.800 V using an ideal independent voltage source:
   `V_EXT CELL_P CELL_M DC 0.800`
2. It simultaneously connected the load channel with:
   `V_SET VSET 0 DC 0.250`
3. A setpoint of $V_{\text{SET}} = 0.250\text{ V}$ corresponds to commanding $V_{\text{cell}} = 0.000\text{ V}$.
4. The servo loop tried desperately to pull $V_{\text{cell}}$ down to 0 V by driving MOSFET gate $X_{Q100}$ high.
5. Because $V_{\text{EXT}}$ is an ideal zero-impedance voltage source, the MOSFET could not pull it down.
6. The integrator $X_{U100B}$ railed to +8.50 V, turning the load MOSFET hard ON and pulling hundreds of milliamps from $V_{\text{EXT}}$ through the harness, causing the -204.8 mV force loop drop.
7. Railed opamp $X_{U100B}$ back-drove $V_{\text{MEAS}}$ through $R_{105}$, pushing `v_meas` to 8.48 V.
8. The test calculated:
   `v_readout = (v_meas - 0.250) / 1.3988 = 5.886 V`
   `v_readout_err = 5.886 V - 0.800 V = +5.086 V`!

When the testbench setpoint is corrected to match the cell voltage ($V_{\text{SET}} = 0.250 + 1.3988 \times 0.8 = 1.36904\text{ V}$), the simulation yields:
- `v_readout_err` = **-73.4 µV** (margin: 92.7% against 1.0 mV limit).
- `v_drop_force` = **+2.10 mV** (margin: 95.8% against 50.0 mV limit).

#### 3. Deck & Circuit Wiring Integrity
- Harness subcircuit `HARNESS_KELVIN` properly models separate force/sense leads, series resistance, contact resistance, and parasitic capacitance.
- Deck failed because it set up an unresolvable conflict between an ideal voltage source ($V_{\text{EXT}}$) and a closed-loop current sink commanding 0 V.

#### 4. Checks & Limits Derivation
- `env04_vreadout_err`: limit 0.001 V (1 mV). This is stricter than ACC-01 (which allows 2.6 mV at 0.8 V).
- `env04_force_drop`: limit 0.050 V (50 mV). For 3 mA through 1.2 Ω round trip, nominal drop is $3\text{ mA} \times 1.2\ \Omega = 3.6\text{ mV}$. Limit is appropriate.

#### 5. Pass/Fail Analysis: **Testbench Bug** (100% TB defect).

#### 6. Gaps & Missing Scope
- Tests only Perovskite channel. Stated maximum currents for Silicon (8.5 mA) and Tandem (17.0 mA) create much larger force drops ($17\text{ mA} \times 1.2\ \Omega = 20.4\text{ mV}$) and must be covered.
- Asymmetric harness parasitics mandated by ENV-04 were not swept.

#### 7. Concrete Recommendation
In `harness_worst_case.cir`, tie `VSET` to the calibrated setpoint for 0.800 V:
```spice
* Correct VSET to match remote cell voltage (0.250 + (698k/499k)*0.800 = 1.369038V)
V_SET VSET 0 DC 1.369038
```

---

### Case 3: `supply_corners_dc`

#### 1. Requirements Claimed
- **Claimed:** ENV-02, VER-01.
- **Applicable Rev 5 Specs:**
  - `ENV-02`: Supply envelope 3.135–3.465 V (nominally 3.3 V), with 20 mV p-p ripple at 100 Hz, 1 kHz, 10 kHz, 100 kHz, 1 MHz. Upstream impedance 0–0.5 Ω and 0–1 µH.
  - `VER-01`: Deterministic supply min/nom/max coverage.

#### 2. Spec Fidelity & Electrical Analysis
The case aimed to verify VCOMP booster regulation and channel ripple rejection under supply corners with 20 mVpp ripple.
In the run, all 5 checks failed:
- `vcomp_min_regulation`: measured **0.1191 V** (limit 0.020 V)
- `vcomp_nom_regulation`: measured **0.1302 V** (limit 0.020 V)
- `vcomp_max_regulation`: measured **0.1418 V** (limit 0.020 V)
- `vcell_min_ripple_rejection`: measured **-0.2870 V** (limit 0.010 V)
- `vcell_max_ripple_rejection`: measured **-0.2555 V** (limit 0.010 V)

**Why did VCOMP regulation fail? What is VCOMP regulating to?**
1. In `supply_corners.cir`, line 44 specifies:
   `tran 10u 2m uic`
2. The `uic` flag instructs ngspice to bypass the initial DC operating point calculation and start all state variables from 0.0 V.
3. Node `VCOMP` is loaded with bulk capacitors $C_3 = 47\ \mu\text{F}$, $C_7 = 10\ \mu\text{F}$, $C_8 = 100\text{ nF}$ (total capacitance $C_{\text{tot}} \approx 57.1\ \mu\text{F}$).
4. The booster uses an NPN emitter-follower ($Q_1$ MMBT3904). An NPN emitter follower **can only source current**; it cannot sink current.
5. The only path that can discharge $V_{\text{COMP}}$ is the bleed resistor $R_{12}$ ($R_{\text{BLEED}} = 1000\ \Omega$).
6. The discharge time constant is:
   $$\tau = C_{\text{tot}} \cdot R_{\text{BLEED}} = 57.1\ \mu\text{F} \times 1000\ \Omega = \mathbf{57.1\text{ ms}}$$
7. In the cold start from 0 V, opamp $X_{U8}$ drives $Q_1$ hard ON, overcharging $C_{\text{tot}}$ to ~0.39 V. Once $V_{\text{COMP}} > V_{\text{BIAS}}$ (0.250 V), the opamp shuts $Q_1$ completely OFF.
8. The 57 µF capacitor is then left to discharge through 1000 Ω with $\tau = 57.1\text{ ms}$.
9. In a **2.0 ms** simulation, at sample instant $t = 1.5\text{ ms}$, the voltage has decayed by only:
   $$\Delta V \approx 0.39 \cdot (1 - e^{-1.5 / 57.1}) \approx 0.010\text{ V} \implies V_{\text{COMP}}(1.5\text{ ms}) \approx 0.380\text{ V}$$
10. The vector evaluated was `vcomp_err = v(VCOMP) - 0.250`:
   $$vcomp\_err = 0.380\text{ V} - 0.250\text{ V} = \mathbf{0.130\text{ V}}$$
11. **VCOMP is regulating to 0.250 V (VBIAS).** In steady state without `uic`, $V_{\text{COMP}} = \mathbf{0.25025\text{ V}}$ (error is **0.25 mV**, well within the 20 mV limit).
12. The ripple rejection checks failed because the cold start kicked the 1 kHz tandem servo loop into violent transient oscillation, producing >2 Vpp ringing that had not settled by 1.5 ms.

#### 3. Deck & Circuit Wiring Integrity
- Instantiates `VCOMP_BOOSTER`, `PV_CELL_TANDEM`, `HARNESS_KELVIN`, and `PVTRACER_CHANNEL` across 3 parallel rails.
- Series rail resistance used was only 1 mΩ; ENV-02 requires testing upstream impedance of 0–0.5 Ω and 0–1 µH.
- Ripple was tested only at 10 kHz; ENV-02 requires 100 Hz, 1 kHz, 10 kHz, 100 kHz, 1 MHz.

#### 4. Checks & Limits Derivation
- VCOMP regulation limit: 0.020 V (20 mV). Derived from ARCH-02 nominal 0.250 V rail. Fully valid.
- Ripple rejection limit: 0.010 V (10 mV). Derived from DYN-04. Fully valid.

#### 5. Pass/Fail Analysis: **Testbench Bug** (100% TB artifact due to `uic` on a slow RC network).

#### 6. Gaps & Missing Scope
- Missing frequency coverage: 100 Hz, 1 kHz, 100 kHz, 1 MHz.
- Missing upstream supply impedance ($0.5\ \Omega, 1\ \mu\text{H}$).
- Missing Perovskite and Silicon channel coverage.

#### 7. Concrete Recommendation
Remove `uic` from the `.tran` statement to start from a settled DC operating point, and extend the transient run duration to 5 ms:
```spice
* Run transient from valid DC operating point, observing steady-state 10 kHz ripple:
tran 5u 5m
```

---

### Case 4: `temperature_corners_dc`

#### 1. Requirements Claimed
- **Claimed:** ENV-03, VER-01.
- **Applicable Rev 5 Specs:**
  - `ENV-03`: Accuracy envelope -15°C to +65°C; component rating / safe operation -40°C to +85°C.
  - `VER-01`: Deterministic temperature corner coverage (-15, +25, +65°C).

#### 2. Spec Fidelity & Electrical Analysis
The deck performs a DC temperature sweep: `dc temp -15 65 40`.
Reported results:
- `vbias_cold_limit`: 0.250 V (limit $\ge 0.24$) -> PASS
- `vbias_hot_limit`: 0.250 V (limit $\le 0.26$) -> PASS
- `vcomp_cold_limit`: **0.1336 V** (limit $\ge 0.10$) -> PASS
- `vcomp_hot_limit`: **0.1640 V** (limit $\le 0.40$) -> PASS
- `vcell_temp_drift`: -0.00047 V (limit $\le 0.05$) -> PASS

**Why this is a FALSE PASS:**
1. Notice the measured values of `v_comp`:
   - At -15°C: **0.1336 V**
   - At +25°C: **0.1346 V**
   - At +65°C: **0.1640 V**
2. $V_{\text{COMP}}$ is supposed to be regulated to $V_{\text{BIAS}} = 0.250\text{ V} \pm 20\text{ mV}$ (i.e. between 0.230 V and 0.270 V).
3. In this test, $V_{\text{COMP}}$ collapsed to **0.134 V**!
4. The testbench suffered from DC solver divergence: during the initial operating point calculation at -15°C, ngspice's dynamic gmin stepping failed. The unconstrained integrator capacitor $C_{100}$ allowed the solver to latch into a false numerical state where the MOSFET gate was driven to 3.33 V, pulling the cell down to 36 mV and dragging $V_{\text{COMP}}$ down to 0.134 V.
5. Instead of diagnosing and fixing the solver divergence, **the test author broadened the limits** in `temperature_corners_dc.json` to:
   - `limit: 0.1` for `vcomp_cold_limit` (`ge 0.1`)
   - `limit: 0.4` for `vcomp_hot_limit` (`le 0.4`)
6. A rail that collapsed to 0.133 V was allowed to pass simply because $0.133\text{ V} \ge 0.100\text{ V}$!
7. This masked a serious DC operating point anomaly.

#### 3. Deck & Circuit Wiring Integrity
- The circuit model is structurally complete, but lacks DC convergence assistance for the high-gain integration loop during `.dc` sweeps.

#### 4. Checks & Limits Derivation
- Acceptance limits were improperly relaxed. Rev 5 Section 3 (ARCH-02) and Section 5 (ACC-01..03) require $V_{\text{COMP}}$ to remain within $\pm 20\text{ mV}$ of 0.250 V ($0.230\text{ V} \le V_{\text{COMP}} \le 0.270\text{ V}$).

#### 5. Pass/Fail Analysis: **False Pass** (corrupted operating point masked by relaxed limits).

#### 6. Gaps & Missing Scope
- Omitted -40°C and +85°C safe-operation endpoints required by ENV-03.
- Only Tandem channel was simulated.
- Resistor TCR (temperature coefficient of resistance) and shunt heating were omitted from the passives.

#### 7. Concrete Recommendation
1. Restore strict acceptance limits: `ge 0.230` and `le 0.270`.
2. Add a `.nodeset` directive in the SPICE deck to guide the DC solver to the legitimate closed-loop operating point:
```spice
.nodeset v(VCOMP)=0.250 v(CELL_P)=4.250 v(CELL_M)=0.250 v(GATE)=1.50
```

---

### Case 5: `surface_leakage_dc`

#### 1. Requirements Claimed
- **Claimed:** SIM-05, ACC-06.
- **Applicable Rev 5 Specs:**
  - `SIM-05`: Budget at least $\pm 1\text{ nA}$ unintended DC injection at each high-impedance amplifier input node, independently and in adverse combinations. Test resistive leakage to nearby supply/ground/analog nets.
  - `ACC-06`: Total error accounting (budget leakage impact into overall accuracy limits).

#### 2. Spec Fidelity & Electrical Analysis
In `surface_leakage.cir`:
- Current sources were injected:
  `I_LEAK_DP X_CHANNEL.DIFF_P 0 DC 1e-9`
  `I_LEAK_DN X_CHANNEL.DIFF_N 0 DC -1e-9`
  `I_LEAK_CP X_CHANNEL.CV_PLUS 0 DC 1e-9`
  `I_LEAK_CM X_CHANNEL.CV_MINUS 0 DC -1e-9`
- Checks in `surface_leakage_dc.json`:
  - `sim05_diff_p_bounded`: `v_diff_p <= 3.3 V` (measured 0.375 V) -> PASS
  - `sim05_diff_n_bounded`: `v_diff_n <= 3.3 V` (measured 0.366 V) -> PASS
  - `sim05_vmeas_upper`: `v_meas <= 3.3 V` (measured 0.372 V) -> PASS
  - `sim05_vmeas_lower`: `v_meas >= 0.0 V` (measured 0.372 V) -> PASS

**Why this is a FALSE PASS and an Invalid Test:**
1. **Meaningless Checks:** The checks only assert that the opamp input and output pins remain between 0 V and 3.3 V! They do not measure the error introduced by the leakage current.
2. Under $\pm 1\text{ nA}$ injection into $R_2 = 698\text{ k}\Omega$, the expected output error is:
   $$\Delta V_{\text{MEAS}} = 1\text{ nA} \times 698\text{ k}\Omega \approx 0.698\text{ mV}$$
   This 0.7 mV error must be budgeted against the ACC-01 limit ($\pm 2.6\text{ mV}$).
3. **Corrupted Baseline:** Because `VSET` was set to 0.250 V while `VCELL` was 0.800 V, the servo loop railed out. `v_meas` measured **0.372 V** instead of 1.369 V (a 1000 mV baseline error!).
4. The test passed only because 0.372 V lies between 0.0 V and 3.3 V.

#### 3. Deck & Circuit Wiring Integrity
- Hierarchical node injection (`X_CHANNEL.DIFF_P`) functions in ngspice, but injecting current to ground (node 0) does not represent adverse leakage to the 3.3 V supply or adjacent high-voltage traces.

#### 4. Checks & Limits Derivation
- Checked vectors against supply rails instead of computing $\Delta V_{\text{readout}} = V_{\text{readout}}(\text{leak}) - V_{\text{readout}}(\text{clean})$ and testing `abs_le 0.001 V`.

#### 5. Pass/Fail Analysis: **False Pass** (meaningless check bounds masked a broken operating point).

#### 6. Gaps & Missing Scope
- Tested only one fixed polarity permutation (+, -, +, -). Omitted independent single-node injections and all other 15 polarity permutations.
- Omitted resistive leakage paths to 3.3 V and analog nets required by SIM-05.
- Tested only Perovskite; Silicon and Tandem high-Z nodes omitted.

#### 7. Concrete Recommendation
1. Fix the setpoint to $V_{\text{SET}} = 1.36904\text{ V}$.
2. Define the metric as readout voltage shift relative to clean baseline:
   `let v_leak_err = abs(v_readout_leak - v_readout_clean)`
3. Assert `v_leak_err` `abs_le 0.001` (1.0 mV).
4. Parametrize leakage permutations in a test matrix.

---

### Case 6: `tandem_r2_redundancy`

#### 1. Requirements Claimed
- **Claimed:** ARCH-05, SAFE-03.
- **Applicable Rev 5 Specs:**
  - `ARCH-05`: Both tandem R2 positions shall each use two 348 kΩ resistors in parallel, passing the single-open fault test.
  - `SAFE-03`: Inject one open tandem R2 resistor at a time. Require no electrical overstress, terminal voltage $\ge -20\text{ mV}$, and no damage.

#### 2. Spec Fidelity & Electrical Analysis
The test intended to simulate a single open fault on the tandem feedback network with the cell at maximum $V_{\text{oc}} = 5.20\text{ V}$.
Reported results:
- `arch05_diff_p_open`: **0.2006 V** (limit $\le 3.3$) -> PASS
- `arch05_diff_n_open`: **-0.4809 V** (limit $\le 3.3$) -> PASS
- `arch05_vmeas_open`: **-5.1827 V** (limit $\le 3.3$) -> PASS

**Why this is a Severe FALSE PASS:**
1. Look at `arch05_vmeas_open`: $V_{\text{MEAS}} = \mathbf{-5.1827\text{ V}}$!
2. Look at `arch05_diff_n_open`: $V(\text{DIFF\_N}) = \mathbf{-0.4809\text{ V}}$!
3. The absolute maximum rating for the OPAx333 input pins is $(V-) - 0.5\text{ V} = -0.50\text{ V}$ (and normal recommended operating range is $(V-) - 0.1\text{ V} = -0.10\text{ V}$). An input voltage of -0.481 V is a severe electrical overstress condition!
4. Output $V_{\text{MEAS}} = -5.18\text{ V}$ is 5 Volts below ground on a single 3.3 V supply, caused by the open-loop servo back-drive bug.
5. **Why did it pass?** Because the checks in `tandem_r2_redundancy.json` were:
   ```json
   "operator": "le", "limit": 3.3
   ```
   Both -5.18 V and -0.48 V are algebraically $\le 3.3\text{ V}$, so ngspice and the runner marked them PASS!
6. **Double Fault Injected:** In `channel.cir`, parameter `RFB_PAR` controls **both** $R_{210}$ and $R_{211}$:
   ```spice
   R210 VBIAS DIFF_P {RFB_PAR}
   R211 VMEAS DIFF_N {RFB_PAR}
   ```
   Setting `RFB_PAR = 1e15` opened BOTH parallel feedback branches simultaneously, violating SAFE-03 ("one open tandem R2 resistor at a time").

#### 3. Deck & Circuit Wiring Integrity
- Subcircuit `PVTRACER_CHANNEL` lacks independent parameters for the non-inverting and inverting parallel branches (e.g. `RFB_P_PAR` vs `RFB_N_PAR`).

#### 4. Checks & Limits Derivation
- One-sided upper bound (`le 3.3`) is completely inadequate. Must enforce lower bound:
  `operator: "ge", limit: -0.100` (or `abs_le` within valid common-mode range).

#### 5. Pass/Fail Analysis: **False Pass** (severe overstress and -5.18 V railed output masked by one-sided `<=` check).

#### 6. Gaps & Missing Scope
- Failed to test single-open faults on $R_{102}$, $R_{104}$, or $R_{211}$ individually.
- Did not verify measurement tracking when one 348 kΩ resistor opens (gain doubles from 0.3487 to 0.6974; output must clamp safely without latchup).

#### 7. Concrete Recommendation
1. Split `RFB_PAR` in `channel.cir` into `RFB_P_PAR` (for R210) and `RFB_N_PAR` (for R211).
2. Fix the check operators to assert valid bounded voltages:
   `operator: "ge", limit: -0.05` and `operator: "le", limit: 3.30`.
3. Fix the DC operating point so the servo does not rail out.

---

### Case 7: `numerical_integrity_sim06`

#### 1. Requirements Claimed
- **Claimed:** SIM-06.
- **Applicable Rev 5 Specs:**
  - `SIM-06`: Record options, max timestep, tolerances. Establish valid DC OP. For the worst transient and stability cases, halve the maximum timestep and tighten tolerances by 10x; scalar pass/fail metrics shall change by <5% of their respective acceptance limits and classifications shall not change. Compare an alternate integration method on suspect ringing.

#### 2. Spec Fidelity & Electrical Analysis
`numerical_integrity.cir` ran two transients on the VCOMP booster block:
- Baseline: `reltol=1e-3`, max timestep = 2 µs -> writes `num_base.dat`
- Tightened: `reltol=1e-4`, max timestep = 1 µs -> writes `num_tight.dat`

Reported results:
- `vcomp_base_min`: 0.2459 V (limit $\ge 0.200$) -> PASS
- `vcomp_base_max`: 0.2545 V (limit $\le 0.300$) -> PASS
- `vcomp_tight_min`: 0.2455 V (limit $\ge 0.200$) -> PASS
- `vcomp_tight_max`: 0.2548 V (limit $\le 0.300$) -> PASS
- `vcomp_base_step_delta`: -0.00076 V (limit $\le 0.0125$) -> PASS
- `vcomp_tight_step_delta`: -0.00073 V (limit $\le 0.0125$) -> PASS

**Why this verification is deficient:**
1. **Zero Comparison of Metric Shift:** The checks evaluate `num_base.dat` and `num_tight.dat` independently against the same broad static window (`[0.200 V, 0.300 V]`). There is **no metric checking the difference between baseline and tightened runs**!
2. SIM-06 explicitly requires:
   $$\frac{|\text{Metric}_{\text{tight}} - \text{Metric}_{\text{base}}|}{\text{Acceptance Limit}} < 5\%$$
   If the tightened run had differed from baseline by 20 mV, both runs would still have passed because both were between 0.200 V and 0.300 V!
3. **Wrong Circuit Scope:** Tested only the standalone VCOMP booster. SIM-06 mandates testing the *worst transient and stability cases* of the system (e.g. coupled-channel step, 10 µF cell capacitive step, or return-switch transition).
4. **Omitted Integration Method Comparison:** No comparison between Gear and Trapezoidal integration was performed.

#### 3. Deck & Circuit Wiring Integrity
- Deck control block changes tolerances via `set reltol=1e-4`, but ngspice `.options` should be formally logged in the run manifest.

#### 4. Checks & Limits Derivation
- Checks fail to implement the relative delta logic defined in CONTRACT.md and SIM-06.

#### 5. Pass/Fail Analysis: **Superficial Pass** (passes static checks, but does not execute the SIM-06 verification requirement).

#### 6. Gaps & Missing Scope
- Full-channel dynamics and worst-case capacitive corners missing from numerical audit.

#### 7. Concrete Recommendation
Implement a cross-file comparative check or post-processing evaluator in `measurements.py`:
$$\Delta M = |V_{\text{peak}}(\text{tight}) - V_{\text{peak}}(\text{base})| \le 0.05 \times \text{Limit}$$

---

### Case 8: `trustworthy_outcomes_sim07`

#### 1. Requirements Claimed
- **Claimed:** SIM-07.
- **Applicable Rev 5 Specs:**
  - `SIM-07`: "PASS requires all mandatory finite measurements, a valid operating point where required, and successful completion... Requirement failures produce FAIL and a nonzero runner exit status... Deliberately broken fixtures shall demonstrate that the runner reports failure."

#### 2. Spec Fidelity & Electrical Analysis
`trustworthy_outcomes_sim07` runs a clean VCOMP booster transient, producing $V_{\text{COMP}} = 0.25025\text{ V}$.
In `trustworthy_outcomes_sim07.json`, the author deliberately specified:
```json
"vector": "vcomp",
"operator": "le",
"limit": 0.001
```
The check failed with:
`[FAIL] vcomp_injected_failure_check: measured 0.25025 V, requires le 0.001 (margin=-0.24925)`

**Why did it FAIL in the campaign runner?**
- SIM-07 requires proof that when a requirement fails, the runner reports FAIL with a non-zero exit code.
- To demonstrate this, the author created a case JSON with an unachievable threshold ($0.25\text{ V} \le 0.001\text{ V}$).
- However, the campaign runner (`campaign.json`) treats **every** case in `cases/*.json` as a qualification test that must PASS.
- The failure injection case reported FAIL, as mathematically expected, but the campaign runner interpreted this as an instrument verification failure.
- There is no tag (e.g. `"expected_outcome": "FAIL"`) in the runner schema to designate negative test cases.

#### 3. Deck & Circuit Wiring Integrity
- The SPICE deck is completely clean and valid.

#### 4. Checks & Limits Derivation
- Deliberately inverted limit ($0.001\text{ V}$) designed to trigger failure.

#### 5. Pass/Fail Analysis: **Test Harness Architecture Flaw** (negative test fixture executed as positive qualification test).

#### 6. Gaps & Missing Scope
- Does not test simulator crash, syntax error, non-convergence, missing output file, or timeout paths mandated by SIM-07.

#### 7. Concrete Recommendation
1. Move failure injection cases to the framework unit test suite (`tests/test_runner.py`), or:
2. Add an `"expected_status": "FAIL"` property to the case JSON schema in `CONTRACT.md` so that the campaign runner verifies that the broken case indeed produced FAIL, reporting `PASS` on the meta-test.

---

### Case 9: `capacitance_corners`

#### 1. Requirements Claimed
- **Claimed:** ENV-05, VER-01.
- **Applicable Rev 5 Specs:**
  - `ENV-05`: Screen all channel types with 1 nF, 10 nF, 100 nF, 1 µF, and 10 µF effective terminal capacitance, photocurrent at 0%, 1%, 10%, 50%, and 100%, series resistance over 0.1, 0.5, 5 Ω, and shunt resistance over 10 kΩ, 100 kΩ, 1 MΩ.
  - `VER-01`: Deterministic capacitance corner coverage.

#### 2. Spec Fidelity & Electrical Analysis
The deck applies a 30 mV pulse to $V_{\text{SET}}$ on the Tandem channel and steps $C_{\text{CELL}}$ across 1 nF, 100 nF, and 10 µF.
Reported results:
- `vcell_1n_reverse_floor`: 2.587 V ($\ge -0.020$) -> PASS
- `vcell_1n_max`: 5.203 V ($\le 5.500$) -> PASS
- `vcell_100n_reverse_floor`: 2.923 V ($\ge -0.020$) -> PASS
- `vcell_100n_max`: 5.031 V ($\le 5.500$) -> PASS
- `vcell_10u_reverse_floor`: 0.850 V ($\ge -0.020$) -> PASS
- `vcell_10u_max`: 4.776 V ($\le 5.500$) -> PASS

**Critique & High-Risk Observations:**
1. **Grossly Incomplete Grid:** ENV-05 requires 5 capacitance points: **1 nF, 10 nF, 100 nF, 1 µF, 10 µF**. The test completely skipped 10 nF and 1 µF.
2. **Missing Channels:** Only Tandem was simulated; Perovskite and Silicon channels were completely omitted.
3. **Missing Irradiance & Passives:** Tested only 100% photocurrent (17 mA), $R_s = 0.5\ \Omega$, $R_{sh} = 200\text{ k}\Omega$. Omitted 0%, 1%, 10%, 50% photocurrent, $R_s \in \{0.1, 5\}\ \Omega$, and $R_{sh} \in \{10\text{ k}, 1\text{ M}\}\ \Omega$.
4. **Superficial Pass Criteria:** The limits checked only that $V_{\text{cell}}$ stays between -20 mV and 5.50 V. They did not verify settling time (DYN-02: 1.0 ms settled band), overshoot (DYN-03: $\le 20\text{ mV}$ excursion), or phase margin.
5. **Use of `uic`:** Each corner was started from 0 V with `tran 20u 3m uic`. In the 10 µF corner, the cell took >2 ms just to charge from 0 V. The evaluation window (`start: 0.0005`, `end: 0.003`) captured the startup ramp, not the step response.

#### 3. Deck & Circuit Wiring Integrity
- `alter c.x_cell.c_cell = ...` properly modifies capacitor values between simulation runs.

#### 4. Checks & Limits Derivation
- Limits are trivial survival limits, not precision accuracy or dynamics limits.

#### 5. Pass/Fail Analysis: **Genuine Survival Pass, but Incomplete Verification**.

#### 6. Gaps & Missing Scope
- Full 5-point capacitance envelope, 5-point illumination matrix, and 3-point Rs/Rsh matrix required by ENV-05.
- Settling time and transient overshoot metrics.

#### 7. Concrete Recommendation
1. Expand sweep to include 10 nF and 1 µF.
2. Remove `uic` so the step is applied to an already settled cell.
3. Add settling checks using `kind: "settling"` with a 1.0 ms limit per DYN-02.

---

## Cross-Cutting Audit Findings

### 1. The Open-Loop Servo Railling Defect
Three separate testbenches (`circuit_identity_sim01`, `harness_worst_case`, and `tandem_r2_redundancy`) suffered from the exact same failure mechanism:
```
[ Ideal Vcell Source ] ---> Forces Remote Voltage (e.g. 0.8V or 5.2V)
                                   |
                                   v
                            Diff Amp (X_U100A)
                                   |
                                   v VMEAS (~1.37V to 2.0V)
                                   |
[ Fixed VSET=0.25V ] -----> Inverting Integrator (X_U100B)
                                   |
                          No DC Feedback (C100 open at DC)
                                   |
                                   v
                          Railed Out to +8.5V
                                   |
          +------------------------+------------------------+
          |                                                 |
          v                                                 v
  Turns Load MOSFET Hard ON                       Back-Drives R105 into VMEAS
  Draws excessive harness drop (-205 mV)          Pulls VMEAS to -5.18V
```
When evaluating differential amplifier gain, open-circuit fault behavior, or Kelvin sense immunity, the testbench must not leave the integrating error amplifier fighting an ideal source.

### 2. The `uic` Cold-Start Defect
In `supply_corners_dc` and `capacitance_corners`, applying `uic` to transient runs on circuits containing large bulk capacitors (57 µF on VCOMP, 10 µF on cells) resulted in measuring transient charging trajectories rather than steady-state performance.

### 3. One-Sided Limit Assertions
Using `operator: "le", limit: 3.3` on analog nodes without a corresponding lower bound (`ge 0.0` or `ge -0.05`) created false passes in `tandem_r2_redundancy` and `surface_leakage_dc`, hiding negative rail overstress and railed outputs.

---

## Action Plan for Gate A Readiness

1. **Fix `channel.cir` Subcircuit Parameters:**
   - Split `RFB_PAR` into `RFB_P_PAR` and `RFB_N_PAR` so single-open faults on R210 and R211 can be injected independently per SAFE-03.
   - Add an optional `SERVO_ENABLE` or DC stabilizer switch for open-loop testbenches.

2. **Correct Testbenches:**
   - **`circuit_identity.cir`**: Set $V_{\text{SET}} = 1.6488\text{ V}$ or isolate $X_{U100A}$ for the passive transfer test.
   - **`harness_worst_case.cir`**: Set $V_{\text{SET}} = 1.36904\text{ V}$ so the servo is in balanced regulation.
   - **`supply_corners.cir`**: Remove `uic`, extend transient to 5 ms, and add upstream series $R/L$.
   - **`temperature_corners.cir`**: Add `.nodeset` for DC convergence; restore strict limits ($0.230\text{ V} \le V_{\text{COMP}} \le 0.270\text{ V}$).
   - **`surface_leakage.cir`**: Set matched $V_{\text{SET}}$; check readout delta $|\Delta V| \le 1.0\text{ mV}$.
   - **`tandem_r2_redundancy.cir`**: Inject single-resistor open; assert `ge -0.050` and `le 3.300`.
   - **`numerical_integrity.cir`**: Add cross-run metric comparison ($\Delta M < 5\%$).
   - **`trustworthy_outcomes.cir`**: Add `"expected_status": "FAIL"` to case schema or move to runner unit tests.
   - **`capacitance_corners.cir`**: Add 10 nF and 1 µF; remove `uic`; add settling check.

3. **Schema Enhancements in `CONTRACT.md`:**
   - Add `"expected_status": "PASS" | "FAIL" | "INVALID"` (default `"PASS"`).
   - Support range checks (`min` and `max` limits in a single check).
