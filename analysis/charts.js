/* Offline SVG chart renderer. Load this file with a classic script tag. */
(function (root) {
  'use strict';

  const NS = 'http://www.w3.org/2000/svg';
  const COLORS = ['#176b5b', '#a74d32', '#365f9d', '#8b5b9d', '#9a6a12', '#277c8b',
                  '#427638', '#a12e63', '#4a55a1', '#76543a'];
  const MAX_DRAWN_POINTS = 1800;
  const M = { top: 28, right: 24, bottom: 62, left: 82 };

  function svgEl(name, attrs, parent) {
    const el = document.createElementNS(NS, name);
    Object.keys(attrs || {}).forEach(k => el.setAttribute(k, String(attrs[k])));
    if (parent) parent.appendChild(el);
    return el;
  }
  function text(parent, x, y, value, cls, attrs) {
    const el = svgEl('text', Object.assign({ x, y, class: cls || '' }, attrs || {}), parent);
    el.textContent = value;
    return el;
  }
  function niceStep(span, count) {
    if (!(span > 0)) return 1;
    const raw = span / count, power = Math.pow(10, Math.floor(Math.log10(raw)));
    const f = raw / power;
    return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 2.5 ? 2.5 : f <= 5 ? 5 : 10) * power;
  }
  function fmt(v, precision = 4, exponentPrecision = 2) {
    if (!Number.isFinite(v)) return '';
    const a = Math.abs(v);
    if (a !== 0 && (a >= 1e5 || a < 1e-3)) return v.toExponential(exponentPrecision).replace('e+', 'e');
    return Number(v.toPrecision(precision)).toString();
  }
  function timeFmt(v, step) {
    const decimals = Math.max(0, Math.ceil(-Math.log10(step)) + 2);
    const magnitude = Math.max(0, Math.floor(Math.log10(Math.abs(v) || 1)));
    const precision = Math.min(17, Math.max(7, magnitude + decimals + 1));
    return fmt(v, precision, precision - 1);
  }
  function reducePoints(points, max) {
    if (points.filter(Boolean).length <= max) return points;
    // Decimate each contiguous run independently so explicit missing samples stay gaps.
    const runs = [], run = [];
    points.forEach(p => { if (p) run.push(p); else if (run.length) { runs.push(run.splice(0)); } });
    if (run.length) runs.push(run);
    const budget = Math.max(4, Math.floor(max / runs.length));
    const reduced = [];
    runs.forEach((segment, si) => {
      const partReduced = reduceRun(segment, budget);
      if (si) reduced.push(null);
      reduced.push(...partReduced);
    });
    return reduced;
  }
  function reduceRun(points, max) {
    if (points.length <= max) return points;
    // Keep each bucket's first/last and y extrema in source order, preserving spikes.
    const bucket = Math.ceil(points.length / Math.max(1, Math.floor(max / 4))), out = [];
    for (let i = 0; i < points.length; i += bucket) {
      const part = points.slice(i, i + bucket);
      let lo = 0, hi = 0;
      part.forEach((p, j) => { if (p[1] < part[lo][1]) lo = j; if (p[1] > part[hi][1]) hi = j; });
      [0, lo, hi, part.length - 1].sort((a, b) => a - b).forEach(j => {
        if (!out.length || out[out.length - 1] !== part[j]) out.push(part[j]);
      });
    }
    return out;
  }

  function render(container, spec) {
    if (!container || !container.ownerDocument) throw new TypeError('render(container, spec) requires a DOM element');
    spec = spec || {};
    while (container.firstChild) container.removeChild(container.firstChild);
    container.classList.add('pv-chart');
    const W = 720, H = 375, plot = { x: M.left, y: M.top, w: W - M.left - M.right, h: H - M.top - M.bottom };
    const logX = spec.xScale === 'log';
    const series = (Array.isArray(spec.series) ? spec.series : []).map((s, i) => ({
      label: String(s.label == null ? `Series ${i + 1}` : s.label), mode: s.mode === 'points' ? 'points' : 'line',
      color: s.color || COLORS[i % COLORS.length],
      points: reducePoints((Array.isArray(s.points) ? s.points : []).map(p =>
        Array.isArray(p) && Number.isFinite(p[0]) && Number.isFinite(p[1]) && (!logX || p[0] > 0) ? p : null),
        MAX_DRAWN_POINTS)
    }));
    const all = series.flatMap(s => s.points.filter(Boolean));
    const title = String(spec.title || 'Chart');
    const desc = String(spec.description || `${spec.xLabel || 'X'} versus ${spec.yLabel || 'Y'}`);
    const heading = container.ownerDocument.createElement('h3');
    heading.textContent = title;
    container.append(heading);
    if (spec.description) {
      const note = container.ownerDocument.createElement('p');
      note.className = 'pv-chart__description';
      note.textContent = desc;
      container.append(note);
    }
    const svg = svgEl('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img', tabindex: '0', class: 'pv-chart__svg', 'aria-label': title, 'aria-describedby': 'pv-chart-desc' }, container);
    const titleEl = svgEl('title', {}, svg); titleEl.textContent = title;
    const descEl = svgEl('desc', { id: `pv-chart-desc-${Math.random().toString(36).slice(2)}` }, svg); descEl.textContent = desc;
    svg.setAttribute('aria-describedby', descEl.id);
    const style = svgEl('style', {}, svg);
    style.textContent = '.pv-chart__background{fill:#fffdf8}.pv-chart__title,.pv-chart__label,.pv-chart__legend-text,.pv-chart__tooltip-text,.pv-chart__empty{fill:#202923;font-family:system-ui,sans-serif}.pv-chart__title{font-size:16px;font-weight:650}.pv-chart__label{font-size:13px}.pv-chart__tick,.pv-chart__legend-text{fill:#34423b;font:12px system-ui,sans-serif}.pv-chart__grid{stroke:#dce3dc;stroke-width:1}.pv-chart__axes line{stroke:#4c5c53;stroke-width:1}.pv-chart__line,.pv-chart__legend-line{fill:none;stroke-width:2}.pv-chart__point{stroke:#fffdf8;stroke-width:1}.pv-chart__tooltip rect{fill:#fffdf8;stroke:#34423b}.pv-chart__tooltip-text{font-size:12px}.pv-chart__marker{fill:#fffdf8;stroke-width:2}.pv-chart__empty{font-size:15px}.pv-chart__svg{display:block;width:100%;height:auto;max-width:100%;background:#fffdf8;border-radius:12px}.pv-chart__svg:focus-visible{outline:3px solid #176b5b;outline-offset:3px}';
    svgEl('rect', { class: 'pv-chart__background', x: 0, y: 0, width: W, height: H, rx: 12 }, svg);
    if (!all.length) {
      text(svg, W / 2, H / 2, 'No data to display', 'pv-chart__empty', { 'text-anchor': 'middle' });
      return svg;
    }
    let xmin = Math.min(...all.map(p => p[0])), xmax = Math.max(...all.map(p => p[0]));
    if (Array.isArray(spec.xDomain) && spec.xDomain.length === 2 && spec.xDomain.every(Number.isFinite) && spec.xDomain[1] > spec.xDomain[0]) {
      xmin = spec.xDomain[0]; xmax = spec.xDomain[1];
    }
    let ymin = Math.min(...all.map(p => p[1])), ymax = Math.max(...all.map(p => p[1]));
    if (xmin === xmax) { xmin = logX ? xmin / 10 : xmin - 1; xmax = logX ? xmax * 10 : xmax + 1; }
    if (ymin === ymax) { const pad = Math.abs(ymin) * .05 || 1; ymin -= pad; ymax += pad; }
    else { const pad = (ymax - ymin) * .06; ymin -= pad; ymax += pad; }
    const tx = x => logX ? Math.log(x) : x;
    const lx0 = tx(xmin), lx1 = tx(xmax);
    const X = x => plot.x + (tx(x) - lx0) / (lx1 - lx0) * plot.w;
    const Y = y => plot.y + (ymax - y) / (ymax - ymin) * plot.h;
    const axis = svgEl('g', { class: 'pv-chart__axes' }, svg);
    svgEl('line', { x1: plot.x, y1: plot.y, x2: plot.x, y2: plot.y + plot.h }, axis);
    svgEl('line', { x1: plot.x, y1: plot.y + plot.h, x2: plot.x + plot.w, y2: plot.y + plot.h }, axis);
    let xticks = [], yticks = [], xStep = null;
    if (logX) {
      for (let e = Math.ceil(Math.log10(xmin)); e <= Math.floor(Math.log10(xmax)); e++) xticks.push(Math.pow(10, e));
      if (xticks.length > 8) xticks = xticks.filter((_, i) => i % Math.ceil(xticks.length / 8) === 0);
    } else {
      xStep = niceStep(xmax - xmin, 7);
      for (let v = Math.ceil(xmin / xStep) * xStep, n = 0; v <= xmax + xStep * 1e-8 && n < 100; n++) {
        xticks.push(v); const next = v + xStep; if (!(next > v)) break; v = next;
      }
    }
    const ystep = niceStep(ymax - ymin, 6);
    for (let v = Math.ceil(ymin / ystep) * ystep, n = 0; v <= ymax + ystep * 1e-8 && n < 100; n++) {
      yticks.push(v); const next = v + ystep; if (!(next > v)) break; v = next;
    }
    xticks.forEach(v => { const x = X(v); svgEl('line', { x1: x, y1: plot.y, x2: x, y2: plot.y + plot.h, class: 'pv-chart__grid' }, svg); text(svg, x, plot.y + plot.h + 20, spec.xDomain && /^Time \(/.test(spec.xLabel || '') ? timeFmt(v, xStep) : fmt(v), 'pv-chart__tick', { 'text-anchor': 'middle' }); });
    yticks.forEach(v => { const y = Y(v); svgEl('line', { x1: plot.x, y1: y, x2: plot.x + plot.w, y2: y, class: 'pv-chart__grid' }, svg); text(svg, plot.x - 10, y + 4, fmt(v), 'pv-chart__tick', { 'text-anchor': 'end' }); });
    text(svg, plot.x + plot.w / 2, H - 12, String(spec.xLabel || 'X'), 'pv-chart__label', { 'text-anchor': 'middle' });
    text(svg, 20, plot.y + plot.h / 2, String(spec.yLabel || 'Y'), 'pv-chart__label', { 'text-anchor': 'middle', transform: `rotate(-90 20 ${plot.y + plot.h / 2})` });
    const drawn = [];
    series.forEach(s => {
      if (!s.points.length) return;
      drawn.push(...s.points.filter(Boolean).map(p => ({ p, label: s.label, color: s.color })));
      if (s.mode === 'points') {
        const step = Math.max(1, Math.ceil(s.points.length / 700));
        s.points.forEach((p, i) => { if (p && i % step === 0) svgEl('circle', { cx: X(p[0]), cy: Y(p[1]), r: 2.5, fill: s.color, class: 'pv-chart__point' }, svg); });
      } else {
        let path = '', started = false;
        s.points.forEach(p => { if (!p || !Number.isFinite(X(p[0])) || !Number.isFinite(Y(p[1]))) { started = false; return; } path += `${started ? 'L' : 'M'}${X(p[0]).toFixed(2)},${Y(p[1]).toFixed(2)} `; started = true; });
        svgEl('path', { d: path, stroke: s.color, class: 'pv-chart__line' }, svg);
      }
    });
    const legend = container.ownerDocument.createElement('ul');
    legend.className = 'pv-chart__legend';
    for (const s of series.filter(s => s.points.some(Boolean))) {
      const item = container.ownerDocument.createElement('li');
      const dot = container.ownerDocument.createElement('span');
      dot.style.backgroundColor = s.color;
      item.append(dot, s.label);
      legend.append(item);
    }
    container.append(legend);

    // A single live tooltip avoids thousands of interactive SVG nodes.
    const tip = svgEl('g', { class: 'pv-chart__tooltip', visibility: 'hidden', 'pointer-events': 'none' }, svg);
    svgEl('rect', { x: 0, y: 0, width: 220, height: 54, rx: 5 }, tip);
    const tipText1 = text(tip, 9, 19, '', 'pv-chart__tooltip-text');
    const tipText2 = text(tip, 9, 39, '', 'pv-chart__tooltip-text');
    const marker = svgEl('circle', { r: 5, class: 'pv-chart__marker', visibility: 'hidden' }, svg);
    function svgPoint(ev) {
      const matrix = svg.getScreenCTM();
      if (!matrix) return null;
      const point = svg.createSVGPoint();
      point.x = ev.clientX;
      point.y = ev.clientY;
      return point.matrixTransform(matrix.inverse());
    }
    if (typeof spec.onXSelection === 'function' && !logX) {
      const drag = svgEl('rect', { x: plot.x, y: plot.y, width: plot.w, height: plot.h, fill: 'transparent', class: 'pv-chart__drag' }, svg);
      let start = null;
      let shade = null;
      let activePointer = null;
      const xAt = ev => {
        const point = svgPoint(ev);
        return point ? Math.max(plot.x, Math.min(plot.x + plot.w, point.x)) : null;
      };
      drag.addEventListener('pointerdown', ev => {
        if (activePointer !== null || ev.button !== 0) return;
        start = xAt(ev); if (start === null) return;
        activePointer = ev.pointerId; svg.setAttribute('data-brushing', 'true');
        show(null);
        drag.setPointerCapture(ev.pointerId);
        shade = svgEl('rect', { x: start, y: plot.y, width: 0, height: plot.h, class: 'pv-chart__selection', 'pointer-events': 'none' }, svg);
      });
      drag.addEventListener('pointermove', ev => {
        if (start === null || !shade || ev.pointerId !== activePointer) return;
        const x = xAt(ev); if (x !== null) { shade.setAttribute('x', Math.min(start, x)); shade.setAttribute('width', Math.abs(start - x)); }
      });
      const finish = ev => {
        if (start === null || ev.pointerId !== activePointer) return;
        const x = xAt(ev), from = start; start = null;
        activePointer = null; svg.removeAttribute('data-brushing');
        if (shade) { shade.remove(); shade = null; }
        if (x !== null && Math.abs(x - from) >= 5) {
          const a = xmin + (Math.min(from, x) - plot.x) / plot.w * (xmax - xmin);
          const b = xmin + (Math.max(from, x) - plot.x) / plot.w * (xmax - xmin);
          spec.onXSelection(a, b);
        }
      };
      drag.addEventListener('pointerup', finish);
      const cancel = ev => { if (activePointer !== null && ev.pointerId !== activePointer) return; start = null; activePointer = null; svg.removeAttribute('data-brushing'); if (shade) shade.remove(); shade = null; };
      drag.addEventListener('pointercancel', cancel);
      drag.addEventListener('lostpointercapture', cancel);
    }
    function show(item) {
      if (!item) { tip.setAttribute('visibility', 'hidden'); marker.setAttribute('visibility', 'hidden'); return; }
      const p = item.p, px = X(p[0]), py = Y(p[1]);
      marker.setAttribute('cx', px); marker.setAttribute('cy', py); marker.setAttribute('stroke', item.color); marker.setAttribute('visibility', 'visible');
      tipText1.textContent = item.label;
      const timeStep = spec.xDomain && spec.xDomain.length === 2 ? (spec.xDomain[1] - spec.xDomain[0]) / 7 : null;
      tipText2.textContent = `${spec.xLabel || 'X'}: ${timeStep && /^Time \(/.test(spec.xLabel || '') ? timeFmt(p[0], timeStep) : fmt(p[0])}   ${spec.yLabel || 'Y'}: ${fmt(p[1])}`;
      const bx = Math.min(W - 230, Math.max(4, px + 12)), by = py > plot.y + 64 ? py - 62 : py + 12;
      tip.setAttribute('transform', `translate(${bx} ${by})`); tip.setAttribute('visibility', 'visible');
    }
    function nearest(x, y) {
      let best = null, dist = Infinity;
      drawn.forEach(item => { const dx = X(item.p[0]) - x, dy = Y(item.p[1]) - y, dd = dx * dx + dy * dy; if (dd < dist) { dist = dd; best = item; } });
      return dist < 100 * 100 ? best : null;
    }
    svg.addEventListener('pointermove', ev => {
      const point = svgPoint(ev);
      if (!point) return;
      if (svg.hasAttribute('data-brushing')) { show(null); return; }
      show(nearest(point.x, point.y));
    });
    svg.addEventListener('pointerleave', () => show(null));
    let focusIndex = -1;
    svg.addEventListener('keydown', ev => {
      if (ev.key !== 'ArrowRight' && ev.key !== 'ArrowLeft') return;
      ev.preventDefault(); focusIndex = (focusIndex + (ev.key === 'ArrowRight' ? 1 : -1) + drawn.length) % drawn.length; show(drawn[focusIndex]);
    });
    svg.addEventListener('blur', () => show(null));
    return svg;
  }

  root.PvCharts = { render };
})(globalThis);
