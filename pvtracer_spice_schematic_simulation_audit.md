# PvTracer SPICE Simulation Audit & Adversarial Verification Report

**Document ID:** PVTRACER-AUDIT-2026-10-30  
**Target Repository:** `/Users/remybozung/PerovSat/PvTracer`  
**Scope:** Schematic SPICE Netlist & Circuit Topology (`hardware/*.kicad_sch`, `simulation/circuits/`, `simulation/config/channels.json`)  
**Status:** Verification Audit Complete — Zero Hardware Fixes Applied (Per User Mandate)  

---

## 1. Executive Summary & Audit Methodology

All 521 automated unit tests across the repository pass (`python3 -m unittest discover -s simulation/tests`). However, a deep, multi-tier SPICE simulation audit reveals that **the passing unit test suite suffers from severe blind spots**:
1. Critical stability tests evaluated synthetic Norton sources ($R = 400\ \Omega$) with cell junction capacitance omitted ($C_J = 0\text{ F}$), completely bypassing the second-order plant pole.
2. Standard test decks (e.g., `capacitance_corners.cir`) hardcoded stale Perovskite parameters ($R_Z = 3.3\text{ k}\Omega, R_{\text{SOURCE}} = 30\ \Omega$), completely masking the uncompensated hardware configuration of the Tandem channel.
3. Cross-channel disturbance assertions evaluated only the 5 ms settled residual (`v_step_res_mv <= 1.0 mV`), omitting the peak disturbance assertion (`peak_v_step_dev_mv <= 5.0 mV`) and allowing large transient excursions to pass silently.

### 1.1 The Multi-Agent Adversarial Verification Model

To ensure no agent's report was taken for granted, this investigation executed a multi-stage verification pipeline:
- **Phase 1 (Deep Subsystem Evaluation):** Independent parallel subagents evaluated specific functional aspects of the schematic against physical operating extremes (ENV-05, DYN-01 through DYN-04, ACC-01 through ACC-04).
- **Phase 2 (Adversarial Red-Team Audits):** Separate red-team subagents audited every claim produced in Phase 1 to challenge assumptions, isolate simulation artifacts (such as numerical solver chatter, impedance loading, single-ended vs differential probing), and stress-test areas claimed to be "working".
- **Phase 3 (Ground-Truth Time-Domain & Root-Cause Reconciliation):** Claims were reconciled against transient simulations, Middlebrook/Tian dual-injection loop-gain analyses, logarithmic decrement ringing measurements, and exact schematic netlist traces.

---

## 2. Aspect 1: Perovskite Analog Channel (`Channel_P.kicad_sch`, `channels.json`)

### 2.1 What Is Working (Verified Boundaries)
- **Full-Scale Sweep Mode Compliance (ACC-04 / Proposal P1):**
  - Commanding $V_{\text{SET}} = 0.000\text{ V}$ with `SWEEP_EN = 1` pulls cell terminal voltage to $+0.080\text{ mV}$ at full short-circuit current ($I_{\text{sc}} = 3.0\text{ mA}$), providing $+2.92\text{ mV}$ margin against the $3.0\text{ mV}$ ceiling.
  - Stress testing across cold/hot corners ($-15^\circ\text{C}$ to $+65^\circ\text{C}$), supply voltage ($3.135\text{--}3.465\text{ V}$), maximum harness resistance ($1.2\ \Omega$), and harness inductance ($2\ \mu\text{H}$) confirms zero loss of compliance ($V_{\text{cell}} \le +0.095\text{ mV}$).
  - MOSFET $Q_{100}$ (DMN2024) operates with $> 113.8\text{ mV}$ drain-to-source reserve margin, preventing saturation.
- **Hold Mode Regulation at Normal Voltages (REG-01):**
  - Channel holds nominal $50\%\ V_{\text{oc}}$ ($600\text{ mV}$) with $< 0.01\text{ mV}$ DC error and $> 45\text{ dB}$ DC loop gain.
  - Sinks photocurrent cleanly down to $120\text{ mV}$ terminal voltage.
- **DC Common-Mode Rejection:**
  - Inverting and non-inverting DC divider networks ($R_{101}=499\text{ k}\Omega, R_{102}=698\text{ k}\Omega$ vs $R_{103}=499\text{ k}\Omega, R_{104}=698\text{ k}\Omega$) match to 0.1%, rejecting common-mode ground offset up to $V_{\text{BIAS}} = 0.250\text{ V}$.

### 2.2 Potential Issues & Deficiencies Found

