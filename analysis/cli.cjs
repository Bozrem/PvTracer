#!/usr/bin/env node
/* Zero-dependency CLI over analysis/data.js and analysis/views.js for agents and developers. */
'use strict';

const fs = require('fs');
const path = require('path');
const PvData = require('./data.js');
const PvViews = require('./views.js');

const SKIP_DIRS = new Set(['dependencies', '__pycache__', '.git', 'node_modules']);

function collectFiles(targetPath) {
  const resolved = path.resolve(targetPath);
  if (!fs.existsSync(resolved)) {
    throw new Error(`Path does not exist: ${targetPath}`);
  }
  const stat = fs.statSync(resolved);
  const rootName = path.basename(resolved);
  const files = [];

  function walk(dir, relPrefix) {
    for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
      if (entry.isDirectory()) {
        if (SKIP_DIRS.has(entry.name)) continue;
        walk(path.join(dir, entry.name), path.posix.join(relPrefix, entry.name));
      } else if (entry.isFile()) {
        const fullPath = path.join(dir, entry.name);
        const relPath = path.posix.join(relPrefix, entry.name);
        const st = fs.statSync(fullPath);
        files.push({
          name: entry.name,
          webkitRelativePath: relPath,
          lastModified: st.mtimeMs,
          diskPath: fullPath,
          text: () => fs.promises.readFile(fullPath, 'utf8')
        });
      }
    }
  }

  if (stat.isFile()) {
    files.push({
      name: rootName,
      webkitRelativePath: rootName,
      lastModified: stat.mtimeMs,
      diskPath: resolved,
      text: () => fs.promises.readFile(resolved, 'utf8')
    });
  } else {
    walk(resolved, rootName);
  }
  return files;
}

async function loadRuns(paths) {
  const allFiles = [];
  for (const p of paths) allFiles.push(...collectFiles(p));
  const catalog = await PvData.loadCatalog(allFiles);
  catalog.runs.sort((a, b) => b.modified - a.modified || a.id.localeCompare(b.id));
  return catalog;
}

async function loadSingleRun(targetPath) {
  const { runs, diagnostics } = await loadRuns([targetPath]);
  if (!runs.length) {
    throw new Error(`No saved runs found under ${targetPath}`);
  }
  if (runs.length > 1) {
    const sample = runs.slice(0, 8).map(r => r.path || r.id).join(', ');
    const more = runs.length > 8 ? ` (+${runs.length - 8} more)` : '';
    throw new Error(`Expected a single run directory for ${targetPath}, found ${runs.length}: ${sample}${more}`);
  }
  return { run: runs[0], diagnostics };
}

function resolveCaseIndex(run, spec) {
  if (!run.cases.length) throw new Error(`Run ${run.path || run.id} has no cases`);
  if (spec === undefined || spec === null || spec === '') return 0;
  const byId = run.cases.findIndex(c => c.id === spec);
  if (byId >= 0) return byId;
  if (/^\d+$/.test(String(spec))) {
    const num = Number(spec);
    if (num >= 0 && num < run.cases.length) return num;
    if (num >= 1 && num <= run.cases.length) return num - 1;
  }
  const available = run.cases.map(c => c.id).join(', ');
  throw new Error(`Case ${JSON.stringify(spec)} not found; available: ${available}`);
}

function parseFlags(argv) {
  const positionals = [];
  const flags = Object.create(null);
  const multi = new Set(['signal', 'metric']);
  for (let i = 0; i < argv.length; i++) {
    const token = argv[i];
    if (!token.startsWith('--') || token === '--') {
      if (token === '--') {
        positionals.push(...argv.slice(i + 1));
        break;
      }
      positionals.push(token);
      continue;
    }
    const eq = token.indexOf('=');
    const key = (eq >= 0 ? token.slice(2, eq) : token.slice(2));
    const hasInline = eq >= 0;
    const isBool = ['json', 'all-cases', 'strict', 'help'].includes(key);
    let value = true;
    if (hasInline) {
      value = token.slice(eq + 1);
    } else if (!isBool) {
      if (i + 1 >= argv.length) throw new Error(`Missing value for --${key}`);
      value = argv[++i];
    }
    if (multi.has(key)) {
      if (!Array.isArray(flags[key])) flags[key] = [];
      flags[key].push(value);
    } else {
      flags[key] = value;
    }
  }
  return { positionals, flags };
}

