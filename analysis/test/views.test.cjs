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
