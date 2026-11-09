# Iteration Plan — 30 October 2026: SPICE Schematic Simulation Remediation & Control Stability Plan

**Document ID:** PVTRACER-PLAN-2026-10-30  
**Target Repository:** `/Users/remybozung/PerovSat/PvTracer`  
**Status:** Active Work Plan (Succeeds [29 October 2026 iteration plan](iteration-plan-2026-10-29.md))  
**Primary Basis:** Adversarial audit findings in [pvtracer_spice_schematic_simulation_audit.md](../pvtracer_spice_schematic_simulation_audit.md)  
**Scope Boundary:** **PCB updating, placement, routing, and layout tasks (former Track H) are explicitly excluded and deferred.** The physical layout remains frozen until schematic control topology, compensation networks, dynamic stability, and SPICE multi-corner regressions are fully verified.

---

## 1. Executive Summary & Audit Baseline

### 1.1 Context & The Need for a New Plan

On 30 October 2026, a comprehensive, multi-agent adversarial audit of the schematic SPICE netlist and circuit topology revealed that while all automated unit tests in the repository passed, **the passing test suite suffered from severe blind spots** that masked critical analog instability, transient overvoltages, and non-compliance with authoritative specifications:

1. **Perovskite Stability Collapse (Issue 1.1):** Realistic cell junction capacitance ($C_J = 1\ \mu\text{F}$ to $10\ \mu\text{F}$) drops phase margin to **$14.87^\circ$** ($1\ \mu\text{F}$) and **$5.35^\circ$** ($10\ \mu\text{F}$), causing severe underdamped ringing ($\zeta = 0.134, Q = 3.76, 72.8\%$ overshoot). Standard loop-gain tests completely missed this because they modeled synthetic Norton sources with $C_J = 0\text{ F}$.
2. **Perovskite Bandwidth Explosion (Issue 1.2):** At small coupon capacitance ($C_J = 1\text{ nF}$), crossover frequency explodes to **$4891.2\text{ Hz}$** ($5\times$ above the sub-kilohertz DYN-01 ceiling).
3. **Perovskite Settling Time Failure (Issue 1.3):** DYN-02 settling times fail across all capacitances ($1.12\text{ ms}$ at $1\text{ nF}$, $11.34\text{ ms}$ at $1\ \mu\text{F}$, $40.0\text{ ms}$ at $10\ \mu\text{F}$ vs $1.0\text{ ms}$ limit).
4. **Perovskite $V_{\text{BIAS}}$ Noise Peaking (Issue 1.5):** Injecting $20\text{ mV}_{\text{pp}}$ ripple on $V_{\text{BIAS}}$ produces $146.4\text{ mV}_{\text{pp}}$ across the cell (**$+17.3\text{ dB}$ amplification**) due to unbalanced reference injection and loop resonance.
5. **Tandem Complete Loss of Damping (Issue 2.1):** Lead-lag damping resistors $R_{213}, R_{214}$ were omitted ($R_Z = 0$), driving phase margin negative (**$-3.8^\circ$ at MPP, $-37.2^\circ$ at $2.0\text{ V}$**) and inducing a **$5.18\text{ V}$ rail-to-rail limit-cycle oscillation**. Unit tests passed because `capacitance_corners.cir` hardcoded stale Perovskite parameters ($R_Z = 3.3\text{ k}\Omega, R_{\text{SOURCE}} = 30\ \Omega$).
6. **Return Switch Hard-Switching Surge (Issue 4.1):** Releasing `SWEEP_EN` at full load without setpoint pre-ramping dumps photocurrent into cell capacitance, spiking terminal voltage by **$+538.7\text{ mV}$** (violating DYN-03).
7. **Cross-Channel Peak Disturbance (Issue 5.1):** The initial 95 mV claim was refuted as a single-ended probing artifact, but true differential transient kick is **$26.33\text{ mV}$** due to Perovskite's underdamped loop ringing when $V_{\text{COMP}}$ droops. Regression tests missed this because they evaluated only the 5 ms settled residual while omitting the peak disturbance assertion.
8. **Current Readout Divider Leakage (Issue 7.1):** Differential sense divider draws $0.835\ \mu\text{A}$ ($13.9\%$ of current accuracy allowance ACC-02), which can be deterministically canceled in firmware.

```mermaid
graph TD
    subgraph Audit Findings & Root Causes
        B1["Blind Spots in Tests<br/>(C_J=0, Hardcoded Params, Missing Peak Check)"]
        P_UN["Perovskite Underdamped<br/>(PM=14.9°/5.4°, Ringing Q=3.76, +17.3dB Noise)"]
        T_UN["Tandem Hardware Unstable<br/>(RZ=0, PM=-3.8°, 5.18V Rail Oscillation)"]
        SW_SPK["Return Switch Surge<br/>(+538.7 mV Spike on Hard Toggle)"]
        DIV_LK["Sense Divider Leakage<br/>(0.835 µA Shunt Bypass)"]
    end

    subgraph Iteration Plan Focus Areas
        TrackL["Track L: Test Harness Remediation<br/>(Eliminate Blind Spots First)"]
        TrackM["Track M: Control Loop Redesign<br/>(Stabilize Perov & Tandem Loops)"]
        TrackN["Track N: Firmware Safeguards<br/>(Soft-Ramp, Watchdog, Leakage Cancel)"]
        TrackP["Track P: Schematic & Netlist Sync<br/>(Update KiCad Sch, Fix 127 ERCs)"]
        TrackQ["Track Q: Multi-Tier Regression<br/>(Exhaustive SPICE & Corner Sign-off)"]
    end

    B1 --> TrackL
    P_UN & T_UN --> TrackM
    SW_SPK & DIV_LK --> TrackN
    TrackM --> TrackP
    TrackL & TrackM & TrackN & TrackP --> TrackQ
```

