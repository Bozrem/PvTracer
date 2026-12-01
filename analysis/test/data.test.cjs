const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const data = require('../data.js');
const file = (name, content) => ({ name: path.basename(name), webkitRelativePath: name, lastModified: 123, text: async () => content });
test('loads partial runs and keeps waveform lazy', async () => {
  let read = false;
  const wave = file('runs/a/case-1/trace/waveform.dat', 'time v\n0 1');
  wave.text = async () => { read = true; return 'time v\n0 1'; };
  const catalog = await data.loadCatalog([
    file('runs/a/run.json', JSON.stringify({ cases: ['case-1/result.json', 'case-2/result.json', 'case-3/result.json'] })),
    file('runs/a/case-1/result.json', JSON.stringify({ points: [{terminal_v: 0.5}], transient: { unavailable: 'no probe' } })),
    file('runs/a/case-3/result.json', '{bad'), wave
  ]);
  assert.equal(catalog.runs.length, 1);
  const run = catalog.runs[0];
  assert.deepEqual(run.cases.map(data.caseStatus), ['partial', 'unavailable', 'unavailable']);
  assert.deepEqual(data.issues(run.cases[0].data), [{ path: 'transient', reason: 'no probe' }]);
  assert.equal(data.waveformFiles(run, run.cases[0])[0].file, wave);
  assert.equal(read, false);
  assert.equal(catalog.diagnostics.length, 2);
});

test('ignores dependencies, __pycache__, and simulator logs during catalog indexing', async () => {
  const catalog = await data.loadCatalog([
    file('runs/a/run.json', JSON.stringify({ cases: ['case-1/result.json'] })),
    file('runs/a/case-1/result.json', JSON.stringify({ experiment: 'step', transient: { signals: { terminal_v: { end: 1 } } } })),
    file('runs/a/case-1/trace/run.cir', '* deck'),
    file('runs/a/case-1/trace/stdout.log', 'ok'),
    file('runs/a/case-1/trace/stderr.log', ''),
    file('runs/a/case-1/trace/dependencies/0001/waveform.dat', 'should be skipped'),
    file('runs/a/case-1/trace/dependencies/0001/result.json', '{bad json')
  ]);
  assert.equal(catalog.runs.length, 1);
  assert.equal(catalog.diagnostics.length, 0);
  assert.equal(data.waveformFiles(catalog.runs[0], catalog.runs[0].cases[0]).length, 0);
});
test('keeps gaps in finite ordered waveform samples', () => {
  assert.deepEqual(data.parseWaveform('frequency gain\n1 4\n2 NaN\n1 4\nNaN 5\n3 6\n'),
    {headers: ['frequency', 'gain'], columns: [[1, 2, 3], [4, null, 6]], skipped: 2});
});
test('reads versioned and legacy manifests and distinguishes empty from partial evidence', async () => {
  const files = [
    file('current/run.json', JSON.stringify({framework_version:'1.1.0',cases:['case-001/result.json']})),
    file('current/case-001/result.json', JSON.stringify({experiment:'range',loads:[
      {points:[{point_index:0,requested_terminal_v:0,unavailable:'convergence'}]}]})),
    file('legacy/run.json', JSON.stringify({cases:['case-001/result.json']})),
    file('legacy/case-001/result.json', JSON.stringify({experiment:'step',transient:{signals:{terminal_v:{end:.6}}}}))
  ];
  const { runs } = await data.loadCatalog(files);
  assert.equal(runs.length, 2);
  assert.equal(data.caseStatus(runs.find(r => r.id === 'current').cases[0]), 'unavailable');
  assert.equal(data.caseStatus(runs.find(r => r.id === 'legacy').cases[0]), 'measured');
});

test('runCounts, runStatus, and runMeta summarize loaded runs', async () => {
  const { runs } = await data.loadCatalog([
    file('run-x/run.json', JSON.stringify({
      label: 'Test step',
      circuit: 'simulation/circuits/tandem.json',
      experiment: 'step',
      framework_version: '1.2.0',
      framework_fingerprint: 'abc123',
      cases: ['case-001/result.json', 'case-002/result.json']
    })),
    file('run-x/case-001/result.json', JSON.stringify({ experiment: 'step', transient: { signals: { terminal_v: { end: 1 } } } })),
    file('run-x/case-002/result.json', JSON.stringify({ experiment: 'step', unavailable: 'timeout' }))
  ]);
  const run = runs[0];
  assert.deepEqual(data.runCounts(run), { measured: 1, partial: 0, unavailable: 1 });
  assert.equal(data.runStatus(run), 'partial');
  const meta = data.runMeta(run);
  assert.equal(meta.label, 'Test step');
  assert.equal(meta.circuitName, 'Tandem');
  assert.equal(meta.experimentName, 'Step');
  assert.equal(meta.frameworkFingerprint, 'abc123');
});

test('timeBound, sweepPointBounds, reducePoints, interpolateAt, and summarizeSeries work on windows and gaps', () => {
  const xs = [0, 0.001, 0.002, 0.003, 0.004];
  const ys = [1.0, 1.0, 0.5, 1.5, 1.0];
  assert.equal(data.timeBound(xs, 0.002), 2);
  assert.equal(data.timeBound(xs, 0.002, true), 3);
  assert.equal(data.interpolateAt(xs, ys, 0.0015), 0.75);
  assert.equal(data.interpolateAt(xs, ys, 0.005), null);

  const summary = data.summarizeSeries(xs, ys, { from: 0.001, to: 0.004, baselineAt: 0.001, maxSamples: 4 });
  assert.equal(summary.count, 4);
  assert.equal(summary.min.y, 0.5);
  assert.equal(summary.max.y, 1.5);
  assert.equal(summary.baseline, 1.0);
  assert.equal(summary.minDelta.delta, -0.5);
  assert.equal(summary.maxDelta.delta, 0.5);
  assert.equal(summary.end, 1.0);
  assert.ok(Math.abs(summary.mean - 1.0) < 1e-12);
  assert.ok(summary.samples.length <= 4);

  const gapped = data.reducePoints([[0, 1], [1, 5], [2, 2], null, [3, 8], [4, 1], [5, 3]], 4);
  assert.ok(gapped.includes(null));

  const trace = { headers: ['time', 'terminal_v'], columns: [xs, ys] };
  const bounds = data.sweepPointBounds(trace, {
    data: { point_updates_s: [0.001, 0.003], points: [{ point_index: 0, command_v: 1.2 }, { point_index: 1, command_v: 0.0 }] }
  });
  assert.deepEqual(bounds, [
    { pointIndex: 0, number: 1, start: 0.001, end: 0.003, command: 1.2 },
    { pointIndex: 1, number: 2, start: 0.003, end: 0.004, command: 0.0 }
  ]);
});
