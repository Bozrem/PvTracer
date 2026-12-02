# PvTracer Hardware Overview & Active Circuit Characterization

**Audience:** Cross-functional engineering & science team  
**Scope:** Active SPICE analog design ([channel.cir](../simulation/circuits/channel.cir), [booster.cir](../simulation/circuits/booster.cir), and [perovskite](../simulation/circuits/perovskite.json) / [silicon](../simulation/circuits/silicon.json) / [tandem](../simulation/circuits/tandem.json) builds)  
**Status:** Analog SPICE characterization (`ngspice 47`); MCU, DAC/ADC acquisition, fault interlocks, and PCB layout remain open/unintegrated.

---

## 1. System Overview & Current Operating Model

PvTracer is an eight-channel solar-cell current–voltage (IV) tracer (`4× Perovskite`, `2× Silicon`, `2× Tandem`) designed to hold seven cells continuously near their maximum power point while sweeping one selected cell down to `0.0 V` (`Isc`) over `~100 ms`. Rather than using switching converters, each channel regulates cell terminal voltage using a **linear MOSFET sink** (`DMN2024UFDF-7`) driven by a zero-drift analog servo (`OPA2333`), paired with four-wire Kelvin sensing to eliminate harness drops.

![PvTracer active hardware architecture and current return paths](figures/fig01-system-architecture.png)

### Why the `+250 mV` (`VCOMP`) Floating Return Rail Exists
* **In Hold (`SWEEP_EN = 0 V`):** Each channel's MOSFET source connects back to `VCOMP` (`+250 mV`), the same node tied to `CELL−`. Cell current circulates locally through the shunt, MOSFET, and hold switch without drawing pass current from the `3.3 V` supply.
* **In Sweep (`SWEEP_EN = 3.3 V`):** Only the active channel switches its MOSFET source to `GND` while `CELL−` remains anchored at `VCOMP (+250 mV)`. That `250 mV` offset supplies the headroom needed for the switch, shunt, source degeneration resistor, harness, and MOSFET so the cell terminals can be pulled down to `0.0 V` at full short-circuit current. During a sweep, the shared `VCOMP` booster sources the selected cell's return current from `3.3 V`.
* **External Digital/MCU Boundary:** An MCU (to be selected) will drive per-channel analog setpoints (`VSET`, `0–2.5 V`), assert one `SWEEP_EN` line at a time, and sample the analog `VMEAS` and `IMEAS` outputs (shifted by `VBIAS = +250 mV`).

### Active Simulated Channel Builds

| Build | Assumed Flight Count | Electronics Full Scale (V / I) | Shunt `RSHUNT` | Voltage Sense Gain `g` | Servo Compensation (`R_IN`, `C`, `R_Z`, `R_SRC`) |
| --- | ---: | --- | ---: | ---: | --- |
| **Perovskite** | 4 | `1.50 V` / `3.5 mA` | `3.01 Ω` | `698 kΩ / 499 kΩ = 1.3988` | `100 kΩ`, `47 nF`, `9.1 kΩ`, `30.0 Ω` |
| **Silicon (provisional)** | 2 | `2.20 V` / `10 mA` | `1.07 Ω` (`1.05 Ω` cand.) | `174 kΩ / 499 kΩ = 0.3487` | `20 kΩ`, `100 nF`, `1.0 kΩ`, `2.0 Ω` |
| **Tandem** | 2 | `6.00 V` / `20 mA` | `0.511 Ω` | `174 kΩ / 499 kΩ = 0.3487` | `20 kΩ`, `100 nF`, `1.0 kΩ`, `2.0 Ω` |

> **Note:** Active SPICE characterization uses simplified behavioral return switches (`1 Ω` / `100 MΩ`), ideal private `250 mV` `VBIAS` and `VSET` sources in isolated channel runs, and linear Norton or single-diode cell models ([pv_cell.cir](../simulation/subcircuits/pv_cell.cir)). Silicon currently reuses the tandem voltage scale (`174/499`) provisionally.

---

## 2. Core Measurement & Voltage-Control Loop

Each channel consists of four tightly coupled analog stages sharing one `OPA2333` dual zero-drift op-amp, one `INA190A4` current-sense amplifier, one `DMN2024UFDF-7` load MOSFET, and one `TS5A3159`-modeled SPDT return switch.