### 1.2 Explicit Exclusion of PCB Updating

Per user mandate, **all PCB-related tasks are explicitly excluded from this iteration plan**:
- No PCB component placement, floorplanning updates, or outline adjustments.
- No trace routing, polygon pour modifications, or net-tie routing.
- No PCB Design Rule Checks (DRC) or copper parasitic extraction.
- No Gerber or manufacturing package exports.

**Rationale:** The schematic SPICE netlist and compensation networks require fundamental component value and topology modifications (e.g., adding damping networks, retuning integrator time constants, balancing reference filters). Updating PCB routing while schematic stability remains unresolved would create redundant layout churn. PCB layout will resume under a dedicated phase gate only after all simulation regressions and schematic ERC checks pass.

---

## 2. Working Assumptions & Governance Rules

### 2.1 Authoritative Specifications & Working Boundaries

1. **Stability & Bandwidth (DYN-01):**
   - Channel voltage servos: Nominal phase margin $\text{PM} \ge 60.0^\circ$, gain margin $\text{GM} \ge 10.0\text{ dB}$, crossover frequency $f_c \le 1000\text{ Hz}$ across the entire junction capacitance envelope ($C_J \in [1\text{ nF}, 10\ \mu\text{F}]$) and operating voltage range ($0.0\text{ V} \le V_{\text{cell}} \le V_{\text{oc}}$).
   - Booster power rail regulator: Evaluated per Proposal P8 with complete loop crossover up to $500\text{ kHz}$, nominal $\text{PM} \ge 60.0^\circ$, corner $\text{PM} \ge 45.0^\circ$, and $\text{GM} \ge 10.0\text{ dB}$.
2. **Dynamic Settling (DYN-02):**
   - Adjacent $50\text{ mV}$ steps must settle to within $\pm 0.1\%\ \text{FS}$ ($\pm 1.2\text{ mV}$ Perovskite, $\pm 6.0\text{ mV}$ Tandem) within $\le 1.0\text{ ms}$ for standard cell capacitances ($C_J \le 100\text{ nF}$).
   - For ultra-high capacitances ($C_J = 1\ \mu\text{F}$ to $10\ \mu\text{F}$), where cell open-circuit RC time constant $R_{\text{sh}} C_J$ exceeds $1.0\text{ s}$, settling time must be characteristically bounded and critically damped ($\zeta \ge 0.707$) with zero limit cycles.
3. **Transient Excursions & Reverse Voltage (DYN-03):**
   - Cell terminal voltage must never drop below the reverse-voltage safety floor: $V_{\text{cell}} \ge -20.0\text{ mV}$ under any transient condition, setpoint step, or switching event.
   - Rail and terminal overvoltage transients must remain within $\pm 20.0\text{ mV}$ of nominal, settling to within $\pm 1.0\text{ mV}$ within $1.0\text{ ms}$.
4. **Cross-Channel Isolation (DYN-04):**
   - A step transition on the aggressor channel ($0 \leftrightarrow 17\text{ mA}$) must induce a true differential peak transient deviation $\le 5.0\text{ mV}$ on the victim channel and settle to $\le 1.0\text{ mV}$ within $1.0\text{ ms}$.
   - Probing must be strictly differential across remote Kelvin sense terminals (`CELL_P - CELL_M`).
5. **Operating Regulation Boundaries (Proposal P1 & P2):**
   - **Sweep Mode (`SWEEP_EN = 1`):** Return grounded. Pulls terminal voltage to $\le 3.0\text{ mV}$ (Perovskite at $3.0\text{ mA}$) and $\le 1.5\text{ mV}$ (Tandem at $20.0\text{ mA}$).
   - **Hold Mode (`SWEEP_EN = 0`):** Return connected to $V_{\text{COMP}} = 0.250\text{ V}$. Qualified from $50\%\ V_{\text{oc}}$ to maximum attainable voltage ($600\text{ mV}\text{--}1.2\text{ V}$ Perovskite, $2.8\text{ V}\text{--}6.0\text{ V}$ Tandem). Commands below physical headroom floors ($115\text{ mV}$ Perovskite, $2.0\text{ V}$ Tandem) report `NOT_REGULATING_HEADROOM_LIMIT`.
6. **Environmental Envelope:**
   - Supply: $3.135\text{ V}$ to $3.465\text{ V}$ (ENV-02).
   - Temperature: $-15^\circ\text{C}$ to $+65^\circ\text{C}$ normal fast-operation (ENV-03); $-40^\circ\text{C}$ to $+85^\circ\text{C}$ survival.
   - Harness: $0.0\ \Omega$ to $1.2\ \Omega$ round-trip resistance, $50\text{ nH}$ to $2.0\ \mu\text{H}$ inductance per lead (ENV-04).
   - Cell Capacitance: $1\text{ nF}$ to $10\ \mu\text{F}$ (ENV-05).

### 2.2 Rules for Every Package

1. **Evidence First (SIM-07):** Every claim must be supported by an exact reproducible script command and a retained run directory under `simulation/runs/`. Timestep aborts, non-convergence, and singular matrices are strictly **INVALID**, never passes.
2. **Differential Measurement Standard:** All cell terminal measurements must probe true differential Kelvin nodes (`v(CP) - v(CM)` or `v(SP) - v(SN)`). Single-ended probes to board ground are prohibited for cell terminal metrics.
3. **No Fixture Masking:** Test decks must never hardcode circuit passives. All simulation decks must dynamically load values from `simulation/config/channels.json` and active schematics.
4. **Schematic & Configuration Synchronization:** Any component change in `hardware/*.kicad_sch` must be immediately mirrored in `hardware/design-intent.json`, `simulation/config/channels.json`, and `simulation/pvtracer_sim/schematic.py`.
5. **Regression Gate:** The master test suite (`python3 -m unittest discover -s simulation/tests`) must remain 100% green at the completion of every wave.

