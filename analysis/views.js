/* Saved-run analysis adapters. No simulator or DOM dependency. */
(function (root) {
  'use strict';
  const handlers = Object.create(null);
  const projections = [];
  const finite = n => typeof n === 'number' && Number.isFinite(n);
  const fmt = (n, unit) => {
    if (!finite(n)) return '—';
    const scaled = {V: [1e3, 'mV'], A: [1e6, 'µA'], W: [1e3, 'mW'], s: [1e3, 'ms']}[unit];
    if (scaled && n !== 0 && Math.abs(n) < (unit === 'A' ? .001 : 1)) {
      return `${Number((n * scaled[0]).toPrecision(5))} ${scaled[1]}`;
    }
    if (unit === 'A' && Math.abs(n) < 1) return `${Number((n * 1e3).toPrecision(5))} mA`;
    return `${Number(n.toPrecision(5))} ${unit}`.trim();
  };
  const human = s => String(s).replace(/_/g, ' ');
  const addMetric = (view, label, n, unit, detail) => { if (finite(n)) view.metrics.push({label, value: fmt(n, unit), ...(detail ? {detail} : {})}); };
  const addChart = (view, title, xLabel, yLabel, series, description, log) => {
    series = series.map(s => ({...s, points: s.points.map(p =>
      p && finite(p[0]) && finite(p[1]) && (!log || p[0] > 0) ? p : null)})).filter(s => s.points.some(Boolean));
    if (series.length) view.charts.push({title, xLabel, yLabel, series, ...(description ? {description} : {}), ...(log ? {xScale: 'log'} : {})});
  };
  const points = (arr, x, y, scale = 1) => (Array.isArray(arr) ? arr : []).map(p =>
    p && finite(p[x]) && finite(p[y]) ? [p[x], p[y] * scale] : null);
  const result = c => c && c.data && typeof c.data === 'object' ? c.data : {};
  const blank = () => ({metrics: [], charts: [], tables: []});
  const guides = {
    readout: ['Readout compares the circuit’s analog estimates with independent terminal voltage and current at the same samples.', 'Readout error = analog readout − independent terminal measurement. Look across the observed points; these naturally reached points do not cover the full electronics range.'],
    compliance: ['Compliance records terminal voltage and current under commanded conditions in the selected return mode.', 'Inspect both measurements at the zero-voltage command, especially at high current; a command alone does not establish the achieved endpoint.'],
    range: ['Range samples the electronics at specified voltage and current fractions, including a zero-current off-state check.', 'Inspect actual terminal voltage and current together, raw and corrected errors, and any unavailable calibration fits.'],
    step: ['Step observes tracking and analog readout after a command change, including errors at delays, extrema and late-window statistics.', 'Tracking error = terminal voltage − command; readout error = analog readout − independent terminal measurement. Signed at delay is the error at that instant; peak absolute after delay is the largest absolute error from then through the observation window. A small late mean can coexist with a large excursion or oscillation.', 'Channel supply power uses an ideal return rail and excludes real booster conversion loss, ADC and digital power, and reference overhead.'],
    sweep: ['Sweep samples paired terminal and readout values at each commanded point. The final hold also has a transient summary.', 'Tracking error = terminal voltage − command; readout error = analog readout − independent terminal measurement. Compare point averages with the waveform; the transient summary covers the final transition, not every earlier transition.', 'Channel supply power uses an ideal return rail and excludes real booster conversion loss, ADC and digital power, and reference overhead.'],
    'load-step': ['Load-step observes booster output during load application and release.', 'Inspect both excursions and late behavior in their stated windows; a late mean alone does not establish settling.'],
    coupling: ['Coupling observes a holding victim channel during an aggressor sweep and a separate booster load application and release.', 'Inspect signed changes and their times, the deviation after 1 ms, and both application and release.'],
    response: ['Response is a closed-loop small-signal measurement around the reported DC bias. For a channel it is command-to-terminal voltage transfer (V/V); for a booster it is output impedance (Ω).', 'Inspect the bias first, then magnitude and phase versus frequency in Waveforms. For a channel, look for roughly 1 V/V at low frequency, then peaking, rolloff and phase lag. For a booster, lower impedance means a stiffer rail: 0.3 Ω × 10 mA corresponds to 3 mV for a small sinusoidal load variation.', 'These curves describe small perturbations around the bias, not large command or load steps. The peak is the largest sampled magnitude in the recorded range; it is not a stability margin.'],
    loop: ['Loop gain is the small-signal return ratio at the selected feedback probe and reported DC bias. The probe describes that loop and operating point, not every possible circuit mode.', 'Magnitude in dB is 20 log10 |L|; 60 dB means a magnitude of 1,000. Large low-frequency gain is usually useful for reducing error, but gain alone does not establish stability. Inspect both bias records and all observed crossings: at a 0 dB unity crossing, phase margin describes the phase distance from −180°. Gain margin is reported at odd-180° phase crossings. Crossings outside the sampled frequency range are not observed.']
  };
  function transient(view, t, prefix) {
    if (!t) return;
    const window = Array.isArray(t.window_s) ? `Observation ${t.window_s.map(n => fmt(n, 's')).join('–')}` : '';
    const late = Array.isArray(t.late_window_s) ? `Late window ${t.late_window_s.map(n => fmt(n, 's')).join('–')}` : '';
    for (const [key, unit] of [['tracking_error_v','V'],['voltage_error_v','V'],['current_error_a','A']]) {
      const s = (t.signals || {})[key] || {};
      addMetric(view, `${prefix} ${human(key)} peak absolute`, s.max_abs, unit, window);
      addMetric(view, `${prefix} ${human(key)} late mean`, s.late_mean, unit, late);
      addMetric(view, `${prefix} ${human(key)} late peak-to-peak`, s.late_peak_to_peak, unit, late);
      const delays = Object.entries(t.delay_errors || {}).map(([d,v]) => [Number(d), v && v[key]]).sort((a,b)=>a[0]-b[0]);
      const scale = unit === 'A' ? 1e6 : 1e3;
      const values = field => delays.map(([d,v]) => finite(v?.[field]) ? [d*1e3, v[field]*scale] : null);
      addChart(view, `${prefix} ${human(key)} by delay`, 'Delay (ms)', unit === 'A' ? 'Error (µA)' : 'Error (mV)', [
        {label:'Signed at delay', points:values('signed_at_delay')},
        {label:'Peak absolute after delay', points:values('max_abs')},
        {label:'Peak deviation from late mean', points:values('max_deviation_from_late_mean')}
      ], window);
    }
    const power = t.power && (t.power.combined || t.power.sources?.supply_w);
    if (power) addMetric(view, `${prefix} ${t.power.combined ? 'combined ' : ''}mean supply power`, power.average_w, 'W', window);
  }
  function sampled(run, c) {
    const d=result(c), v=blank(), groups = Array.isArray(d.loads) ? d.loads : [{points:d.points, calibrated:d.calibrated}];
    const groupName = (g,i) => finite(g.current_fraction) ? `${fmt(g.current_fraction*100,'%')} IFS` :
      finite(g.isc_a) ? fmt(g.isc_a,'A') : groups.length>1 ? `Load ${i+1}` : 'Samples';
    for (const [y, label, unit, scale] of [['terminal_i','Terminal current','mA',1e3],
      ['tracking_error_v','Tracking error','mV',1e3],['voltage_error_v','Voltage readout error','mV',1e3],
      ['current_error_a','Current readout error','µA',1e6]]) {
      const ss=[];
      const tracking = y === 'tracking_error_v';
      const x = tracking ? 'command_v' : 'terminal_v';
      groups.forEach((g,i)=>{
        if (!g) return;
        const name=groupName(g,i);
        ss.push({label:`${name}${y === 'terminal_i' ? '' : ' · raw'}`,points:points(g.points,x,y,scale),mode:'points'});
        if (y === 'voltage_error_v' || y === 'current_error_a') {
          ss.push({label:`${name} · calibrated`,points:points(g.calibrated?.points,x,y,scale),mode:'points'});
        }
        if (tracking && Array.isArray(g.command_calibrated?.points)) {
          const corrected = g.command_calibrated.points.map(p => ({...p,
            target_error_v: p.target_error_v ?? p.corrected_tracking_error_v}));
          ss.push({label:`${name} · corrected command`,points:points(corrected,'requested_terminal_v','target_error_v',scale),mode:'points'});
        }
      });
      addChart(v,label,tracking ? 'Target voltage (V)' : 'Measured terminal voltage (V)',`${label} (${unit})`,ss,
        tracking ? 'Terminal voltage minus target. Corrected command points use the requested terminal target.' :
        y === 'terminal_i' ? 'Paired terminal observations at each sample point.' : 'Readout minus independent terminal truth.');
    }
    for (const [key, unit] of [['tracking_error_v','V'],['voltage_error_v','V'],['current_error_a','A']]) {
      let best = null;
      groups.forEach((g,i) => (g?.points || []).forEach(p => {
        if (p && finite(p[key]) && (!best || Math.abs(p[key]) > Math.abs(best.p[key]))) best={p,i};
      }));
      if (best) addMetric(v, `Sampled ${human(key)} largest absolute`, Math.abs(best.p[key]), unit,
        `Signed ${fmt(best.p[key],unit)} at terminal ${fmt(best.p.terminal_v,'V')}, ${fmt(best.p.terminal_i,'A')}; load ${best.i+1}, point ${best.p.point_index ?? 'unknown'}.`);
    }
    const rows = groups.flatMap((g,i) => (g?.points || []).filter(Boolean).map(p =>
      [groupName(g,i), p.point_index ?? '—', fmt(p.command_v ?? p.requested_command_v,'V'),
       fmt(p.terminal_v,'V'), fmt(p.terminal_i,'A'), fmt(p.tracking_error_v,'V'),
       fmt(p.voltage_error_v,'V'), fmt(p.current_error_a,'A'), p.unavailable || 'Measured']));
    if (rows.length) v.tables.push({title:'Sampled point measurements', columns:['Load','Point','Command',
      'Terminal voltage','Terminal current','Tracking error','Voltage readout error','Current readout error','Availability'],rows});
    if (d.sampled_pmax_w) addMetric(v,'Sampled terminal peak power',d.sampled_pmax_w.terminal,'W','Maximum among sampled sweep points.');
    if (d.transient) transient(v,d.transient,'Final hold');
    if (d.settling && Array.isArray(d.settling.points)) settling(v, d.settling);
    return v;
  }
  function settling(view, data) {
    const rows = Array.isArray(data.points) ? data.points : [];
    const settled = [], limits = [];
    const toMs = seconds => seconds * 1e3;
    const counts = {settled:0, not_settled:0, reference_uncertain:0, no_transition:0};
    for (const p of rows) {
      if (!p) continue;
      const status = counts.hasOwnProperty(p.status) ? p.status : 'other';
      if (status !== 'other') counts[status]++;
      const command = p.command_v;
      const bound = finite(p.last_sample_s) && finite(p.update_s) ? toMs(p.last_sample_s - p.update_s) : null;
      if (status === 'settled' && finite(command) && finite(p.settle_s)) settled.push([command, toMs(p.settle_s)]);
      if (status === 'not_settled' && finite(command) && finite(bound) && bound >= 0) limits.push([command, bound]);
    }
    const summary = Object.entries(counts).map(([status, count]) => `${status.replace(/_/g,' ')} ${count}`).join(' · ');
    view.metrics.push({label:'Settling observations',value:`${rows.length} sweep points`,detail:summary});
    addChart(view, 'Settling vs. voltage', 'Target voltage (V)', 'Time to settle (ms)', [
      {label:'Settled', points:settled, mode:'points'},
      {label:'Not settled · observation limit (lower bound)', points:limits, mode:'points'}
    ], 'Finite observation through the last accepted sample. Not-settled values are lower bounds, not observed settling times.');
    const tableRows = rows.filter(Boolean).map(p => {
      const signal = p.signals || {};
      const ms = value => finite(value) ? fmt(toMs(value), '') + ' ms' : '—';
      const observation = finite(p.last_sample_s) && finite(p.update_s) && finite(p.from_command_v) ? ms(p.last_sample_s - p.update_s) : '—';
      const limiting = {terminal_v:'Terminal voltage',readout_i:'Readout current'}[p.limiting_signal] || '—';
      return [p.point_index ?? '—', fmt(p.command_v,'V'), String(p.status || 'unknown').replace(/_/g,' '),
        p.status === 'settled' ? ms(p.settle_s) : '—', ms(signal.terminal_v?.settle_s), ms(signal.readout_i?.settle_s),
        limiting, observation];
    });
    view.tables.push({title:'Sweep settling points', columns:['Point','Target voltage','Status','Combined','Terminal voltage','Readout current','Limiting signal','Transition observation duration'], rows:tableRows});
  }
  function step(run,c) {
    const v=blank(), d=result(c);
    transient(v,d.transient,'Step');
    if (d.calibrated_transient) transient(v,d.calibrated_transient,'Calibrated step');
    return v;
  }
  function loadStep(run,c) { const d=result(c),v=blank(); transient(v,d.application,'Application'); transient(v,d.release,'Release'); return v; }
  function ac(run,c) {
    const d=result(c),v=blank(), loop=d.loop || {}, freq=loop.frequency_hz || [], re=loop.gain_re || [], im=loop.gain_im || [];
    if (d.probe) v.metrics.push({label:'Loop probe',value:String(d.probe),detail:'Return ratio at the reported bias and selected probe.'});
    const mag=freq.map((f,i)=>[f, finite(re[i]) && finite(im[i]) ? 20*Math.log10(Math.hypot(re[i],im[i])) : null]);
    const phase=freq.map((f,i)=>[f, finite(re[i]) && finite(im[i]) ? Math.atan2(im[i],re[i])*180/Math.PI : null]);
    addChart(v,'Loop gain magnitude','Frequency (Hz)','Magnitude (dB)',[{label:'Return ratio',points:mag}], 'Selected probe and operating point.',true);
    addChart(v,'Loop gain phase','Frequency (Hz)','Phase (°)',[{label:'Return ratio',points:phase}], 'Principal phase, wrapped to ±180°.',true);
    for (const [key,title] of [['unity_crossings','Unity-gain crossings'],['phase_crossings','Phase crossings']]) {
      if (Array.isArray(loop[key]) && loop[key].length) {
        const columns=['Frequency (Hz)','Phase (°)','Phase margin (°)','Gain margin (dB)','Direction'];
        v.tables.push({title,columns,rows:loop[key].map(x=>[fmt(x.frequency_hz,''),fmt(x.phase_deg,''),fmt(x.phase_margin_deg,''),fmt(x.gain_margin_db,''),String(x.direction || '—')])});
      }
    }
    addMetric(v,'Observed response peak',d.peak_magnitude,d.response_unit === 'ohm' ? 'Ω' : (d.response_unit || 'V/V'),finite(d.peak_frequency_hz) ? `At ${fmt(d.peak_frequency_hz,'Hz')}` : undefined);
    const bias = d.bias || {};
    const biasRows = (bias.voltage || bias.current ? Object.entries(bias) : [['Operating point', bias]])
      .flatMap(([name, values]) => Object.entries(values || {}).filter(([, value]) => finite(value))
        .map(([key, value]) => [human(name), human(key), fmt(value, /_w$/.test(key) ? 'W' : /_i$/.test(key) ? 'A' : 'V')]));
    if (biasRows.length) v.tables.unshift({title:'DC bias used for AC analysis', columns:['Injection','Quantity','Measured'], rows:biasRows});
    const crossing = loop.unity_crossings?.[0];
    if (finite(crossing?.frequency_hz)) {
      v.metrics.push({label:'First unity crossing', value:fmt(crossing.frequency_hz,'Hz'),
        detail:`Probe ${d.probe || 'unrecorded'} · phase margin ${fmt(crossing.phase_margin_deg,'°')}`, summary:true});
    }
    return v;
  }
  function coupling(run,c) {
    const d=result(c),v=blank();
    for (const [path,name] of [['aggressor','Aggressor sweep'],['external_load','External load']]) for (const [event,eventName] of [['application','application'],['release','release']]) {
      const t=(d[path]||{})[event]; if (!t) continue;
      const rows=[];
      for (const [key,s] of Object.entries(t.signals||{})) {
        if (!key.startsWith('victim_') && !key.includes('supply') && !key.includes('booster')) continue;
        const unit=/(_i|_a)$/.test(key) ? 'A' : /_w$/.test(key) ? 'W' : 'V';
        const tail=s.tail_from_1ms || {};
        rows.push([human(key),fmt(s.pre_event,unit),fmt(s.min && s.min.delta,unit),fmt(s.min && s.min.time_s,'s'),fmt(s.max && s.max.delta,unit),fmt(s.max && s.max.time_s,'s'),fmt(tail.signed_delta,unit),fmt(tail.time_s,'s'),fmt(s.late_mean,unit),fmt(s.late_peak_to_peak,unit)]);
      }
      if(rows.length) v.tables.push({title:`${name} ${eventName}: changes from pre-event`,columns:['Signal','Pre-event','Minimum Δ','Time','Maximum Δ','Time','Largest Δ after 1 ms','Time','Late mean','Late peak-to-peak'],rows});
    }
    const a=d.aggressor || {}, ap=a.sweep_points || [], vp=a.victim_points || [];
    for (const [key, label, unit] of [['terminal_v','Victim terminal voltage','V'],['terminal_i','Victim terminal current','A']]) {
      const paired=vp.map((p,i)=>[ap[i] && ap[i].command_v,p[key]]);
      addChart(v,label+' during aggressor sweep','Aggressor command (V)',label+' ('+unit+')',[{label:'Paired samples',points:paired,mode:'points'}],'Samples are paired at the same sweep point.');
    }
    for (const [key, label] of [['aggressor','Aggressor sweep'],['external_load','External load']]) {
      for (const event of ['application','release']) {
        const phase = d[key]?.[event], s = phase?.signals?.victim_terminal_v;
        const extremes = [s?.min, s?.max].filter(x => finite(x?.delta)).sort((a,b) => Math.abs(b.delta) - Math.abs(a.delta));
        if (extremes.length) addMetric(v,`${label} ${event} · victim voltage peak change`, extremes[0].delta, 'V',
          finite(extremes[0].time_s) ? `At ${fmt(extremes[0].time_s,'s')} in saved trace` : undefined);
      }
    }
    addMetric(v,'Victim command',d.victim_command_v,'V');
    return v;
  }
  function fallback(run,c) {
    const d=result(c),v=blank();
    for(const [k,val] of Object.entries(d)) if (finite(val)) addMetric(v,human(k),val,'');
    return v;
  }
  for (const e of ['range','readout','compliance','sweep']) handlers[e]=sampled;
  handlers.step=step; handlers['load-step']=loadStep; handlers.loop=ac; handlers.response=ac; handlers.coupling=coupling;
  function register(experiment, handler) { if (typeof experiment !== 'string' || typeof handler !== 'function') throw new TypeError('Expected experiment name and handler function'); handlers[experiment]=handler; }
  function describe(run, c) {
    const d=result(c), name=d.experiment || (run && run.manifest && run.manifest.experiment);
    const view = (handlers[name] || fallback)(run || {},c || {});
    if (guides[name]) view.guide = guides[name];
    return view;
  }
  function registerWaveform(projection) {
    if (typeof projection !== 'function') throw new TypeError('Expected a waveform projection function');
    projections.push(projection);
  }
  function waveformFields(headers, c) {
    return projections.flatMap(p => p(headers, c) || []);
  }
  registerWaveform(headers => headers.flatMap(key => {
    const match = /^(.*)terminal_v$/.exec(key);
    if (!match) return [];
    const prefix = match[1];
    return [
      ['Tracking error', 'terminal_v', 'command_v', 'mV', 1e3],
      ['Voltage readout error', 'readout_v', 'terminal_v', 'mV', 1e3],
      ['Current readout error', 'readout_i', 'terminal_i', 'µA', 1e6]
    ].flatMap(([label, a, b, unit, scale]) => {
      const inputs = [prefix + a, prefix + b];
      return inputs.every(k => headers.includes(k)) ? [{
        label: `${prefix ? human(prefix).trim() + ' ' : ''}${label}`,
        inputs, unit, measure: (x, y) => (x - y) * scale
      }] : [];
    });
  }));
  registerWaveform((headers, c) => {
    const inputs = ['response_re','response_im'];
    if (!inputs.every(key => headers.includes(key))) return [];
    return [
      {label:'Response magnitude', inputs, unit:c?.data?.response_unit === 'ohm' ? 'Ω' : 'V/V', measure:Math.hypot},
      {label:'Response phase', inputs, unit:'°', measure:(r,i) => Math.atan2(i,r) * 180 / Math.PI}
    ];
  });
  const api={register,describe,registerWaveform,waveformFields};
  root.PvViews=api;
  if (typeof module !== 'undefined' && module.exports) module.exports=api;
})(typeof globalThis !== 'undefined' ? globalThis : this);