function mdTable(columns, rows) {
  const esc = v => String(v ?? '—').replace(/\|/g, '\\|').replace(/\r?\n/g, ' ');
  const lines = [
    '| ' + columns.map(esc).join(' | ') + ' |',
    '| ' + columns.map(() => '---').join(' | ') + ' |',
    ...rows.map(r => '| ' + r.map(esc).join(' | ') + ' |')
  ];
  return lines.join('\n');
}

function formatAxis(x, xAxis) {
  if (x === null || x === undefined) return '—';
  if (xAxis === 'time') return PvViews.fmt(x, 's');
  if (xAxis === 'frequency') return PvViews.fmt(x, 'Hz');
  return String(Number(x.toPrecision(5)));
}

function simLine(run) {
  return run?.manifest?.simulator?.version?.split('\n').find(l => /ngspice/i.test(l))
    ?.replace(/^\*+\s*/, '').trim() || 'Unrecorded';
}

function summarizeRunItem(run) {
  const meta = PvData.runMeta(run);
  const status = PvData.runStatus(run);
  const counts = PvData.runCounts(run);
  return {
    path: run.path,
    status,
    label: meta.label || null,
    circuit: meta.circuitName,
    experiment: meta.experiment,
    cell: run.manifest?.cell || null,
    cases: run.cases.length,
    counts,
    framework_version: meta.frameworkVersion,
    framework_fingerprint: meta.frameworkFingerprint,
    modified: run.modified || null
  };
}

function filterRuns(runs, flags) {
  const terms = String(flags.filter || '').trim().toLowerCase().split(/\s+/).filter(Boolean);
  const statusFilter = flags.status ? String(flags.status).toLowerCase() : null;
  const expFilter = flags.experiment ? String(flags.experiment).toLowerCase() : null;
  return runs.filter(run => {
    const item = summarizeRunItem(run);
    if (statusFilter && item.status !== statusFilter) return false;
    if (expFilter && String(item.experiment || '').toLowerCase() !== expFilter) return false;
    if (!terms.length) return true;
    const haystack = [item.label, item.circuit, item.experiment, item.path, item.status, item.cell]
      .filter(Boolean).join(' ').toLowerCase();
    return terms.every(t => haystack.includes(t));
  });
}

async function cmdList(positionals, flags) {
  const dirs = positionals.length ? positionals : ['simulation/runs'];
  const { runs, diagnostics } = await loadRuns(dirs);
  const rows = filterRuns(runs, flags).map(summarizeRunItem);
  if (flags.json) {
    return { stdout: JSON.stringify({ runs: rows, diagnostics }, null, 2) + '\n', exitCode: 0 };
  }
  if (!rows.length) {
    return { stdout: 'No matching runs found.\n', exitCode: 0 };
  }
  const table = mdTable(
    ['Status', 'Label / Circuit', 'Experiment', 'Cases (M/P/U)', 'Path'],
    rows.map(r => [
      r.status,
      r.label ? `${r.label} (${r.circuit})` : r.circuit,
      r.experiment,
      `${r.cases} (${r.counts.measured}/${r.counts.partial}/${r.counts.unavailable})`,
      r.path
    ])
  );
  return { stdout: table + '\n', exitCode: 0 };
}

function caseInspectPayload(run, c) {
  const issues = PvData.issues(c.data);
  if (c.error) issues.unshift({ path: '$', reason: c.error });
  const view = c.data ? PvViews.describe(run, c) : { metrics: [], charts: [], tables: [] };
  const traces = PvData.waveformFiles(run, c).map(f => f.path);
  return {
    id: c.id,
    path: c.path,
    status: PvData.caseStatus(c),
    conditions: c.data?.conditions || null,
    issues,
    metrics: (view.metrics || []).map(({ label, value, raw, unit, detail }) => ({
      label, value, ...(raw !== undefined ? { raw, unit } : {}), ...(detail ? { detail } : {})
    })),
    tables: view.tables || [],
    traces
  };
}

