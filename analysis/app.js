/* Offline workbench. All inputs are browser File objects chosen by the user. */
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const main = $('main');
  const folder = $('folder');
  const filter = $('run-filter');
  const state = { runs: [], diagnostics: [], selected: null, caseIndex: 0, page: 'overview',
                  tab: 'measurements', loading: false, source: '', ticket: 0,
                  compare: { baseRun: null, candRun: null, baseCaseIndex: 0, candCaseIndex: 0 } };
  const names = PvData.EXPERIMENT_NAMES;
  const labels = { measured: 'Measured', partial: 'Partial', unavailable: 'Unavailable' };
  const nice = value => String(value ?? '').replaceAll('_', ' ');
  const title = value => nice(value).replace(/^\w/, c => c.toUpperCase());
  const metaOf = run => PvData.runMeta(run);
  const experiment = run => metaOf(run).experiment;
  const circuit = run => metaOf(run).circuit;
  const circuitName = run => metaOf(run).circuitName;
  const experimentName = run => metaOf(run).experimentName;
  const runName = run => metaOf(run).runName;
  const runLabel = run => metaOf(run).label;
  const version = run => metaOf(run).frameworkVersion;
  const fileTime = run => run.modified ? new Date(run.modified).toLocaleString() : 'Time unavailable';
  const statusByRun = new WeakMap();
  const status = run => {
    if (statusByRun.has(run)) return statusByRun.get(run);
    const value = PvData.runStatus(run);
    statusByRun.set(run, value);
    return value;
  };

  function el(tag, cls, content) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (content !== undefined) node.textContent = content;
    return node;
  }
  function button(text, cls, click) {
    const node = el('button', cls, text);
    node.type = 'button';
    node.addEventListener('click', click);
    return node;
  }
  function badge(value, click) {
    const cls = `badge ${value}`;
    return click ? button(labels[value], cls, click) : el('span', cls, labels[value]);
  }
  function panel(parent, heading, note) {
    const node = el('section', 'panel');
    const head = el('div', 'panel-head');
    head.append(el('h2', '', heading));
    if (note) head.append(el('p', 'muted', note));
    node.append(head);
    parent.append(node);
    return node;
  }
  function card(grid, label, value, detail) {
    const node = el('section', 'card');
    node.append(el('div', 'card-label', label), el('strong', 'card-value', value));
    if (detail) node.append(el('p', 'card-detail', detail));
    grid.append(node);
  }
  function heading(parent, eyebrow, text, subtitle, stateBadge) {
    const hero = el('header', 'hero'), label = el('div');
    label.append(el('p', 'eyebrow', eyebrow), el('h1', '', text), el('p', 'lead', subtitle));
    hero.append(label);
    if (stateBadge) hero.append(stateBadge);
    parent.append(hero);
  }
  function details(parent, label, value) {
    const section = el('details');
    section.append(el('summary', '', label), el('pre', '', JSON.stringify(value, null, 2)));
    parent.append(section);
  }
  function table(parent, columns, rows, cls) {
    const wrap = el('div', 'scroll-table');
    const t = el('table', cls), head = el('thead'), row = el('tr'), body = el('tbody');
    for (const name of columns) {
      const th = el('th', '', name); th.scope = 'col'; row.append(th);
    }
    head.append(row);
    for (const values of rows) {
      const tr = el('tr');
      for (const value of values) {
        const td = el('td');
        if (value instanceof Node) td.append(value);
        else td.textContent = value ?? '—';
        tr.append(td);
      }
      body.append(tr);
    }
    t.append(head, body);
    wrap.append(t);
    parent.append(wrap);
  }
  function select(label, id, items, selected, callback) {
    const wrap = el('div', 'field');
    const l = el('label', '', label), node = el('select');
    l.htmlFor = id; node.id = id;
    for (const item of items) {
      const option = el('option', '', item.label);
      option.value = item.value; node.append(option);
    }
    node.value = selected;
    node.addEventListener('change', () => callback(node.value));
    wrap.append(l, node);
    return { wrap, node };
  }
  function go(page, moveFocus = true) {
    state.page = page;
    render();
    if (moveFocus) { main.focus(); window.scrollTo(0, 0); }
  }
  function openRun(run, preferIssue = false, caseIndex) {
    state.selected = run;
    state.caseIndex = caseIndex ?? (preferIssue ?
      Math.max(0, run.cases.findIndex(c => PvData.caseStatus(c) !== 'measured')) : 0);
    state.tab = 'measurements';
    go('run');
  }
  function refreshSidebar() {
    const query = filter.value.trim().toLowerCase().split(/\s+/).filter(Boolean);
    const list = $('run-list');
    list.replaceChildren();
    $('source-name').textContent = state.source || 'Choose a folder with saved runs';
    filter.disabled = !state.runs.length;
    const visible = state.runs.filter(run => {
      const search = [runLabel(run), circuit(run), circuitName(run), experimentName(run),
                      run.path, labels[status(run)]].join(' ').toLowerCase();
      return query.every(term => search.includes(term));
    });
    $('run-count').textContent = state.runs.length ? `${visible.length}/${state.runs.length}` : '';
    for (const run of visible) {
      const label = runLabel(run);
      const context = `${circuitName(run)} · ${experimentName(run)}`;
      const b = button('', 'run-entry', () => openRun(run));
      b.title = [label, run.path, labels[status(run)], fileTime(run)].filter(Boolean).join(' · ');
      if (state.page === 'run' && run === state.selected) b.setAttribute('aria-current', 'true');
      const text = el('span');
      text.append(el('strong', label ? 'run-label' : '', label || context),
                  el('small', '', label ? context : runName(run)));
      b.append(el('span', `status-dot ${status(run)}`), text);
      list.append(b);
    }
    if (!visible.length && state.runs.length) list.append(el('p', 'sidebar-note', 'No runs match this filter.'));
  }
  function renderDiagnostics(parent) {
    if (!state.diagnostics.length) return;
    const node = el('details', 'notice');
    node.append(el('summary', '', `Import notes (${state.diagnostics.length})`));
    const ul = el('ul');
    for (const message of state.diagnostics) ul.append(el('li', '', message));
    node.append(ul);
    parent.append(node);
  }
  function overview() {
    if (!state.runs.length) {
      const blank = el('section', 'panel empty');
      blank.append(el('p', 'eyebrow', 'LOCAL ANALYSIS WORKBENCH'),
                   el('h1', '', state.loading ? 'Reading saved runs…' : 'Explore your saved runs'),
                   el('p', 'lead', 'Browse circuit measurements, compare evidence coverage, and inspect waveforms from saved SPICE results.'));
      if (!state.loading) {
        blank.append(button('Choose a run folder', 'button', () => folder.click()),
                     el('p', 'folder-hint', 'Start with simulation/runs or choose a single run directory.'));
      }
      main.append(blank);
      renderDiagnostics(main);
      return;
    }
    const byCircuit = new Map();
    for (const run of state.runs) {
      if (!byCircuit.has(circuit(run))) byCircuit.set(circuit(run), new Map());
      const row = byCircuit.get(circuit(run));
      if (!row.has(experiment(run))) row.set(experiment(run), run);
    }
    const latest = [...byCircuit.values()].flatMap(row => [...row.values()])
      .sort((a,b) => b.modified - a.modified);
    const gaps = latest.filter(run => status(run) !== 'measured');
    heading(main, 'Saved evidence', 'Circuit overview',
            'The most recent saved run for each circuit and experiment. Status describes measurement availability.');
    const cards = el('div', 'cards');
    card(cards, 'Circuits in this folder', byCircuit.size, `${state.runs.length} saved runs`);
    card(cards, 'Latest runs with measurements', latest.filter(run => status(run) !== 'unavailable').length,
         `Across ${latest.length} circuit and experiment pairs`);
    card(cards, 'Latest runs with missing results', gaps.length, 'Partial or unavailable measurements');
    main.append(cards);
    const matrix = panel(main, 'Evidence by circuit', '— means no saved run for that pair');
    const experiments = [...new Set(latest.map(experiment))].sort((a, b) => (names[a] || a).localeCompare(names[b] || b));
    const rows = [...byCircuit.values()].map(row => {
      const first = row.values().next().value;
      const label = el('strong', '', circuitName(first)); label.title = circuit(first);
      return [label, ...experiments.map(key => {
        const run = row.get(key);
        if (!run) return el('span', 'missing-cell', '—');
        const b = badge(status(run), () => openRun(run, true));
        b.title = `${run.path} · ${fileTime(run)}`;
        b.setAttribute('aria-label', `${circuitName(run)} ${experimentName(run)}, ${labels[status(run)]}`);
        return b;
      })];
    });
    table(matrix, ['Circuit', ...experiments.map(e => names[e] || title(e))], rows, 'matrix');
    const focus = panel(main, 'Runs to inspect', 'Most recent incomplete results');
    if (!gaps.length) focus.append(el('p', 'muted', 'All displayed latest runs contain their requested measurements.'));
    for (const run of gaps.slice(0, 12)) {
      const firstCase = run.cases.find(c => PvData.caseStatus(c) !== 'measured');
      const reason = firstCase?.error || PvData.issues(firstCase?.data)[0]?.reason ||
                     run.calibrationError || PvData.issues(run.calibration)[0]?.reason ||
                     'No readable measurements in the selected case results.';
      const row = el('div', 'focus-item');
      row.append(button(`${circuitName(run)} · ${experimentName(run)}`, 'link-button', () => openRun(run, true)),
                 el('p', 'muted', reason), badge(status(run)));
      focus.append(row);
    }
    const readings = [];
    for (const run of latest) {
      const index = run.cases.findIndex(c => PvData.caseStatus(c) !== 'unavailable');
      if (index < 0) continue;
      const c = run.cases[index];
      let metric;
      try {
        const { metrics = [] } = PvViews.describe(run, c);
        metric = metrics.find(m => m.summary) || metrics[0];
      }
      catch { continue; }
      if (!metric) continue;
      readings.push([
        button(`${circuitName(run)} · ${experimentName(run)}`, 'link-button', () => openRun(run, false, index)),
        c.id, metric.label, el('strong', 'mono', metric.value), metric.detail || '—'
      ]);
      if (readings.length >= 8) break;
    }
    if (readings.length) table(panel(main, 'Recent readings', 'One reading per displayed run · open a run for the full measurement set'),
                               ['Circuit and experiment','Case','Measurement','Observed','Context'], readings);
    renderDiagnostics(main);
  }
  function issueBox(parent, label, issues) {
    if (!issues.length) return;
    const box = el('details', 'notice');
    box.open = true;
    box.append(el('summary', '', `${label} (${issues.length})`));
    const list = el('ul');
    for (const item of issues) {
      const row = el('li');
      if (item.path && item.path !== '$') row.append(el('code', '', item.path + ' · '));
      row.append(document.createTextNode(item.reason));
      list.append(row);
    }
    box.append(list);
    parent.append(box);
  }
  function measurements(parent, run, c) {
    const issues = PvData.issues(c?.data);
    if (c?.error) issues.unshift({ reason: c.error });
    issueBox(parent, 'Unavailable measurements', issues);
    issueBox(parent, 'Unavailable calibration', run.calibrationError ?
      [{reason: run.calibrationError}] : PvData.issues(run.calibration));
    if (!c?.data) return;
    let view;
    try { view = PvViews.describe(run, c); }
    catch (error) {
      issueBox(parent, 'View could not interpret the saved result', [{reason: error.message}]);
      return;
    }
    if (view.guide?.length) {
      const guide = panel(parent, 'How to interpret this experiment');
      for (const paragraph of view.guide) guide.append(el('p', 'muted', paragraph));
      guide.append(el('p', 'muted', 'These are characterization results for the recorded circuit, conditions and models. Compare with the engineering requirements separately; completion is not a pass verdict.'));
    }
    if (view.metrics?.length) {
      const grid = el('div', 'cards');
      for (const metric of view.metrics) card(grid, metric.label, metric.value, metric.detail);
      parent.append(grid);
    }
    if (view.charts?.length) {
      const grid = el('div', 'chart-grid');
      for (const spec of view.charts) {
        const card = el('section', 'chart-panel');
        PvCharts.render(card, spec);
        grid.append(card);
      }
      parent.append(grid);
    }
    for (const spec of view.tables || []) table(panel(parent, spec.title), spec.columns, spec.rows);
    if (!view.metrics?.length && !view.charts?.length && !view.tables?.length && !issues.length) {
      panel(parent, 'Saved measurements').append(el('p', 'muted', 'Open Waveforms or Run record to inspect the saved data for this experiment.'));
    }
  }
  const signalGroup = key => /(_i|_a)$/.test(key) ? 'A' : /_v$/.test(key) ? 'V' : /_w$/.test(key) ? 'W' : '';
  function waveforms(parent, run, c) {
    const paths = PvData.waveformFiles(run, c);
    const section = panel(parent, 'Saved waveform', 'Loaded on demand from the selected folder');
    if (!paths.length) {
      section.append(el('p', 'muted', 'No waveform files were saved for this selection.'));
      return;
    }

    const toolbar = el('div', 'toolbar');
    const chart = el('div', 'chart-panel');
    const meta = el('p', 'muted');
    meta.setAttribute('aria-live', 'polite');
    let selection = 0;
    let trace = null;
    let projected = new Map();
    let ticket = 0;
    let xDomain = null;
    let zoomEnabled = false;
    let pointBounds = [];

    const file = select('Trace file', 'trace-file', paths.map((path, i) => ({ label: path.label, value: i })), 0,
      index => load(Number(index)));
    const signals = select('Signal', 'trace-signal', [], '', name => draw(name));
    const overlay = el('label', 'muted');
    const toggle = el('input');
    toggle.type = 'checkbox';
    toggle.checked = true;
    overlay.append(toggle, document.createTextNode(' Overlay related signals'));
    toggle.addEventListener('change', () => draw(signals.node.value));
    toolbar.append(file.wrap, signals.wrap, overlay);
    section.append(toolbar);

    const rangeForm = document.createElement('form');
    rangeForm.className = 'toolbar waveform-zoom';
    rangeForm.hidden = true;
    const startWrap = el('div', 'field');
    const endWrap = el('div', 'field');
    const startLabel = el('label', '', 'Start (ms)');
    const endLabel = el('label', '', 'End (ms)');
    const startInput = el('input');
    const endInput = el('input');
    startInput.id = 'waveform-zoom-start';
    endInput.id = 'waveform-zoom-end';
    startLabel.htmlFor = startInput.id;
    endLabel.htmlFor = endInput.id;
    startInput.type = endInput.type = 'number';
    startInput.step = endInput.step = 'any';
    startInput.setAttribute('aria-label', 'Zoom start in milliseconds');
    endInput.setAttribute('aria-label', 'Zoom end in milliseconds');
    startWrap.append(startLabel, startInput);
    endWrap.append(endLabel, endInput);

    const apply = el('button', 'button', 'Zoom');
    apply.type = 'submit';
    const full = button('Full trace', 'link-button', () => resetRange());
    const pointsWrap = el('div', 'field waveform-points');
    const pointsLabel = el('label', '', 'Sweep point');
    const pointsSelect = el('select');
    pointsSelect.id = 'sweep-point';
    pointsLabel.htmlFor = pointsSelect.id;
    pointsWrap.append(pointsLabel, pointsSelect);
    rangeForm.append(startWrap, endWrap, apply, full, pointsWrap);
    section.append(rangeForm, meta, chart);

    const timeBound = (values, targetMs, upper = false) => PvData.timeBound(values, targetMs / 1000, upper);
    function applyRange(a, b, pointIndex = null) {
      if (!zoomEnabled || !trace || trace.headers[0] !== 'time') return;
      const times = trace.columns[0];
      const lo = times[0] * 1000;
      const hi = times[times.length - 1] * 1000;
      if (a == null && (!startInput.value.trim() || !endInput.value.trim())) {
        meta.textContent = `Enter both time bounds, or choose ${full.textContent}.`;
        return;
      }
      const from = Number(a ?? startInput.value);
      const to = Number(b ?? endInput.value);
      if (!Number.isFinite(from) || !Number.isFinite(to) || from >= to) {
        meta.textContent = `Enter a valid positive-width time range, or choose ${full.textContent}.`;
        return;
      }
      const clampedA = Math.max(lo, Math.min(hi, from));
      const clampedB = Math.max(lo, Math.min(hi, to));
      if (!(clampedB > clampedA)) {
        meta.textContent = `That range does not overlap the saved waveform. Choose ${full.textContent} or enter an in-range interval.`;
        return;
      }
      const first = timeBound(times, clampedA);
      const end = timeBound(times, clampedB, true);
      if (first >= end) {
        meta.textContent = 'No saved samples fall in that interval. Choose a wider range.';
        return;
      }
      xDomain = [clampedA, clampedB];
      if (pointIndex === null) pointsSelect.value = '';
      draw(signals.node.value);
    }
    function resetRange() {
      xDomain = null;
      pointsSelect.value = '';
      if (trace && zoomEnabled) {
        startInput.value = String(trace.columns[0][0] * 1000);
        endInput.value = String(trace.columns[0].at(-1) * 1000);
      }
      draw(signals.node.value);
    }
    rangeForm.addEventListener('submit', event => {
      event.preventDefault();
      applyRange();
    });

    function draw(name) {
      if (!trace) return;
      const headers = trace.headers;
      const columns = trace.columns;
      const x = columns[0];
      const raw = headers[0];
      const isTime = raw === 'time';
      const isFreq = raw === 'frequency';
      const projection = projected.get(name);
      const voltage = /^(.*?)(command_v|terminal_v|readout_v)$/.exec(name);
      const current = /^(.*?)(terminal_i|readout_i)$/.exec(name);
      let keys = [name];
      if (toggle.checked && voltage) keys = ['command_v', 'terminal_v', 'readout_v'].map(key => voltage[1] + key);
      if (toggle.checked && current) keys = ['terminal_i', 'readout_i'].map(key => current[1] + key);
      const unit = projection?.unit || signalGroup(name);
      const xValue = value => isTime ? value * 1000 : value;
      const first = zoomEnabled && xDomain ? timeBound(x, xDomain[0]) : 0;
      const end = zoomEnabled && xDomain ? timeBound(x, xDomain[1], true) : x.length;
      const pointsFor = measure => {
        const points = [];
        for (let i = first; i < end; i++) points.push(measure(i));
        return points;
      };
      const series = projection ? [{
        label: title(projection.label),
        mode: end - first === 1 ? 'points' : 'line',
        points: pointsFor(i => {
          const values = projection.inputs.map(key => columns[headers.indexOf(key)]?.[i]);
          return values.every(Number.isFinite) ? [xValue(x[i]), projection.measure(...values)] : null;
        })
      }] : keys.filter(key => headers.includes(key)).map(key => {
        const y = columns[headers.indexOf(key)];
        return {
          label: title(key),
          mode: end - first === 1 ? 'points' : 'line',
          points: pointsFor(i => Number.isFinite(y[i]) ? [xValue(x[i]), y[i]] : null)
        };
      });
      const description = projection ?
        'Calculated from simultaneous saved samples for display.' :
        'Raw saved samples. Dense traces preserve extrema when drawn at reduced resolution.';
      const chartDescription = zoomEnabled ? `${description} Drag across the plot to zoom; arrow keys inspect plotted points.` : description;
      const fullDomain = zoomEnabled ? [xValue(x[0]), xValue(x[x.length - 1])] : undefined;
      PvCharts.render(chart, {
        title: title(projection?.label || name),
        description: chartDescription,
        xLabel: isTime ? 'Time (ms)' : isFreq ? 'Frequency (Hz)' : title(raw),
        yLabel: unit || title(projection?.label || name),
        xScale: isFreq && x.every(frequency => frequency > 0) ? 'log' : 'linear',
        xDomain: zoomEnabled ? (xDomain || fullDomain) : undefined,
        onXSelection: zoomEnabled && isTime ? (a, b) => applyRange(a, b) : undefined,
        series
      });
      if (zoomEnabled) {
        startInput.value = String(xDomain?.[0] ?? fullDomain[0]);
        endInput.value = String(xDomain?.[1] ?? fullDomain[1]);
      }
      const sampleCount = end - first;
      meta.textContent = zoomEnabled ?
        `${sampleCount.toLocaleString()} visible / ${x.length.toLocaleString()} saved samples · ${paths[selection].path}` +
          (trace.skipped ? ` · ${trace.skipped} unreadable rows` : '') :
        `${x.length.toLocaleString()} saved samples · ${paths[selection].path}` +
          (trace.skipped ? ` · ${trace.skipped} unreadable rows` : '');
    }
    function rawTimeTrace(value) {
      return value?.headers?.[0] === 'time' && value?.columns?.[0]?.length >= 2;
    }
    async function load(i) {
      const now = ++ticket;
      selection = i;
      trace = null;
      xDomain = null;
      pointBounds = [];
      zoomEnabled = false;
      rangeForm.hidden = true;
      pointsSelect.replaceChildren();
      pointsWrap.hidden = true;
      signals.node.disabled = true;
      pointsSelect.disabled = true;
      chart.replaceChildren();
      meta.textContent = 'Reading saved waveform…';
      try {
        const decoded = PvData.parseWaveform(await paths[i].file.text());
        if (ticket !== now || !section.isConnected) return;
        if (decoded.headers.length < 2 || !decoded.columns[0]?.length) throw new Error('No readable data rows.');
        trace = decoded;
        const headers = trace.headers.slice(1);
        projected = new Map(PvViews.waveformFields(headers, c).map((field, index) => [`:${index}`, field]));
        const fields = [...headers.map(header => [header, title(header)]), ...[...projected].map(([key, field]) => [key, title(field.label)])];
        signals.node.replaceChildren(...fields.map(([key, label]) => {
          const option = el('option', '', label);
          option.value = key;
          return option;
        }));
        signals.node.value = headers.find(header => /(^|victim_)terminal_v$/.test(header)) ||
          [...projected].find(([, field]) => field.label === 'Response magnitude')?.[0] || headers[0];
        signals.node.disabled = false;
        const primary = /(?:^|\/)trace\/waveform\.dat$/i.test(paths[i].path) ||
          (paths.length === 1 && rawTimeTrace(trace));
        zoomEnabled = rawTimeTrace(trace);
        rangeForm.hidden = !zoomEnabled;
        full.textContent = experiment(run) === 'sweep' ? 'Full sweep' : 'Full trace';
        if (zoomEnabled) {
          startInput.value = String(trace.columns[0][0] * 1000);
          endInput.value = String(trace.columns[0].at(-1) * 1000);
        }
        const pointEnabled = experiment(run) === 'sweep' && zoomEnabled && primary;
        if (pointEnabled) {
          const validPoints = PvData.sweepPointBounds(trace, c);
          pointBounds = validPoints.map(point => [point.start, point.end]);
          const placeholder = el('option', '', 'Choose point');
          placeholder.value = '';
          pointsSelect.replaceChildren(placeholder, ...validPoints.map((point, index) => {
            const command = Number.isFinite(point.command) ? ` · ${Number(point.command).toPrecision(4)} V` : '';
            const option = el('option', '', `Point ${point.number}${command}`);
            option.value = index;
            return option;
          }));
          pointsWrap.hidden = !validPoints.length;
          pointsSelect.disabled = !validPoints.length;
        }
        draw(signals.node.value);
      } catch (error) {
        if (ticket === now) {
          rangeForm.hidden = true;
          pointsWrap.hidden = true;
          meta.textContent = `Waveform unavailable · ${error.message}`;
        }
      }
    }
    pointsSelect.addEventListener('change', () => {
      if (pointsSelect.value === '') return;
      const index = Number(pointsSelect.value);
      const bounds = pointBounds[index];
      if (bounds) applyRange(bounds[0] * 1000, bounds[1] * 1000, index);
    });

    const preferred = paths.findIndex(path =>
      (experiment(run) === 'sweep' ? /(?:^|\/)trace\/waveform\.dat$/i : /(?:external_load|trace|response)\/waveform\.dat$/i)
        .test(path.path));
    file.node.value = Math.max(0, preferred);
    load(Number(file.node.value));
  }
  function runRecord(parent, run, c) {
    const node = panel(parent, 'Run provenance');
    const manifest = run.manifest || {};
    const fields = [
      ['Folder', run.path || '.'], ['Circuit', circuit(run)], ['Framework version', version(run)],
      ['Framework fingerprint', manifest.framework_fingerprint],
      ['Descriptor SHA-256', manifest.descriptor?.sha256],
      ['Simulator', manifest.simulator?.version?.split('\n').find(line => /ngspice/i.test(line))?.trim()],
      ['Run manifest timestamp', fileTime(run)]
    ];
    const dl = el('dl', 'kv');
    for (const [key, value] of fields) dl.append(el('dt', '', key), el('dd', 'mono', value || 'Unrecorded'));
    node.append(dl);
    if (c?.data?.conditions) details(node, 'Resolved case conditions', c.data.conditions);
    if (c?.data?.scope) details(node, 'Measurement scope', c.data.scope);
    if (run.calibration) details(node, 'Calibration references and coefficients', run.calibration);
    if (c?.data) details(node, 'Raw result JSON', c.data);
    if (run.manifest) details(node, 'Raw run manifest', run.manifest);
    const manifests = [...run.files].filter(([path]) => path.split('/').pop() === 'inputs.json');
    if (manifests.length) {
      const evidence = panel(parent, 'Simulator input manifests', 'Executed deck and dependency hashes');
      const value = el('pre', '', 'Select a manifest to read it.');
      let ticket = 0;
      evidence.append(select('Manifest', 'input-manifest', [{value:'',label:'Choose a simulator invocation'}, ...manifests.map(([path], i) => ({value:i,label:path}))], '', async index => {
        const now = ++ticket;
        value.textContent = index === '' ? 'Select a manifest to read it.' : 'Reading manifest…';
        if (index === '') return;
        try {
          const saved = await manifests[Number(index)][1].text();
          if (now === ticket) value.textContent = JSON.stringify(JSON.parse(saved), null, 2);
        } catch (error) {
          if (now === ticket) value.textContent = error.message;
        }
      }).wrap, value);
    }
  }
  function caseLabel(v) {
    const c = v.data?.conditions;
    const context = c ? [c.mode, Number.isFinite(c.temperature_c) ? `${c.temperature_c} °C` : '',
                          Number.isFinite(c.capacitance_f) ? `${Number((c.capacitance_f * 1e9).toPrecision(4))} nF` : '',
                          Number.isFinite(c.dwell_s) ? `${Number((c.dwell_s * 1000).toPrecision(4))} ms dwell` : '',
                          Number.isFinite(c.seed) ? `seed ${c.seed}` : ''].filter(Boolean).join(' · ') : '';
    return [v.id, labels[PvData.caseStatus(v)], context].filter(Boolean).join(' · ');
  }
  function runDisplayLabel(run) {
    const label = runLabel(run);
    const context = `${circuitName(run)} · ${experimentName(run)}`;
    return label ? `${label} (${context})` : `${context} · ${runName(run)}`;
  }
  function pairDefaults(baseRun, candRun) {
    const pairs = baseRun && candRun ? PvViews.pairCases(baseRun, candRun) : [];
    const first = pairs.find(p => p.candCase) || pairs[0];
    state.compare.baseCaseIndex = first?.baseIndex ?? 0;
    state.compare.candCaseIndex = first?.candIndex ?? 0;
  }
  function startCompare(candRun) {
    const cand = candRun || state.selected || state.runs[0] || null;
    const match = state.runs.find(r => r !== cand && experiment(r) === experiment(cand) &&
      (r.manifest?.cell || '') === (cand?.manifest?.cell || '')) || state.runs.find(r => r !== cand) || cand;
    state.compare.candRun = cand;
    state.compare.baseRun = match;
    pairDefaults(match, cand);
    go('compare');
  }
  function compareRunsView() {
    if (!state.runs.length) { go('overview', false); return; }
    if (!state.compare.candRun || !state.runs.includes(state.compare.candRun)) {
      startCompare(state.selected || state.runs[0]);
      return;
    }
    if (!state.compare.baseRun || !state.runs.includes(state.compare.baseRun)) {
      state.compare.baseRun = state.runs.find(r => r !== state.compare.candRun) || state.compare.candRun;
    }
    const baseRun = state.compare.baseRun;
    const candRun = state.compare.candRun;
    heading(main, 'Run comparison', 'Compare baseline and candidate',
            'Verify matching framework fingerprint, fixture hashes, and resolved conditions before interpreting deltas.');
    const runItems = state.runs.map((r, i) => ({ value: i, label: runDisplayLabel(r) }));
    const bar = el('div', 'toolbar');
    const baseSel = select('Baseline run', 'compare-base-run', runItems, state.runs.indexOf(baseRun), idx => {
      state.compare.baseRun = state.runs[Number(idx)];
      pairDefaults(state.compare.baseRun, state.compare.candRun);
      render();
    });
    const candSel = select('Candidate run', 'compare-cand-run', runItems, state.runs.indexOf(candRun), idx => {
      state.compare.candRun = state.runs[Number(idx)];
      pairDefaults(state.compare.baseRun, state.compare.candRun);
      render();
    });
    const swap = button('⇄ Swap', 'button secondary', () => {
      state.compare.baseRun = candRun;
      state.compare.candRun = baseRun;
      const bi = state.compare.baseCaseIndex;
      state.compare.baseCaseIndex = state.compare.candCaseIndex;
      state.compare.candCaseIndex = bi;
      render();
    });
    bar.append(baseSel.wrap, candSel.wrap, swap);
    if (baseRun.cases.length) {
      bar.append(select('Baseline case', 'compare-base-case',
        baseRun.cases.map((v, i) => ({ value: i, label: caseLabel(v) })),
        Math.min(state.compare.baseCaseIndex, baseRun.cases.length - 1),
        idx => { state.compare.baseCaseIndex = Number(idx); render(); }).wrap);
    }
    if (candRun.cases.length) {
      bar.append(select('Candidate case', 'compare-cand-case',
        candRun.cases.map((v, i) => ({ value: i, label: caseLabel(v) })),
        Math.min(state.compare.candCaseIndex, candRun.cases.length - 1),
        idx => { state.compare.candCaseIndex = Number(idx); render(); }).wrap);
    }
    panel(main, 'Selection').append(bar);

    const diff = PvViews.compareRuns(baseRun, candRun, {
      baseCaseIndex: state.compare.baseCaseIndex,
      candCaseIndex: state.compare.candCaseIndex
    });
    const banner = el('div', diff.comparability.comparable ? 'notice ok' : 'notice');
    if (diff.comparability.comparable) {
      banner.append(el('strong', '', 'Comparable runs'),
        el('p', '', 'Framework fingerprint, experiment, cell profile, simulator settings, and resolved case conditions match.'));
    } else {
      banner.append(el('strong', '', `Comparability warnings (${diff.comparability.warnings.length})`));
      const ul = el('ul');
      for (const w of diff.comparability.warnings) ul.append(el('li', '', w));
      banner.append(ul);
    }
    main.append(banner);

    const deltaCards = diff.metrics.filter(m => m.delta !== null).slice(0, 6);
    if (deltaCards.length) {
      const grid = el('div', 'cards');
      for (const m of deltaCards) {
        const pct = m.relText !== '—' ? ` (${m.relText})` : '';
        card(grid, m.label, m.deltaFormatted + pct, `Base ${m.baseline} → Cand ${m.candidate}`);
      }
      main.append(grid);
    }
    if (diff.metrics.length) {
      table(panel(main, 'Metric comparison', 'Delta = Candidate − Baseline'),
        ['Metric', 'Baseline', 'Candidate', 'Delta', 'Relative', 'Context'],
        diff.metrics.map(m => [
          m.label,
          el('span', 'mono', m.baseline),
          el('span', 'mono', m.candidate),
          el('strong', 'mono', m.deltaFormatted),
          m.relText,
          [m.baseDetail, m.candDetail].filter(Boolean).join(' vs. ') || '—'
        ]));
    } else {
      panel(main, 'Metric comparison').append(el('p', 'muted', 'No paired metrics were produced for the selected cases.'));
    }
    if (diff.charts.length) {
      const grid = el('div', 'chart-grid');
      for (const spec of diff.charts) {
        const cPanel = el('section', 'chart-panel');
        PvCharts.render(cPanel, spec);
        grid.append(cPanel);
      }
      main.append(grid);
    }
    table(panel(main, 'Comparability checks'),
      ['Check', 'Status', 'Baseline', 'Candidate'],
      diff.comparability.checks.map(chk => [
        chk.field,
        el('span', `badge ${chk.status === 'match' ? 'measured' : 'partial'}`, chk.status),
        el('span', 'mono', chk.baseline),
        el('span', 'mono', chk.candidate)
      ]));
  }
  function runDetail() {
    const run = state.selected, c = run.cases[state.caseIndex];
    const label = runLabel(run);
    const context = `${experimentName(run)} · ${runName(run)}`;
    heading(main, label ? `${circuitName(run)} · ${context}` : context, label || circuitName(run),
            `${fileTime(run)} · Framework ${version(run)} · ${run.cases.length} saved case${run.cases.length === 1 ? '' : 's'}`,
            badge(status(run)));
    const bar = el('div', 'case-header');
    if (run.cases.length) {
      bar.append(select('Condition / case', 'run-case', run.cases.map((v, i) => ({
        value: i, label: caseLabel(v)
      })), state.caseIndex, index => { state.caseIndex = Number(index); render(); $('run-case')?.focus(); }).wrap);
    }
    if (state.runs.length >= 1) {
      bar.append(button('Compare with…', 'button secondary', () => startCompare(run)));
    }
    main.append(bar);
    const nav = el('nav', 'detail-nav'); nav.setAttribute('aria-label', 'Run detail views');
    for (const [id, name] of [['measurements','Measurements'],['waveforms','Waveforms'],['record','Run record']]) {
      const b = button(name, `nav-button ${state.tab === id ? 'active' : ''}`, () => {
        state.tab = id; render(); $(`detail-${id}`)?.focus();
      });
      b.id = `detail-${id}`;
      if (state.tab === id) b.setAttribute('aria-current', 'page');
      nav.append(b);
    }
    main.append(nav);
    if (state.tab === 'record') runRecord(main, run, c);
    else if (state.tab === 'waveforms') waveforms(main, run, c);
    else if (c) measurements(main, run, c);
    else panel(main, 'No cases').append(el('p', 'muted', 'The selected folder contains a run manifest with no case results.'));
  }
  function render() {
    main.replaceChildren();
    refreshSidebar();
    const inRun = state.page === 'run' && !!state.selected;
    const inCompare = state.page === 'compare' && state.runs.length > 0;
    for (const [id, active] of [['overview-nav', !inRun && !inCompare], ['run-nav', inRun], ['compare-nav', inCompare]]) {
      const b = $(id); b.classList.toggle('active', active);
      if (active) b.setAttribute('aria-current', 'page');
      else b.removeAttribute('aria-current');
    }
    $('run-nav').disabled = !state.selected;
    $('compare-nav').disabled = !state.runs.length;
    if (inRun) runDetail();
    else if (inCompare) compareRunsView();
    else overview();
  }
  folder.addEventListener('change', async () => {
    const files = Array.from(folder.files);
    folder.value = '';
    if (!files.length) return;
    const ticket = ++state.ticket;
    state.source = files[0].webkitRelativePath?.split('/')[0] || 'Selected folder';
    state.runs = []; state.diagnostics = []; state.selected = null; state.loading = true;
    state.compare = { baseRun: null, candRun: null, baseCaseIndex: 0, candCaseIndex: 0 };
    filter.value = '';
    go('overview', false);
    $('announcement').textContent = 'Reading saved runs';
    try {
      const catalog = await PvData.loadCatalog(files);
      if (ticket !== state.ticket) return;
      state.runs = catalog.runs.sort((a, b) => b.modified - a.modified || a.id.localeCompare(b.id));
      state.diagnostics = catalog.diagnostics;
      if (!state.runs.length) state.diagnostics.push('No run.json or result.json files found in the selected folder.');
    } catch (error) {
      if (ticket === state.ticket) state.diagnostics = [`Unable to read the folder · ${error.message}`];
    }
    if (ticket === state.ticket) {
      state.loading = false;
      $('announcement').textContent = `${state.runs.length} saved runs loaded`;
      render();
    }
  });
  $('brand').addEventListener('click', event => { event.preventDefault(); go('overview'); });
  $('open-folder').addEventListener('click', () => folder.click());
  $('overview-nav').addEventListener('click', () => go('overview'));
  $('run-nav').addEventListener('click', () => go('run'));
  $('compare-nav').addEventListener('click', () => startCompare(state.selected || state.runs[0]));
  filter.addEventListener('input', refreshSidebar);
  render();
})();