```
+----------------------------------------------------------------------------------------------------+
| Issue 1.1: Phase Margin Collapse with Realistic Cell Capacitance (CONFIRMED REAL HARDWARE BUG)     |
+----------------------------------------------------------------------------------------------------+
```
- **Specification Violated:** DYN-01 ($\text{PM} \ge 60.0^\circ, f_c \le 1000\text{ Hz}$).
- **Operating Conditions:** Perovskite cell holding at MPP ($V_{\text{cell}} = 1.054\text{ V}, I_{\text{cell}} = 2.85\text{ mA}$) with realistic junction capacitance ($C_J = 1\ \mu\text{F}$ to $10\ \mu\text{F}$ per ENV-05).
- **Quantitative Finding:**
  - Small-Signal Tian / Middlebrook Loop Gain:
    - At $C_J = 100\text{ nF}$: $f_c = 1547.4\text{ Hz}$, $\text{PM} = 37.1^\circ$ (FAIL DYN-01).
    - At $C_J = 1\ \mu\text{F}$: $f_c = 516.8\text{ Hz}$, **$\text{PM} = 14.87^\circ$** (SEVERE FAILURE).
    - At $C_J = 10\ \mu\text{F}$: $f_c = 158.1\text{ Hz}$, **$\text{PM} = 5.35^\circ$** (NEAR-OSCILLATORY).
  - Ground-Truth Time-Domain Verification:
    - A 10 mV setpoint step around MPP with $C_J = 1\ \mu\text{F}$ produces severe underdamped ringing:
      - Ringing Frequency: $485.4\text{ Hz}$
      - Logarithmic Decrement Damping: $\zeta = 0.134 \implies \text{PM}_{\text{equiv}} = 15.3^\circ$
      - Percentage Overshoot: $M_p = 72.8\%$ ($Q = 3.76$)
- **Root Cause Analysis:**
  The Perovskite solar cell's dynamic shunt resistance ($R_{\text{sh}} \approx 100\text{ k}\Omega$) and junction capacitance ($C_J = 1\ \mu\text{F}$) form a plant pole at $f_p = 1 / (2\pi R_{\text{sh}} C_J) \approx 1.59\text{ Hz}$. Cascaded with the op-amp integrator pole at $0\text{ Hz}$, the loop phase drops to $-180^\circ$ by $10\text{ Hz}$. The lead zero formed by $R_{113} C_{100} = 3.3\text{ k}\Omega \times 47\text{ nF}$ is located at $f_z = 1026\text{ Hz}$. Because the plant gain causes loop crossover to occur at $516\text{ Hz}$ ($1\ \mu\text{F}$) and $158\text{ Hz}$ ($10\ \mu\text{F}$), the loop crosses $0\text{ dB}$ *before* the lead zero can restore phase lead.
- **Adversarial Reconciliation:**
  Evaluator's claim was challenged as a potential impedance loading artifact of the Tian injection point. Red-team re-simulated Tian injection at `GATE_INJ`, Middlebrook injection at `VMEAS`, and time-domain log-decrement ringing. All three methods yielded consistent results ($\text{PM} \approx 14.8^\circ\text{--}15.3^\circ$). Confirmed as a physical circuit deficiency.

```
+----------------------------------------------------------------------------------------------------+
| Issue 1.2: Crossover Frequency Explosion at Low Capacitance (CONFIRMED REAL BUG)                   |
+----------------------------------------------------------------------------------------------------+
```
- **Specification Violated:** DYN-01 ($f_c \le 1000\text{ Hz}$).
- **Operating Conditions:** Perovskite small cell coupon with $C_J = 1.0\text{ nF}$.
- **Quantitative Finding:** $f_c = 4891.2\text{ Hz}$ with $\text{PM} = 64.2^\circ$. While phase margin is preserved, crossover exceeds the sub-kilohertz bandwidth ceiling by nearly $5\times$, allowing high-frequency switched-mode ripple and ADC kickback to enter the analog servo loop.

```
+----------------------------------------------------------------------------------------------------+
| Issue 1.3: DYN-02 Settling Time Failure Across All Capacitances (CONFIRMED REAL BUG)               |
+----------------------------------------------------------------------------------------------------+
```
- **Specification Violated:** DYN-02 (Settling time $\le 1.0\text{ ms}$ to within $\pm 0.1\%\ \text{FS} = 1.2\text{ mV}$).
- **Quantitative Finding:** Adjacent $50\text{ mV}$ step settling times:
  - $C_J = 1\text{ nF}$: $1.12\text{ ms}$ ($+12\%$ over limit)
  - $C_J = 100\text{ nF}$: $1.73\text{ ms}$ ($+73\%$ over limit)
  - $C_J = 1\ \mu\text{F}$: $11.34\text{ ms}$ ($11.3\times$ over limit)
  - $C_J = 10\ \mu\text{F}$: $40.0\text{ ms}$ ($40\times$ over limit)