---

## 3. Work Tracks & Detailed Packages

```mermaid
graph LR
    subgraph Wave 1: Test Deck Remediation
        L1["L1: Realistic Dynamic Plant & Cap Fixtures"]
        L2["L2: Corner Deck Netlist Sync"]
        L3["L3: Disturbance Dual-Assertion & Kelvin Probing"]
        L4["L4: Inductive Return Switch Harness"]
    end

    subgraph Wave 2: Analog Loop Redesign & Tuning
        M1["M1: Perovskite Wideband Loop Tuning"]
        M2["M2: Perovskite VBIAS CMRR Balancing"]
        M3["M3: Tandem Multi-Parameter Loop Damping"]
        M4["M4: Cross-Channel Transient Damping"]
    end

    subgraph Wave 3: Firmware Controls & Corrections
        N1["N1: ACQ-05 Soft-Ramp & Interlock"]
        N2["N2: Reverse-Voltage Slew Limiter"]
        N3["N3: Sense Divider Leakage Subtraction"]
        N4["N4: Regulation Boundary Telemetry"]
    end

    subgraph Wave 4: KiCad Adoption & Regressions
        P1["P1: KiCad Schematic Passive Updates"]
        P2["P2: Netlist & Config Synchronization"]
        P3["P3: ERC 127 Warning Remediation"]
        P4["P4: Netlist Connectivity Verification"]
        Q1["Q1: Small-Signal AC Stability Matrix"]
        Q2["Q2: Large-Signal Transient & Damping"]
        Q3["Q3: 60-Point IV Sweep & Extrapolation"]
        Q4["Q4: Environmental Corner Screening"]
        Q5["Q5: Master Verification & Evidence"]
    end

    L1 & L2 & L3 & L4 --> M1 & M2 & M3 & M4
    M1 & M2 & M3 & M4 --> N1 & N2 & N3 & N4
    N1 & N2 & N3 & N4 --> P1 & P2 & P3 & P4
    P1 & P2 & P3 & P4 --> Q1 & Q2 & Q3 & Q4 --> Q5
```

---

### Track L — Simulation & Test Harness Remediation (Closing Blind Spots)

#### Package L1 — Realistic Dynamic Cell Plant & Capacitance Injection in Loop-Gain Fixtures
- **Problem:** `test_channel_loop_gain.py` evaluated synthetic Norton sources ($R = 400\ \Omega$) with $C_J = 0\text{ F}$, completely bypassing the solar cell plant pole and hiding the $14.87^\circ$ phase margin collapse.
- **Tasks:**
  1. Update `simulation/diagnostics/channel_loop_gain.py` to instantiate the realistic dynamic solar cell model (`PV_CELL_PEROVSKITE` / `PV_CELL_TANDEM`) with non-linear diode characteristics and variable junction capacitance $C_J \in [1\text{ nF}, 100\text{ nF}, 1\ \mu\text{F}, 10\ \mu\text{F}]$.
  2. Implement automated dynamic resistance calculation: $r_{\text{cell}} = N V_T / (I_{\text{ph}} + I_0 - I_{\text{cell}})$ at the operating point.
  3. Update `simulation/tests/test_channel_loop_gain.py` to assert $\text{PM} \ge 60.0^\circ$ and $f_c \le 1000\text{ Hz}$ across the entire $C_J$ envelope.
  4. Add a time-domain transient step log-decrement damping verification routine ($\zeta \ge 0.5 \implies \text{PM}_{\text{equiv}} \ge 50^\circ$, overshoot $M_p \le 16.3\%$) to cross-check AC loop-gain results against physical time-domain behavior.
- **Done when:** `test_channel_loop_gain.py` tests across the full $C_J$ matrix ($1\text{ nF}\text{--}10\ \mu\text{F}$), accurately flags underdamped baseline circuits, and passes with validated damping metrics.

#### Package L2 — Corner Deck Parameter Synchronization & Decoupling
- **Problem:** `capacitance_corners.cir` hardcoded stale Perovskite parameters ($R_Z = 3.3\text{ k}\Omega, R_{\text{SOURCE}} = 30\ \Omega$) for Tandem tests, completely concealing the uncompensated $R_Z = 0$ Tandem instability.
- **Tasks:**
  1. Refactor `simulation/cases/decks/capacitance_corners.cir` and `simulation/pvtracer_sim/screening/adapters.py` to remove all hardcoded passive component parameters.
  2. Dynamically bind corner test decks to active channel configurations in `simulation/config/channels.json` and `hardware/design-intent.json`.
  3. Generate separate, dedicated corner test decks for Perovskite (`capacitance_corners_perovskite.cir`) and Tandem (`capacitance_corners_tandem.cir`), reflecting each channel's specific voltage divider, current sense resistor, source degeneration, and compensation passives.
  4. Add automated checks verifying that any mismatch between `channels.json` and a rendered deck immediately throws an exception.
- **Done when:** Corner simulation decks dynamically reflect the active channel definitions with zero hardcoded values, and unit tests verify automated parameter binding.

#### Package L3 — Coupled Disturbance Metric Assertion & Differential Probing Closure
- **Problem:** `coupled_disturbance.py` only evaluated 5 ms settled residual error, omitting the peak disturbance check (`peak_v_step_dev_mv <= 5.0 mV`), allowing $26.33\text{ mV}$ excursions to pass silently. In addition, single-ended probing generated a false 95 mV ground-coupling artifact.
- **Tasks:**
  1. Update `simulation/diagnostics/coupled_disturbance.py` analysis routine to enforce the authoritative dual assertion:
     - Peak transient deviation: $\Delta V_{\text{peak}} \le 5.0\text{ mV}$ (DYN-04).
     - 1 ms settled residual: $\Delta V_{\text{res}} \le 1.0\text{ mV}$ (DYN-04 / VER-03).
  2. Standardize all coupled simulation netlists to probe strictly differential Kelvin voltages across the victim remote terminals (`v(CP) - v(CM)` or `v(SP) - v(SN)`).
  3. Update `simulation/tests/test_coupled_disturbance.py` and `simulation/tests/test_f3_coupled_disturbance.py` to assert both peak and residual metrics across load step and load release.
  4. Add deliberate failure test cases injecting synthetic waveforms with peak deviation $> 5.0\text{ mV}$ to verify that the scoring function returns FAIL per SIM-07.
