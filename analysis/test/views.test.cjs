const test = require('node:test');
const assert = require('node:assert/strict');
const views = require('../views.js');

const record = settling => ({data:{experiment:'sweep',points:[],settling}});

test('sweep settling converts seconds to milliseconds and keeps statuses distinct', () => {
  const view = views.describe({}, record({points:[
    {point_index:0,from_command_v:null,command_v:0.2,update_s:0,last_sample_s:0.009,dwell_end_s:0.01,status:'no_transition',settle_s:null,limiting_signal:null,signals:{}},
    {point_index:1,from_command_v:0.2,command_v:0.4,update_s:0.01,last_sample_s:0.019,dwell_end_s:0.02,status:'settled',settle_s:0.003,limiting_signal:'readout_i',signals:{terminal_v:{status:'settled',settle_s:0.002},readout_i:{status:'settled',settle_s:0.003}}},
    {point_index:2,from_command_v:0.4,command_v:0.6,update_s:0.02,last_sample_s:0.028,dwell_end_s:0.03,status:'not_settled',settle_s:null,limiting_signal:null,signals:{terminal_v:{status:'not_settled',settle_s:null},readout_i:{status:'not_settled',settle_s:null}}},
    {point_index:3,from_command_v:0.6,command_v:0.8,update_s:0.03,last_sample_s:0.039,dwell_end_s:0.04,status:'reference_uncertain',settle_s:null,signals:{}}
  ]}));
  const chart = view.charts.find(x => x.title === 'Settling vs. voltage');
  assert.deepEqual(chart.series[0].points, [[0.4,3]]);
  assert.ok(Math.abs(chart.series[1].points[0][1] - 8) < 1e-12);
  const table = view.tables.find(x => x.title === 'Sweep settling points');
  assert.deepEqual(table.rows.map(r=>r[2]), ['no transition','settled','not settled','reference uncertain']);
  assert.equal(table.rows[1][4], '2 ms');
  assert.equal(table.rows[1][5], '3 ms');
  assert.equal(table.rows[1][6], 'Readout current');
  assert.equal(table.rows[1][7], '9 ms');
  assert.equal(table.rows[2][7], '8 ms');
  assert.equal(table.rows[0][7], '—');
  const summary = view.metrics.find(m=>m.label === 'Settling observations');
  assert.equal(summary.value, '4 sweep points');
  assert.match(summary.detail, /no transition 1/);
});

test('legacy sweep results without settling keep the existing view unchanged', () => {
  const view = views.describe({}, record(undefined));
  assert.equal(view.charts.some(x=>x.title === 'Settling vs. voltage'), false);
  assert.equal(view.tables.some(x=>x.title === 'Sweep settling points'), false);
  assert.equal(view.metrics.some(x=>x.label === 'Settling observations'), false);
});

test('settling status table is retained when no finite plot point exists', () => {
  const view = views.describe({}, record({points:[
    {point_index:1,from_command_v:0.2,command_v:0.4,update_s:0.01,last_sample_s:0.019,dwell_end_s:0.02,status:'reference_uncertain',signals:{}}
  ]}));
  assert.equal(view.charts.some(x=>x.title === 'Settling vs. voltage'), false);
  assert.equal(view.tables.find(x=>x.title === 'Sweep settling points').rows.length, 1);
});

test('coupling view includes shared_ground_v, source_current_a, and 1 ms deviation metrics', () => {
  const sig = (pre, minD, maxD, tailD) => ({
    pre_event: pre,
    min: { value: pre + minD, delta: minD, time_s: 0.0201 },
    max: { value: pre + maxD, delta: maxD, time_s: 0.0202 },
    tail_from_1ms: { signed_delta: tailD, time_s: 0.021 },
    late_mean: pre,
    late_peak_to_peak: 1e-6
  });
  const view = views.describe({}, {
    data: {
      experiment: 'coupling',
      victim_command_v: 0.6,
      aggressor: {
        application: {
          signals: {
            victim_terminal_v: sig(0.6, -0.012, 0.002, 0.0021),
            shared_ground_v: sig(0.0001, 0, 0.0002, 0.0001),
            source_current_a: sig(0.003, 0, 0.024, 0.017),
            aggressor_terminal_v: sig(4.16, -0.4, 0, 0)
          }
        }
      }
    }
  });
  const table = view.tables.find(t => t.title === 'Aggressor sweep application: changes from pre-event');
  const names = table.rows.map(r => r[0]);
  assert.ok(names.includes('shared ground v'));
  assert.ok(names.includes('source current a'));
  assert.equal(names.includes('aggressor terminal v'), false);
  assert.ok(view.metrics.some(m => m.label === 'Aggressor sweep application · victim deviation ≥1 ms' && Math.abs(m.raw - 0.0021) < 1e-12));
});

test('ac view records phase and gain margin metrics', () => {
  const view = views.describe({}, {
    data: {
      experiment: 'loop',
      probe: 'servo',
      loop: {
        frequency_hz: [10, 1000],
        gain_re: [100, -1],
        gain_im: [0, 0],
        unity_crossings: [{ frequency_hz: 600, phase_deg: -115, phase_margin_deg: 65, direction: 'falling' }],
        phase_crossings: [{ frequency_hz: 5000, phase_deg: -180, gain_margin_db: 14.5, direction: 'falling' }]
      }
    }
  });
  assert.equal(view.metrics.find(m => m.label === 'First unity phase margin').raw, 65);
  assert.equal(view.metrics.find(m => m.label === 'First phase crossing gain margin').raw, 14.5);
});