```
+----------------------------------------------------------------------------------------------------+
| Issue 1.4: Reverse-Voltage Floor Violation (-145.6 mV) (CONFIRMED REAL WITH NUANCE)                |
+----------------------------------------------------------------------------------------------------+
```
- **Specification Violated:** DYN-03 (Cell terminal voltage must remain $\ge -20.0\text{ mV}$ under all transient conditions to prevent perovskite cell degradation).
- **Operating Conditions:** Full-scale step from $V_{\text{cell}} = 1.200\text{ V} \to 0.000\text{ V}$ with fast DAC transition edge ($1\ \mu\text{s}$).
- **Quantitative Finding:**
  - With $1\ \mu\text{s}$ edge: $V_{\text{cell,min}} = -145.6\text{ mV}$ (breaches $-20\text{ mV}$ limit by $125.6\text{ mV}$).
  - With $20\ \mu\text{s}$ edge (unfiltered DAC8831): $V_{\text{cell,min}} = -118.2\text{ mV}$ (FAIL).
  - With $100\ \mu\text{s}$ edge: $V_{\text{cell,min}} = -54.7\text{ mV}$ (FAIL).
  - With $500\ \mu\text{s}$ edge: $V_{\text{cell,min}} = -16.4\text{ mV}$ (PASS).
  - With $1.0\text{ ms}$ firmware ramp: $V_{\text{cell,min}} = -1.2\text{ mV}$ (PASS).
- **Adversarial Reconciliation:**
  The evaluator's $-145.6\text{ mV}$ spike is physical for an unshaped setpoint step. However, firmware soft setpoint ramping ($\ge 500\ \mu\text{s}$, per ACQ-05) prevents the spike in normal operation. The underlying issue remains an underdamped analog loop that rings whenever high-frequency spectral content is presented to the setpoint.

```
+----------------------------------------------------------------------------------------------------+
| Issue 1.5: VBIAS Ripple Amplification (+17.3 dB) (CONFIRMED REAL)                                 |
+----------------------------------------------------------------------------------------------------+
```
- **Specification Impact:** Signal-to-noise degradation under noisy power reference conditions.
- **Quantitative Finding:** Injecting a $20\text{ mV}_{\text{pp}}$ $1\text{ kHz}$ ripple on $V_{\text{BIAS}}$ results in $146.4\text{ mV}_{\text{pp}}$ ripple across the cell terminals ($+17.29\text{ dB}$, or $7.32\times$ amplification).
- **Root Cause:** $C_{106}$ ($47\text{ nF}$) and $R_{114}$ ($3.3\text{ k}\Omega$) connect $V_{\text{BIAS}}$ directly to the non-inverting input of error integrator $U_{100B}$, while the inverting input connects to $V_{\text{SET}}$. Because the closed-loop transfer function has high resonance ($Q \approx 3.76$ at $485\text{ Hz}$), high-frequency ripple on $V_{\text{BIAS}}$ excites loop peaking and transfers directly to the cell without common-mode cancellation.

```
+----------------------------------------------------------------------------------------------------+
| Issue 1.6: Hold Mode Dropout Below 115 mV (SPECIFICATION CLARIFICATION / PHYSICAL BOUNDARY)        |
+----------------------------------------------------------------------------------------------------+
```
- **Evaluation Status:** Not a specification violation; expected single-quadrant physical boundary.
- **Details:** At $I_{\text{sc}} = 3.0\text{ mA}$, the passive series drop across $R_{\text{source}} = 30\ \Omega$ is $90\text{ mV}$, plus $R_{\text{shunt}} = 3.01\ \Omega$ ($9\text{ mV}$), return switch $R_{\text{on}} = 1.2\ \Omega$ ($3.6\text{ mV}$), and harness resistance ($2\times 0.25\ \Omega = 1.5\text{ mV}$). The total IR drop is $104.1\text{ mV}$. Adding the MOSFET minimum saturation voltage ($V_{\text{DS,sat}} \approx 10\text{ mV}$), the channel cannot regulate cell voltage below $114\text{ mV}$ in Hold mode without a negative supply rail.
- Requirement REG-01 requires holding at $50\%\ V_{\text{oc}} = 600\text{ mV}$, which passes with $> 480\text{ mV}$ margin.

---

## 3. Aspect 2: Tandem Analog Channel (`Channel_T.kicad_sch`, `channels.json`)