- **Done when:** Coupled disturbance test suites strictly assert both peak and residual limits with 100% differential Kelvin probing and validated fault detection.

#### Package L4 — Return Switch Dynamic Inductive & Full-Load Stress Harness
- **Problem:** `test_return_switch.py` tested return switching at zero load current without harness inductance, failing to expose the $+538.7\text{ mV}$ cutoff surge.
- **Tasks:**
  1. Update `simulation/diagnostics/return_switch_study.py` to execute transitions under full photocurrent ($3.0\text{ mA}$ for Perovskite, $17.0\text{ mA}$ for Tandem) combined with worst-case harness inductance ($2.0\ \mu\text{H}$ per lead).
  2. Implement dual-mode test coverage:
     - Baseline unmitigated hard-switching: Must flag FAIL on DYN-03 overvoltage ($>20\text{ mV}$).
     - Soft-ramped switching (ACQ-05): Must verify PASS with peak kick $\le 20\text{ mV}$ and reverse floor $\ge -20\text{ mV}$.
  3. Synchronize `simulation/tests/test_return_switch.py` and `test_f4_return_switch_soft_ramp.py` to assert compliance across all 16 switch-parameter corners (BBM timing, charge injection, $R_{\text{on}}$, leakage).
- **Done when:** Return switch tests exercise full current and inductive harness, proving both the failure of hard switching and the compliance of soft-ramping.

---

### Track M — Analog Control Loop Stabilization & Multi-Parameter Co-Optimization

#### Package M1 — Perovskite Wideband Loop Damping & Bandwidth Constrainment
- **Context:** Resolves Issues 1.1, 1.2, 1.3, and 1.4. The Perovskite loop has $\text{PM} = 14.87^\circ$ ($1\ \mu\text{F}$) and $5.35^\circ$ ($10\ \mu\text{F}$) because the cell dynamic resistance ($R_{\text{sh}} \approx 100\text{ k}\Omega$) and $C_J$ place a plant pole at $1.59\text{ Hz}$. The lead zero $R_{113} C_{100}$ ($1026\text{ Hz}$) is too high to restore phase before crossover ($516\text{ Hz}$ / $158\text{ Hz}$). At low capacitance ($1\text{ nF}$), crossover explodes to $4.89\text{ kHz}$.
- **Tasks:**
  1. Derive analytical loop transfer function including op-amp integrator, MOSFET transconductance $g_m$, source degeneration $R_{\text{SOURCE}} = 30\ \Omega$, sense divider ($499\text{ k}\Omega / 698\text{ k}\Omega$), and dynamic cell plant ($R_{\text{sh}} \parallel C_J$).
  2. Implement candidate circuit `simulation/circuits/candidates/channel_p_stabilized.cir`:
     - Shift lead zero lower in frequency by tuning $R_{113}$ and $C_{100}$ (e.g., $R_{113} = 10\text{ k}\Omega, C_{100} = 47\text{ nF} \implies f_z = 338\text{ Hz}$).
     - Retune integrator time constant $\tau = R_{105} C_{\text{INT}}$ to ensure crossover frequency remains strictly $\le 1000\text{ Hz}$ even at $C_J = 1\text{ nF}$.
     - Verify phase margin $\text{PM} \ge 60.0^\circ$ and gain margin $\text{GM} \ge 10.0\text{ dB}$ across $C_J \in [1\text{ nF}, 10\ \mu\text{F}]$ and $V_{\text{cell}} \in [0.1\text{ V}, 1.2\text{ V}]$.
  3. Execute step transient tests in time domain: verify well-damped response ($\zeta \ge 0.707$, overshoot $M_p \le 5\%$) and absence of limit cycles during full 60-point IV descent (`full_curve_sweep.py`).
  4. Characterize DYN-02 settling time across capacitances: verify $\le 1.0\text{ ms}$ for $C_J \le 100\text{ nF}$, and establish physics-based monotonic settling envelope for $1\text{--}10\ \mu\text{F}$.
- **Done when:** Perovskite candidate achieves $\text{PM} \ge 60.0^\circ$ and $f_c \le 1000\text{ Hz}$ across all capacitances, passes transient step damping, and executes the 60-point sweep with zero limit cycles.

#### Package M2 — Perovskite Reference Path Balancing & $V_{\text{BIAS}}$ Noise Rejection
- **Context:** Resolves Issue 1.5 ($+17.3\text{ dB}$ ripple amplification). $C_{106}$ ($47\text{ nF}$) and $R_{114}$ ($3.3\text{ k}\Omega$) connect $V_{\text{BIAS}}$ directly to the non-inverting input of error integrator $U_{100B}$, while the inverting input connects to $V_{\text{SET}}$. High closed-loop resonance ($Q \approx 3.76$) transfers $V_{\text{BIAS}}$ ripple directly to the cell without common-mode cancellation.
- **Tasks:**
  1. Analyze closed-loop transfer function from $V_{\text{BIAS}}$ noise to cell terminal voltage:
     $$T_{\text{noise}}(s) = \frac{V_{\text{cell}}(s)}{V_{\text{BIAS}}(s)}$$
  2. Balance the non-inverting reference branch ($R_{114}, C_{106}$) against the inverting feedback branch ($R_{113}, C_{100}, R_{\text{MEAS}}$) so that common-mode perturbations on $V_{\text{BIAS}}$ cancel identically at the differential inputs of $U_{100B}$.
  3. Validate ripple rejection: inject $20\text{ mV}_{\text{pp}}$ sinusoidal ripple on $V_{\text{BIAS}}$ across frequencies from $10\text{ Hz}$ to $100\text{ kHz}$.
  4. Verify that cell terminal ripple is attenuated by $\ge 20\text{ dB}$ ($<2.0\text{ mV}_{\text{pp}}$), completely eliminating the $+17.3\text{ dB}$ amplification.