![Core channel measurement and voltage-control loop schematic](figures/fig02-core-channel-schematic.png)

### How the Four Stages Work Together
1. **Four-Wire Kelvin Cell & Current Sense:** `FORCE_P` carries load current through `RSHUNT` into the MOSFET drain, while high-impedance `SENSE_P` and `SENSE_N` measure voltage directly at the cell terminals. `X_INA190` (`G = 200 V/V`, referenced to `VBIAS = 0.250 V`) amplifies the Kelvin drop across `RSHUNT` to output `IMEAS = VBIAS + 200 · RSHUNT · I_shunt`. Firmware/analog decoding adds back the small current bypassing the shunt into the positive voltage-sense resistor network (`~µA` scale).
2. **Differential Voltage Sense (`X_U100A`):** A matched differential stage (`R101 = R103 = RDIFF_IN = 499 kΩ`, feedback `RFB_eff || 100 pF`) translates the floating differential cell voltage `Vcell = V(SENSE_P) − V(SENSE_N)` to a single-ended ground-referenced output `VMEAS = VBIAS + g · Vcell`.
3. **Symmetrical Lead-Lag Voltage Servo (`X_U100B`):** Integrates the difference between `VMEAS` and the scaled setpoint `VSET = VBIAS + g · V_command` using symmetric RC branches (`RMEAS_IN = RINT`, `CINT = C_PLUS`, `RZ = RZ_PLUS`) so the servo regulates `Vcell` independently of harness and shunt drops. In the adopted circuit, `RZ_PLUS` ties to quiet `VBIAS`; a candidate modification (`CPLUS_TO_SOURCE=1`, dashed purple) moves it to `SOURCE` to reject shared-rail crosstalk (see Section 5).
4. **MOSFET Sink & Hold/Sweep Switch (`X_Q100` + `SW`):** The servo drives the `DMN2024UFDF-7` gate through `RGATE = 100 Ω` (`RGS = 100 kΩ` pull-down) across source degeneration resistor `R_SOURCE` (`30 Ω` perovskite, `2 Ω` silicon/tandem) to linearize transconductance and stabilize light-load gain.

### Sweep Tracking, Readout Error & Step Settling (`27 °C`, `3.3 V`, `1 µF` Norton Cell)

During a standard 60-point descending sweep (`80% Voc → 0.0 V` at `1.667 ms` per point), each point waits `1.2 ms` after the DAC update before averaging four paired samples at `1.2, 1.3, 1.4, and 1.5 ms`. Across the sampled windows in isolated `1 µF` runs (ideal `250 mV` return), all three builds track within a fraction of a millivolt:

![Sweep tracking error, readout error, and single-dwell step response](figures/fig03-sweep-error-profiles.png)

* **Tracking Error (`V_term − V_cmd`):** Sampled errors stay between `+0.09` and `+0.21 mV` (Perovskite), `+0.10` and `+0.25 mV` (Silicon), and `+0.10` and `+0.44 mV` (Tandem) across all 60 points.
* **Analog Readout Error (`V_read − V_term` and `I_read − I_term`):** Before calibration, nominal analog decode tracks within `−0.09 mV` in voltage and `−2.5 µA` (Perovskite), `−7.2 µA` (Silicon), and `−14.9 µA` (Tandem) in current—driven primarily by `OPAx333` / `INA190A4` macro-model offsets and finite op-amp gain.
* **Single-Dwell Step Dynamics (Panel B):** Immediately after each `−70.5 mV` DAC step (`t = 0`), tracking error rings briefly across `0–0.9 ms` before entering the settled band ahead of the `1.2–1.5 ms` acquisition window (`+0.187 mV` at Tandem Point 30).

### Behavior at the `0.0 V` Endpoint (Sampled vs. Continuous Transient)

At the bottom of the sweep (`Point 59`, `V_command = 0.0 V`), the `1.2–1.5 ms` sampled average lands cleanly at `+0.188 mV` (Perovskite), `+0.252 mV` (Silicon), and `+0.312 mV` (Tandem). However, **continuous traces between `0` and `0.8 ms` show momentary negative terminal excursions** before the servo recovers:

![Continuous terminal voltage undershoot vs sampled average at 0.0 V endpoint](figures/fig04-zero-endpoint-transient.png)