async function cmdInspect(positionals, flags) {
  if (!positionals.length) throw new Error('inspect requires <run-dir>');
  const { run, diagnostics } = await loadSingleRun(positionals[0]);
  const meta = PvData.runMeta(run);
  const status = PvData.runStatus(run);
  const selectedCases = flags['all-cases']
    ? run.cases
    : (run.cases.length ? [run.cases[resolveCaseIndex(run, flags.case)]] : []);
  const cases = selectedCases.map(c => caseInspectPayload(run, c));
  const payload = {
    path: run.path,
    status,
    ...meta,
    simulator: simLine(run),
    calibrationIssues: run.calibrationError ? [{ path: '$', reason: run.calibrationError }] : PvData.issues(run.calibration),
    cases,
    diagnostics
  };
  if (flags.json) {
    return { stdout: JSON.stringify(payload, null, 2) + '\n', exitCode: 0 };
  }
  const out = [];
  out.push(`# ${meta.label || meta.circuitName} (${meta.experimentName})`);
  out.push(`- **Status:** ${status} | **Folder:** \`${run.path}\``);
  out.push(`- **Circuit:** \`${meta.circuit}\` | **Framework:** ${meta.frameworkVersion} (\`${meta.frameworkFingerprint || 'unrecorded'}\`)`);
  out.push(`- **Simulator:** ${simLine(run)}`);
  if (payload.calibrationIssues.length) {
    out.push('\n## Calibration issues');
    for (const item of payload.calibrationIssues) out.push(`- \`${item.path}\`: ${item.reason}`);
  }
  for (const c of cases) {
    out.push(`\n## ${c.id} (${c.status})`);
    if (c.conditions) {
      const cond = c.conditions;
      out.push(`Conditions: mode=${cond.mode}, T=${cond.temperature_c}°C, C=${PvViews.fmt((cond.capacitance_f || 0) * 1e9, 'nF')}, ` +
        `supply=${cond.supply_v}V, dwell=${PvViews.fmt(cond.dwell_s, 's')}, seed=${cond.seed}, source=${cond.source}`);
    }
    if (c.issues.length) {
      out.push('\n**Unavailable:**');
      for (const item of c.issues) out.push(`- \`${item.path}\`: ${item.reason}`);
    }
    if (c.metrics.length) {
      out.push('\n' + mdTable(['Metric', 'Value', 'Context'],
        c.metrics.map(m => [m.label, m.value, m.detail || '—'])));
    }
    for (const t of c.tables) {
      out.push(`\n### ${t.title}\n` + mdTable(t.columns, t.rows));
    }
    if (c.traces.length) {
      out.push('\n**Waveforms:** ' + c.traces.map(p => `\`${p}\``).join(', '));
    }
  }
  return { stdout: out.join('\n') + '\n', exitCode: 0 };
}

async function cmdCompare(positionals, flags) {
  if (positionals.length < 2) throw new Error('compare requires <baseline-run-dir> <candidate-run-dir>');
  const { run: baseRun } = await loadSingleRun(positionals[0]);
  const { run: candRun } = await loadSingleRun(positionals[1]);
  const baseMeta = PvData.runMeta(baseRun), candMeta = PvData.runMeta(candRun);
  const hasExplicit = flags['base-case'] !== undefined || flags['cand-case'] !== undefined || flags.case !== undefined;
  let diffs;
  if (flags['all-cases'] && !hasExplicit) {
    const pairs = PvViews.pairCases(baseRun, candRun);
    diffs = pairs.map(p => PvViews.compareRuns(baseRun, candRun, {
      baseCaseIndex: p.baseIndex,
      candCaseIndex: p.candIndex
    }));
  } else {
    const opts = {};
    if (flags['base-case'] !== undefined || flags.case !== undefined) {
      opts.baseCaseIndex = resolveCaseIndex(baseRun, flags['base-case'] ?? flags.case);
    }
    if (flags['cand-case'] !== undefined || flags.case !== undefined) {
      opts.candCaseIndex = resolveCaseIndex(candRun, flags['cand-case'] ?? flags.case);
    }
    diffs = [PvViews.compareRuns(baseRun, candRun, opts)];
  }
  const anyWarning = diffs.some(d => !d.comparability.comparable);
  const strictFail = flags.strict && anyWarning;
  if (flags.json) {
    const payload = {
      baseline: { path: baseRun.path, ...baseMeta },
      candidate: { path: candRun.path, ...candMeta },
      comparisons: diffs.map(d => ({
        baseCaseId: d.baseCaseId,
        candCaseId: d.candCaseId,
        baseStatus: d.baseStatus,
        candStatus: d.candStatus,
        comparability: d.comparability,
        metrics: d.metrics
      }))
    };
    return { stdout: JSON.stringify(payload, null, 2) + '\n', exitCode: strictFail ? 2 : 0 };
  }
  const out = [];
  out.push(`# Comparison: ${baseMeta.label || baseMeta.circuitName} → ${candMeta.label || candMeta.circuitName}`);
  for (const diff of diffs) {
    if (diffs.length > 1) out.push(`\n## ${diff.baseCaseId || 'none'} vs ${diff.candCaseId || 'none'}`);
    out.push(`- **Baseline:** \`${baseRun.path}\` (${diff.baseCaseId || 'none'}, ${diff.baseStatus})`);
    out.push(`- **Candidate:** \`${candRun.path}\` (${diff.candCaseId || 'none'}, ${diff.candStatus})`);
    if (diff.comparability.comparable) {
      out.push('- **Comparability:** MATCH (framework fingerprint, conditions, and settings match)');
    } else {
      out.push(`- **Comparability warnings (${diff.comparability.warnings.length}):**`);
      for (const w of diff.comparability.warnings) out.push(`  - ${w}`);
    }
    if (diff.metrics.length) {
      out.push('\n' + mdTable(
        ['Metric', 'Baseline', 'Candidate', 'Delta', 'Rel %', 'Context'],
        diff.metrics.map(m => [
          m.label, m.baseline, m.candidate, m.deltaFormatted, m.relText,
          [m.baseDetail, m.candDetail].filter(Boolean).join(' vs. ') || '—'
        ])
      ));
    } else {
      out.push('\nNo paired metrics found for the selected cases.');
    }
  }
  return { stdout: out.join('\n') + '\n', exitCode: strictFail ? 2 : 0 };
}