- **Done when:** Common-mode balancing is validated in SPICE, demonstrating $\ge 20\text{ dB}$ rejection of $V_{\text{BIAS}}$ noise across the entire audio frequency band.

#### Package M3 — Tandem Multi-Parameter Control Loop Stabilization
- **Context:** Resolves Issue 2.1 (negative phase margin, $5.18\text{ V}$ limit-cycle oscillation). In `Channel_T.kicad_sch`, lead-lag resistors $R_{213}, R_{214}$ were omitted ($R_Z = 0$). With $R_{\text{SOURCE}} = 2.0\ \Omega$, crossover occurs at $7.5\text{ kHz}$ with $\text{PM} = -3.8^\circ$ at MPP and $-37.2^\circ$ at $2.0\text{ V}$. Sweeping $R_Z$ alone fails because the lead zero increases high-frequency gain ($f_c \to 18\text{ kHz}$).
- **Tasks:**
  1. Implement candidate circuit `simulation/circuits/candidates/channel_t_stabilized.cir`:
     - Increase integrator capacitor $C_{200}$ from $22\text{ nF}$ to $\ge 470\text{ nF}$ (reducing unity-gain bandwidth to counteract the transconductance gain of $R_{\text{SOURCE}} = 2.0\ \Omega$).
     - Introduce matched lead-lag damping resistors $R_{213}$ and $R_{214}$ to provide phase lead without pushing crossover beyond $1.0\text{ kHz}$.
     - Optimize $R_{205}, R_{206}, C_{200}, R_{213}, R_{214}$ jointly.
  2. Execute small-signal Middlebrook/Tian dual-injection loop gain analysis across the operating envelope:
     - MPP Hold: $V_{\text{cell}} = 4.471\text{ V}, I_{\text{cell}} = 17.0\text{ mA}$.
     - Low-bias Hold: $V_{\text{cell}} = 2.0\text{ V}$.
     - Capacitance envelope: $C_J \in [1\text{ nF}, 100\text{ nF}, 1\ \mu\text{F}, 10\ \mu\text{F}]$.
     - Target: $\text{PM} \ge 60.0^\circ, \text{GM} \ge 10.0\text{ dB}, f_c \le 1000\text{ Hz}$.
  3. Verify large-signal transient stability in time domain:
     - Apply $10\text{ mV}$ and full-scale steps. Verify that the $5.18\text{ V}$ rail-to-rail oscillation is completely eliminated (`v_tail_ripple_mv < 0.1 mV`).
     - Verify clean, non-oscillatory step settling ($\zeta \ge 0.707$) with zero simulator timestep aborts.
- **Done when:** Tandem candidate satisfies DYN-01 ($\text{PM} \ge 60.0^\circ, f_c \le 1000\text{ Hz}$) across all operating points and eliminates limit-cycle oscillations in time domain.

#### Package M4 — Cross-Channel Transient Rejection & Sweep Staggering Verification
- **Context:** Resolves Issue 5.1 ($26.33\text{ mV}$ differential kick). Tandem stepping $0 \leftrightarrow 17\text{ mA}$ causes $V_{\text{COMP}}$ to droop by $6.5\text{ mV}$, exciting Perovskite's underdamped resonance. With properly tuned loops, the kick should collapse.
- **Tasks:**
  1. Instantiate the stabilized Perovskite and Tandem candidates together in `simulation/cases/decks/coupled_channels.cir`.
  2. Simulate Case A (Tandem stepping $0 \leftrightarrow 17\text{ mA}$, Perovskite holding at MPP):
     - Measure differential peak transient deviation across remote Kelvin terminals (`CELL_P - CELL_M`).
     - Verify peak deviation drops from $26.33\text{ mV}$ to $<0.50\text{ mV}$ (well below the $5.0\text{ mV}$ DYN-04 ceiling).
     - Verify 1 ms settled residual is $<0.05\text{ mV}$ (below $1.0\text{ mV}$ limit).
  3. Simulate Case B (Perovskite stepping $0 \leftrightarrow 3\text{ mA}$, Tandem holding at MPP):
     - Verify peak deviation $\le 5.0\text{ mV}$ and 1 ms residual $\le 1.0\text{ mV}$.
  4. Verify architectural sweep staggering: simulate protocol where victim channel is held at $V_{\text{oc}}$ during active sweep, confirming total galvanic isolation ($0.00\text{ mV}$ coupled kick).
- **Done when:** Coupled disturbance passes DYN-04 peak ($\le 5.0\text{ mV}$) and residual ($\le 1.0\text{ mV}$) limits with $>90\%$ safety margins.

---

### Track N — Firmware Safeguards & Measurement Correction Algorithms

#### Package N1 — ACQ-05 Dynamic Soft-Ramp Protocol & Return Switch Interlock
- **Context:** Resolves Issue 4.1 ($+538.7\text{ mV}$ hard-switching surge).
- **Tasks:**
  1. Implement ACQ-05 firmware soft setpoint ramping protocol in bench controller driver (`firmware/src/` or diagnostic model):
     - Prior to toggling TS5A3159 return switch from Sweep ($0\text{ V}$) to Hold ($0.250\text{ V}$), ramp DAC setpoint towards $V_{\text{oc}}$ over a $\ge 500\ \mu\text{s}$ window, driving load current to $<1.0\text{ mA}$.
     - Toggle return switch at near-zero current.
     - Ramp setpoint to active hold target over $\ge 500\ \mu\text{s}$.
  2. Implement safety supervisor interlock (STATE-02): firmware watchdog monitors current readout and prohibits return switch state changes if channel current exceeds $1.5\text{ mA}$.
  3. Validate against DYN-03 across all 16 switch-parameter corners: verify peak deviation $\le 20.0\text{ mV}$ and 1 ms residual $\le 1.0\text{ mV}$.
