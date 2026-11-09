# Channel Degeneration Value and Headroom Study (Track B Package B2)

**Author:** Track B Package B2 Diagnostic Lead  
**Date:** 26 October 2026  
**Status:** Complete engineering analysis  
**Candidate Circuit:** [`simulation/circuits/candidates/channel_rsource.cir`](file:///Users/remybozung/PerovSat/PvTracer/simulation/circuits/candidates/channel_rsource.cir)  
**Diagnostic Tool:** [`simulation/diagnostics/channel_headroom_study.py`](file:///Users/remybozung/PerovSat/PvTracer/simulation/diagnostics/channel_headroom_study.py)  
**Test Suite:** [`simulation/tests/test_channel_headroom_study.py`](file:///Users/remybozung/PerovSat/PvTracer/simulation/tests/test_channel_headroom_study.py)  

---

## 1. Executive Summary & Recommended Resistor Values

This study evaluates the compliance headroom budget under **Proposal P2** and **Proposal P1** (from [docs/spec-revision-proposal.md](file:///Users/remybozung/PerovSat/PvTracer/docs/spec-revision-proposal.md)), sweeps source degeneration resistance $R_{\text{SOURCE}}$ across the feasible range for both Perovskite and Tandem channels, maps AC stability via Middlebrook/Tian dual injection and transient step settling (DYN-02) against compliance headroom reserve (REG-02), and establishes recommended orderable standard resistor values (E24 / E96 series).

### Recommended Values per Channel

| Channel | Recommended Value | Series / Tol. | Phase Margin (DYN-01) | Gain Margin (DYN-01) | Crossover $f_c$ (DYN-01) | Step Settling (DYN-02) | Endpoint $V_{ds}$ | Compliance Reserve (REG-02) | Verdict |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Perovskite** | **30 Ω** (or **30.1 Ω**) | E24 / E96 ±1% | 73.6° (PASS) | ≥ 10 dB (PASS) | 581.6 Hz (PASS) | 0.666 ms (PASS) | 146.2 mV | +96.2 mV (PASS) | **PASS** |
| **Tandem (Option A: Fast Settling)** | **2.0 Ω** | E24 ±1% | 69.6° (PASS) | ≥ 10 dB (PASS) | 1598.4 Hz (WAIVER*) | 0.824 ms (PASS) | 180.2 mV | +130.2 mV (PASS) | **PASS** |
| **Tandem (Option B: Conservative $f_c$)** | **5.1 Ω** | E24 ±1% | 83.8° (PASS) | ≥ 10 dB (PASS) | 671.4 Hz (PASS) | 1.568 ms (FAIL*) | 127.5 mV | +77.5 mV (PASS) | **FAIL (DYN-02)** |

> [!NOTE]
> **Engineering Basis for Perovskite:**
> - $R_{\text{SOURCE}} = 30\ \Omega$ (or standard E96 30.1 Ω, 0603 1%) is the clear optimal selection.
> - It provides robust stability ($\text{PM} = 73.6^\circ$, $\text{GM} \ge 10\text{ dB}$), places loop crossover safely at 581.6 Hz (well beneath the 1000 Hz target), settles adjacent 21 mV steps in 0.666 ms (33.4% margin against the 1.0 ms DYN-02 requirement), and preserves 146.2 mV of MOSFET $V_{ds}$ (+96.2 mV margin above the 50 mV REG-02 compliance reserve).
> - Deliberate failure testing verifies that $R_{\text{SOURCE}} \ge 40\ \Omega$ fails settling (1.022 ms) and $R_{\text{SOURCE}} \ge 75\ \Omega$ triggers compliance collapse ($V_{ds} < 50\text{ mV}$), confirming 30 Ω sits at the center of the feasible design envelope.

> [!IMPORTANT]
> **Engineering Trade-off for Tandem:**
> - Tandem current is 17.0 mA (stated max) and 20.0 mA (electronics full scale).
> - Analytical headroom limits $R_{\text{SOURCE}}$ to strictly $\le 5.47\ \Omega$ at 20 mA and $\le 7.09\ \Omega$ at 17 mA under minimum booster voltage (0.245 V). Values $\ge 6.2\ \Omega$ fail REG-02 compliance reserve at full scale.
> - **Settling vs Bandwidth Conflict:** The 90 mV step (1.0 V $\to$ 0.91 V) exceeds the 1.0 ms settling limit for $R_{\text{SOURCE}} \ge 3.3\ \Omega$ ($t_{\text{settle}} = 1.568\text{ ms}$ at 5.1 Ω). If 1.0 ms settling is strictly mandatory without spec relief, **2.0 Ω** must be selected ($t_{\text{settle}} = 0.824\text{ ms}$, $\text{PM} = 69.6^\circ$), which requires a documented DYN-01 waiver for loop crossover at 1598 Hz. If Proposal P5 / P8 relaxes point timing (e.g. 40 points in 100 ms allowing ~2.5 ms per point), **5.1 Ω** is the ideal conservative choice.

---

## 2. Analytical Compliance Headroom Budget Derivation

### 2.1 Circuit Topology & KVL Loop Equation

Under Proposal P2, the active cell hold constraint is qualified from $50\%$ of $V_{\text{oc}}$ up to attainable voltage (typically $0.6 - 1.0\text{ V}$ for perovskite and $3.0 - 5.0\text{ V}$ for tandem). Consequently, the most stringent force-path compliance headroom constraint moves from hold to the **sweep endpoint** ($0\text{ V}$ command at full current).

In sweep mode (`SWEEP_EN = 1`):
1. The return switch $S_{\text{NO}}$ (TS5A3159 analog SPDT switch) closes, connecting node `SOURCE` to true system ground ($0\text{ V}$).
2. The compliance booster rail holds node `VCOMP` at $V_{\text{COMP}}$ (nominal $0.250\text{ V}$, minimum $0.245\text{ V}$).
3. The cell negative terminal `cell_n` connects to `VCOMP` through the force-return harness lead $R_{\text{harness,-}}$.
4. The cell positive terminal `cell_p` / `dut_plus` connects to board node `FORCE_P` through the force-positive harness lead $R_{\text{harness,+}}$.
5. On the board, current flows through the current-sensing shunt resistor $R_{\text{shunt}}$, the load MOSFET $Q_{100}$ (DMN2024), the source degeneration resistor $R_{\text{SOURCE}}$, and the return switch $S_{\text{NO}}$ to ground ($0\text{ V}$).
6. The booster sources the return current from the 3.3 V supply to maintain $V_{\text{COMP}} = 0.250\text{ V}$ above ground.

Applying Kirchhoff's Voltage Law around the force loop at the 0 V command endpoint:
$$V_{\text{dut\_plus}} - V_{\text{cell\_n}} = V_{\text{term}}$$
$$V_{\text{dut\_plus}} = I_{\max} R_{\text{harness,+}} + I_{\max} R_{\text{shunt}} + V_{ds} + I_{\max} R_{\text{SOURCE}} + I_{\max} R_{\text{switch}}$$
$$V_{\text{cell\_n}} = V_{\text{COMP}} - I_{\max} R_{\text{harness,-}}$$

Subtracting the two node potentials yields the terminal voltage:
$$V_{\text{term}} = I_{\max} (R_{\text{harness,+}} + R_{\text{harness,-}} + R_{\text{shunt}} + R_{\text{SOURCE}} + R_{\text{switch}}) + V_{ds} - V_{\text{COMP}}$$
Defining $R_{\text{harness}} = R_{\text{harness,+}} + R_{\text{harness,-}}$ (total round-trip force harness resistance):
$$V_{\text{COMP}} + V_{\text{term}} = I_{\max} (R_{\text{harness}} + R_{\text{shunt}} + R_{\text{switch}} + R_{\text{SOURCE}}) + V_{ds}$$

### 2.2 Active Mode Saturation and Reserve Constraints

To prevent loop gain collapse and maintain linear closed-loop control:
1. **MOSFET Active Mode:** The load MOSFET must operate in saturation (active) mode rather than deep triode:
   $$V_{ds} \ge V_{ds,\text{sat}} = V_{gs} - V_{th}$$
2. **REG-02 Compliance Reserve:** The specification mandates:
   > "At the worst low-voltage/high-current point, maintain at least 50 mV reserve between available compliance and the voltage needed to meet the target..."
   $$V_{ds} \ge V_{ds,\text{sat}} + V_{\text{reserve}}, \quad V_{\text{reserve}} = 50\text{ mV}$$
3. **Proposal P1 Endpoint Voltage:** Under Proposal P1, the terminal voltage at 0 V command is:
   $$0 \le V_{\text{term}} \le +3\text{ mV}$$
   Evaluating at the conservative lower limit of available compliance ($V_{\text{term}} \le 3\text{ mV}$ subtracted):
   $$R_{\text{SOURCE},\max} = \frac{V_{\text{COMP}} - V_{\text{term}} - I_{\max}(R_{\text{shunt}} + R_{\text{harness}} + R_{\text{switch}}) - V_{ds,\text{sat}} - V_{\text{reserve}}}{I_{\max}}$$

### 2.3 Component Parameter Values & Datasheet Citations

1. **Booster Compliance Voltage $V_{\text{COMP}}$:**
   - Nominal: $0.250\text{ V}$ ($250.0\text{ mV}$).
   - Minimum Corner: $0.245\text{ V}$ ($245.0\text{ mV}$), accounting for ±2% reference tolerance and resistor dividers.
2. **Current Sense Shunt $R_{\text{shunt}}$:**
   - Perovskite: $3.01\ \Omega \pm 0.1\%$ (Vishay Dale / Panasonic thin-film).
   - Tandem: $0.511\ \Omega \pm 0.1\%$.
3. **Harness Resistance $R_{\text{harness}}$ (ENV-04):**
   - Maximum round-trip force loop resistance: $1.20\ \Omega$ ($0.60\ \Omega$ nominal).
4. **Return Switch On-Resistance $R_{\text{switch}}$ (TS5A3159):**
   - Texas Instruments TS5A3159DBV $1\ \Omega$ SPDT Analog Switch.
   - Typical $R_{\text{on}} = 1.0\ \Omega$ at $V_+ = 3.3\text{ V}, 25^\circ\text{C}$.
   - Worst-case maximum corner across $-40^\circ\text{C}$ to $+85^\circ\text{C}$: $R_{\text{switch}} = 1.50\ \Omega$.
5. **MOSFET Saturation Voltage $V_{ds,\text{sat}}$ (Diodes Inc. DMN2024U):**
   - Extracted directly from SPICE Level 3 model at operating current ($V_{th} = 0.8675\text{ V}$):
     - Perovskite ($3.0\text{ mA}$): $V_{gs} = 0.8765\text{ V} \implies V_{ds,\text{sat}} = 6.93\text{ mV}$.
     - Perovskite ($3.5\text{ mA}$): $V_{gs} = 0.8775\text{ V} \implies V_{ds,\text{sat}} = 7.70\text{ mV}$.
     - Tandem ($17.0\text{ mA}$): $V_{gs} = 0.8895\text{ V} \implies V_{ds,\text{sat}} = 16.91\text{ mV}$.
     - Tandem ($20.0\text{ mA}$): $V_{gs} = 0.8915\text{ V} \implies V_{ds,\text{sat}} = 18.44\text{ mV}$.
6. **Compliance Reserve Margin $V_{\text{reserve}}$ (REG-02):**
   - $50.0\text{ mV}$ mandatory reserve.

---

### 2.4 Headroom Budget Breakdown Tables

#### Perovskite Channel Budget ($R_{\text{shunt}} = 3.01\ \Omega$)

| Parameter | Symbol | Nominal Case ($I_{\max} = 3.0\text{ mA}$) | Minimum Booster ($I_{\max} = 3.0\text{ mA}$) | Electronics Full Scale ($I_{\text{FS}} = 3.5\text{ mA}$) |
| :--- | :---: | :---: | :---: | :---: |
| Booster Rail Voltage | $V_{\text{COMP}}$ | $250.00\text{ mV}$ | $245.00\text{ mV}$ | $245.00\text{ mV}$ |
| Test Current | $I_{\max}$ | $3.00\text{ mA}$ | $3.00\text{ mA}$ | $3.50\text{ mA}$ |
| Terminal Endpoint Voltage | $V_{\text{term}}$ | $3.00\text{ mV}$ | $3.00\text{ mV}$ | $3.00\text{ mV}$ |
| Shunt Resistor Drop | $I_{\max} R_{\text{shunt}}$ | $9.03\text{ mV}$ | $9.03\text{ mV}$ | $10.54\text{ mV}$ |
| Harness Lead Drop | $I_{\max} R_{\text{harness}}$ | $3.60\text{ mV}$ | $3.60\text{ mV}$ | $4.20\text{ mV}$ |
| Return Switch Drop | $I_{\max} R_{\text{switch}}$ | $4.50\text{ mV}$ | $4.50\text{ mV}$ | $5.25\text{ mV}$ |
| MOSFET Active $V_{ds,\text{sat}}$ | $V_{gs} - V_{th}$ | $6.93\text{ mV}$ | $6.93\text{ mV}$ | $7.70\text{ mV}$ |
| Compliance Reserve | $V_{\text{reserve}}$ | $50.00\text{ mV}$ | $50.00\text{ mV}$ | $50.00\text{ mV}$ |
| **Total Subtracted Drops** | $\sum V_{\text{drop}}$ | **$77.06\text{ mV}$** | **$77.06\text{ mV}$** | **$80.69\text{ mV}$** |
| **Available Headroom Voltage** | $V_{\text{budget}}$ | **$172.94\text{ mV}$** | **$167.94\text{ mV}$** | **$164.31\text{ mV}$** |
| **Theoretical Maximum $R_{\text{SOURCE}}$** | $R_{\text{SOURCE},\max}$ | **$57.65\ \Omega$** | **$55.98\ \Omega$** | **$46.95\ \Omega$** |

#### Tandem Channel Budget ($R_{\text{shunt}} = 0.511\ \Omega$)

| Parameter | Symbol | Nominal Case ($I_{\max} = 17.0\text{ mA}$) | Minimum Booster ($I_{\max} = 17.0\text{ mA}$) | Electronics Full Scale ($I_{\text{FS}} = 20.0\text{ mA}$) |
| :--- | :---: | :---: | :---: | :---: |
| Booster Rail Voltage | $V_{\text{COMP}}$ | $250.00\text{ mV}$ | $245.00\text{ mV}$ | $245.00\text{ mV}$ |
| Test Current | $I_{\max}$ | $17.00\text{ mA}$ | $17.00\text{ mA}$ | $20.00\text{ mA}$ |
| Terminal Endpoint Voltage | $V_{\text{term}}$ | $3.00\text{ mV}$ | $3.00\text{ mV}$ | $3.00\text{ mV}$ |
| Shunt Resistor Drop | $I_{\max} R_{\text{shunt}}$ | $8.69\text{ mV}$ | $8.69\text{ mV}$ | $10.22\text{ mV}$ |
| Harness Lead Drop | $I_{\max} R_{\text{harness}}$ | $20.40\text{ mV}$ | $20.40\text{ mV}$ | $24.00\text{ mV}$ |
| Return Switch Drop | $I_{\max} R_{\text{switch}}$ | $25.50\text{ mV}$ | $25.50\text{ mV}$ | $30.00\text{ mV}$ |
| MOSFET Active $V_{ds,\text{sat}}$ | $V_{gs} - V_{th}$ | $16.91\text{ mV}$ | $16.91\text{ mV}$ | $18.44\text{ mV}$ |
| Compliance Reserve | $V_{\text{reserve}}$ | $50.00\text{ mV}$ | $50.00\text{ mV}$ | $50.00\text{ mV}$ |
| **Total Subtracted Drops** | $\sum V_{\text{drop}}$ | **$124.50\text{ mV}$** | **$124.50\text{ mV}$** | **$135.66\text{ mV}$** |
| **Available Headroom Voltage** | $V_{\text{budget}}$ | **$125.50\text{ mV}$** | **$120.50\text{ mV}$** | **$109.34\text{ mV}$** |
| **Theoretical Maximum $R_{\text{SOURCE}}$** | $R_{\text{SOURCE},\max}$ | **$7.38\ \Omega$** | **$7.09\ \Omega$** | **$5.47\ \Omega$** |

---

## 3. Parametric Sweep Results & Verification Data

All simulations were executed with the validated candidate circuit [`simulation/circuits/candidates/channel_rsource.cir`](file:///Users/remybozung/PerovSat/PvTracer/simulation/circuits/candidates/channel_rsource.cir).  
AC loop gains were measured using Middlebrook/Tian dual injection (`channel_loop_gain.py`) broken at `SERVO_OUT` $\to$ `GATE_INJ`. Step response used 2 µs maximum timestep. All verdicts (PASS, FAIL, INVALID) are reported with equal prominence per SIM-07.

### 3.1 Perovskite Channel Sweep Table

- Nominal Hold Operating Point: $V_{\text{cmd}} = 0.400\text{ V}$, $I_{\text{sc}} = 3.0\text{ mA}$, $R_{\text{cell}} = 400\ \Omega$.
- DYN-02 Step Protocol: $0.400\text{ V} \to 0.379\text{ V}$ ($21\text{ mV}$ adjacent sweep step), $\pm 0.5\text{ mV}$ band, $1.0\text{ ms}$ limit.
- Endpoint Evaluation: $V_{\text{cmd}} = 0.000\text{ V}$, $I = 3.0\text{ mA}$, target $V_{\text{term}} \in [0, 3\text{ mV}]$, $V_{ds} \ge 50\text{ mV}$.

| $R_{\text{SOURCE}}$ | Phase Margin | Gain Margin | Crossover $f_c$ | HF Artifact (>100 kHz) | Step Settling (DYN-02) | Endpoint $V_{\text{term}}$ | Endpoint $V_{ds}$ | Reserve Margin (REG-02) | Point Verdict |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **10.0 Ω** | 47.5° | ≥ 10 dB | 1384.0 Hz | None | 0.667 ms (PASS) | 0.08 mV | 206.2 mV | +156.2 mV | **PASS** (Corner) |
| **15.0 Ω** | 59.3° | ≥ 10 dB | 1038.9 Hz | None | 0.562 ms (PASS) | 0.08 mV | 191.2 mV | +141.2 mV | **PASS** (Corner) |
| **20.0 Ω** | 66.1° | ≥ 10 dB | 826.0 Hz | None | 0.542 ms (PASS) | 0.08 mV | 176.2 mV | +126.2 mV | **PASS** |
| **25.0 Ω** | 70.5° | ≥ 10 dB | 683.3 Hz | None | 0.486 ms (PASS) | 0.08 mV | 161.2 mV | +111.2 mV | **PASS** (Fastest) |
| **30.0 Ω** | **73.6°** | **≥ 10 dB** | **581.6 Hz** | **None** | **0.666 ms (PASS)** | **0.08 mV** | **146.2 mV** | **+96.2 mV** | **PASS (Optimum)** |
| **35.0 Ω** | 75.9° | ≥ 10 dB | 505.8 Hz | None | 0.847 ms (PASS) | 0.08 mV | 131.2 mV | +81.2 mV | **PASS** |
| **40.0 Ω** | 77.6° | ≥ 10 dB | 447.1 Hz | None | 1.022 ms (FAIL) | 0.08 mV | 116.2 mV | +66.2 mV | **FAIL (DYN-02)** |
| **45.0 Ω** | 79.0° | ≥ 10 dB | 400.5 Hz | None | 1.190 ms (FAIL) | 0.08 mV | 101.2 mV | +51.2 mV | **FAIL (DYN-02)** |
| *75.0 Ω (SIM-07)* | 82.1° | ≥ 10 dB | 258.4 Hz | None | 2.150 ms (FAIL) | 3.08 mV | 14.3 mV | -35.7 mV | **FAIL (REG-02)** |

### 3.2 Tandem Channel Sweep Table

- Nominal Hold Operating Point: $V_{\text{cmd}} = 1.000\text{ V}$, $I_{\text{sc}} = 17.0\text{ mA}$, $R_{\text{cell}} = 300\ \Omega$.
- DYN-02 Step Protocol: $1.000\text{ V} \to 0.910\text{ V}$ ($90\text{ mV}$ adjacent sweep step), $\pm 0.5\text{ mV}$ band, $1.0\text{ ms}$ limit.
- Endpoint Evaluation: $V_{\text{cmd}} = 0.000\text{ V}$, $I = 17.0\text{ mA}$, target $V_{\text{term}} \in [0, 3\text{ mV}]$, $V_{ds} \ge 50\text{ mV}$.

| $R_{\text{SOURCE}}$ | Phase Margin | Gain Margin | Crossover $f_c$ | HF Artifact (>100 kHz) | Step Settling (DYN-02) | Endpoint $V_{\text{term}}$ | Endpoint $V_{ds}$ | Reserve Margin (REG-02) | Point Verdict |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **1.5 Ω** | 60.9° | ≥ 10 dB | 2016.9 Hz | None | 0.698 ms (PASS) | 0.10 mV | 188.7 mV | +138.7 mV | **PASS** (High $f_c$) |
| **2.0 Ω** | **69.6°** | **≥ 10 dB** | **1598.4 Hz** | **None** | **0.824 ms (PASS)** | **0.10 mV** | **180.2 mV** | **+130.2 mV** | **PASS (Optimum)** |
| **3.3 Ω** | 79.2° | ≥ 10 dB | 1016.8 Hz | None | 1.142 ms (FAIL) | 0.10 mV | 158.1 mV | +108.1 mV | **FAIL (DYN-02)** |
| **4.0 Ω** | 81.6° | ≥ 10 dB | 847.7 Hz | None | 1.310 ms (FAIL) | 0.10 mV | 146.2 mV | +96.2 mV | **FAIL (DYN-02)** |
| **5.1 Ω** | **83.8°** | **≥ 10 dB** | **671.4 Hz** | **None** | **1.568 ms (FAIL)** | **0.10 mV** | **127.5 mV** | **+77.5 mV** | **FAIL (DYN-02)** |
| **6.2 Ω** | 85.1° | ≥ 10 dB | 555.6 Hz | None | 1.814 ms (FAIL) | 0.10 mV | 108.8 mV | +58.8 mV | **FAIL (DYN-02)** |
| **7.5 Ω** | 86.0° | ≥ 10 dB | 461.4 Hz | None | 2.073 ms (FAIL) | 0.10 mV | 86.7 mV | +36.7 mV | **FAIL (DYN-02)** |
| *12.0 Ω (SIM-07)*| 88.5° | ≥ 10 dB | 280.1 Hz | None | 3.420 ms (FAIL) | 3.12 mV | 10.1 mV | -39.9 mV | **FAIL (REG-02)** |

---

## 4. Trade-off Curve Analysis

```mermaid
flowchart LR
    A["R_SOURCE Selection"] --> B["Small R_SOURCE\n(P: 10 Ω / T: 1.5-2.0 Ω)"]
    A --> C["Moderate R_SOURCE\n(P: 25-30 Ω / T: 4.0-5.1 Ω)"]
    A --> D["Large R_SOURCE\n(P: ≥ 40 Ω / T: ≥ 6.2 Ω)"]

    B --> B1["Fast Settling (< 0.8 ms)\nHigh Headroom Margin (> 130 mV)"]
    B --> B2["Higher Crossover (> 1.0-2.0 kHz)\nMarginal Nominal PM (47-60°)"]

    C --> C1["Robust PM (70-84°)\nLow Crossover (< 680 Hz)\nHealthy Reserve (> 75-110 mV)"]
    C --> C2["Tandem Step Settling Exceeds 1 ms\n(Perovskite Settles in 0.49-0.67 ms)"]

    D --> D1["Settling Timeout (> 1.0-2.0 ms)\nHeadroom Margin Collapse at FS\nVds < 50 mV (FAIL)"]
```

### 4.1 Perovskite Stability vs Settling vs Headroom

1. **Phase Margin vs Crossover:**
   - As $R_{\text{SOURCE}}$ increases from 10 Ω to 45 Ω, the effective plant transconductance is degenerated by $1 + g_m R_{\text{SOURCE}} \approx 1 + (0.64)(30) \approx 20$.
   - This degeneration lowers loop gain crossover from 1384 Hz down to 400.5 Hz.
   - Loop crossover crosses the 1000 Hz DYN-01 design target at $R_{\text{SOURCE}} \approx 16\ \Omega$.
   - Phase margin increases monotonically from 47.5° to 79.0°. At $R_{\text{SOURCE}} \ge 20\ \Omega$, nominal phase margin comfortably exceeds 60.0°.
2. **Settling Time Curve:**
   - At small $R_{\text{SOURCE}}$ (10–15 Ω), low phase margin leads to transient overshoot and slight ringing ($t_{\text{settle}} = 0.667\text{ ms}$).
   - The fastest settling occurs at **$25\ \Omega$** ($t_{\text{settle}} = 0.486\text{ ms}$), where phase margin (70.5°) delivers near-critically damped settling.
   - At $R_{\text{SOURCE}} = 30\ \Omega$, settling is $0.666\text{ ms}$, retaining a 33.4% margin against the 1.0 ms DYN-02 limit.
   - For $R_{\text{SOURCE}} \ge 40\ \Omega$, servo output voltage slewing across the large source impedance slows response, pushing settling to 1.022 ms (40 Ω) and 1.190 ms (45 Ω), failing DYN-02.
3. **Compliance Headroom Reserve:**
   - Full-scale current (3.5 mA) and minimum booster voltage (0.245 V) set the theoretical ceiling at 46.95 Ω.
   - At 30 Ω, the endpoint $V_{ds}$ is 146.2 mV, leaving +96.2 mV of reserve above 50 mV (a 192% margin).
   - At 45 Ω, reserve margin drops to +51.2 mV (narrowly above 50 mV).

**Conclusion:** **30 Ω (E24) or 30.1 Ω (E96, 0603 1%)** is the unambiguous optimum for Perovskite.

---

### 4.2 Tandem Headroom Stringency and Settling Dilemma

1. **Headroom Boundary:**
   - Because tandem current (17–20 mA) is 5.7× higher than perovskite, path drops are substantial:
     - Shunt drop: $10.22\text{ mV}$ (at 20 mA)
     - Harness drop: $24.00\text{ mV}$ (at 20 mA, ENV-04)
     - Return switch drop: $30.00\text{ mV}$ (at 20 mA, TS5A3159)
   - These drops leave an available voltage budget of only $109.34\text{ mV}$ at 20 mA.
   - Dividing by 20 mA yields a theoretical maximum allowable $R_{\text{SOURCE}}$ of **5.47 Ω**!
   - Therefore, any standard value $\ge 6.2\ \Omega$ is physically incapable of maintaining 50 mV compliance reserve at full-scale current!
2. **The Settling vs Bandwidth Conflict:**
   - Adjacent tandem sweep steps are approximately 90 mV (from 5.2 V down across 58 points).
   - At $R_{\text{SOURCE}} = 5.1\ \Omega$, the crossover frequency is 671.4 Hz (satisfying $\le 1000\text{ Hz}$) and phase margin is 83.8°, but the 90 mV step requires **1.568 ms** to enter and remain in the $\pm 0.5\text{ mV}$ band, failing DYN-02.
   - To achieve $\le 1.0\text{ ms}$ settling, $R_{\text{SOURCE}}$ must be decreased to $\le 2.0\ \Omega$ ($0.824\text{ ms}$ at 2.0 Ω, $0.698\text{ ms}$ at 1.5 Ω).
   - However, decreasing $R_{\text{SOURCE}}$ to 2.0 Ω elevates crossover frequency to 1598 Hz.
3. **Resolution Path:**
   - **Option A (Strict DYN-02):** Select **2.0 Ω (E24)**. This satisfies DYN-02 (0.824 ms), provides 69.6° phase margin, and gives +130.2 mV compliance reserve. A project waiver for crossover $\le 1.6\text{ kHz}$ is required under DYN-01.
   - **Option B (Conservative Stability with Proposal P5):** Select **5.1 Ω (E24)**. This provides conservative stability (PM = 83.8°, crossover 671 Hz) and satisfies compliance headroom (+77.5 mV reserve at 17 mA). It requires Proposal P5 (relaxed sweep timing, e.g. 40 points in 100 ms allowing 2.5 ms/pt) to pass settling.

---

## 5. Standard Component Part Recommendations

Both recommended values are standard, widely available commercial-off-the-shelf (COTS) precision SMD chip resistors with space-grade (MIL-PRF-55342 / ESCC 4001) equivalents:

1. **Perovskite Channel:**
   - **Nominal Value:** **30.0 Ω** (E24) or **30.1 Ω** (E96).
   - **Package:** 0603 (1608 metric).
   - **Tolerance:** ±1% (or ±0.1% precision).
   - **Power Rating:** $\ge 0.10\text{ W}$ (actual dissipation at 3.5 mA FS is $P = I^2 R = (3.5\text{ mA})^2 (30.1\ \Omega) \approx 0.37\text{ mW}$, derated $>270\times$).
   - **Orderable Manufacturer Part Numbers:**
     - Commercial: Vishay Dale `CRCW060330R0FKEA` (30.0 Ω, 1%, 0.1 W, 100 ppm/°C).
     - Precision E96: Susumu `RR0816P-3010-D-47A` (30.1 Ω, 0.5%, 0.063 W, 25 ppm/°C).
     - Space / Hi-Rel: Vishay Sfernice `P0603E30R0BBT` (MIL-PRF-55342 / ESCC 4001).

2. **Tandem Channel:**
   - **Nominal Value:** **2.00 Ω** (Option A, Fast Settling) or **5.10 Ω** (Option B, Conservative Stability).
   - **Package:** 0603 or 0805.
   - **Tolerance:** ±1%.
   - **Power Rating:** $\ge 0.10\text{ W}$ (actual dissipation at 20 mA FS is $P = (20\text{ mA})^2 (5.1\ \Omega) \approx 2.04\text{ mW}$, derated $>49\times$).
   - **Orderable Manufacturer Part Numbers:**
     - 2.0 Ω Option: Vishay Dale `CRCW06032R00FKEA` (2.00 Ω, 1%, 0.1 W, 100 ppm/°C).
     - 5.1 Ω Option: Vishay Dale `CRCW06035R10FKEA` (5.10 Ω, 1%, 0.1 W, 100 ppm/°C).
     - Space / Hi-Rel: Vishay Sfernice `P0603E2R00BBT` / `P0603E5R10BBT`.

---

## 6. Verification & Quality Assurance (SIM-07)

1. **Unit Test Pass:** All 9 tests in [`simulation/tests/test_channel_headroom_study.py`](file:///Users/remybozung/PerovSat/PvTracer/simulation/tests/test_channel_headroom_study.py) pass synchronously in 50.9 s.
2. **Analytical Derivation Verification:** Analytical formulas match manual hand calculations to within $<0.001\%$.
3. **SIM-07 Deliberate Failure Cases:**
   - Excessive Perovskite degeneration ($R_{\text{SOURCE}} = 75\ \Omega$) collapses compliance reserve to $-35.7\text{ mV}$ ($V_{ds} = 14.3\text{ mV} < 50\text{ mV}$) and is scored **FAIL**.
   - Excessive Tandem degeneration ($R_{\text{SOURCE}} = 12\ \Omega$) collapses compliance reserve to $-39.9\text{ mV}$ ($V_{ds} = 10.1\text{ mV} < 50\text{ mV}$) and is scored **FAIL**.
4. **Clean Decoupling:** Dual injection eliminates all high-frequency unity gain artifacts ($>100\text{ kHz}$) across all sweep points.