* At `1 µF` and full current, Tandem dips to **`−13.81 mV` at `0.431 ms`** and Silicon dips to **`−3.05 mV` at `0.483 ms`**, while Perovskite remains positive (`+0.101 mV`).
* At lower cell capacitance or low light, the sub-millisecond undershoot grows sharper (`−17.08 mV` at `0.149 ms` for Tandem `100 nF` at `10%` light; `−4.18 mV` at `0.020 ms` for Perovskite `1 nF`).
* **Implication:** Averaging at `1.2–1.5 ms` hides sub-millisecond transient dips from the sampled IV curve, so any sensitive cell chemistry needs protection/verification against brief negative voltage swings right after the `0.0 V` step.

### Settling Time, Hold Steps & Internal Load Dissipation

![Measured 20ms-dwell settling times, hold step tracking, and internal MOSFET power](figures/fig05-settling-and-hold-step.png)

* **Settling Time vs. Capacitance (Panel A):** Measured using `20 ms`-dwell runs (settled band `±0.5 mV` & `±0.05% I_FS`):
  * **Perovskite:** `0.766 ms` max at `1 µF`, slowing to `1.64 ms` (`100 nF`) and `1.69 ms` (`1 nF`) because lower cell capacitance raises the loop crossover sensitivity.
  * **Silicon:** `0.893 ms` max at `1 µF` (`0.70–0.74 ms` at `100 nF` and `1 nF`).
  * **Tandem:** `1.288 ms` max at `1 µF` (Point 1, `4.09 V`), settling within `0.67–0.74 ms` at `100 nF` and `1 nF`.
* **Hold-Mode Command Steps (Panel B):** Stepping setpoint upward in Hold (`2.60 → 3.38 V` Tandem, `0.95 → 1.235 V` Silicon at `1 µF`) recovers smoothly to `<0.11 mV` steady error within `~1.5 ms`. (Note: the Perovskite `0.60 → 0.78 V` hold step failed ngspice convergence in the baseline.)
* **Internal MOSFET Power (Panel C):** Probing internal nodes (`GATE`, `SOURCE_INT`, `DRAIN_MOS`) across the nominal Tandem sweep shows `V_GS` stays around `0.87–0.90 V` while `V_DS × I_D` peaks at **`25.37 mW`** near mid-curve (`58.3 ms` absolute / `38.3 ms` into sweep).

---

## 3. Range Modification & Re-Scaling Guide

All three channel variants share the exact same schematic topology ([channel.cir](../simulation/circuits/channel.cir)). Changing a channel's voltage or current range only requires updating a coupled set of resistors and compensation capacitors—generated automatically via `python3 -m simulation.circuits.candidate`—subject to three hard circuit boundaries:
1. **Analog Signal Ceiling (`≤ 2.400 V`):** Keeps `VMEAS` and `IMEAS` comfortably inside the `2.560 V` ADC reference and `OPA2333`/`INA190` output swing across initial tolerances and `±40 °C` drift.
2. **DAC Command Span (`0–2.500 V`):** Keeps `VSET = VBIAS + g · V_command_FS ≤ 2.500 V`.
3. **Compliance Headroom (`VCOMP = 0.250 V`):** At `0.0 V` command and full-scale current `I_FS`, the sum of harness, shunt, return switch (`~1–2.1 Ω`), and `R_SOURCE` drops must leave sufficient `V_DS` across the MOSFET (`≥50 mV` reserve).

### Parametric Scaling Equations