function selectTrace(run, c, spec) {
  const files = PvData.waveformFiles(run, c);
  if (!files.length) throw new Error(`No waveform files found for case ${c.id}`);
  if (spec) {
    const exact = files.find(f => f.path === spec);
    if (exact) return exact;
    const matches = files.filter(f => f.path.includes(spec));
    if (matches.length === 1) return matches[0];
    if (matches.length > 1) {
      throw new Error(`Ambiguous --trace ${JSON.stringify(spec)}; matches: ${matches.map(m => m.path).join(', ')}`);
    }
    throw new Error(`Trace ${JSON.stringify(spec)} not found; available: ${files.map(f => f.path).join(', ')}`);
  }
  const exp = PvData.runMeta(run).experiment;
  const preferred = files.find(f =>
    (exp === 'sweep' ? /(?:^|\/)trace\/waveform\.dat$/i : /(?:external_load|trace|response)\/waveform\.dat$/i).test(f.path));
  return preferred || files[0];
}

function numOpt(flags, key) {
  if (flags[key] === undefined) return undefined;
  const val = Number(flags[key]);
  if (!Number.isFinite(val)) throw new Error(`--${key} must be a finite number`);
  return val;
}

async function cmdWaveform(positionals, flags) {
  if (!positionals.length) throw new Error('waveform requires <run-dir>');
  const target = path.resolve(positionals[0]);
  if (!fs.existsSync(target)) throw new Error(`Path does not exist: ${positionals[0]}`);
  const stat = fs.statSync(target);
  let runPath = positionals[0], caseId = 'standalone', traceLabel, text, c = null;
  const directFile = stat.isFile() ? target :
    (!fs.existsSync(path.join(target, 'run.json')) && !fs.existsSync(path.join(target, 'result.json')) &&
      fs.existsSync(path.join(target, 'waveform.dat')) ? path.join(target, 'waveform.dat') : null);
  if (directFile) {
    traceLabel = path.basename(directFile);
    text = await fs.promises.readFile(directFile, 'utf8');
  } else {
    const { run } = await loadSingleRun(positionals[0]);
    c = run.cases[resolveCaseIndex(run, flags.case)];
    const traceFile = selectTrace(run, c, flags.trace);
    runPath = run.path;
    caseId = c.id;
    traceLabel = traceFile.path;
    text = await traceFile.file.text();
  }
  const parsed = PvData.parseWaveform(text);
  const opts = {
    signals: flags.signal,
    fromMs: numOpt(flags, 'from-ms'),
    toMs: numOpt(flags, 'to-ms'),
    baselineMs: numOpt(flags, 'baseline-ms'),
    pointIndex: flags.point !== undefined ? Number(flags.point) : undefined,
    maxSamples: flags.samples !== undefined ? Number(flags.samples) : undefined
  };
  if (opts.pointIndex !== undefined && !Number.isInteger(opts.pointIndex)) {
    throw new Error('--point must be an integer point_index');
  }
  if (opts.maxSamples !== undefined && (!Number.isInteger(opts.maxSamples) || opts.maxSamples < 1)) {
    throw new Error('--samples must be a positive integer');
  }
  const query = PvViews.queryWaveform(parsed, c, opts);
  const payload = { run: runPath, case: caseId, trace: traceLabel, skippedRows: parsed.skipped, ...query };
  if (flags.json) {
    return { stdout: JSON.stringify(payload, null, 2) + '\n', exitCode: 0 };
  }
  const out = [];
  out.push(`# Waveform: ${traceLabel} (${caseId})`);
  out.push(`- **Window:** ${formatAxis(query.window[0], query.xAxis)} – ${formatAxis(query.window[1], query.xAxis)} ` +
    `(${query.totalSamples} total samples${parsed.skipped ? `, ${parsed.skipped} skipped` : ''})`);
  if (query.point) {
    out.push(`- **Sweep point:** point_index ${query.point.pointIndex} (Point ${query.point.number}, ` +
      `command ${PvViews.fmt(query.point.command, 'V')})`);
  }
  const hasBaseline = query.signals.some(s => s.stats?.baseline !== undefined);
  const cols = hasBaseline
    ? ['Signal', 'Baseline', 'Min (at x)', 'Max (at x)', 'Peak Δ (at x)', 'Mean', 'End']
    : ['Signal', 'Min (at x)', 'Max (at x)', 'Mean', 'Peak-to-peak', 'End'];
  const rows = query.signals.map(s => {
    const st = s.stats;
    if (!st) return hasBaseline ? [s.label, '—', '—', '—', '—', '—', '—'] : [s.label, '—', '—', '—', '—', '—'];
    const u = s.unit;
    const minStr = `${PvViews.fmt(st.min.y, u)} @ ${formatAxis(st.min.x, query.xAxis)}`;
    const maxStr = `${PvViews.fmt(st.max.y, u)} @ ${formatAxis(st.max.x, query.xAxis)}`;
    if (hasBaseline) {
      const pkStr = st.peakAbsDelta
        ? `${PvViews.fmtSigned(st.peakAbsDelta.delta, u)} @ ${formatAxis(st.peakAbsDelta.x, query.xAxis)}`
        : '—';
      return [s.label, PvViews.fmt(st.baseline, u), minStr, maxStr, pkStr, PvViews.fmt(st.mean, u), PvViews.fmt(st.end, u)];
    }
    return [s.label, minStr, maxStr, PvViews.fmt(st.mean, u), PvViews.fmt(st.peakToPeak, u), PvViews.fmt(st.end, u)];
  });
  out.push('\n' + mdTable(cols, rows));
  if (opts.maxSamples && query.signals.length === 1 && query.signals[0].stats?.samples?.length) {
    const sig = query.signals[0];
    out.push(`\n### Samples (${sig.stats.samples.filter(Boolean).length})`);
    out.push(mdTable([query.xAxis, `${sig.label}${sig.unit ? ` (${sig.unit})` : ''}`],
      sig.stats.samples.filter(Boolean).map(([x, y]) => [formatAxis(x, query.xAxis), PvViews.fmt(y, sig.unit)])));
  }
  return { stdout: out.join('\n') + '\n', exitCode: 0 };
}