- **Done when:** Soft-ramp sequencing is validated in firmware and simulation, eliminating the $+538.7\text{ mV}$ surge across all corners.

#### Package N2 — Reverse-Voltage Floor Protection & Slew-Rate Limiting
- **Context:** Resolves Issue 1.4 ($-145.6\text{ mV}$ reverse spike on fast setpoint steps).
- **Tasks:**
  1. Implement DAC setpoint slew-rate limiting in firmware acquisition engine:
     - Restrict maximum command transition rate to $\le 2.0\text{ V/ms}$ (minimum $500\ \mu\text{s}$ for a full $1.0\text{ V}$ step).
  2. Simulate worst-case full-scale step ($V_{\text{cell}} = 1.200\text{ V} \to 0.000\text{ V}$) with rate-limited setpoint:
     - Verify minimum terminal voltage $V_{\text{cell,min}} \ge -10.0\text{ mV}$ (maintaining a $+10.0\text{ mV}$ safety margin to the $-20.0\text{ mV}$ DYN-03 floor).
  3. Verify that normal 60-point IV descent step sizes ($\Delta V \le 20\text{ mV}$) naturally satisfy the slew limit without slowing down the $100\text{ ms}$ total sweep budget.
- **Done when:** Slew-rate limiter prevents negative cell excursions beyond $-10.0\text{ mV}$ under all operating conditions.

#### Package N3 — Deterministic Sense Divider Leakage Current Cancellation
- **Context:** Resolves Issue 7.1 ($0.835\ \mu\text{A}$ leakage current bypassing $R_{\text{shunt}}$, consuming $13.9\%$ of ACC-02 budget).
- **Tasks:**
  1. Formulate deterministic leakage equation based on known divider resistance:
     $$I_{\text{leak}} = \frac{V_{\text{meas}}}{R_{101} + R_{102}} = \frac{V_{\text{meas}}}{1.197\text{ M}\Omega} \quad (\text{Perovskite})$$
     $$I_{\text{leak}} = \frac{V_{\text{meas}}}{R_{201} + R_{\text{fb,eff}}} = \frac{V_{\text{meas}}}{673\text{ k}\Omega} \quad (\text{Tandem})$$
  2. Implement software leakage subtraction in ADC readout pipeline:
     $$I_{\text{true}} = I_{\text{meas}} - I_{\text{leak}}(V_{\text{meas}})$$
  3. Analyze residual error across $0.1\%$ resistor tolerance envelope: verify uncalibrated residual error is $\le 0.008\ \mu\text{A}$ ($<0.15\%$ of ACC-02 $6.0\ \mu\text{A}$ budget).
  4. Integrate correction into unit tests and diagnostic readout decoders.
- **Done when:** Software leakage subtraction is implemented and verified, reducing residual leakage error to $<0.008\ \mu\text{A}$.

#### Package N4 — Operational Regulation Boundaries & Telemetry Status Flagging
- **Context:** Resolves Issues 1.6 & 2.2 (Hold mode regulation floors at $115\text{ mV}$ and $2.0\text{ V}$).
- **Tasks:**
  1. Formalize operational boundaries in `docs/specification.md` and firmware telemetry dictionary:
     - Hold mode is qualified for $V_{\text{cell}} \ge 50\%\ V_{\text{oc}}$ ($600\text{ mV}$ Perovskite, $2.8\text{ V}$ Tandem per Proposal P2).
     - Commands requested below physical saturation limits ($120\text{ mV}$ Perovskite, $2.0\text{ V}$ Tandem) flag telemetry status as `NOT_REGULATING_HEADROOM_LIMIT`.
  2. Verify that Sweep mode (`SWEEP_EN = 1`) grounds the return path and achieves full short-circuit compliance ($V_{\text{term}} \le 3.0\text{ mV}$ Perovskite, $\le 1.5\text{ mV}$ Tandem).
  3. Add automated test cases asserting that commands below $50\%\ V_{\text{oc}}$ in Hold mode flag status cleanly without triggering false alarms.
- **Done when:** Operating boundaries are codified, telemetry status flags are verified, and Sweep mode compliance is preserved.

---

### Track P — KiCad Schematic Adoption, Netlist Synchronization & ERC Remediation

*(Note: PCB layout, placement, and routing files are strictly excluded from this track).*

#### Package P1 — KiCad Schematic Passive Component Updates
- **Context:** Adopts stabilized Track M component values into the official KiCad schematic files.
- **Tasks:**
  1. Update `hardware/Channel_P.kicad_sch`:
     - Update lead damping resistor $R_{113}$ (e.g. `10k 0.1%`) and lead capacitor $C_{100}$ (e.g. `47nF 50V C0G`).
     - Update reference path balancing resistor $R_{114}$ and capacitor $C_{106}$ to match inverting branch impedance.
     - Update integrator passives ($R_{105}, R_{106}, C_{\text{INT}}$) to Track M1 converged values.
     - Update source degeneration resistor $R_{112}$ (`30R 1%`).
  2. Update `hardware/Channel_T.kicad_sch`:
     - Insert lead-lag damping resistors $R_{213}$ and $R_{214}$ into the error integrator feedback loop.
     - Update integrator capacitor $C_{200}$ ($\ge 470\text{ nF}$) and reference filter $C_{206}$.
     - Update source degeneration resistor $R_{212}$ (`2.0R 1%`).
  3. Update `hardware/Power_Reference.kicad_sch`:
     - Update bleed resistor $R_{12}$ property `Value` to `100R 1%`.
     - Update current limit sense resistor $R_2$ property `Value` to `0.30R 1%`.
     - Ensure dual-feedback remote sense resistor $R_{15}$ (`10k 0.1%`) and summing node `FB_SUM` match candidate `booster_dual_feedback.cir`.
