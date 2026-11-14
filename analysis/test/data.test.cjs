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
