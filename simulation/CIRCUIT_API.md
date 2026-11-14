# SPICE circuit API

A circuit is a SPICE subcircuit plus a JSON descriptor. Example:

```json
{
  "kind": "channel",
  "subckt": "MY_CHANNEL",
  "netlist": "my_channel.cir",
  "probes": {"servo": ["servo_a", "servo_b"]}
}
```

The descriptor refers to a netlist relative to its own directory. Use
`.include` for circuit dependencies, relative to the file containing the
directive. The fixture instantiates the declared subcircuit as `Xdut`.
Pin names below describe their semantics. Position determines the connection.

| Kind | Base pins, in order |
| --- | --- |
| `channel` | `force_p force_n sense_p sense_n command sweep_en supply ground readout_v readout_i` |
| `booster` | `supply reference output ground` |

- **Force and sense** are the board-side Kelvin connections. `force_n` is
  powered by a 250 mV return rail. The fixture supplies an independent cell
  and harness. For a channel, hold current returns to that rail. Sweep mode
  selects the circuit's ground return.
- **Command** is the desired remote differential voltage in volts relative to
  `ground`. `sweep_en` is 0 V for hold and the supply voltage for sweep. The
  adapter maps these inputs onto its own design.
- **Readout** is the circuit's own analog estimate, scaled to volts and to
  amps (1 V represents 1 A on `readout_i`). Use the actual sensing path
  and the design's fixed nominal conversion. The fixture measures the
  reference voltage and total current independently at the remote terminals.
- **Booster** receives the nominal reference on `reference` and drives
  `output` against a fixture-controlled load.

An optional `probes` object appends two subcircuit pins per probe, in the
order in which the probes appear in the descriptor. Each pair is a split in
a selected internal feedback path. Leave the two sides disconnected in the
design. In normal experiments, the fixture joins them with a zero-volt
source. During loop analysis, it uses the shared two-injection probe on the
selected pair and closes the other pairs. Choose a split that covers the
feedback paths of interest and document the choice in the netlist. AC probe
analysis uses a solved DC bias and has the scope of the chosen loop and
frequency range.

An optional channel `leakage_pins` object maps logical leakage names to
subcircuit pin names. Append one pin per entry after the probe pins, in
descriptor order. Connect each pin directly to the internal node it
exposes. The fixture leaves these pins unloaded by default and can attach
current or resistive leakage when requested. Use the same logical names
across candidates when the corresponding input nodes exist.

For coupling, treat `ground` as the supplied local return node throughout
the subcircuit and its adapter. Reference commands, controls and decoded
readouts to this pin. The fixture can move local ground relative to
simulator node 0 through the shared return impedance.

To compare a candidate, pass its descriptor path to
`python3 -m simulation.characterize.cli` with the same experiment and options
as the baseline. If the candidate filename differs from a standard profile,
set `--cell` explicitly. The experiment and measurement code stays the same
when the candidate's internal topology changes.