| Design Parameter | Exact Governing Formula | Practical Constraint / Check |
| --- | --- | --- |
| **Voltage-Sense Gain (`g`)** | $g = \dfrac{R_{\mathrm{FB,eff}}}{R_{\mathrm{DIFF\_IN}}}$ where $R_{\mathrm{FB,eff}} = R_{\mathrm{FB}} \parallel R_{\mathrm{FB\_PAR}}$ | Choose $g \le \dfrac{2.400\,\mathrm{V} - 0.250\,\mathrm{V}}{V_{\mathrm{FS}}}$ (so `VMEAS ≤ 2.40 V` and `VSET ≤ 2.40 V`). Match `R101 = R103 = RDIFF_IN` and $R_{102} \parallel R_{210} = R_{104} \parallel R_{211} = R_{\mathrm{FB,eff}}$. |
| **Current Shunt (`RSHUNT`)** | $V_{\mathrm{IMEAS,FS}} = 0.250\,\mathrm{V} + 200 \cdot R_{\mathrm{SHUNT}} \cdot I_{\mathrm{FS}}$ | Choose $R_{\mathrm{SHUNT}} \le \dfrac{2.400\,\mathrm{V} - 0.250\,\mathrm{V}}{200 \cdot I_{\mathrm{FS}}} = \dfrac{10.75\,\mathrm{mV}}{I_{\mathrm{FS}}}$ (with tolerance/drift margin). |
| **Source Degeneration (`R_SOURCE`)** | $V_{\mathrm{DS,min}} \approx V_{\mathrm{COMP}} - I_{\mathrm{FS}}\,(R_{\mathrm{harness}} + R_{\mathrm{SHUNT}} + R_{\mathrm{SW}} + R_{\mathrm{SOURCE}})$ | Keep `R_SOURCE` small enough at high current that $V_{\mathrm{DS,min}}$ retains `≥50 mV` reserve above the MOSFET `RDS(on)` region (`30 Ω` @ `3.5 mA`; `2 Ω` @ `10–20 mA`). |
| **Servo Compensation (`RINT`, `CINT`, `RZ`)** | Keep $R_{\mathrm{MEAS\_IN}} = R_{\mathrm{INT}}$, $C_{\mathrm{PLUS}} = C_{\mathrm{INT}}$, $R_{\mathrm{Z\_PLUS}} = R_{\mathrm{Z}}$ | Scale integrator time constant $\tau_i = R_{\mathrm{INT}} C_{\mathrm{INT}}$ inversely with `g` and plant gain so unity crossover stays around `~500–700 Hz` across `1 nF–10 µF`. Keep `RDIFF_IN · CDIFF ≈ 50 µs` (`100 pF` @ `499 kΩ`). |
| **Readout Decode (Firmware/Analog)** | $V_{\mathrm{cell}} = \dfrac{V_{\mathrm{MEAS}} - V_{\mathrm{BIAS}}}{g}$, $\quad I_{\mathrm{shunt}} = \dfrac{I_{\mathrm{MEAS}} - V_{\mathrm{BIAS}}}{200\,R_{\mathrm{SHUNT}}}$ | Total cell current adds positive-sense bypass: $I_{\mathrm{cell}} \approx I_{\mathrm{shunt}} + \dfrac{V_{\mathrm{cell}} + V_{\mathrm{FORCE\_N}} - I_{\mathrm{shunt}}\,R_{\mathrm{ret}} - V_{\mathrm{BIAS}}}{R_{\mathrm{DIFF\_IN}} + R_{\mathrm{FB,eff}}}$. |

### Headroom & Sense-Impedance Tradeoffs

![Full-scale analog output headroom and sense-impedance trade](figures/fig06-range-headroom-and-sense-trade.png)

* **Silicon Shunt Selection (`1.07 Ω` vs. `1.05 Ω`, Panel A):** At `10.0 mA`, the provisional `1.07 Ω` shunt produces `2.390 V` nominally (`+10 mV` under `2.400 V`), but rises to **`2.4136 V`** under adverse initial tolerances and `±40 °C` drift (`−13.6 mV` past ceiling). Switching to **`1.05 Ω`** ([silicon-shunt-1r05.json](../simulation/circuits/candidates/silicon-shunt-1r05.json)) recovers `40.2 mV` of headroom (`2.3734 V` worst corner, `+26.6 mV` margin) at the cost of only `1.9%` coarser current resolution (`0.1860` vs. `0.1825 µA/LSB` on a 16-bit `2.56 V` ADC).
* **Sense-Input Impedance (`499 kΩ` vs. `249.5 kΩ` / `99.8 kΩ`, Panel B):** Lowering `RDIFF_IN` (and scaling `RFB` proportionally) shrinks PCB leakage sensitivity (`±1 nA` differential input leakage shifts terminal truth by `±0.998 mV` at `499 kΩ`, vs. `±0.499 mV` at `249.5 kΩ` and `±0.200 mV` at `99.8 kΩ`). However, at `99.8 kΩ`, the sense divider steals **`31.45 µA` of `31.59 µA` available (`99.6%`)** during a `1%` low-light tandem hold (`170 µA`, `4.3 V`), collapsing regulation by **`−67.6 mV`**. `499 kΩ` therefore remains the adopted baseline pending guarded layout and low-leakage validation (`249.5 kΩ` is a middle diagnostic option).