### 3.1 What Is Working (Verified Boundaries)
- **Sweep Mode Compliance (ACC-04 / Proposal P1):**
  - Terminal voltage pulls down to $+0.040\text{ mV}$ at $17\text{ mA}$ and $+0.050\text{ mV}$ at $20\text{ mA}$ (full scale), complying with the revised Proposal P1 ceiling ($1.5\text{ mV}$).
- **Voltage Sense Attenuation:**
  - Divider network ($R_{101}=499\text{ k}\Omega, R_{\text{fb,eff}}=174\text{ k}\Omega$) provides $0.3487\times$ scaling. Across $0\text{--}6.0\text{ V}$ cell range, $V_{\text{MEAS}}$ spans $0.250\text{ V}$ to $2.342\text{ V}$, well within the linear common-mode range of $U_{100A}$ (OPA333: $0.18\text{ V}$ to $2.34\text{ V}$).
- **Hold Mode Regulation at Normal Voltages:**
  - Holds cleanly at MPP ($4.471\text{ V}$) and $50\%\ V_{\text{oc}}$ ($2.80\text{ V}$).

### 3.2 Potential Issues & Deficiencies Found

```
+----------------------------------------------------------------------------------------------------+
| Issue 2.1: Complete Loss of Damping (RZ = 0) & Negative Phase Margin (CONFIRMED CRITICAL BUG)      |
+----------------------------------------------------------------------------------------------------+
```
- **Specification Violated:** DYN-01 ($\text{PM} \ge 60.0^\circ, f_c \le 1000\text{ Hz}$).
- **Operating Conditions:** Tandem channel holding at MPP ($V_{\text{cell}} = 4.471\text{ V}, I_{\text{cell}} = 17\text{ mA}$) and low bias ($V_{\text{cell}} = 2.0\text{ V}$).
- **Quantitative Finding:**
  - In `Channel_T.kicad_sch` and `channels.json`, lead-lag damping resistors $R_{213}$ and $R_{214}$ are omitted ($R_Z = 0, R_{Z,\text{plus}} = 0$).
  - Small-Signal Dual-Injection Loop Gain:
    - At Nominal MPP ($4.471\text{ V}$): $f_c = 7534.7\text{ Hz}$, **$\text{PM} = -3.8^\circ$** (UNSTABLE).
    - At Low Bias ($2.0\text{ V}$): $f_c = 7898.7\text{ Hz}$, **$\text{PM} = -37.2^\circ$** (HIGHLY UNSTABLE).
    - At $C_J = 1\ \mu\text{F}$ / $10\ \mu\text{F}$: phase margin collapses to $<-45^\circ$.
  - Ground-Truth Time-Domain Verification:
    - Running transient step simulation with $R_Z = 0$ results in a **$5.18\text{ V}$ rail-to-rail limit-cycle oscillation** (`v_tail_ripple_mv: 5176.4 mV`).
    - Note on solver behavior: If pre-biased exactly at DC equilibrium with zero perturbation, ngspice reports a flat trace because linear small-signal negative phase margin sits at an unstable equilibrium point. However, injecting any perturbation (a $10\text{ mV}$ step or noise) immediately triggers persistent rail-to-rail oscillation, causing ngspice convergence failure unless timestep is severely throttled.
- **Root Cause & Component Sweep Exploration:**
  - Reducing source degeneration from $R_{\text{SOURCE}} = 5.1\ \Omega$ to $2.0\ \Omega$ increased MOSFET transconductance gain, pushing crossover from $783\text{ Hz}$ to $7.5\text{ kHz}$.
  - Sweeping $R_Z$ alone with existing $R_{\text{INT}} = 20\text{ k}\Omega, C_{\text{INT}} = 22\text{ nF}$:
    - $R_Z = 500\ \Omega \implies f_c = 8049\text{ Hz}, \text{PM} = 21.4^\circ$
    - $R_Z = 1500\ \Omega \implies f_c = 11642\text{ Hz}, \text{PM} = 38.4^\circ$
    - $R_Z = 3300\ \Omega \implies f_c = 18480\text{ Hz}, \text{PM} = 29.8^\circ$
    - *Result: No single value of $R_Z$ alone can satisfy both $\text{PM} \ge 60^\circ$ and $f_c \le 1.0\text{ kHz}$ because the lead zero increases high-frequency gain.*
  - Multi-parameter tuning exploration confirms that restoring stability requires increasing the integrator time constant:
    - $R_{\text{INT}} = 20\text{ k}\Omega, C_{\text{INT}} = 470\text{ nF}, R_Z = 0\ \Omega \implies f_c = 727.4\text{ Hz}, \text{PM} = 78.2^\circ$ (PASSES DYN-01).
