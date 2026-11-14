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

  async function loadCatalog(input) {
    const all = new Map(), diagnostics = [];
    for (const file of input || []) {
      const p = clean(file.webkitRelativePath || file.name);
      if (!p) continue;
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
  const api = { loadCatalog, issues, caseStatus, waveformFiles, parseWaveform };
  root.PvData = api;
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
})(globalThis);