---

## 4. Shared `VCOMP` Compliance Booster

All eight channels share one `VCOMP` rail generated by an `OPA2310` error amplifier (`X_U8`) driving an `MMBT3904` NPN pass stage (`Q1`) from `3.3 V` ([booster.cir](../simulation/circuits/booster.cir)).

![Shared +250 mV compliance booster schematic](figures/fig07-booster-schematic.png)

### Dual-Feedback Architecture
* **Low-Frequency Precision (`RFB = 10 kΩ`):** Senses `VCOMP` directly *after* the `R2 = 0.30 Ω` isolation resistor so DC load changes do not shift the `250.25 mV` rail.
* **High-Frequency Stability (`C6 = 22 nF`):** Feeds back locally from the `Q1` emitter (`VCOMP_FB`, *before* `R2`), bypassing the phase lag of the `57.1 µF` output reservoir bank (`C3 = 47 µF`, `C7 = 10 µF`, `C8 = 100 nF`).
* **Bleed Load (`R12`):** Draws continuous bias current (`2.50 mA` at `100 Ω`; `0.93 mA` at the `270 Ω` candidate) so `Q1` remains forward-biased at zero external load and can discharge small positive hold-channel currents returning to `VCOMP`.

### Loop Stability & Bleed Resistance Trade

![VCOMP booster Bode plot and R12 bleed trade](figures/fig08-booster-bode-and-bleed.png)

* **Complete-Loop Stability (Panel A):** Dual-injection AC analysis at `FB_SUM` shows wide stability across load and bleed values at `27 °C, 3.3 V`:
  * `R12 = 100 Ω` (adopted): **`110.1 kHz` / `86.1°` phase margin** at `0 mA` load, increasing to **`212.7 kHz` / `89.7°`** at `12.5 mA`.
  * `R12 = 270 Ω` (candidate, [booster_270.json](../simulation/circuits/candidates/booster_270.json)): **`54.2 kHz` / `81.3°`** at `0 mA` (`80.6°` min at `+65 °C`).
* **Bleed Tradeoff (Panel B):** Raising `R12` from `100 Ω` to **`270 Ω`** cuts unloaded booster input power from **`8.80 mW` to `3.60 mW` (`−5.20 mW` saved at `3.3 V`)** while keeping `+65 °C / 3.465 V` worst-case `1 ms` stress-recovery error with `0.25 mA` backfeed at **`0.077 mV`**. Above `270 Ω` (`330–470 Ω`), bleed current falls too close to backfeed current, degrading `1 ms` recovery to `0.95–2.44 mV`.

### `0 ↔ 25 mA` Load-Step Transient & `Q1` Dissipation

![Booster 0 to 25 mA load-step transient and Q1 power dissipation](figures/fig09-booster-load-step.png)

* **Transient Excursion (Panels A & B):** Applying and releasing `25 mA` (`1 µs` edges) produces virtually identical fast peaks for `100 Ω` and `270 Ω`: **`−6.25 mV`** on application and **`+6.75 mV`** on release (`~49 µs` after the edge), decaying cleanly below `0.1 mV` within `1 ms`.
* **Supply & Pass-Transistor Power (Panel C):** At `3.465 V` and `+85 °C`, `25 mA` load raises booster input power from `9.24 mW` to `95.87 mW` steady (`100.71 mW` peak), with `Q1` dissipating **`87.84 mW`** steady (`92.45 mW` peak at `20.095 ms`).

---

## 5. Measured System Limitations, Coupling & Open Gaps

While isolated single-channel sweeps and standalone booster metrics look clean, coupled multi-channel simulations, thermal/leakage screens, and power/SOA checks expose **five major hardware limitations** in the active design.

### 5.1 Shared-Rail Victim Coupling (`147 mV` Disturbance From a `4.4 mV` Rail Dip)

![Shared-rail coupling diagnosis and internal MOSFET mechanism](figures/fig10-coupling-diagnosis-and-mechanism.png)