async function cmdMatrix(positionals, flags) {
  const dirs = positionals.length ? positionals : ['simulation/runs'];
  const { runs, diagnostics } = await loadRuns(dirs);
  const matched = filterRuns(runs, flags);
  const baseLoaded = flags.baseline ? await loadSingleRun(flags.baseline) : null;
  const refRun = baseLoaded ? baseLoaded.run : (flags.strict && matched.length ? matched[0] : null);

  if (!matched.length) {
    if (flags.json) {
      return { stdout: JSON.stringify({ baseline: refRun?.path || null, columns: [], rows: [], diagnostics }, null, 2) + '\n', exitCode: 0 };
    }
    return { stdout: 'No matching runs found.\n', exitCode: 0 };
  }

  const entries = [];
  for (const run of matched) {
    const meta = PvData.runMeta(run);
    const item = summarizeRunItem(run);
    if (!run.cases.length) {
      entries.push({ run, meta, item, c: null, caseIndex: null, refCaseIndex: null });
      continue;
    }
    const indices = flags['all-cases']
      ? run.cases.map((_, idx) => idx)
      : [resolveCaseIndex(run, flags.case)];
    const refPairs = refRun ? PvViews.pairCases(run, refRun) : null;
    for (const idx of indices) {
      let refCaseIndex = null;
      if (refRun && refRun.cases.length) {
        if (flags['base-case'] !== undefined) {
          refCaseIndex = resolveCaseIndex(refRun, flags['base-case']);
        } else {
          const paired = refPairs?.find(p => p.baseIndex === idx && p.candIndex !== null);
          refCaseIndex = paired ? paired.candIndex : Math.min(idx, refRun.cases.length - 1);
        }
      }
      entries.push({ run, meta, item, c: run.cases[idx], caseIndex: idx, refCaseIndex });
    }
  }

  let strictFail = false;
  const allMetricLabels = [];
  const summaryLabels = new Set();
  const seenLabels = new Set();

  const evaluated = entries.map(entry => {
    const { run, meta, item, c, caseIndex, refCaseIndex } = entry;
    const view = c?.data ? PvViews.describe(run, c) : { metrics: [] };
    const metricMap = new Map();
    for (const m of view.metrics || []) {
      if (!Number.isFinite(m.raw)) continue;
      metricMap.set(m.label, m);
      if (!seenLabels.has(m.label)) {
        seenLabels.add(m.label);
        allMetricLabels.push(m.label);
      }
      if (m.summary) summaryLabels.add(m.label);
    }
    let diff = null;
    if (refRun && c && Number.isInteger(caseIndex) && Number.isInteger(refCaseIndex)) {
      diff = PvViews.compareRuns(refRun, run, { baseCaseIndex: refCaseIndex, candCaseIndex: caseIndex });
      if (flags.strict && !diff.comparability.comparable) strictFail = true;
    } else if (flags.strict && refRun) {
      strictFail = true;
    }
    const diffMap = new Map((diff?.metrics || []).map(m => [m.label, m]));
    return {
      path: run.path,
      label: meta.label || null,
      circuit: meta.circuitName,
      experiment: meta.experiment,
      status: c ? PvData.caseStatus(c) : item.status,
      caseId: c?.id || null,
      conditions: c?.data?.conditions || null,
      comparable: diff ? diff.comparability.comparable : null,
      warnings: diff ? diff.comparability.warnings : [],
      metricMap,
      diffMap
    };
  });

  const wants = Array.isArray(flags.metric)
    ? flags.metric.map(s => String(s).trim().toLowerCase()).filter(Boolean)
    : [];
  const matchingLabels = wants.length
    ? allMetricLabels.filter(l => wants.some(w => l.toLowerCase().includes(w)))
    : allMetricLabels;
  const shownLabels = wants.length
    ? matchingLabels
    : [
        ...matchingLabels.filter(l => summaryLabels.has(l)),
        ...matchingLabels.filter(l => !summaryLabels.has(l))
      ].slice(0, 8);

  if (flags.json) {
    const payload = {
      baseline: refRun ? { path: refRun.path, ...PvData.runMeta(refRun) } : null,
      columns: matchingLabels,
      rows: evaluated.map(r => {
        const metrics = {};
        for (const label of matchingLabels) {
          const m = r.metricMap.get(label);
          const d = r.diffMap.get(label);
          if (!m && !d) continue;
          metrics[label] = {
            value: m?.value ?? null,
            raw: m?.raw ?? null,
            unit: m?.unit ?? d?.unit ?? '',
            ...(d ? { delta: d.delta, deltaFormatted: d.deltaFormatted, relText: d.relText } : {})
          };
        }
        return {
          path: r.path,
          label: r.label,
          circuit: r.circuit,
          experiment: r.experiment,
          status: r.status,
          caseId: r.caseId,
          conditions: r.conditions,
          ...(refRun ? { comparable: r.comparable, warnings: r.warnings } : {}),
          metrics
        };
      }),
      diagnostics
    };
    return { stdout: JSON.stringify(payload, null, 2) + '\n', exitCode: strictFail ? 2 : 0 };
  }

  const showCase = Boolean(flags['all-cases']) || evaluated.some(r => r.caseId && r.caseId !== 'case-001');
  const headers = [
    'Run',
    'Experiment',
    ...(showCase ? ['Case'] : []),
    'Status',
    ...(refRun ? ['Comparable'] : []),
    ...shownLabels
  ];
  const tableRows = evaluated.map(r => [
    r.label ? `${r.label} (${r.circuit})` : `${r.circuit} (${path.basename(r.path)})`,
    r.experiment,
    ...(showCase ? [r.caseId || '—'] : []),
    r.status,
    ...(refRun ? [r.comparable === true ? 'MATCH' : r.comparable === false ? `WARN (${r.warnings.length})` : '—'] : []),
    ...shownLabels.map(label => {
      const m = r.metricMap.get(label);
      const d = r.diffMap.get(label);
      if (!m) return '—';
      if (flags.baseline && d && d.delta !== null) return `${m.value} (${d.deltaFormatted})`;
      return m.value;
    })
  ]);

  const out = [`# Run matrix (${evaluated.length} row${evaluated.length === 1 ? '' : 's'})`];
  if (refRun) {
    const rm = PvData.runMeta(refRun);
    out.push(`- **Reference:** ${rm.label || rm.circuitName} (\`${refRun.path}\`)`);
  }
  if (!wants.length && matchingLabels.length > shownLabels.length) {
    out.push(`- Showing ${shownLabels.length} of ${matchingLabels.length} numeric metrics; pass \`--metric <substr>\` or \`--json\` for more.`);
  }
  out.push('', mdTable(headers, tableRows));
  return { stdout: out.join('\n') + '\n', exitCode: strictFail ? 2 : 0 };
}

