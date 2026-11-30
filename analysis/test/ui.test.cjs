const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

function makeDom() {
  const byId = new Map();
  class MockNode {
    constructor(tag = '#text', ns = null) {
      this.tagName = tag;
      this.namespaceURI = ns;
      this.children = [];
      this.attrs = {};
      this.style = {};
      this.listeners = {};
      this.textContent = '';
      this.value = '';
      this.checked = false;
      this.disabled = false;
      this.hidden = false;
      this.isConnected = true;
      this.ownerDocument = doc;
      const classes = new Set();
      this._classes = classes;
      this.classList = {
        add: (...names) => names.forEach(n => classes.add(n)),
        toggle: (name, force) => (force === undefined ? !classes.has(name) : force) ? classes.add(name) : classes.delete(name),
        contains: name => classes.has(name)
      };
    }
    set className(v) { this._classes.clear(); String(v || '').split(/\s+/).filter(Boolean).forEach(n => this._classes.add(n)); }
    get className() { return [...this._classes].join(' '); }
    set id(v) { this._id = v; if (v) byId.set(v, this); }
    get id() { return this._id || ''; }
    get firstChild() { return this.children[0] || null; }
    append(...items) {
      for (const item of items) {
        const node = typeof item === 'string' ? doc.createTextNode(item) : item;
        this.children.push(node);
      }
    }
    appendChild(node) { this.children.push(node); return node; }
    removeChild(node) { this.children = this.children.filter(c => c !== node); return node; }
    replaceChildren(...items) { this.children = []; this.append(...items); }
    remove() {}
    setAttribute(k, v) { this.attrs[k] = String(v); }
    removeAttribute(k) { delete this.attrs[k]; }
    hasAttribute(k) { return Object.prototype.hasOwnProperty.call(this.attrs, k); }
    addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); }
    async dispatch(type, event = {}) {
      for (const fn of this.listeners[type] || []) await fn({ preventDefault() {}, ...event });
    }
    focus() {}
    getScreenCTM() { return null; }
    createSVGPoint() { return { x: 0, y: 0, matrixTransform: () => ({ x: 0, y: 0 }) }; }
  }
  const doc = {
    getElementById: id => byId.get(id) || null,
    createElement: tag => new MockNode(tag),
    createElementNS: (ns, tag) => new MockNode(tag, ns),
    createTextNode: text => { const n = new MockNode('#text'); n.textContent = String(text); return n; }
  };
  for (const [id, tag] of [
    ['main', 'main'], ['folder', 'input'], ['run-filter', 'input'], ['run-list', 'nav'],
    ['source-name', 'p'], ['run-count', 'span'], ['announcement', 'div'], ['brand', 'a'],
    ['open-folder', 'button'], ['overview-nav', 'button'], ['run-nav', 'button'], ['compare-nav', 'button']
  ]) {
    const el = new MockNode(tag);
    el.id = id;
  }
  return { doc, byId, MockNode };
}

function walkText(node) {
  if (!node) return '';
  return (node.textContent || '') + ' ' + (node.children || []).map(walkText).join(' ');
}

function findNodes(node, pred, acc = []) {
  if (!node) return acc;
  if (pred(node)) acc.push(node);
  for (const child of node.children || []) findNodes(child, pred, acc);
  return acc;
}

test('workbench UI enables universal time-domain zoom and renders Compare runs view', async () => {
  const { doc, byId, MockNode } = makeDom();
  const sandbox = {
    console,
    Math, Number, String, Array, Object, Map, Set, WeakMap, Date, RegExp, Error, TypeError, JSON, Promise,
    document: doc,
    Node: MockNode,
    window: { scrollTo() {} }
  };
  sandbox.globalThis = sandbox;
  vm.createContext(sandbox);
  for (const file of ['data.js', 'views.js', 'charts.js', 'app.js']) {
    vm.runInContext(fs.readFileSync(path.join(__dirname, '..', file), 'utf8'), sandbox, { filename: file });
  }

  const mkFile = (rel, content, mtime) => ({
    name: path.basename(rel),
    webkitRelativePath: rel,
    lastModified: mtime,
    text: async () => content
  });
  const wf = 'time command_v terminal_v readout_v\n0 0.6 0.6 0.6\n0.02 0.6 0.6 0.6\n0.025 0.5 0.5 0.5\n';
  const mkRun = (name, label, peakErr, mtime) => [
    mkFile(`runs/${name}/run.json`, JSON.stringify({
      label, circuit: 'simulation/circuits/perovskite.json', cell: 'perovskite',
      experiment: 'step', framework_version: '1.2.0', framework_fingerprint: 'fp-1',
      cases: ['case-001/result.json']
    }), mtime),
    mkFile(`runs/${name}/case-001/result.json`, JSON.stringify({
      experiment: 'step',
      conditions: { temperature_c: 27, capacitance_f: 1e-6, seed: 0 },
      transient: {
        window_s: [0.02, 0.04], late_window_s: [0.035, 0.04],
        signals: { tracking_error_v: { max_abs: peakErr, late_mean: 0, late_peak_to_peak: 0 } },
        delay_errors: { 0.001: { tracking_error_v: { signed_at_delay: peakErr, max_abs: peakErr, max_deviation_from_late_mean: peakErr } } }
      }
    }), mtime),
    mkFile(`runs/${name}/case-001/trace/waveform.dat`, wf, mtime)
  ];

  const folder = byId.get('folder');
  folder.files = [...mkRun('base', 'Baseline step', 0.01, 100), ...mkRun('cand', 'Damped step', 0.002, 200)];
  await folder.dispatch('change');

  assert.equal(byId.get('compare-nav').disabled, false);
  const runEntries = findNodes(byId.get('run-list'), n => n.classList.contains('run-entry'));
  assert.equal(runEntries.length, 2);

  await runEntries[0].dispatch('click');
  await byId.get('detail-waveforms').dispatch('click');
  await new Promise(resolve => setTimeout(resolve, 10));

  const zoomForm = findNodes(byId.get('main'), n => n.classList.contains('waveform-zoom'))[0];
  assert.equal(zoomForm.hidden, false);
  const pointsWrap = findNodes(byId.get('main'), n => n.classList.contains('waveform-points'))[0];
  assert.equal(pointsWrap.hidden, true);
  assert.equal(byId.get('waveform-zoom-start').value, '0');
  assert.equal(byId.get('waveform-zoom-end').value, '25');

  await byId.get('compare-nav').dispatch('click');
  const mainText = walkText(byId.get('main'));
  assert.match(mainText, /Compare baseline and candidate/);
  assert.match(mainText, /Comparable runs/);
  assert.match(mainText, /Metric comparison/);
  assert.match(mainText, /-80\.00%/);
  const svgs = findNodes(byId.get('main'), n => n.tagName === 'svg');
  assert.ok(svgs.length >= 1);
});