- **Adversarial Reconciliation:**
  Evaluator's claim of negative phase margin is fully verified. Unit tests masked this because `capacitance_corners.cir` hardcoded $R_Z = 3.3\text{ k}\Omega$ and $R_{\text{SOURCE}} = 30\ \Omega$.

```
+----------------------------------------------------------------------------------------------------+
| Issue 2.2: Hold Mode Regulation Floor at 2.0 V (CONFIRMED REAL PHYSICAL BOUNDARY)                  |
+----------------------------------------------------------------------------------------------------+
```
- **Specification Impact:** In Hold mode, commanding cell voltage below $2.0\text{ V}$ at full current ($17\text{ mA}$) fails because the return path is connected to $V_{\text{COMP}} = 0.250\text{ V}$.
- At $17\text{ mA}$, the drop across $R_{\text{SOURCE}} = 2.0\ \Omega$ ($34\text{ mV}$), $R_{\text{shunt}} = 0.511\ \Omega$ ($8.7\text{ mV}$), and switch $R_{\text{on}} = 1.2\ \Omega$ ($20.4\text{ mV}$) leaves insufficient $V_{\text{DS}}$ across $Q_{100}$ to stay out of subthreshold cutoff when sinking to $V_{\text{COMP}}$.
- In Sweep mode (`SWEEP_EN = 1`), the return is grounded and regulation succeeds down to $+0.040\text{ mV}$.

---

## 4. Aspect 3: Compliance Booster & Power Subsystem (`Power_Reference.kicad_sch`, `booster.cir`)

### 4.1 What Is Working (Verified Boundaries)
- **Composite Loop Stability & Margins:**
  - Dual-loop composite amplifier maintains **$\text{PM} \ge 83.5^\circ$** across all load levels ($0\text{--}25\text{ mA}$), supply rails ($3.135\text{--}3.465\text{ V}$), and temperatures ($-15^\circ\text{C}$ to $+65^\circ\text{C}$). Nominal phase margin is $86.1^\circ$.
  - Stability is fully robust against passive component tolerances: varying $C_6$ ($22\text{ nF}$) by $\pm 20\%$ yields $\text{PM} \ge 84.8^\circ$; varying bulk reservoir capacitor ESR from $1\text{ m}\Omega$ to $1.0\ \Omega$ yields $\text{PM} \ge 84.1^\circ$.
- **Load Step & Release Dynamics:**
  - A $25\text{ mA}$ load step produces peak droop of $-6.49\text{ mV}$ (well within the $\le 20.0\text{ mV}$ ceiling).
  - A $25\text{ mA}$ load release with $R_{12} = 100\ \Omega$ bleed resistor produces peak overshoot of $+6.50\text{ mV}$ (within $\le 20.0\text{ mV}$).
  - Settling time is $0.44\text{ ms}$; residual error at $1\text{ ms}$ is $+0.076\text{ mV}$ (passing DYN-03 $\le 1.0\text{ mV}$ with $> 92\%$ margin).
- **Simultaneous Multi-Channel Step (42 mA Stress):**
  - Stepping Tandem ($17\text{ mA}$) and Perovskite ($25\text{ mA}$) simultaneously ($42\text{ mA}$ total) causes peak droop of **$-10.91\text{ mV}$**, maintaining a $+9.09\text{ mV}$ ($45.5\%$) safety margin to the $20\text{ mV}$ limit.
  - Pass transistor $Q_1$ (MMBT3904) remains active ($V_{\text{CE}} = 3.04\text{ V}$), and driver op-amp $U_1$ (OPA2310) retains $2.23\text{ V}$ of headroom to the positive rail.
- **Quiescent Power Consumption (PWR-01):**
  - Sinks $2.5\text{ mA}$ bleed through $R_{12} = 100\ \Omega$, consuming $8.80\text{ mW}$ total quiescent power from $3.3\text{ V}$ (passing PWR-01 $\le 50\text{ mW}$ with $82.4\%$ margin).
- **Bandwidth Compliance (Adversarially Verified):**
  - Outer loop crossover frequency is $719\text{ Hz}$ ($\text{PM} = 85.5^\circ$), satisfying sub-kilohertz channel targets. Complete loop crossover of $110\text{--}240\text{ kHz}$ complies with Proposal P8's revised $500\text{ kHz}$ ceiling for the booster power stage.

