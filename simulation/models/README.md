# Simulation model register

The `.lib` files in this directory are simulator inputs, not qualified device
models. Their versions, local-file hashes, upstream sources, pin order, and
known limits are recorded in [manifest.json](manifest.json). Keep each vendor
file unchanged; adapt circuits around its documented subcircuit pin order.

The four files currently included by simulation cases are `OPA2310.lib`,
`OPAx333.LIB`, `ina190a4.lib`, and `dmn2024.lib`. The OPA2310, OPAx333, and
INA190A4 files came from vendor PSpice archives. The DMN2024 file is a local
text model labelled v1.0J (2018); its exact upstream archive and correspondence
to the manufacturer's current model could not be verified. Treat it as an
unvalidated approximation. In particular, no MOSFET model here establishes
linear safe operating area or self-heating.

The INA190A4 vendor notes exclude temperature effects and caution that results
may disagree with specifications below 5 V supply and at larger output swings.
The model has also failed to converge in a channel simulation; that run is
reported as invalid evidence. OPA model behavior, powered-off behavior,
package-level coupling, and all model behavior outside the vendor's stated
coverage require separate validation. A successful SPICE run does not remove
these limitations. Earlier audits and duplicate upstream archives remain
available in Git history at commit `6e5eb7c`.
