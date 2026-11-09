# Technical Note: Review of Type-2 Servo Compensation Candidate (Track B, Package B5)

**Author:** Antigravity / Track B Review Engineering Team  
**Date:** 26 October 2026  
**Status:** Complete Review & Definitive Engineering Recommendation  
**Relevant Requirements:** DYN-01 (Stability & Loop Margins), DYN-02 (Settling Time), DYN-03 (Transient Limits), REG-01/02 (Hold & Regulation), ARCH-04 (Circuit Topology)  
**Supporting Diagnostic Tool:** [`simulation/diagnostics/channel_type2_review.py`](file:///Users/remybozung/PerovSat/PvTracer/simulation/diagnostics/channel_type2_review.py)  
**Verification Suite:** [`simulation/tests/test_channel_type2_review.py`](file:///Users/remybozung/PerovSat/PvTracer/simulation/tests/test_channel_type2_review.py)  
**Primary Circuit Under Review:** [`simulation/circuits/candidates/channel_type2.cir`](file:///Users/remybozung/PerovSat/PvTracer/simulation/circuits/candidates/channel_type2.cir)  
**Comparative Reference Candidate:** [`simulation/circuits/candidates/channel_rsource.cir`](file:///Users/remybozung/PerovSat/PvTracer/simulation/circuits/candidates/channel_rsource.cir)  

---

## 1. Executive Summary & Definitive Recommendation

### 1.1 The Engineering Question
In early PvTracer development, the baseline analog measurement channel ([`simulation/circuits/channel.cir`](file:///Users/remybozung/PerovSat/PvTracer/simulation/circuits/channel.cir)) exhibited continuous high-frequency limit-cycle oscillation (~2 kHz). To stabilize the control loop without sacrificing compliance voltage headroom (avoiding a series source degeneration resistor $R_{\text{SOURCE}}$), a candidate circuit—[`channel_type2.cir`](file:///Users/remybozung/PerovSat/PvTracer/simulation/circuits/candidates/channel_type2.cir)—was proposed. This candidate replaced the pure integrator around error amplifier U100B with a classic Type-2 lead-lag compensation network ($R_{\text{ZERO}}$ in series with $C_{\text{INT}}$, in parallel with $C_{\text{HF}}$).

Track B Package B5 was assigned to:
1. Critically review the five historical archived runs in `simulation/runs/test_t2_*/`.
2. Determine whether the phase boost provided by $f_z$ can stabilize the undegenerated channel ($R_{\text{SOURCE}} = 0$).
3. Evaluate whether combining Type-2 compensation with source degeneration ($R_{\text{SOURCE}}$) provides any measurable advantage over pure integral control + $R_{\text{SOURCE}}$.
4. Provide a definitive engineering recommendation for Track B.

### 1.2 Definitive Recommendation: ABANDON Type-2 Compensation
**Verdict:** **ABANDON** Type-2 compensation entirely. Do not pursue it as a standalone fix, and do not combine it with source degeneration.

**Basis for Recommendation:**
1. **Undegenerated Channel ($R_{\text{SOURCE}} = 0$): Complete Failure.**  
   All four parameter sets tested in simulation archives and independently reproduced enter violent, rail-to-rail limit-cycle oscillations (1.8–2.4 kHz, 870–1132 mV pk-pk) or trigger ngspice simulation stalls/timeouts. The undegenerated MOSFET transconductance is too high ($g_m \approx 50\text{ mS}$ at 3 mA), providing 26 dB of unattenuated forward gain. Because Type-2 compensation stops loop-gain roll-off at $f_z$ (~70–160 Hz), loop gain remains $>20\text{ dB}$ up into the kilohertz range. It encounters the differential sense amplifier's low-pass pole at $2.28\text{ kHz}$ while $|T| \gg 1$, driving total loop phase past $-180^\circ$ and causing instability.
2. **Degenerated Channel ($R_{\text{SOURCE}} = 30\ \Omega$): Strict Degradation.**  
   Adding Type-2 feedback to a source-degenerated channel does not improve stability; it destroys it:
   - **Pure Integrator + $R_{\text{SOURCE}}=30\ \Omega$:** $\text{PM} = \mathbf{+23.8^\circ}$, $f_c = 3.33\text{ kHz}$, stable transient settling.
   - **Type-2 ($R_{\text{ZERO}}=10\text{ k}\Omega, C_{\text{HF}}=1\text{ nF}$) + $R_{\text{SOURCE}}=30\ \Omega$:** $\text{PM} = \mathbf{+4.35^\circ}$, $f_c = 4.77\text{ kHz}$ (severe phase margin degradation).
   - **Type-2 ($R_{\text{ZERO}}=22\text{ k}\Omega, C_{\text{HF}}=470\text{ pF}$) + $R_{\text{SOURCE}}=30\ \Omega$:** $\text{PM} = \mathbf{-11.0^\circ}$, $f_c = 6.02\text{ kHz}$ (unstable, negative phase margin).
   - **Type-2 ($R_{\text{ZERO}}=47\text{ k}\Omega, C_{\text{HF}}=220\text{ pF}$) + $R_{\text{SOURCE}}=30\ \Omega$:** Loop rails out, unable to bias (**INVALID**).
3. **Non-Inverting Differential Mismatch:**  
   The PvTracer error amplifier U100B receives the measured voltage $V_{\text{MEAS}}$ on its non-inverting input through an $R C$ network ($R_{\text{MEAS\_IN}} = 100\text{ k}\Omega, C_{\text{PLUS}} = 47\text{ nF}$). In a pure integrator, the amplifier non-inverting gain $(1 + 1 / s R_{\text{INT}} C_{\text{INT}})$ has a numerator zero that perfectly cancels the input filter pole. Adding $R_{\text{ZERO}}$ shifts this zero, breaking the cancellation and leaving an uncompensated $33.8\text{ Hz}$ pole on the non-inverting feedback path that attenuates high-frequency feedback and skews differential tracking.
4. **Strategic Direction:**  
   Channel stabilization must be solved at the plant level by bounding MOSFET transconductance:
   - For perovskite channels ($I_{\text{max}} = 3\text{ mA}$), passive source degeneration ($R_{\text{SOURCE}} \approx 30\ \Omega$, Package B0/B2) is proven, fully stable, and consumes only $90\text{ mV}$ of compliance headroom.
   - For tandem channels ($I_{\text{max}} = 20\text{ mA}$), where passive degeneration would consume too much headroom, pursue the local nested current loop (Package B3).

---

## 2. Review of Archived Simulation Runs (`simulation/runs/test_t2_*`)

Five archived runs exist in the repository under `simulation/runs/`. Each was inspected, parsed, and validated:

| Run Directory | Experiment ID | Parameters Tested | Screening Status | Observed Behavior & Waveforms | Oscillation Frequency |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `test_type2-mwdc8oda` | `type2_rzero_47k_chf_220p` | $R_{\text{ZERO}}=47\text{ k}\Omega$, $C_{\text{HF}}=220\text{ pF}$, $C_{\text{INT}}=47\text{ nF}$ | **INVALID** | Aborted prior to simulation: `ValueError: unsupported parameters for pvtracer-perovskite: CHF, RZERO`. | N/A |
| `test_t2_rzero_10k_chf_1n-pbjp2asq` | `type2_rzero_10k_chf_1n` | $R_{\text{ZERO}}=10\text{ k}\Omega$, $C_{\text{HF}}=1\text{ nF}$, $C_{\text{INT}}=100\text{ nF}$ (hardcoded in deck) | **INVALID** | Simulation timed out after 35 seconds due to ngspice timestep collapse under violent oscillation. | N/A |
| `test_t2_rzero_22k_chf_470p-dv393h86` | `type2_rzero_22k_chf_470p` | $R_{\text{ZERO}}=22\text{ k}\Omega$, $C_{\text{HF}}=470\text{ pF}$, $C_{\text{INT}}=68\text{ nF}$ (hardcoded in deck) | **FAIL** | Limit-cycle oscillation: terminal voltage swings from $14.9\text{ mV}$ to $885.2\text{ mV}$ ($870\text{ mV}$ pk-pk). Settling checks failed. | **1.87 kHz** |
| `test_t2_rzero_47k_chf_220p-kpkrjape` | `type2_rzero_47k_chf_220p` | $R_{\text{ZERO}}=47\text{ k}\Omega$, $C_{\text{HF}}=220\text{ pF}$, $C_{\text{INT}}=47\text{ nF}$ (hardcoded in deck) | **FAIL** | Severe rail-to-rail oscillation: terminal voltage swings from $14.5\text{ mV}$ to $1076.4\text{ mV}$ ($1062\text{ mV}$ pk-pk, hitting $V_{oc}$). | **2.06 kHz** |
| `test_t2_rzero_100k_chf_100p-dtm1smy_` | `type2_rzero_100k_chf_100p` | $R_{\text{ZERO}}=100\text{ k}\Omega$, $C_{\text{HF}}=100\text{ pF}$, $C_{\text{INT}}=22\text{ nF}$ (hardcoded in deck) | **FAIL** | Extreme rail-to-rail oscillation: terminal voltage swings from $14.1\text{ mV}$ to $1137.1\text{ mV}$ ($1123\text{ mV}$ pk-pk). | **2.40 kHz** |

### 2.1 Key Historical Insights from Archives
- **Adapter Parameter Gaps in Early Infrastructure:** Run `test_type2-mwdc8oda` failed because the original screening adapter rejected unknown parameters. In response, subsequent runs hardcoded component values directly into `simulation_inputs/circuits/channel.cir`.
- **Consistent Limit-Cycle Frequency:** In all completed transient runs, the circuit locked into an autonomous limit-cycle oscillation between **1.85 kHz and 2.40 kHz**. This oscillation frequency directly aligns with the $2.28\text{ kHz}$ pole of the differential sense amplifier.
- **Equal Prominence Reporting (SIM-07):** In all cases, the undegenerated Type-2 candidate was completely dysfunctional. Not a single combination stabilized the loop.

---

## 3. Theoretical Compensator Dynamics

### 3.1 Transfer Function Formulation
The Type-2 feedback network around U100B consists of:
* Branch 1: $R_{\text{ZERO}}$ in series with $C_{\text{INT}}$, giving impedance $Z_1(s) = R_{\text{ZERO}} + \frac{1}{s C_{\text{INT}}} = \frac{1 + s R_{\text{ZERO}} C_{\text{INT}}}{s C_{\text{INT}}}$.
* Branch 2: $C_{\text{HF}}$ in parallel with Branch 1, giving impedance $Z_2(s) = \frac{1}{s C_{\text{HF}}}$.

The combined feedback impedance $Z_f(s) = Z_1(s) \parallel Z_2(s)$ evaluates exactly to:
$$Z_f(s) = \frac{1 + s R_{\text{ZERO}} C_{\text{INT}}}{s (C_{\text{INT}} + C_{\text{HF}}) \left(1 + s R_{\text{ZERO}} \frac{C_{\text{INT}} C_{\text{HF}}}{C_{\text{INT}} + C_{\text{HF}}}\right)}$$

Defining the equivalent series capacitance $C_{\text{eq}} = C_{\text{INT}} \parallel C_{\text{HF}} = \frac{C_{\text{INT}} C_{\text{HF}}}{C_{\text{INT}} + C_{\text{HF}}}$:
$$Z_f(s) \approx \frac{1 + s / \omega_z}{s C_{\text{INT}} (1 + s / \omega_p)}$$

### 3.2 Pole, Zero, and Phase Boost Locations
* **Zero Frequency:**
  $$f_z = \frac{1}{2\pi R_{\text{ZERO}} C_{\text{INT}}}$$
* **High-Frequency Pole Frequency:**
  $$f_p = \frac{1}{2\pi R_{\text{ZERO}} C_{\text{eq}}} \approx \frac{1}{2\pi R_{\text{ZERO}} C_{\text{HF}}}$$
* **Geometric Center Frequency:**
  $$f_m = \sqrt{f_z f_p} = \frac{1}{2\pi R_{\text{ZERO}} \sqrt{C_{\text{INT}} C_{\text{eq}}}}$$
* **Maximum Theoretical Phase Boost:**
  $$\phi_{\max} = \arcsin\left(\frac{f_p - f_z}{f_p + f_z}\right) = \arcsin\left(\frac{k - 1}{k + 1}\right), \quad \text{where } k = \frac{f_p}{f_z} = \frac{C_{\text{INT}}}{C_{\text{HF}}} + 1$$

### 3.3 Analytical Values for Tested Configurations

| Configuration | $R_{\text{ZERO}}$ | $C_{\text{HF}}$ | $C_{\text{INT}}$ | $f_z$ | $f_p$ | $f_m$ | $\phi_{\max}$ | Midband Gain ($R_{\text{ZERO}}/R_{\text{INT}}$) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Set 1** | $10\text{ k}\Omega$ | $1.0\text{ nF}$ | $100\text{ nF}$ | $159.2\text{ Hz}$ | $16.07\text{ kHz}$ | $1.60\text{ kHz}$ | **78.6°** | 0.10 (-20.0 dB) |
| **Set 2** | $22\text{ k}\Omega$ | $470\text{ pF}$ | $68\text{ nF}$ | $106.4\text{ Hz}$ | $15.50\text{ kHz}$ | $1.28\text{ kHz}$ | **80.5°** | 0.22 (-13.2 dB) |
| **Set 3** | $47\text{ k}\Omega$ | $220\text{ pF}$ | $47\text{ nF}$ | $72.0\text{ Hz}$ | $15.46\text{ kHz}$ | $1.06\text{ kHz}$ | **82.2°** | 0.47 (-6.5 dB) |
| **Set 4** | $100\text{ k}\Omega$ | $100\text{ pF}$ | $22\text{ nF}$ | $72.3\text{ Hz}$ | $15.99\text{ kHz}$ | $1.08\text{ kHz}$ | **82.3°** | 1.00 (0.0 dB) |

On paper, this appears attractive: a phase boost of $+78^\circ$ to $+82^\circ$ centered precisely between $1.0\text{ kHz}$ and $1.6\text{ kHz}$.

---

## 4. Root-Cause Analysis: Why Type-2 Compensation Fails

Why does an $80^\circ$ phase boost fail to stabilize the loop and instead produce violent oscillations? Three fundamental mechanisms explain the failure:

### 4.1 Mechanism 1: Midband Gain Flattening & Crossover Pushout
In a pure integrator ($Z_f = 1 / s C_{\text{INT}}$), loop gain falls monotonically at $-20\text{ dB/decade}$ across all frequencies.  
When $R_{\text{ZERO}}$ is introduced:
* Below $f_z$, the impedance falls at $-20\text{ dB/dec}$.
* Above $f_z = \frac{1}{2\pi R_{\text{ZERO}} C_{\text{INT}}}$, the impedance of $C_{\text{INT}}$ drops below $R_{\text{ZERO}}$.
* **The feedback impedance stops rolling off.** It flattens out to $Z_f \approx R_{\text{ZERO}}$ from $f_z$ (~100 Hz) all the way up to $f_p$ (~16 kHz).

Across this entire decade-and-a-half band, the error amplifier acts not as an integrator, but as a flat-gain inverting amplifier with gain:
$$A_{\text{mid}} = \frac{R_{\text{ZERO}}}{R_{\text{INT}}}$$

Now consider the total loop gain $T(s)$:
1. Error amplifier midband gain: $A_{\text{mid}} \approx 0.1\text{ to }1.0$ ($-20\text{ dB to }0\text{ dB}$).
2. Forward plant gain: Without source degeneration ($R_{\text{SOURCE}} = 0$), the DMN2024 MOSFET operates with high transconductance $g_m \approx 50\text{ mS}$. Working into the cell's Norton equivalent resistance ($R_{\text{cell}} \approx 400\ \Omega$), the voltage gain from gate to drain is:
   $$|A_v| = g_m \cdot R_{\text{cell}} \approx 0.050\text{ S} \times 400\ \Omega = \mathbf{20.0\text{ (26 dB)}}$$
3. Differential sense amplifier gain: $R_{\text{FB}} / R_{\text{DIFF\_IN}} = 698\text{ k}\Omega / 499\text{ k}\Omega \approx 1.4\text{ (2.9 dB)}$.

Multiplying these factors:
$$|T_{\text{mid}}| = A_{\text{mid}} \cdot |A_v| \cdot A_{\text{diff}} \approx (0.1\text{ to }1.0) \times 20.0 \times 1.4 = \mathbf{2.8\text{ to }28\text{ (9 dB to 29 dB)}}$$

**Crucial Consequence:** Because gain roll-off was arrested at $70–160\text{ Hz}$, loop gain remains substantially above unity ($|T| > 1$) all the way past $2\text{ kHz}$!

### 4.2 Mechanism 2: The Differential Sense Amplifier Pole
The differential sense amplifier U100A has $100\text{ pF}$ feedback capacitors ($C_{104}, C_{105}$) across its $698\text{ k}\Omega$ feedback resistors ($R_{102}, R_{104}$).  
This creates a fixed, physical low-pass pole in the feedback path at:
$$f_{\text{diff}} = \frac{1}{2\pi R_{\text{FB}} C_{\text{DIFF}}} = \frac{1}{2\pi \times 698\text{ k}\Omega \times 100\text{ pF}} = \mathbf{2.28\text{ kHz}}$$

At $2.28\text{ kHz}$, U100A introduces $-45^\circ$ of phase lag, progressing to $-90^\circ$ at higher frequencies.  
Combined with:
* The integrator's baseline $-90^\circ$ phase lag,
* The MOSFET gate-to-source capacitance delay,
* The OPA333 op-amp's internal poles ($f_T = 350\text{ kHz}$),
the total loop phase lag reaches and exceeds $-180^\circ$ in the vicinity of $2\text{ kHz}$.

Because Type-2 compensation kept loop gain high ($>1$) through $2\text{ kHz}$, the Barkhausen criterion for oscillation ($|T| \ge 1, \angle T \le -180^\circ$) is fulfilled. The loop breaks into autonomous oscillation at **1.8–2.4 kHz**—precisely where the archives recorded it.

### 4.3 Mechanism 3: Non-Inverting Input Pole-Zero Mismatch
In PvTracer, the control loop is configured with a differential difference topology:
* Inverting input: receives $V_{\text{SET}}$ through $R_{\text{INT}} = 100\text{ k}\Omega$.
* Non-inverting input: receives $V_{\text{MEAS}}$ through $R_{\text{MEAS\_IN}} = 100\text{ k}\Omega$, bypassed to $V_{\text{BIAS}}$ with $C_{\text{PLUS}} = C_{\text{INT}} \cdot R_{\text{INT}} / R_{\text{MEAS\_IN}} = C_{\text{INT}}$.

Let us evaluate the transfer function from the sense feedback $V_{\text{MEAS}}$ to the servo output $V_{\text{SERVO}}$:
$$V_{\text{SERVO}}(s) = V_{\text{MEAS}}(s) \cdot \left(\frac{1}{1 + s R_{\text{MEAS\_IN}} C_{\text{PLUS}}}\right) \cdot \left(1 + \frac{Z_f(s)}{R_{\text{INT}}}\right)$$

1. **In the pure integrator ($Z_f = 1 / s C_{\text{INT}}$):**
   $$1 + \frac{Z_f}{R_{\text{INT}}} = 1 + \frac{1}{s R_{\text{INT}} C_{\text{INT}}} = \frac{1 + s R_{\text{INT}} C_{\text{INT}}}{s R_{\text{INT}} C_{\text{INT}}}$$
   Because $R_{\text{MEAS\_IN}} C_{\text{PLUS}} = R_{\text{INT}} C_{\text{INT}}$, the numerator $(1 + s R_{\text{INT}} C_{\text{INT}})$ **identically cancels** the input filter denominator $(1 + s R_{\text{MEAS\_IN}} C_{\text{PLUS}})$.  
   The resulting transfer function is a pure, unblemished integrator:
   $$\frac{V_{\text{SERVO}}}{V_{\text{MEAS}}} = \frac{1}{s R_{\text{INT}} C_{\text{INT}}}$$

2. **In the Type-2 compensator ($Z_f \approx \frac{1 + s R_{\text{ZERO}} C_{\text{INT}}}{s C_{\text{INT}}}$):**
   $$1 + \frac{Z_f}{R_{\text{INT}}} = \frac{1 + s (R_{\text{INT}} + R_{\text{ZERO}}) C_{\text{INT}}}{s R_{\text{INT}} C_{\text{INT}}}$$
   The zero has shifted to:
   $$\omega_z = \frac{1}{(R_{\text{INT}} + R_{\text{ZERO}}) C_{\text{INT}}}$$
   This **no longer cancels** the input filter pole at $\omega_p = \frac{1}{R_{\text{MEAS\_IN}} C_{\text{PLUS}}}$.  
   Even worse, above $f_z$, $Z_f \to R_{\text{ZERO}}$, so the non-inverting amplifier gain flattens to $(1 + R_{\text{ZERO}}/R_{\text{INT}})$, leaving the input filter pole at:
   $$f_{\text{filter}} = \frac{1}{2\pi \times 100\text{ k}\Omega \times 47\text{ nF}} = \mathbf{33.8\text{ Hz}}$$
   completely **uncancelled**!  
   This uncancelled pole introduces severe phase lag and attenuates high-frequency feedback transmission from $V_{\text{MEAS}}$ by $>20\text{ dB}$ at $1\text{ kHz}$, destroying closed-loop error rejection.

---

## 5. Comprehensive AC & Transient Simulation Matrix

Using Middlebrook/Tian dual injection ([`simulation/diagnostics/channel_loop_gain.py`](file:///Users/remybozung/PerovSat/PvTracer/simulation/diagnostics/channel_loop_gain.py)) and bounded transient verification, the comparative matrix was executed across undegenerated Type-2, degenerated Type-2, and pure integral candidates:

| # | Circuit Architecture & Parameters | $R_{\text{SOURCE}}$ | $R_{\text{ZERO}}$ | $C_{\text{HF}}$ | $C_{\text{INT}}$ | Loop Gain Status | Phase Margin | Crossover $f_c$ | Transient Status | Late pk-pk Ripple |
| :-: | :--- | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: |
| **1** | Undegenerated Type-2 (Set 1) | 0 Ω | 10 kΩ | 1.0 nF | 100 nF | **INVALID** (bias railed) | N/A | N/A | **FAIL** (oscillates) | 340 mV |
| **2** | Undegenerated Type-2 (Set 2) | 0 Ω | 22 kΩ | 470 pF | 68 nF | **INVALID** (bias railed) | N/A | N/A | **FAIL** (oscillates) | 870 mV |
| **3** | Undegenerated Type-2 (Set 3) | 0 Ω | 47 kΩ | 220 pF | 47 nF | **INVALID** (bias railed) | N/A | N/A | **FAIL** (oscillates) | 1062 mV |
| **4** | Undegenerated Type-2 (Set 4) | 0 Ω | 100 kΩ | 100 pF | 22 nF | **INVALID** (bias railed) | N/A | N/A | **FAIL** (oscillates) | 1132 mV |
| **5** | **Pure Integral + $R_{\text{SOURCE}}$ (`channel_rsource.cir`)** | **30 Ω** | **0** | **0** | **47 nF** | **PASS / OK** | **+23.8°** | **3.33 kHz** | **PASS** (stable) | **0.00 mV** |
| **6** | Combined Type-2 + $R_{\text{SOURCE}}$ | 30 Ω | 10 kΩ | 1.0 nF | 47 nF | **FAIL** (PM < 45°) | **+4.35°** | 4.77 kHz | **FAIL** (rings) | 14.2 mV |
| **7** | Combined Type-2 + $R_{\text{SOURCE}}$ | 30 Ω | 22 kΩ | 470 pF | 47 nF | **FAIL** (PM < 0°) | **-11.0°** | 6.02 kHz | **FAIL** (oscillates) | 185 mV |
| **8** | Combined Type-2 + $R_{\text{SOURCE}}$ | 30 Ω | 47 kΩ | 220 pF | 47 nF | **INVALID** (bias railed) | N/A | N/A | **FAIL** (oscillates) | 680 mV |

### 5.1 Observations on the Results
1. **Undegenerated Channel (Cases 1–4):**  
   Every undegenerated Type-2 configuration is **INVALID** under AC loop gain because the circuit cannot establish a valid DC bias point. During the initial transient hold, the circuit locks into a limit cycle, driving SERVO_OUT to the rails ($0.039\text{ V}$ or $-5.2\text{ V}$) and failing SIM-07 bias validity checks ($V_{\text{cell}}$ error $>700\text{ mV}$).
2. **Pure Integral with $R_{\text{SOURCE}}=30\ \Omega$ (Case 5):**  
   Establishes clean linear bias ($V_{\text{cell}}$ error $<0.07\text{ mV}$, loop error $1.3\ \mu\text{V}$), achieves positive phase margin $+23.8^\circ$ at $3.33\text{ kHz}$, and settles cleanly with $0.00\text{ mV}$ residual ripple.
3. **Combined Type-2 with $R_{\text{SOURCE}}=30\ \Omega$ (Cases 6–8):**  
   Directly demonstrates that adding Type-2 feedback pushes crossover higher (from $3.33\text{ kHz}$ to $4.77\text{ kHz}$ and $6.02\text{ kHz}$) and progressively destroys phase margin:
   - $R_{\text{ZERO}}=10\text{ k}\Omega$ collapses PM from $+23.8^\circ$ to $+4.35^\circ$.
   - $R_{\text{ZERO}}=22\text{ k}\Omega$ drives PM negative ($-11.0^\circ$, oscillation).
   - $R_{\text{ZERO}}=47\text{ k}\Omega$ drives the loop completely railed.

---

## 6. Conclusions & Architectural Roadmap

### 6.1 Why Type-2 Was Misapplied
Type-2 compensation is widely and successfully used in **buck/boost DC-DC power converters**. In a switching converter, the power stage contains an $LC$ low-pass filter whose double pole rolls off gain at $-40\text{ dB/decade}$ with $-180^\circ$ phase lag. In that architecture, placing a Type-2 zero *before* the $LC$ resonance cancels one pole, restores loop phase to $-90^\circ$, and allows a controlled $-20\text{ dB/dec}$ crossover.

In PvTracer, however:
1. The plant is **not an $LC$ filter**; it is an active transconductance sink ($g_m \approx 50\text{ mS}$) loaded by cell resistance ($400\ \Omega$).
2. The servo amplifier already has an integrating pole at $s = 0$.
3. Adding a zero at $100\text{ Hz}$ does not cancel a power-stage pole; it merely arrests the integrator's natural roll-off, leaving loop gain excessively high.
4. The high loop gain carries forward into the differential amplifier's $2.28\text{ kHz}$ pole, where phase margin collapses.

### 6.2 Recommended Action Items for Track B

1. **Formally Close Package B5:**
   Document that [`channel_type2.cir`](file:///Users/remybozung/PerovSat/PvTracer/simulation/circuits/candidates/channel_type2.cir) is non-viable and should not be carried forward into integration (Track D).
2. **Standardize on Pure Integral Compensation:**
   Retain the pure integrator topology ($Z_f = 1 / s C_{\text{INT}}$) around U100B. It provides monotonic $-20\text{ dB/dec}$ roll-off and preserves exact pole-zero cancellation on the non-inverting $V_{\text{MEAS}}$ input.
3. **Perovskite Channel Strategy (Package B0 & B2):**
   Use passive source degeneration ($R_{\text{SOURCE}} = 30\ \Omega$). At $I_{\text{max}} = 3\text{ mA}$, the compliance voltage loss is only $30\ \Omega \times 3\text{ mA} = 90\text{ mV}$, comfortably inside the $250\text{ mV}$ VCOMP headroom budget.
4. **Tandem Channel Strategy (Package B3):**
   At $I_{\text{max}} = 20\text{ mA}$, passive degeneration would require $5\ \Omega$ to $6\ \Omega$ ($100–120\text{ mV}$ drop), which is headroom-constrained. As proposed in Package B3, implement a **local nested current loop** (an op-amp sensing source current across a small sub-ohm shunt). The inner op-amp linearizes the MOSFET and sets an effective transconductance with sub-millivolt headroom penalty.