### 4.2 Potential Issues & Deficiencies Found
- **No Hardware Deficiencies Found in Booster Loop:**
  The compliance booster circuit is verified as the most robust analog block in the instrument.

---

## 5. Aspect 4: Return Path Switching & Inductive Harness Transients (`ts5a3159.cir`)

### 5.1 What Is Working (Verified Boundaries)
- **Break-Before-Make (BBM) with Soft-Ramp:**
  - With firmware soft setpoint ramping (ACQ-05), toggling the return switch (TS5A3159) across break intervals ($1\text{--}5\text{ ns}$) and charge injections ($2\text{--}6\text{ pC}$) induces minimal perturbation:
    - Nominal harness ($50\text{ nH}$): peak kick $= 1.92\text{ mV}$ (passes DYN-03 $\le 20\text{ mV}$).
    - Worst-case harness ($2\ \mu\text{H}$ per lead): peak kick $= 0.83\text{ mV}$ (passes DYN-03).
- **Voltage Stress & Breakdown Margins:**
  - Under worst-case inductive load ($2\ \mu\text{H}$), transient peak voltages are:
    - MOSFET Drain: $V_{\text{DRAIN,max}} = 5.46\text{ V} \ll 20.0\text{ V}$ rating (DMN2024 margin: $+14.54\text{ V}$).
    - Switch Source Pin: $V_{\text{SOURCE,max}} = 0.36\text{ V} \ll 6.0\text{ V}$ rating (TS5A3159 margin: $+5.64\text{ V}$).
    - Breakdown ratings are never exceeded.

### 5.2 Potential Issues & Deficiencies Found

```
+----------------------------------------------------------------------------------------------------+
| Issue 4.1: Hard-Switching Overvoltage Surge (+538.7 mV) (CONFIRMED REAL)                           |
+----------------------------------------------------------------------------------------------------+
```
- **Specification Violated:** DYN-03 ($V_{\text{cell}}$ must not exceed $V_{\text{oc}} + 20\text{ mV}$).
- **Operating Conditions:** Toggling `SWEEP_EN` at full load ($17\text{ mA}$) without setpoint pre-ramping.
- **Quantitative Finding:** Sudden release of `SWEEP_EN` pinches off MOSFET gate voltage, dumping full photocurrent into cell junction capacitance ($170\text{ V/ms}$ rate of rise), generating a **$+538.7\text{ mV}$ overvoltage surge** before the loop recovers.
- **Operational Requirement:** Hard switching at full current is prohibited. Firmware soft setpoint ramping (ACQ-05 / Package F4) is strictly required to prevent cell damage.

---

## 6. Aspect 5: Multi-Channel Cross-Talk & Ground Coupling (`coupled_channels.cir`)

### 6.1 What Is Working (Verified Boundaries)
- **Open-Circuit Immune Hold:**
  - When the victim channel is held at $V_{\text{oc}}$ ($1.200\text{ V}$ for Perovskite), cross-channel coupling from Tandem stepping $0 \leftrightarrow 17\text{ mA}$ is **$0.00\text{ mV}$**. At open circuit, the MOSFET is cut off ($g_m \approx 0$), isolating the channel entirely from $V_{\text{COMP}}$ disturbances.
- **Differential MPP Hold Settling:**
  - Probed differentially at remote cell terminals via Kelvin connections, Perovskite held at MPP ($1.054\text{ V}$) recovers from a Tandem $17\text{ mA}$ step with a **$1\text{ ms}$ residual of $0.006\text{ mV}$**, passing the DYN-04 residual limit ($\le 1.0\text{ mV}$) with $> 99\%$ margin.

### 6.2 Potential Issues & Deficiencies Found

```
+----------------------------------------------------------------------------------------------------+
| Issue 5.1: Cross-Channel 95 mV Disturbance Claim (REFUTED AS PROBING ARTIFACT & UNCOMPENSATED RING) |
+----------------------------------------------------------------------------------------------------+
```
- **Claim Under Audit:** Evaluator claimed Tandem stepping $0 \leftrightarrow 17\text{ mA}$ induces a $94.9\text{ mV}\text{--}95.6\text{ mV}$ peak disturbance on Perovskite, violating DYN-04 by $19\times$.
- **Adversarial Audit Verdict: REFUTED AS PROBING ARTIFACT.**
  - **Measurement Artifact:** The evaluator's $95\text{ mV}$ figure was measured single-ended between the cell positive terminal and board ground. Large return currents through harness and PCB traces shift local ground potentials. When probed differentially across remote Kelvin sense terminals (`CELL_P - CELL_M`), the true peak disturbance across the cell is **$26.33\text{ mV}$**.
  - **Loop Peaking Interaction:** The remaining $26.33\text{ mV}$ peak kick occurs because Perovskite's underdamped loop ($Q \approx 3.76$) rings when $V_{\text{COMP}}$ drops by $6.5\text{ mV}$. When the Perovskite loop is properly damped, the differential kick drops to $< 0.36\text{ mV}$.
