# PvTracer

PvTracer is a solar-cell current–voltage tracer designed to measure one cell while holding the others at controlled voltages. The current prototype is a two-channel engineering design for perovskite and tandem cells; the intended instrument has eight independent channels. The prototype has not demonstrated the current specification’s performance and is not flight qualified.

## Start here

- [Current requirements and release gates](docs/specification.md)
- [Architecture and implementation status](docs/architecture.md)
- [Verification evidence and next work](docs/verification.md)
- [Draft specification revision proposal](docs/spec-revision-proposal.md)
- [Current iteration plan](docs/iteration-plan-2026-10-25.md)
- [Simulation development guide](simulation/README.md)
- [Hardware files and schematic checks](hardware/README.md)
- [User-stated cell limits](cell-ranges.json)

Run the software regression suite from the repository root with `python3 -m unittest discover -s simulation/tests -v`. The simulation tools also support focused screening and circuit diagnostics; see the [simulation guide](simulation/README.md) for prerequisites and commands. A passing software test or synthetic screening run validates the tool path only, not circuit performance.

## Source of truth

The current specification is authoritative for requirements and acceptance limits. The KiCad schematic defines current hardware topology, while `simulation/config/channels.json` holds nominal modeled channel values. `cell-ranges.json` records user-stated cell maxima, population provenance, and the zero target; it does not define circuit configuration.

Removed plans, reviews, research notes, generated simulation runs, and prior evidence remain recoverable from Git commit `6e5eb7c` (the cleanup baseline). For example, inspect an earlier file with `git show 6e5eb7c:path/to/file`. The repository history is the archive; current documentation links only to active source and evidence.