- **Done when:** All three schematic files contain the stabilized component values and topologies.

#### Package P2 — CAD Netlist, Design-Intent & Simulation Config Synchronization
- **Context:** Ensures complete, bit-for-bit synchronization across all project metadata, SPICE decks, and CAD files.
- **Tasks:**
  1. Synchronize `hardware/design-intent.json` with the new passive component values, tolerances, and design notes.
  2. Synchronize `simulation/config/channels.json` with identical parameters.
  3. Promote stabilized candidate circuits from `simulation/circuits/candidates/` to master production SPICE models:
     - `simulation/circuits/channel.cir`
     - `simulation/circuits/booster.cir`
  4. Update `simulation/pvtracer_sim/schematic.py` passives map and verification dictionaries.
- **Done when:** `design-intent.json`, `channels.json`, and production `.cir` files match the KiCad schematics with zero discrepancies.

#### Package P3 — Symbol Library Table & KiCad ERC Warning Closure
- **Context:** Resolves the 127 `footprint_link_issues` ERC warnings currently reported by KiCad CLI.
- **Tasks:**
  1. Audit `hardware/fp-lib-table` and `sym-lib-table`.
  2. Configure standard KiCad footprint library paths (`${KICAD8_FOOTPRINT_DIR}` or `${KICAD_FOOTPRINT_DIR}`) alongside project-local `${KIPRJMOD}/PvTracer.pretty`.
  3. Verify that all 132 schematic symbols resolve valid, existing footprint links.
  4. Execute KiCad Electrical Rules Check (ERC) via KiCad CLI:
     ```bash
     kicad-cli sch erc hardware/PvTracer_RevA.kicad_sch --format json -o hardware/erc.json
     ```
  5. Resolve all reported issues until ERC reports **0 errors and 0 warnings**.
- **Done when:** KiCad ERC executes cleanly with `erc_violations: 0`.

#### Package P4 — End-to-End Netlist & Connectivity Verification
- **Context:** Final verification of electrical netlist integrity prior to regression testing.
- **Tasks:**
  1. Execute automated connectivity verification script:
     ```bash
     python3 hardware/verify_connectivity.py
     ```
  2. Verify 100% netlist matching across all 82 checked net groups and 393 pin assignments.
  3. Execute schematic-to-SPICE netlist comparison tool to confirm zero wiring or pinout discrepancies between CAD schematics and SPICE models.
- **Done when:** `verify_connectivity.py` reports `status: "pass"` with 0 netlist errors and 0 unassigned pins.

---

### Track Q — Comprehensive Multi-Tier SPICE Regression & Sign-Off

#### Package Q1 — Middlebrook/Tian AC Stability Verification Matrix
- **Tasks:**
  1. Execute dual-injection loop gain analysis across all channels (Booster, Perovskite, Tandem).
  2. Sweep cell junction capacitance: $C_J \in [0\text{ nF}, 1\text{ nF}, 10\text{ nF}, 100\text{ nF}, 1\ \mu\text{F}, 10\ \mu\text{F}]$.
  3. Sweep cell command voltage: $V_{\text{cell}} \in [0.100\text{ V}, V_{\text{oc}}]$.
  4. Verify authoritative criteria:
     - Perovskite Channel: $\text{PM} \ge 60.0^\circ, \text{GM} \ge 10.0\text{ dB}, f_c \le 1000\text{ Hz}$.
     - Tandem Channel: $\text{PM} \ge 60.0^\circ, \text{GM} \ge 10.0\text{ dB}, f_c \le 1000\text{ Hz}$.
     - Booster Regulator: $\text{PM} \ge 60.0^\circ, \text{GM} \ge 10.0\text{ dB}, f_c \le 500\text{ kHz}$.
- **Done when:** 100% of simulated AC operating points pass stability margins across all channels.

#### Package Q2 — Large-Signal Time-Domain Transient & Damping Verification
- **Tasks:**
  1. Apply adjacent $50\text{ mV}$ steps and full-scale steps across the $C_J$ envelope.
  2. Compute logarithmic decrement damping ratio ($\zeta \ge 0.707$) and percentage overshoot ($M_p \le 5.0\%$).
  3. Verify DYN-02 settling time ($\le 1.0\text{ ms}$ for $C_J \le 100\text{ nF}$; verify physics-bounded settling for $1\text{--}10\ \mu\text{F}$).
  4. Verify reverse-voltage floor: $V_{\text{cell,min}} \ge -20.0\text{ mV}$ (DYN-03).
  5. Verify $V_{\text{BIAS}}$ ripple rejection: $20\text{ mV}_{\text{pp}}$ ripple produces $\le 2.0\text{ mV}_{\text{pp}}$ terminal disturbance.
- **Done when:** Time-domain transient steps demonstrate critical damping and zero limit cycles across all test cases.

#### Package Q3 — Full 60-Point IV Sweep & Extrapolation Verification
- **Tasks:**
  1. Execute continuous 60-point IV curve descent (`full_curve_sweep.py`) on both Perovskite and Tandem channels.
  2. Verify complete absence of limit-cycle oscillations throughout the entire curve ($0.0\text{ V}$ to $V_{\text{oc}}$).
  3. Verify sweep endpoint compliance (Proposal P1):
     - Perovskite: $0.000\text{ V} \le V_{\text{term}} \le +3.000\text{ mV}$ at $3.0\text{ mA}$.
     - Tandem: $0.000\text{ V} \le V_{\text{term}} \le +1.500\text{ mV}$ at $20.0\text{ mA}$.
  4. Verify linear $I_{\text{sc}}$ extrapolation error $\le 0.05\%$ using points $\le 200\text{ mV}$.
