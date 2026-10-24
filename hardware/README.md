# Hardware source

This directory contains the current two-channel engineering schematic and its
project-local KiCad symbols and footprints. The prototype has one perovskite
channel and one tandem channel. Requirements and the intended architecture are
defined in [the specification](../docs/specification.md); implementation and
open design decisions are summarized in [the architecture record](../docs/architecture.md)
and [verification record](../docs/verification.md).

Open `PvTracer_RevA.kicad_pro` in KiCad. `PvTracer_RevA.kicad_sch` is the root
sheet, with the channel, DAC, power/reference, and readout sheets alongside it.
The local symbol and footprint libraries are referenced through
`sym-lib-table` and `fp-lib-table`.

## Connectivity check

From the repository root, run:

```sh
python3 hardware/verify_connectivity.py
```

Set `KICAD_CLI` when `kicad-cli` is not on `PATH`. The script exports a fresh
netlist and ERC report, checks the topology contract in `design-intent.json`,
and writes its reports beneath `hardware/verification/`. Those reports are
generated evidence; rerun the command after changing a schematic or the
contract. A connectivity/ERC pass does not establish analog performance,
physical package correctness, PCB layout/DRC, or fabrication readiness.

The schematic is an engineering prototype. Exact orderable load MOSFETs and
Kelvin shunts still require selection and physical pin/package review. The
project has no PCB layout, and the simulation models and results have the
limitations recorded in the simulation documentation.