test('compareRuns pairs cases by conditions, flags fingerprint mismatches, and diffs metrics/charts', () => {
  const mkRun = (id, fp, peakErr, cap) => ({
    id,
    path: id,
    manifest: {
      experiment: 'step',
      cell: 'perovskite',
      framework_version: '1.2.0',
      framework_fingerprint: fp,
      simulator: { version: '** ngspice-47' },
      simulator_settings: { abstol: 1e-10 }
    },
    cases: [{
      id: 'case-001',
      data: {
        experiment: 'step',
        conditions: { temperature_c: 27, capacitance_f: cap, seed: 0 },
        transient: {
          window_s: [0.02, 0.04],
          late_window_s: [0.035, 0.04],
          signals: { tracking_error_v: { max_abs: peakErr, late_mean: 1e-4, late_peak_to_peak: 1e-5 } },
          delay_errors: { 0.001: { tracking_error_v: { signed_at_delay: peakErr / 2, max_abs: peakErr, max_deviation_from_late_mean: peakErr } } }
        }
      }
    }]
  });
  const base = mkRun('base', 'fp-1', 0.010, 1e-6);
  const candSame = mkRun('cand', 'fp-1', 0.002, 1e-6);
  const diff = views.compareRuns(base, candSame);
  assert.equal(diff.comparability.comparable, true);
  const peakRow = diff.metrics.find(m => m.label === 'Step tracking error v peak absolute');
  assert.ok(Math.abs(peakRow.delta - (-0.008)) < 1e-12);
  assert.equal(peakRow.relText, '-80.00%');
  assert.ok(diff.charts.some(c => c.title === 'Step tracking error v by delay' && c.series.some(s => s.label.startsWith('Candidate · '))));

  const candDiffFp = mkRun('cand2', 'fp-2', 0.002, 1e-6);
  const warnDiff = views.compareRuns(base, candDiffFp);
  assert.equal(warnDiff.comparability.comparable, false);
  assert.ok(warnDiff.comparability.warnings.some(w => w.includes('Framework fingerprint')));
});

test('queryWaveform slices windows, resolves derived fields, and summarizes sweep points', () => {
  const trace = {
    headers: ['time', 'command_v', 'terminal_v'],
    columns: [
      [0, 0.01, 0.015, 0.02, 0.025, 0.03],
      [1, 1, 1, 0.5, 0.5, 0.5],
      [1, 1, 1, 0.8, 0.52, 0.5]
    ]
  };
  const caseRec = { data: { point_updates_s: [0.01, 0.02], points: [{ point_index: 0, command_v: 1 }, { point_index: 1, command_v: 0.5 }] } };
  const q1 = views.queryWaveform(trace, caseRec, { fromMs: 20, toMs: 30, signals: ['terminal_v', 'Tracking error'] });
  assert.equal(q1.signals.length, 2);
  assert.ok(Math.abs(q1.signals[0].stats.min.y - 0.5) < 1e-12);
  assert.ok(Math.abs(q1.signals[0].stats.peakAbsDelta.delta - (-0.3)) < 1e-12);
  assert.equal(q1.signals[1].unit, 'mV');
  assert.ok(Math.abs(q1.signals[1].stats.max.y - 300) < 1e-9);

  const qPoint = views.queryWaveform(trace, caseRec, { pointIndex: 1, signals: ['terminal_v'] });
  assert.deepEqual(qPoint.window, [0.02, 0.03]);
  assert.equal(qPoint.point.pointIndex, 1);
});

test('formats Hz and Ω with SI prefixes, infers probe signal units, and diffs settling and calibration', () => {
  assert.equal(views.fmt(110100, 'Hz'), '110.1 kHz');
  assert.equal(views.fmt(249500, 'Ω'), '249.5 kΩ');
  assert.equal(views.fmt(0.025, 'Ω'), '25 mΩ');
  assert.equal(views.signalUnit('idrain'), 'A');
  assert.equal(views.signalUnit('q1_w'), 'W');
  assert.equal(views.signalUnit('vgs'), 'V');
  assert.equal(views.signalUnit('sense_p_drop'), 'V');

  const mkSweep = (id, settleS, gain) => ({
    id,
    path: id,
    manifest: { experiment: 'sweep', cell: 'tandem', framework_version: '1.2.0', framework_fingerprint: 'fp-1' },
    calibration: { voltage: { gain, offset: 0.001 } },
    cases: [{
      id: 'case-001',
      data: {
        experiment: 'sweep',
        conditions: { temperature_c: 27, capacitance_f: 1e-7, seed: 0 },
        points: [],
        settling: {
          points: [
            { point_index: 1, command_v: 4.0, update_s: 0.01, last_sample_s: 0.029, dwell_end_s: 0.03, status: 'settled', settle_s: settleS, limiting_signal: 'terminal_v' }
          ]
        }
      }
    }]
  });
  const diff = views.compareRuns(mkSweep('base', 0.003, 1.001), mkSweep('cand', 0.0015, 1.000));
  const settleDiff = diff.metrics.find(m => m.label === 'Worst settled sweep time');
  assert.ok(Math.abs(settleDiff.delta - (-0.0015)) < 1e-12);
  const calDiff = diff.metrics.find(m => m.label === 'Calibration voltage gain');
  assert.ok(Math.abs(calDiff.delta - (-0.001)) < 1e-12);
});