- **Architectural Resolution:** Firmware sweep staggering (holding idle channels at $V_{\text{oc}}$ while one channel sweeps) completely eliminates cross-channel coupling without hardware modifications.

---

## 7. Aspect 6: Analog Readout Chain (`Readout.kicad_sch`)

### 7.1 What Is Working (Verified Boundaries)
- **ADS8866 Sampling Kickback:**
  - Sampling charge kickback from the ADS8866 SAR ADC settles through the OPA2310 buffer to $< 0.004\text{ LSB}$ ($< 0.15\ \mu\text{V}$), orders of magnitude below the $0.25\text{ LSB}$ error budget.
- **Amplifier Linear Headroom:**
  - Current sense amplifier (INA190A4) output provides $> 910\text{ mV}$ margin to $3.3\text{ V}$ and $> 200\text{ mV}$ margin to ADC full scale ($2.560\text{ V}$).

### 7.2 Potential Issues & Deficiencies Found

```
+----------------------------------------------------------------------------------------------------+
| Issue 7.1: Voltage Sense Divider Leakage Current (0.835 µA) (CONFIRMED REAL, FIRMWARE COMPENSABLE) |
+----------------------------------------------------------------------------------------------------+
```
- **Quantitative Finding:** Differential sense divider ($499\text{ k}\Omega + 698\text{ k}\Omega = 1.197\text{ M}\Omega$) draws $0.835\ \mu\text{A}$ at $1.0\text{ V}$ from `SENSE_P`. This current bypasses $R_{\text{shunt}}$, consuming $13.9\%$ of the ACC-02 current measurement allowance ($6.0\ \mu\text{A}$).
- **Mitigation:** Because divider resistance is deterministic, firmware can subtract $I_{\text{leak}} = V_{\text{meas}} / 1.197\text{ M}\Omega$, reducing uncalibrated residual error to $< 0.008\ \mu\text{A}$ ($0.13\%$ of budget).

```
+----------------------------------------------------------------------------------------------------+
| Issue 7.2: INA190 Reverse Saturation Floor (FEATURE OF SINGLE-QUADRANT SINK)                       |
+----------------------------------------------------------------------------------------------------+
```
- **Quantitative Finding:** INA190 saturates at $V_{\text{OL}} \approx 5\text{ mV}$, clipping negative current measurement at $-0.407\text{ mA}$ (Ch P) and $-2.397\text{ mA}$ (Ch T).
- **Audit Verdict:** Consistent with single-quadrant current sink architecture; solar cells generate forward photocurrent.

---

## 8. Automated Test Suite Blind Spots Uncovered

| Test Suite / Script | Apparent Result | Underlying Reality | Root Cause of Blind Spot |
| :--- | :--- | :--- | :--- |
| `test_channel_loop_gain.py` | PASS | Perovskite collapses to $\text{PM} = 14.8^\circ$ ($1\ \mu\text{F}$) and $5.3^\circ$ ($10\ \mu\text{F}$) | Evaluated synthetic $400\ \Omega$ Norton source with $C_J = 0\text{ F}$, hiding the cell plant pole. |
| `capacitance_corners.cir` | PASS | Tandem hardware is unstable ($\text{PM} = -3.8^\circ$, $5.18\text{ V}$ rail-to-rail oscillation) | Hardcoded stale Perovskite parameters ($R_Z = 3.3\text{ k}\Omega, R_{\text{SOURCE}} = 30\ \Omega$), masking true Tandem schematic values. |
| `coupled_disturbance.py` | PASS | Tandem step creates $26.33\text{ mV}$ peak disturbance on Perovskite | Asserted only 5 ms settled residual (`v_step_res_mv <= 1.0 mV`), omitting the peak disturbance check (`peak_v_step_dev_mv <= 5.0 mV`). |
| `test_return_switch.py` | PASS | Hard switching at full current produces $+538.7\text{ mV}$ cell overvoltage surge | Switched with cell at zero current or ideal voltage source without $2\ \mu\text{H}$ harness inductance. |

---

## 9. Comprehensive Synthesis Matrix

