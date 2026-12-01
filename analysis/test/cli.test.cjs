const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { runCli } = require('../cli.cjs');

function writeRun(root, name, opts = {}) {
  const dir = path.join(root, name);
  const traceDir = path.join(dir, 'case-001', 'trace');
  const depDir = path.join(traceDir, 'dependencies', '0001');
  fs.mkdirSync(depDir, { recursive: true });
  fs.writeFileSync(path.join(depDir, 'bad.txt'), 'not a run file');
  fs.writeFileSync(path.join(dir, 'run.json'), JSON.stringify({
    label: opts.label || name,
    circuit: 'simulation/circuits/perovskite.json',
    cell: 'perovskite',
    experiment: 'step',
    framework_version: '1.2.0',
    framework_fingerprint: opts.fingerprint || 'fp-1',
    simulator: { version: '** ngspice-47 : Circuit level simulation program' },
    simulator_settings: { arguments: ['-b'], timeout_s: 30 },
    cases: ['case-001/result.json']
  }));
  fs.writeFileSync(path.join(dir, 'case-001', 'result.json'), JSON.stringify({
    experiment: 'step',
    conditions: { temperature_c: 27, capacitance_f: 1e-6, dwell_s: 0.001667, seed: 0, mode: 'sweep', source: 'norton', supply_v: 3.3 },
    transient: {
      window_s: [0.02, 0.04],
      late_window_s: [0.035, 0.04],
      signals: {
        tracking_error_v: {
          max_abs: opts.peakErr ?? 0.012,
          late_mean: 0.0001,
          late_peak_to_peak: 0.00002
        }
      },
      delay_errors: {
        0.001: { tracking_error_v: { signed_at_delay: 0.001, max_abs: 0.002, max_deviation_from_late_mean: 0.0019 } }
      }
    }
  }));
  fs.writeFileSync(path.join(traceDir, 'waveform.dat'), [
    'time command_v terminal_v readout_v',
    '0 0.6 0.6 0.6',
    '0.02 0.6 0.6 0.6',
    '0.0201 0.5 0.58 0.58',
    '0.025 0.5 0.5001 0.5001',
    '0.04 0.5 0.5001 0.5001'
  ].join('\n') + '\n');
  return dir;
}

test('analysis CLI list, inspect, compare, and waveform work end-to-end', async () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'pv-cli-'));
  try {
    const base = writeRun(tmp, 'run-base', { label: 'Baseline step', peakErr: 0.012 });
    const cand = writeRun(tmp, 'run-cand', { label: 'Damped step', peakErr: 0.003 });
    const diffFp = writeRun(tmp, 'run-diff-fp', { label: 'Other fp', peakErr: 0.003, fingerprint: 'fp-2' });

    const listRes = await runCli(['list', tmp, '--filter', 'Damped', '--json']);
    assert.equal(listRes.exitCode, 0);
    const listData = JSON.parse(listRes.stdout);
    assert.equal(listData.runs.length, 1);
    assert.equal(listData.runs[0].label, 'Damped step');

    const inspRes = await runCli(['inspect', base]);
    assert.equal(inspRes.exitCode, 0);
    assert.match(inspRes.stdout, /# Baseline step \(Step\)/);
    assert.match(inspRes.stdout, /12 mV/);
    assert.match(inspRes.stdout, /case-001\/trace\/waveform\.dat/);

    const cmpMatch = await runCli(['compare', base, cand, '--strict', '--json']);
    assert.equal(cmpMatch.exitCode, 0);
    const cmpJson = JSON.parse(cmpMatch.stdout);
    assert.equal(cmpJson.comparisons[0].comparability.comparable, true);
    const peakMetric = cmpJson.comparisons[0].metrics.find(m => m.label === 'Step tracking error v peak absolute');
    assert.ok(Math.abs(peakMetric.delta - (-0.009)) < 1e-12);

    const cmpMismatch = await runCli(['compare', base, diffFp, '--strict']);
    assert.equal(cmpMismatch.exitCode, 2);
    assert.match(cmpMismatch.stdout, /Comparability warnings/);

    const wfRes = await runCli([
      'waveform', base, '--from-ms', '20', '--to-ms', '25',
      '--signal', 'terminal_v', '--signal', 'Tracking error', '--samples', '3', '--json'
    ]);
    assert.equal(wfRes.exitCode, 0);
    const wfJson = JSON.parse(wfRes.stdout);
    assert.equal(wfJson.signals.length, 2);
    assert.ok(Math.abs(wfJson.signals[0].stats.min.y - 0.5001) < 1e-12);
    assert.ok(Math.abs(wfJson.signals[0].stats.peakAbsDelta.delta - (-0.0999)) < 1e-12);
    assert.equal(wfJson.signals[1].unit, 'mV');
    assert.ok(Math.abs(wfJson.signals[1].stats.max.y - 80) < 1e-9);
    assert.ok(wfJson.signals[0].stats.samples.length <= 3);

    const directProbe = path.join(tmp, 'probe-only');
    fs.mkdirSync(directProbe);
    fs.copyFileSync(path.join(base, 'case-001', 'trace', 'waveform.dat'), path.join(directProbe, 'waveform.dat'));
    const directRes = await runCli(['waveform', directProbe, '--signal', 'terminal_v', '--json']);
    assert.equal(directRes.exitCode, 0);
    const directJson = JSON.parse(directRes.stdout);
    assert.equal(directJson.case, 'standalone');
    assert.ok(Math.abs(directJson.signals[0].stats.min.y - 0.5001) < 1e-12);

    const matrixRes = await runCli([
      'matrix', base, cand, '--baseline', base,
      '--metric', 'peak absolute', '--strict', '--json'
    ]);
    assert.equal(matrixRes.exitCode, 0);
    const matrixJson = JSON.parse(matrixRes.stdout);
    assert.equal(matrixJson.rows.length, 2);
    assert.equal(matrixJson.rows.every(r => r.comparable === true), true);

    const matrixStrictFail = await runCli(['matrix', tmp, '--filter', 'step', '--baseline', base, '--strict']);
    assert.equal(matrixStrictFail.exitCode, 2);
    assert.match(matrixStrictFail.stdout, /WARN/);
  } finally {
    fs.rmSync(tmp, { recursive: true, force: true });
  }
});