* **Measured Behavior (Panel A):** With two channels sharing the modeled `VCOMP` booster (`0.1 Ω` shared supply, `0.01 Ω` shared ground), a `17 mA` booster load step disturbs a **held Tandem victim by `−147.02 mV` at `53 µs`** (`+146.47 mV` on release) and a **held Perovskite victim by `−12.11 mV`**, while Tandem sweep entry disturbs held Perovskite by **`−12.74 mV` at `165 µs`** (`+2.10` to `−3.91 mV` remaining at `1 ms`). Strikingly, **`VCOMP` itself only moves `−4.42 mV`**.
* **Root Cause (Panel B):** Probing internal victim nodes (`0–200 µs`) reveals that `VCOMP` pulls `SOURCE_INT` downward immediately, while the slow (`≤1 kHz`) servo holds `GATE` nearly fixed (`−0.41 mV` vs. `−1.42 mV` at `SOURCE_INT` at `20 µs`). That **`+1.01 mV` transient rise in `V_GS`** drives a **`+0.70 mA` drain-current surge** through the `100 nF` Tandem cell, yanking its terminal voltage down by `147 mV`.

### 5.2 Candidate Coupling Fix (`CPLUS_TO_SOURCE=1`) & Its Switching Penalty

![Source-referenced compensation candidate tradeoff](figures/fig11-source-comp-candidate-tradeoff.png)

* **Held-Channel Breakthrough (Panel A):** Reconnecting `RZ_PLUS` from `VBIAS` to the switched `SOURCE` node (`CPLUS_TO_SOURCE=1`, [tandem-source-comp.json](../simulation/circuits/candidates/tandem-source-comp.json), [perovskite-source-comp.json](../simulation/circuits/candidates/perovskite-source-comp.json)) feeds fast rail motion directly into the servo's `+` input, making `GATE` track `SOURCE` instantaneously. Victim peaks drop **`66×`**: **`−147.02 → −2.21 mV`** (Tandem) and **`−12.11 → −0.047 mV`** (Perovskite), settling to `<6 µV` by `1 ms`.
* **Selected-Channel Penalty (Panel B):** Because `SOURCE` flips from `VCOMP (+250 mV)` to `GND (0 V)` at sweep entry, that `−249 mV` source step injects directly into the active channel's `+` servo input—driving a **`−405.84 mV` entry drop at `2.45 µs`** on Tandem (`100 nF`) and **`−420.10 mV` at `1.90 µs`** on Perovskite (`1 nF`), plus **`+44.4 mV` (`1 µF`) / `+240.4 mV` (`1 nF`)** overshoot on sweep exit. Thus, `CPLUS_TO_SOURCE=1` solves held-victim crosstalk but cannot be adopted until the return-transition switching transient is mitigated (e.g., via soft ramping or pre-charge sequencing).

### 5.3 Eight-Channel Power Rollup & Active Device Thermal Stress

![Eight-channel power budget and transistor dissipation](figures/fig12-power-and-thermal.png)

* **Power Budget (Panel A):** Combining isolated `ngspice 47` measurements with datasheet quiescent currents for an 8-channel board (`4P/2Si/2T`, excluding the unmodeled MCU/GPIO) gives **`25.59 mW` Hold at `3.3 V`** (`27.13 mW` at `3.465 V`) and **`59.47 mW` Tandem sweep average** (`62.71 mW` at `3.465 V`; `86.2 mW` if held continuously at `17 mA`). Static hold power is dominated by the `VCOMP` booster + `100 Ω` bleed (`9.24 mW` at `3.465 V`), shared DAC/buffers (`9.71 mW`), and the `2.2 kΩ` rail discharge resistor (`5.46 mW`). Switching `R12` to `270 Ω` recovers `~5.2 mW` in idle once coupling is resolved.
* **Thermal & Linear SOA Limits (Panel B):**
  * **Load MOSFET (`DMN2024UFDF-7`):** Peaks at `25.37 mW` during a nominal Tandem sweep, but hits **`123.29 mW`** (`6.17 V × 20 mA`) at the `6 V / 20 mA` continuous stress corner. Continuous DC linear-mode SOA and mounted copper thermal resistance are unverified by SPICE.
  * **Booster `Q1` (`MMBT3904`):** At `3.465 V` and `+85 °C`, `Q1` dissipates `62.35 mW` (`17 mA`), `71.91 mW` (`20 mA`), and `87.84 mW` (`25 mA`). Using onsemi's `556 °C/W` FR-5 junction-to-ambient example yields `T_J ≈ 120–134 °C`—leaving minimal or negative margin below a `130 °C` (`20 °C` derated) ceiling at `25 mA`.