function helpText() {
  return `Usage: node analysis/cli.cjs <command> [options]

Commands:
  list [dir...]                 List saved runs, status, and case counts
  inspect <run-dir>             Show metrics, issues, tables, and traces for a run
  compare <base-dir> <cand-dir> Check comparability and diff metrics across two runs
  matrix [dir...]               Build a multi-run comparison table across runs/cases
  waveform <run-dir>            Summarize/slice raw and derived signals from waveform.dat

Common options:
  --json                        Emit machine-readable JSON instead of Markdown
  --case <id|index>             Select case (default: first case, or auto-paired in compare)
  --all-cases                   Inspect every case in the run
  --filter <text>               Filter runs by label, circuit, experiment, or path
  --status <status>             Filter runs by measured | partial | unavailable
  --experiment <name>           Filter matrix runs by experiment name
  --baseline <run-dir>          Reference run for comparability/deltas in matrix
  --metric <text>               Filter matrix metric columns by substring (repeatable)
  --base-case / --cand-case     Explicit case selection in compare / matrix
  --strict                      Exit non-zero in compare/matrix when comparability differs
  --trace <path>                Select specific waveform file (exact or substring)
  --signal <name>               Select raw or derived signal (repeatable)
  --from-ms / --to-ms           Time window bounds in milliseconds
  --point <point_index>         Select a sweep point's dwell window (0-based point_index)
  --baseline-ms <ms>            Reference time for delta calculations (defaults to window start)
  --samples <n>                 Include up to n extrema-preserving points
`;
}

async function runCli(argv) {
  const [command, ...rest] = argv;
  if (!command || command === '--help' || command === '-h' || command === 'help') {
    return { stdout: helpText(), exitCode: 0 };
  }
  const { positionals, flags } = parseFlags(rest);
  if (flags.help) return { stdout: helpText(), exitCode: 0 };
  if (command === 'list') return cmdList(positionals, flags);
  if (command === 'inspect') return cmdInspect(positionals, flags);
  if (command === 'compare') return cmdCompare(positionals, flags);
  if (command === 'matrix') return cmdMatrix(positionals, flags);
  if (command === 'waveform') return cmdWaveform(positionals, flags);
  throw new Error(`Unknown command: ${command}`);
}

module.exports = { collectFiles, loadRuns, loadSingleRun, runCli };

if (require.main === module) {
  runCli(process.argv.slice(2)).then(
    ({ stdout, exitCode }) => {
      process.stdout.write(stdout);
      process.exitCode = exitCode;
    },
    err => {
      process.stderr.write(`Error: ${err.message}\n`);
      process.exitCode = 1;
    }
  );
}