- **Done when:** 60-point IV sweeps complete cleanly on both channels with compliant near-zero endpoints and accurate $I_{\text{sc}}$ extrapolation.

#### Package Q4 — Environmental Corner Stress Matrix (ENV-02 to ENV-05)
- **Tasks:**
  1. Run the comprehensive multi-dimensional corner screening matrix:
     - Supply voltage: $3.135\text{ V}$, $3.300\text{ V}$, $3.465\text{ V}$ ($\pm 5\%$).
     - Temperature: $-15^\circ\text{C}$, $+25^\circ\text{C}$, $+65^\circ\text{C}$.
     - Harness resistance: $0.0\ \Omega$, $0.6\ \Omega$, $1.2\ \Omega$.
     - Harness inductance: $50\text{ nH}$, $500\text{ nH}$, $2.0\ \mu\text{H}$.
     - Cell capacitance: $1\text{ nF}$, $100\text{ nF}$, $1\ \mu\text{F}$, $10\ \mu\text{F}$.
  2. Verify 100% PASS with zero simulator non-convergence or timestep aborts.
- **Done when:** All corner combinations pass with documented numerical margins.

#### Package Q5 — Master Verification Report & Evidence Documentation
- **Tasks:**
  1. Run the complete automated software test suite:
     ```bash
     python3 -m unittest discover -s simulation/tests
     ```
  2. Document all quantitative findings, safety margins, run hashes, and reproducibility commands in `docs/iteration-evidence.md`.
  3. Author the formal SPICE Simulation Sign-Off Report summarizing the resolution of all audit issues.
- **Done when:** Full regression suite passes, `docs/iteration-evidence.md` is updated, and sign-off report is committed.

---

## 4. Wave Execution Order & Dependency Matrix

| Wave | Track & Packages | Focus Area | Prerequisites | Target Deliverable |
| :---: | :--- | :--- | :--- | :--- |
| **Wave 1** | **L1, L2, L3, L4** | Test Deck & Harness Remediation (Closing Blind Spots) | Audit findings in `pvtracer_spice_schematic_simulation_audit.md` | Robust test fixtures: realistic $C_J$ loop gain, dynamic corner decks, dual-assertion disturbance, inductive return switch. |
| **Wave 2** | **M1, M2, M3, M4** | Analog Control Loop Redesign & Multi-Parameter Tuning | Wave 1 remediated test fixtures | Stabilized candidate circuits (`channel_p_stabilized.cir`, `channel_t_stabilized.cir`) meeting DYN-01 across $1\text{ nF}\text{--}10\ \mu\text{F}$. |
| **Wave 3** | **N1, N2, N3, N4** | Firmware Safeguards & Measurement Corrections | Wave 2 stabilized control baseline | ACQ-05 soft-ramp driver, reverse slew limiter, leakage subtraction routine, regulation boundary telemetry flags. |
| **Wave 4** | **P1, P2, P3, P4**<br/>**Q1, Q2, Q3, Q4, Q5** | KiCad Schematic Adoption, ERC Closure & SPICE Regressions | Wave 2 & 3 qualified candidates and firmware | KiCad schematics updated, 0 ERC warnings, 0 netlist errors, 100% master SPICE regression pass, updated `iteration-evidence.md`. |

---

## 5. Exit Criteria (Pre-PCB Phase Gate)

Before unfreezing PCB layout tasks in subsequent iterations, all of the following exit criteria must be satisfied:

- [ ] **Test Integrity:** All automated unit tests in `simulation/tests` evaluate realistic cell capacitance ($C_J \ge 1\ \mu\text{F}$), dynamic parameter binding, and peak disturbance assertions with zero blind spots.
- [ ] **Perovskite Stability:** Small-signal loop gain satisfies $\text{PM} \ge 60.0^\circ$ and $f_c \le 1000\text{ Hz}$ across $C_J \in [1\text{ nF}, 10\ \mu\text{F}]$. Time-domain 10 mV step displays well-damped settling ($\zeta \ge 0.707$, overshoot $\le 5\%$).
- [ ] **Tandem Stability:** Damping resistors ($R_{213}, R_{214}$) and retuned integrator ($C_{200} \ge 470\text{ nF}$) eliminate the $5.18\text{ V}$ limit-cycle oscillation; loop gain satisfies $\text{PM} \ge 60.0^\circ$ and $f_c \le 1000\text{ Hz}$.
- [ ] **Switching Safeguards:** Dynamic soft-ramp protocol (ACQ-05) limits return-switch transient overvoltage to $\le 20.0\text{ mV}$ and reverse undershoot to $\ge -20.0\text{ mV}$ under full current and inductive harness.
- [ ] **Noise Rejection:** $V_{\text{BIAS}}$ reference balancing attenuates $20\text{ mV}_{\text{pp}}$ ripple by $\ge 20\text{ dB}$ across cell terminals.
- [ ] **Cross-Channel Isolation:** Tandem step creates $<0.50\text{ mV}$ differential transient kick on Perovskite (passing DYN-04 with $>90\%$ margin). Sweep staggering yields $0.00\text{ mV}$ coupling.
- [ ] **CAD Integrity:** KiCad schematics (`Channel_P`, `Channel_T`, `Power_Reference`) match simulation models bit-for-bit; KiCad ERC reports **0 errors and 0 warnings**; `verify_connectivity.py` reports **0 netlist errors**.
- [ ] **Master Regression:** 100% pass across all unit tests and environmental corner screening cases (ENV-02 to ENV-05) documented in `docs/iteration-evidence.md`.