| Aspect / Subsystem | What Is Working (Verified Boundaries) | Potential Issues Found | Audit Verdict |
| :--- | :--- | :--- | :--- |
| **Perovskite Channel** | Sweep compliance ($+0.080\text{ mV}$ at $3.0\text{ mA}$); Hold mode regulation down to $120\text{ mV}$; DC CMRR. | Phase margin collapse ($14.9^\circ$ at $1\ \mu\text{F}$, $5.4^\circ$ at $10\ \mu\text{F}$); Settling failure ($11.3\text{--}40\text{ ms}$); $V_{\text{BIAS}}$ noise amplification ($+17.3\text{ dB}$); Reverse spike ($-145.6\text{ mV}$). | **CONFIRMED CRITICAL BUGS** (Stability & Settling) |
| **Tandem Channel** | Sweep compliance ($+0.040\text{ mV}$ at $17\text{ mA}$); Sense divider dynamic range ($0\text{--}6.0\text{ V}$). | Complete lack of damping ($R_Z=0$); Negative phase margin ($-3.8^\circ$ at MPP, $-37.2^\circ$ at $2.0\text{ V}$); $5.18\text{ V}$ transient limit cycles; Hold dropout below $2.0\text{ V}$. | **CONFIRMED CRITICAL BUG** (Hardware Unstable) |
| **Compliance Booster** | Complete loop $\text{PM} \ge 83.5^\circ$; Load step droop $-6.49\text{ mV}$; Load release $+6.50\text{ mV}$; Settling $< 0.44\text{ ms}$; 42 mA multi-channel droop $-10.91\text{ mV}$; Quiescent power $8.80\text{ mW}$. | None. | **VERIFIED FULLY ROBUST** |
| **Return Switching** | BBM switching kick $< 1.92\text{ mV}$; Transistor breakdown margins ($V_{\text{DS,max}} = 5.46\text{ V} \ll 20\text{ V}$, $V_{\text{SW,max}} = 0.36\text{ V} \ll 6.0\text{ V}$). | Hard switching at full load spikes terminal voltage by $+538.7\text{ mV}$. | **CONFIRMED HAZARD** (Firmware Soft-Ramp Required) |
| **Cross-Channel Coupling** | Holding victim at $V_{\text{oc}}$ gives $0.00\text{ mV}$ coupling; Differential MPP residual settles to $0.006\text{ mV}$ at 1 ms. | Initial 95 mV disturbance claim was a probing artifact; true differential kick is $26.33\text{ mV}$ (aggravated by Perovskite loop underdamping). | **REFUTED AS PROBING ARTIFACT** (True Peak $26.33\text{ mV}$) |
| **Analog Readout** | ADC sampling kickback $< 0.004\text{ LSB}$; INA190 output headroom $> 910\text{ mV}$. | Sense divider draws $0.835\ \mu\text{A}$ leakage bypassing $R_{\text{shunt}}$ ($13.9\%$ of ACC-02 budget); INA190 reverse saturation floor. | **CONFIRMED REAL** (Firmware Compensable) |

---

## 10. Recommended Next Steps for Future Iterations

1. **Retune Analog Control Loops (Hardware):**
   - For Perovskite: Shift lead zero $R_{113} C_{100}$ lower in frequency (e.g., $R_{113} = 10\text{ k}\Omega, C_{100} = 47\text{ nF}$ or retune $C_{\text{INT}}$) to restore $\text{PM} \ge 60^\circ$ and $\zeta \ge 0.707$ with $1\ \mu\text{F}$ to $10\ \mu\text{F}$ cells.
   - For Tandem: Add damping resistors ($R_{213}, R_{214}$) and retune integrator capacitor ($C_{200} \ge 470\text{ nF}$) to bring crossover below $1.0\text{ kHz}$ and phase margin above $60^\circ$.
2. **Remediate Automated Test Decks (Simulation):**
   - Remove hardcoded parameters in `capacitance_corners.cir` to pull true values dynamically from `channels.json`.
   - Update `test_channel_loop_gain.py` to test with realistic cell junction capacitances ($100\text{ nF}, 1\ \mu\text{F}, 10\ \mu\text{F}$).
   - Add peak disturbance assertions (`peak_v_step_dev_mv <= 5.0 mV`) to `coupled_disturbance.py`.
3. **Firmware Safeguards:**
   - Enforce mandatory setpoint soft-ramping ($\ge 500\ \mu\text{s}$) prior to return switch toggling.
   - Implement staggered sweeps (holding idle channels at $V_{\text{oc}}$) during multi-channel operation.
   - Implement software divider leakage cancellation ($I_{\text{true}} = I_{\text{meas}} - V_{\text{meas}} / 1.197\text{ M}\Omega$).
