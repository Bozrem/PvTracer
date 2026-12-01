# PvTracer analysis workbench

Open [index.html](index.html) from disk in a browser with folder selection
support. Choose **Open run folder** and select a run directory or a parent
such as `simulation/runs`. The browser reads those files locally. This folder
is a self-contained app and can be copied elsewhere with a set of saved runs.
There are no package installs, server processes, or simulator dependencies.

**Overview** groups the selected evidence by circuit descriptor and experiment.
Each cell opens the latest saved run for that pair by the manifest's file
timestamp. The sidebar includes older runs and filters by run label, circuit,
experiment, path, or availability. Pass `--label "Baseline before damping changes"`
to the characterization CLI to show a description in the sidebar and above the
condition picker. Unlabeled runs show their folder name alongside the circuit
and experiment. Partial results and missing measurements are shown
with the reasons recorded in the run. The readings below the matrix are
examples from specific cases. Availability and the timestamp describe the
selected files. Use the actual case conditions and values for engineering
judgments or comparisons.

**Run detail** provides per-case plots, tables, error summaries, and interpretation guidance. AC views display the recorded bias alongside the measurements; check that it represents the intended operating point before interpreting response or loop gain.
Sweep results with saved settling measurements also show **Settling vs. voltage**.
The x-axis is target voltage and the y-axis is the recorded time to settle.
Not-settled points appear separately at the duration through the last accepted
sample; these are observation limits and lower bounds, not observed settle
times. Reference-uncertain and no-transition points remain visible in the point
table and status counts without being plotted as zero. These results describe
finite observations and raw-signal late-reference checks; they are not a
requirement pass.
**Waveforms** opens a saved trace on demand with time or frequency axes,
related signal overlays, and selected quantities derived from the samples.
Hover over a plot, or focus it and use the arrow keys, to inspect a point. For
any time-domain trace (`step`, `load-step`, `coupling`, `sweep`, etc.), drag
horizontally across the plot to zoom; the Start and End fields accept
milliseconds and **Zoom** applies them while **Full trace** / **Full sweep**
restores the saved time span. When saved update-time metadata is available on a
primary sweep trace, Sweep point selection jumps to that recorded update and
ends at the next update (or the saved trace end for the last point).
**Compare runs** puts a baseline run and candidate run side by side, checks
whether `framework_fingerprint`, simulator settings, fixture hashes, and case
conditions match, prints signed deltas, and overlays matching charts.
**Run record** includes the original conditions, calibration, scope, simulator
identity, and available hashes. Older runs can be inspected with the metadata
they recorded.

The reader uses the following saved artifact conventions:

- `run.json` indexes case results relative to its directory and may contain a run `label`.
- `result.json` contains case measurements and availability. The reader can
  also open result-only folders.
- `calibration.json` or the calibration path in the manifest supplies
  coefficients and reference observations.
- `waveform.dat` holds a named scale column followed by signal columns.
- `inputs.json` contains the simulator's recorded input identities.

## Add a view

`data.js` discovers runs and reads their files. `views.js` translates saved
records into metrics, charts, and tables. `charts.js` draws the chart specs.
`app.js` handles folder selection and navigation. Extensions can add a local
script after `views.js` in `index.html`, or register directly in `views.js`.
Use the experiment name recorded in the result:

```js
PvViews.register('example-experiment', (run, caseRecord) => ({
  metrics: [],
  charts: [{
    title: 'Measured voltage',
    xLabel: 'Time (s)',
    yLabel: 'Voltage (V)',
    series: [{ label: 'Terminal', points: caseRecord.data?.voltage_trace ?? [] }]
  }],
  tables: []
}));
```

Metrics have `label`, `value`, and optional `detail` and `summary`. Set
`summary: true` to make a metric eligible as the preferred overview reading.
Tables have `title`, `columns`, and `rows`. Charts accept `[x, y]` samples,
explicit `null` gaps, `xScale: 'log'`, and `mode: 'points'` on a series.
Keep units and observation windows visible in the view.

Waveforms automatically expose all recorded columns. To add a derived
quantity, register a projection that names its required columns and units:

```js
PvViews.registerWaveform(headers => {
  const inputs = ['terminal_v', 'terminal_i'];
  return inputs.every(name => headers.includes(name)) ? [{
    label: 'Terminal power',
    inputs,
    unit: 'mW',
    measure: (voltage, current) => 1000 * voltage * current
  }] : [];
});
```

The reader and view registry can also be loaded as CommonJS modules, and
[cli.cjs](cli.cjs) exposes the same loader, view adapters, comparability checks,
and waveform window queries directly on the command line for scripts and agents:

```sh
node analysis/cli.cjs list simulation/runs
node analysis/cli.cjs inspect simulation/runs/coupling-diagnosis/coupling-cjcxv_nx
node analysis/cli.cjs compare <baseline-run-dir> <candidate-run-dir> --strict
node analysis/cli.cjs matrix simulation/runs/bleed-2026-11-18 --experiment load-step --metric "supply power"
node analysis/cli.cjs waveform <run-dir> --from-ms 20 --to-ms 21.667 --signal victim_terminal_v
```

Run the standalone reader and CLI checks with `node --test analysis/test/*.test.cjs`
from the project directory or `node --test test/*.test.cjs` from this folder.
