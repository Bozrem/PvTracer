/* Local, lazy reader for saved characterization artifacts. */
(function (root) {
  'use strict';
  const clean = p => String(p || '').replace(/\\/g, '/').split('/').reduce((a, s) => {
    if (!s || s === '.') return a;
    if (s === '..') { if (a.length) a.pop(); } else a.push(s);
    return a;
  }, []).join('/');
  const dir = p => p.includes('/') ? p.slice(0, p.lastIndexOf('/')) : '';
  const base = p => p.slice(p.lastIndexOf('/') + 1);
  const within = (p, d) => !d || p.startsWith(d + '/');
  function owner(path, roots) {
    let p = dir(path);
    while (true) {
      if (roots.has(p)) return p;
      if (!p) return undefined;
      p = dir(p);
    }
  }

  const SKIP_SEGMENTS = new Set(['dependencies', '__pycache__', '.git', 'node_modules']);
  const SKIP_FILES = new Set(['run.cir', 'stdout.log', 'stderr.log']);

  async function loadCatalog(input) {
    const all = new Map(), diagnostics = [];
    for (const file of input || []) {
      const p = clean(file.webkitRelativePath || file.name);
      if (!p) continue;
      const parts = p.split('/');
      if (parts.slice(0, -1).some(seg => SKIP_SEGMENTS.has(seg)) || SKIP_FILES.has(parts[parts.length - 1])) continue;
      if (all.has(p)) { diagnostics.push(`Duplicate file: ${p}`); continue; }
      all.set(p, file);
    }
    const roots = new Map([...all.keys()].filter(p => base(p) === 'run.json').map(p => [dir(p), new Map()]));
    // Result-only selections remain inspectable, even when their manifest is absent.
    for (const p of all.keys()) {
      if (base(p) !== 'result.json' || owner(p, roots) !== undefined) continue;
      const parent = dir(p), candidate = /^case[-_]/i.test(base(parent)) ? dir(parent) : parent;
      roots.set(candidate, new Map());
    }
    for (const [p, f] of all) {
      const path = owner(p, roots);
      if (path !== undefined) roots.get(path).set(path ? p.slice(path.length + 1) : p, f);
    }
    const runs = [];
    for (const [path, files] of roots) {
      let manifest = null, calibration = null, calibrationError = null;
      const read = async (p, kind) => {
        const f = files.get(p);
        if (!f) { diagnostics.push(`${path || '.'}/${p}: missing ${kind}`); return null; }
        try { const value = JSON.parse(await f.text()); if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error('expected an object'); return value; }
        catch (e) { diagnostics.push(`${path || '.'}/${p}: ${e.message}`); return null; }
      };
      if (files.has('run.json')) manifest = await read('run.json', 'manifest');
      else diagnostics.push(`${path || '.'}/run.json: missing manifest`);
      const calibrationPath = typeof manifest?.calibration === 'string' ? clean(manifest.calibration) :
        files.has('calibration.json') ? 'calibration.json' : null;
      if (calibrationPath !== null) {
        calibration = await read(calibrationPath, 'calibration');
        if (calibration === null) calibrationError = `Could not read ${calibrationPath || 'the calibration file'}.`;
      }
      const paths = new Set(manifest && Array.isArray(manifest.cases) ?
        manifest.cases.map(c => typeof c === 'string' ? c : c && (c.path || c.result))
          .filter(p => typeof p === 'string' && p).map(clean) : []);
      for (const p of files.keys()) if (base(p) === 'result.json') paths.add(p);
      const cases = [];
      for (const p of paths) {
        let data = null, error = null;
        if (!files.has(p)) error = `Missing result: ${p}`;
        else try { data = JSON.parse(await files.get(p).text()); if (!data || typeof data !== 'object' || Array.isArray(data)) throw new Error('expected an object'); }
        catch (e) { error = `Invalid result ${p}: ${e.message}`; }
        if (error) diagnostics.push(`${path || '.'}/${error}`);
        cases.push({ id: dir(p) || base(p), path: p, data, error });
      }
      const modified = Number(files.get('run.json')?.lastModified) ||
        [...files.values()].reduce((last, f) => Math.max(last, Number(f.lastModified) || 0), 0);
      runs.push({ id: path || '.', path, manifest, calibration, calibrationError, cases, modified, files });
    }
    return { runs, diagnostics };
  }

  function issues(value) {
    const result = [], seen = new Set();
    function walk(v, path) {
      if (!v || typeof v !== 'object' || seen.has(v)) return;
      seen.add(v);
      if (Object.prototype.hasOwnProperty.call(v, 'unavailable') && v.unavailable) {
        const u = v.unavailable;
        if (typeof u === 'string' || typeof u === 'number' || u === true) result.push({ path: path || '$', reason: String(u) });
        else if (u && typeof u === 'object') {
          for (const [k, reason] of Object.entries(u)) result.push({ path: path ? `${path}.${k}` : k, reason: typeof reason === 'string' ? reason : JSON.stringify(reason) });
        }
      }
      for (const [k, child] of Object.entries(v)) if (k !== 'unavailable') walk(child, path ? `${path}.${k}` : k);
    }
    walk(value, ''); return result;
  }
  const finite = Number.isFinite;
  const points = list => Array.isArray(list) && list.some(p => p && !p.unavailable &&
    (finite(p.terminal_v) || finite(p.terminal_i) || finite(p.readout_v) || finite(p.readout_i)));
  const signals = summary => Object.values(summary?.signals || {}).some(s =>
    s && Object.values(s).some(finite));
  function containsNumber(value) {
    if (finite(value)) return true;
    if (!value || typeof value !== 'object' || value.unavailable) return false;
    return Object.entries(value).some(([key, child]) => !/^(.*conditions|point_index|scope)$/.test(key) &&
      !key.startsWith('requested_') && containsNumber(child));
  }
  function hasMeasurements(d) {
    const loads = Array.isArray(d.loads) ? d.loads : [];
    if (loads.some(l => l && (points(l.points) || points(l.calibrated?.points) || points(l.command_calibrated?.points)))) return true;
    if (points(d.points) || signals(d.transient) || signals(d.application) || signals(d.release) ||
        (Array.isArray(d.loop?.gain_re) && d.loop.gain_re.some(finite)) || finite(d.peak_magnitude)) return true;
    if ([d.aggressor, d.external_load].some(s => signals(s?.application) || signals(s?.release))) return true;
    if (['range','readout','compliance','step','sweep','coupling','load-step','loop','response'].includes(d.experiment)) return false;
    return containsNumber(d);
  }
  function caseStatus(c) {
    if (!c || c.error || !c.data || c.data.unavailable) return 'unavailable';
    if (!hasMeasurements(c.data)) return 'unavailable';
    return issues(c.data).length ? 'partial' : 'measured';
  }
  function waveformFiles(run, c) {
    if (!run || !run.files) return [];
    const folder = dir(c && c.path || '');
    return [...run.files].filter(([p]) => within(p, folder) && /(?:waveform|trace|loop).*\.(?:dat|txt)$/i.test(base(p)))
      .map(([path, file]) => ({ path, label: path, file })).sort((a, b) => a.path.localeCompare(b.path));
  }
  function parseWaveform(text) {
    const lines = String(text || '').trim().split(/\r?\n/);
    if (!lines[0]) return { headers: [], columns: [], skipped: 0 };
    const headers = lines[0].trim().split(/[\s,]+/);
    if (new Set(headers).size !== headers.length) throw new Error('Waveform has duplicate column names.');
    const columns = headers.map(() => []);
    let skipped = 0, last = -Infinity;
    for (let i = 1; i < lines.length; i++) {
      if (!lines[i].trim()) continue;
      const parts = lines[i].trim().split(/[\s,]+/);
      const x = Number(parts[0]);
      if (parts.length !== headers.length || !finite(x) || x <= last) { skipped++; continue; }
      last = x;
      columns[0].push(x);
      for (let j = 1; j < parts.length; j++) {
        const value = Number(parts[j]);
        columns[j].push(finite(value) ? value : null);
      }
    }
    return { headers, columns, skipped };
  }
  const EXPERIMENT_NAMES = {
    range: 'Range', readout: 'Readout', compliance: 'Compliance', step: 'Step',
    sweep: 'Sweep', coupling: 'Coupling', 'load-step': 'Load step',
    loop: 'Loop gain', response: 'Response'
  };
  const basename = p => String(p || '').replace(/\\/g, '/').split('/').pop();
  const nice = value => String(value ?? '').replaceAll('_', ' ');
  const title = value => nice(value).replace(/^\w/, c => c.toUpperCase());

  function runCounts(run) {
    return (run?.cases || []).reduce((out, c) => {
      out[caseStatus(c)]++;
      return out;
    }, { measured: 0, partial: 0, unavailable: 0 });
  }
  function runStatus(run) {
    const n = runCounts(run);
    if (!n.measured && !n.partial) return 'unavailable';
    return n.unavailable || n.partial || run?.calibrationError || issues(run?.calibration).length
      ? 'partial' : 'measured';
  }
  function runMeta(run) {
    const exp = run?.manifest?.experiment ||
      (run?.cases || []).find(c => c.data?.experiment)?.data.experiment || 'unknown';
    const circuit = run?.manifest?.circuit ||
      (run?.cases || []).find(c => c.data?.netlist)?.data.netlist || run?.id || '';
    const label = typeof run?.manifest?.label === 'string' ? run.manifest.label.trim() : '';
    return {
      experiment: exp,
      experimentName: EXPERIMENT_NAMES[exp] || title(exp),
      circuit,
      circuitName: title(basename(circuit).replace(/\.(json|cir)$/i, '').replace(/-/g, ' ')),
      label,
      runName: basename(run?.path) || 'Selected run',
      frameworkVersion: run?.manifest?.framework_version || 'Legacy / unversioned',
      frameworkFingerprint: run?.manifest?.framework_fingerprint || null,
      descriptorSha256: run?.manifest?.descriptor?.sha256 || null
    };
  }

  function timeBound(values, target, upper = false) {
    let lo = 0, hi = values.length;
    while (lo < hi) {
      const mid = lo + Math.floor((hi - lo) / 2);
      const value = values[mid];
      if (value < target || (upper && value === target)) lo = mid + 1;
      else hi = mid;
    }
    return lo;
  }

  function _reduceRun(points, max) {
    if (points.length <= max) return points;
    const bucket = Math.ceil(points.length / Math.max(1, Math.floor(max / 4))), out = [];
    for (let i = 0; i < points.length; i += bucket) {
      const part = points.slice(i, i + bucket);
      let lo = 0, hi = 0;
      for (let j = 0; j < part.length; j++) {
        if (part[j][1] < part[lo][1]) lo = j;
        if (part[j][1] > part[hi][1]) hi = j;
      }
      for (const j of [0, lo, hi, part.length - 1].sort((a, b) => a - b)) {
        if (!out.length || out[out.length - 1] !== part[j]) out.push(part[j]);
      }
    }
    return out;
  }

  function reducePoints(points, max) {
    if (!Array.isArray(points) || points.filter(Boolean).length <= max) return points;
    const runs = [], run = [];
    for (const p of points) {
      if (p) run.push(p);
      else if (run.length) runs.push(run.splice(0));
    }
    if (run.length) runs.push(run);
    const budget = Math.max(4, Math.floor(max / runs.length));
    const reduced = [];
    runs.forEach((segment, si) => {
      if (si) reduced.push(null);
      reduced.push(..._reduceRun(segment, budget));
    });
    return reduced;
  }

  function sweepPointBounds(trace, caseRecord) {
    const times = trace?.columns?.[0];
    if (trace?.headers?.[0] !== 'time' || !Array.isArray(times) || times.length < 2) return [];
    const data = caseRecord?.data || {};
    const updates = data.point_updates_s;
    const savedPoints = data.points;
    if (!Array.isArray(updates) || !updates.length ||
        !updates.every(finite) || !updates.every((t, i) => !i || t > updates[i - 1])) {
      return [];
    }
    const traceStart = times[0], traceEnd = times[times.length - 1];
    const hasPointIndex = Array.isArray(savedPoints) && savedPoints.some(p => Number.isInteger(p?.point_index));
    const candidates = updates.map((t, index) => ({ time: t, index }))
      .filter(item => item.time >= traceStart && item.time <= traceEnd);
    const bounds = [];
    for (let i = 0; i < candidates.length; i++) {
      const start = candidates[i].time;
      const end = candidates[i + 1]?.time ?? traceEnd;
      if (!(end > start)) continue;
      if (timeBound(times, start) >= timeBound(times, end, true)) continue;
      const pointIndex = candidates[i].index;
      const point = Array.isArray(savedPoints)
        ? (hasPointIndex ? savedPoints.find(p => p?.point_index === pointIndex) : savedPoints[pointIndex])
        : null;
      bounds.push({
        pointIndex,
        number: pointIndex + 1,
        start,
        end,
        command: point?.command_v
      });
    }
    return bounds;
  }

  function interpolateAt(xs, ys, at) {
    if (!Array.isArray(xs) || !Array.isArray(ys) || xs.length !== ys.length || !xs.length || !finite(at)) return null;
    if (at < xs[0] || at > xs[xs.length - 1]) return null;
    const hi = timeBound(xs, at);
    if (hi < xs.length && xs[hi] === at) return finite(ys[hi]) ? ys[hi] : null;
    const lo = hi - 1;
    if (lo < 0 || !finite(ys[lo]) || !finite(ys[hi])) return null;
    const span = xs[hi] - xs[lo];
    if (!(span > 0)) return null;
    return ys[lo] + ((at - xs[lo]) / span) * (ys[hi] - ys[lo]);
  }

  function summarizeSeries(xs, ys, options = {}) {
    if (!Array.isArray(xs) || !Array.isArray(ys) || xs.length !== ys.length || !xs.length) return null;
    const startIdx = finite(options.from) ? timeBound(xs, options.from) : 0;
    const endIdx = finite(options.to) ? timeBound(xs, options.to, true) : xs.length;
    if (startIdx >= endIdx) return null;
    const pairs = [];
    let min = null, max = null, area = 0, span = 0, sum = 0, finiteCount = 0;
    let prevX = null, prevY = null;
    for (let i = startIdx; i < endIdx; i++) {
      const x = xs[i], y = ys[i];
      if (!finite(x) || !finite(y)) {
        pairs.push(null);
        prevX = prevY = null;
        continue;
      }
      pairs.push([x, y]);
      finiteCount++;
      sum += y;
      if (!min || y < min.y) min = { x, y };
      if (!max || y > max.y) max = { x, y };
      if (prevX !== null && x > prevX) {
        const dt = x - prevX;
        area += dt * (prevY + y) / 2;
        span += dt;
      }
      prevX = x;
      prevY = y;
    }
    if (!finiteCount) return null;
    const first = pairs.find(Boolean);
    let last = null;
    for (let i = pairs.length - 1; i >= 0; i--) { if (pairs[i]) { last = pairs[i]; break; } }
    const out = {
      count: endIdx - startIdx,
      finiteCount,
      startX: xs[startIdx],
      endX: xs[endIdx - 1],
      start: first[1],
      end: last[1],
      min,
      max,
      peakAbs: Math.abs(min.y) >= Math.abs(max.y) ? { x: min.x, y: min.y, abs: Math.abs(min.y) }
        : { x: max.x, y: max.y, abs: Math.abs(max.y) },
      peakToPeak: max.y - min.y,
      mean: span > 0 ? area / span : sum / finiteCount
    };
    if (finite(options.baselineAt)) {
      const baseline = interpolateAt(xs, ys, options.baselineAt);
      if (baseline !== null) {
        const minD = min.y - baseline, maxD = max.y - baseline;
        const peakD = Math.abs(minD) >= Math.abs(maxD)
          ? { x: min.x, y: min.y, delta: minD, absDelta: Math.abs(minD) }
          : { x: max.x, y: max.y, delta: maxD, absDelta: Math.abs(maxD) };
        out.baselineAt = options.baselineAt;
        out.baseline = baseline;
        out.minDelta = { x: min.x, y: min.y, delta: minD };
        out.maxDelta = { x: max.x, y: max.y, delta: maxD };
        out.peakAbsDelta = peakD;
        out.endDelta = last[1] - baseline;
      }
    }
    if (options.maxSamples > 0) out.samples = reducePoints(pairs, options.maxSamples);
    return out;
  }

  const api = {
    EXPERIMENT_NAMES, loadCatalog, issues, caseStatus, waveformFiles, parseWaveform,
    runCounts, runStatus, runMeta, timeBound, reducePoints, sweepPointBounds,
    interpolateAt, summarizeSeries
  };
  root.PvData = api;
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
})(globalThis);