### 5.4 Thermal Drift, Hot Surface Leakage & Calibration/Model Gaps

![Hot leakage shift at +65 C and calibration-to-corner error subtotals](figures/fig13-thermal-leakage-and-error-budget.png)

* **Blindness to Sense-Input Leakage (Panel A):** Because the `VMEAS` op-amp regulates its input node to match `VSET`, any differential leakage at the `499 kΩ` sense inputs shifts the **actual cell terminal voltage** while the readout stays blind. At `+65 °C` (`Tandem`, `0.0 V` command), `±1 nA` leakage spans **`1.996 mV` (`−0.647` to `+1.349 mV`)** at the cell terminals while `V_read` sits near `+0.331 mV` in all cases.
* **Calibration-to-Corner Drift (Panel B):** After a single `25 °C` calibration, independent `25 ppm/°C` resistors plus `±1 nA` leakage across `±40 °C` (`−15` to `+65 °C`) yield illustrative error subtotals of **`1.45 / 2.70 / 2.70 mV` at `0 V`** and **`5.73 / 8.98 / 19.94 mV` at full scale** (Perovskite / Silicon / Tandem). Moving to `≤5 ppm/°C` tracked resistor ratios for both sense networks and the `VBIAS` divider is essential to keep drift bounded.
* **Unresolved Model & Solver Gaps (Open Work):**

| Open Item | Observed Evidence / Failure | Root Limitation |
| --- | --- | --- |
| **Forced Zero-Current Calibration** | All 3 baseline builds aborted `current_zero` before `40 ms`; alternate solver settings shifted `I_read` at cutoff by up to `29.9 µA` (`Silicon`) | `INA190A4` macro-model convergence near cutoff + vendor disclaimer on `<5 V` supply and absent temperature modeling |
| **Channel Servo AC Phase Margin** | Perovskite loop-gain (`loop-elrk4ivg`) yielded no crossing; Silicon (`0.684 V`) & Tandem (`1.447 V`) solved off their intended conducting bias | DC operating-point sensitivity in `OPAx333`/`DMN2024` loop-break decks; settling transients alone do not prove corner phase margin |
| **Reverse Sweep Coupling & Temp Sweeps** | Perovskite-aggressor baseline coupling aborted `26.5 µs` after entry (`8.97 mA` transient saturating `INA190`); vendor-INA sweeps failed at `−15 / +65 °C` | `INA190A4` model output saturation at `3.3 V` and lack of temperature model support |
| **System / MCU Integration** | MCU, DAC/ADC hardware drivers, `SAFE-01` hardware timeout/load-switch interlock, radiation part disposition, and PCB layout are outside current SPICE | Requires MCU/ADC architecture selection, board-level parasitic extraction, and bench correlation on physical hardware |

---

## Summary: Where the Hardware Stands Today

1. **What Works Well in Current SPICE:** The core `channel.cir` topology and `VCOMP` booster (`booster.cir`) achieve **`<0.45 mV` sampled tracking error** across 60-point fast sweeps, **`0.77–1.29 ms` settling at `1 µF`**, and **`81–90°` booster phase margin** with **`±6.3–6.8 mV` `25 mA` load-step recovery**.
2. **Primary Analog Bottleneck:** Shared-rail crosstalk (`147 mV` victim disturbance from a `4.4 mV` `VCOMP` sag). `CPLUS_TO_SOURCE=1` fixes held-channel rejection (`66×`), so the top analog priority is **softening the active channel's `VCOMP ↔ GND` return transition** (or decoupling the gate/source transient) before layout freeze.
3. **Top Hardware Design Actions Before Fabrication:** Specify `≤5 ppm/°C` ratio-matched sense/`VBIAS` resistors and clean/guarded high-impedance routing; verify `1.05 Ω` silicon shunt headroom; validate `INA190A4` cutoff/calibration behavior and MOSFET/Q1 continuous thermal SOA on a bench test article alongside MCU/interlock selection.
