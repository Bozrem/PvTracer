# Simulation model register

The `.lib` files in this directory are simulator inputs, not qualified device
models. Their versions, local-file hashes, upstream sources, pin order, and
known limits are recorded in [manifest.json](manifest.json). Keep each vendor
file unchanged; adapt circuits around its documented subcircuit pin order.

The seven files registered in the manifest are `OPA2310.lib`,
`OPAx333.LIB`, `ina190a4.lib`, `dmn2024.lib`, `mmbt3904.lib`, `mmbt3906.lib`,
and `2n7002.lib`. The OPA2310, OPA333, and INA190A4 files came from vendor PSpice
archives. The DMN2024 file is a local text model labelled v1.0J (2018); its exact
upstream archive and correspondence to the manufacturer's current model could
not be verified. The MMBT3904, MMBT3906, and 2N7002 models (`mmbt3904.lib`,
`mmbt3906.lib`, `2n7002.lib`) are vendor SPICE models from onsemi / Fairchild
Semiconductor. Treat discrete models as approximations: no MOSFET or BJT model
here establishes linear safe operating area or self-heating, nor are breakdown
voltages or package parasitics clamped.

The INA190A4 vendor notes exclude temperature effects and caution that results
may disagree with specifications below 5 V supply and at larger output swings.
The OPA2310 PSpice macro-model is temperature-invariant: it does not model
input offset voltage drift ($dV_{OS}/dT$), input bias current drift, or
open-loop gain variations across `.temp`. For temperature qualification,
budget offset drift, bias and other residuals alongside simulation. The
[OPA2310 data sheet, §6.7](https://www.ti.com/lit/ds/symlink/opa2310.pdf)
lists ±0.5 µV/°C as typical offset drift at the stated ground common-mode
test condition. That gives a 20 µV sensitivity case from 25 °C to either
precision endpoint. Establish an applicable bound for each circuit role.
OPA model behavior, powered-off behavior, package-level coupling, and all model
behavior outside the vendor's stated coverage require separate validation.
A successful SPICE run does not remove these limitations. Earlier audits and
duplicate upstream archives remain available in Git history at commit `6e5eb7c`.

