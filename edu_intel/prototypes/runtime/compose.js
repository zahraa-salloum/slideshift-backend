/* SlideShift visual composition runtime, prototype v0.1.
 *
 * Renders a "VisualComposition" spec (see edu_intel/scene_spec.md) as an animated SVG.
 * The spec names entities, relations, layouts, a quantitative model and narration-cued operations.
 * This file decides every position, size and colour: a spec never carries coordinates on the stage or
 * colours, only data coordinates (a vector's components, a plot's values) and semantic roles.
 *
 * Deterministic: the picture at time t depends only on (spec, t, level), so scrubbing and
 * screenshots (?t=12) give the same frame as playback.
 */
(function () {
  'use strict';
  const SW = 1600, SH = 900, NS = 'http://www.w3.org/2000/svg';
  const TITLE_H = 104, CAPTION_Y = 772;
  const CONTENT = { x: 50, y: 118, w: 1500, h: 640 };

  // ------------------------------------------------------------------ theme (code owns colour)
  const THEMES = {
    board: { bg: '#14202b', panel: '#1b2a37', ink: '#eef3f7', faint: '#5d7385', muted: '#8aa0b2',
      brand: ['#f2a65a', '#5ec2d6', '#e86f8a', '#9bd37b'] },
    paper: { bg: '#fbfaf7', panel: '#f0eee8', ink: '#1f2a33', faint: '#b9c0c6', muted: '#66727c',
      brand: ['#c8102e', '#1f5aa6', '#d98e04', '#2e8b57'] },
  };
  let TH = THEMES.board;
  function roleColor(role) {
    const b = TH.brand;
    switch (role) {
      case 'a': case 'primary': return b[0];
      case 'b': case 'secondary': return b[1];
      case 'c': case 'negative': return b[2];
      case 'd': case 'positive': return b[3];
      case 'highlight': return b[0];
      case 'muted': return TH.muted;
      case 'faint': return TH.faint;
      case 'ink': case 'neutral': case undefined: case null: return TH.ink;
      default: return TH.ink;
    }
  }

  // ------------------------------------------------------------------ svg helpers
  function mk(tag, attrs, parent) {
    const el = document.createElementNS(NS, tag);
    for (const k in attrs || {}) if (attrs[k] !== undefined && attrs[k] !== null) el.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(el);
    return el;
  }
  const clamp = (v, a = 0, b = 1) => Math.max(a, Math.min(b, v));
  const ease = (p) => (p <= 0 ? 0 : p >= 1 ? 1 : p * p * (3 - 2 * p));
  const lerp = (a, b, p) => a + (b - a) * p;
  function textWidth(s, size) { return String(s).length * size * 0.54; }

  // Writes "V_s", "e^{-t/RC}", "x_{1}" as tspans with sub and superscripts.
  function richText(parent, str, attrs) {
    const t = mk('text', attrs, parent);
    const s = String(str);
    let i = 0, buf = '';
    const flush = () => { if (buf) { mk('tspan', {}, t).textContent = buf; buf = ''; } };
    while (i < s.length) {
      const c = s[i];
      if ((c === '_' || c === '^') && i + 1 < s.length) {
        flush();
        let part;
        if (s[i + 1] === '{') { const j = s.indexOf('}', i + 2); part = s.slice(i + 2, j < 0 ? s.length : j); i = j < 0 ? s.length : j + 1; }
        else { part = s[i + 1]; i += 2; }
        const span = mk('tspan', { 'baseline-shift': c === '_' ? 'sub' : 'super', 'font-size': '68%' }, t);
        span.textContent = part;
        mk('tspan', { 'baseline-shift': '0', 'font-size': '100%' }, t).textContent = '​';
        continue;
      }
      buf += c; i++;
    }
    flush();
    return t;
  }

  // Replace a text element's content, keeping sub and superscripts.
  function setRich(t, str) {
    const tmp = richText(t.parentNode, str, {});
    while (t.firstChild) t.removeChild(t.firstChild);
    while (tmp.firstChild) t.appendChild(tmp.firstChild);
    tmp.remove();
  }

  // ------------------------------------------------------------------ safe expressions
  const FUNCS = { exp: Math.exp, ln: Math.log, log: Math.log10, sqrt: Math.sqrt, sin: Math.sin, cos: Math.cos,
    tan: Math.tan, abs: Math.abs, min: Math.min, max: Math.max, pow: Math.pow, atan2: Math.atan2, floor: Math.floor,
    comb: (n, k) => { if (k < 0 || k > n) return 0; let r = 1; for (let i = 1; i <= k; i++) r = r * (n - k + i) / i; return r; },
    fact: (n) => { let r = 1; for (let i = 2; i <= n; i++) r *= i; return r; } };
  const CONSTS = { pi: Math.PI, e: Math.E };
  const compiled = new Map();
  function compile(expr) {
    if (compiled.has(expr)) return compiled.get(expr);
    if (!/^[\w\s.+\-*/^(),]*$/.test(expr)) throw Error('Unsafe expression: ' + expr);
    const body = expr.replace(/\^/g, '**').replace(/[A-Za-z_]\w*/g, (name) =>
      name in FUNCS ? `F.${name}` : name in CONSTS ? `K.${name}` : `S[${JSON.stringify(name)}]`);
    const fn = new Function('F', 'K', 'S', `"use strict"; return (${body});`);
    const run = (scope) => fn(FUNCS, CONSTS, scope);
    compiled.set(expr, run);
    return run;
  }
  function evaluate(expr, scope) {
    if (typeof expr === 'number') return expr;
    const v = compile(String(expr))(scope);
    return Number.isFinite(v) ? v : 0;
  }
  function fmt(v, digits = 2) {
    if (!Number.isFinite(v)) return '–';
    const a = Math.abs(v);
    if (a !== 0 && (a < 0.01 || a >= 1e5)) return v.toExponential(1).replace('e', '×10^');
    return (Math.round(v * 10 ** digits) / 10 ** digits).toString();
  }
  // Seeded random, so particles are the same on every frame and every machine.
  function rand(seed) { let x = Math.sin(seed * 12.9898 + 78.233) * 43758.5453; return x - Math.floor(x); }

  // ------------------------------------------------------------------ timeline
  function narrationTimes(spec, level) {
    let t = 0.6;
    const cues = {};
    for (const n of spec.narration) {
      const text = (n.levels && n.levels[level]) || n.text;
      const words = text.split(/\s+/).filter(Boolean).length;
      const dur = Math.max(n.min_seconds || 3, words / 2.4) + (n.pause || 0.7);
      cues[n.id] = { start: t, dur, text };
      t += dur;
    }
    return { cues, total: t + 1 };
  }

  function buildOps(spec, cues) {
    return (spec.timeline || []).map((op, i) => {
      const cue = cues[op.cue] || { start: 0, dur: 0 };
      const start = cue.start + (op.at || 0);
      return { ...op, i, start, dur: op.dur === undefined ? (op.op === 'run_clock' ? (op.over || cue.dur) : 0.9) : op.dur };
    }).sort((a, b) => a.start - b.start || a.i - b.i);
  }

  // Model time: run_clock ops map stage time onto model time; the clock holds between runs.
  function modelTime(spec, ops, t) {
    const clock = (spec.model && spec.model.clock) || { from: 0 };
    let tau = clock.from || 0;
    for (const op of ops) {
      if (op.op !== 'run_clock' || t < op.start) continue;
      const p = clamp((t - op.start) / op.dur);
      const from = op.from === undefined ? tau : op.from;
      tau = lerp(from, op.to, p);
    }
    return tau;
  }

  function scopeAt(spec, tau, extra) {
    const m = spec.model || {};
    const scope = { ...(m.params || {}), t: tau, ...(extra || {}) };
    for (const [k, e] of Object.entries(m.vars || {})) scope[k] = evaluate(e, scope);
    return scope;
  }

  // ------------------------------------------------------------------ layout (code owns position)
  const REGIONS = {
    full: CONTENT,
    main: { x: 50, y: 118, w: 930, h: 640 },
    side: { x: 1010, y: 118, w: 540, h: 640 },
    left: { x: 50, y: 118, w: 730, h: 640 },
    right: { x: 820, y: 118, w: 730, h: 640 },
    top: { x: 50, y: 118, w: 1500, h: 300 },
    bottom: { x: 50, y: 440, w: 1500, h: 318 },
  };
  const BLOCK = new Set(['container', 'plot', 'expression', 'state_machine', 'sequence', 'hierarchy', 'network',
    'comparison', 'quantity', 'frame', 'array', 'table']);
  const SIZE = { s: 26, m: 40, l: 62, xl: 96 };
  const CIRCUIT = new Set(['resistor', 'capacitor', 'battery', 'switch', 'lamp']);

  function inset(r, p) { return { x: r.x + p, y: r.y + p, w: Math.max(10, r.w - 2 * p), h: Math.max(10, r.h - 2 * p) }; }
  function center(r) { return { x: r.x + r.w / 2, y: r.y + r.h / 2 }; }

  function layoutSpec(spec) {
    const els = {};
    for (const e of spec.elements) els[e.id] = e;
    const box = {};      // id -> {x,y,w,h} on stage
    const pos = {};      // id -> {x,y} centre for point-like things
    const inside = {};   // container id -> member ids
    for (const e of spec.elements) if (e.in) (inside[e.in] = inside[e.in] || []).push(e.id);
    for (const e of spec.elements) if (e.type === 'container' && e.members)
      for (const m of e.members) { if (!els[m]) continue; els[m].in = e.id; (inside[e.id] = inside[e.id] || []); if (!inside[e.id].includes(m)) inside[e.id].push(m); }

    // Regions: when a spec uses a top or bottom band, the other regions shrink to make room.
    const used = new Set(spec.elements.filter((e) => !e.in).map((e) => e.region || 'main'));
    const middle = ['main', 'side', 'left', 'right', 'full'].some((k) => used.has(k));
    // Only top and bottom bands: they share the whole height, by weight, in spec order.
    const regionOf = (e) => (!middle && (e.region === 'top' || e.region === 'bottom') ? 'full' : (e.region || 'main'));
    const REG = JSON.parse(JSON.stringify(REGIONS));
    const topH = used.has('top') && middle ? 200 : 0, botH = used.has('bottom') && (used.has('left') || used.has('right') || used.has('main') || used.has('side')) ? 220 : 0;
    if (topH) REG.top.h = topH - 12;
    if (botH) { REG.bottom.y = CONTENT.y + CONTENT.h - botH; REG.bottom.h = botH; }
    for (const k of ['main', 'side', 'left', 'right', 'full']) if (used.has('top') || botH) { REG[k].y = CONTENT.y + topH; REG[k].h = CONTENT.h - topH - botH - (botH ? 12 : 0); }
    // Top-level blocks per region, stacked by weight.
    const regionItems = {};
    for (const e of spec.elements) {
      if (e.in) continue;
      if (!(BLOCK.has(e.type) || e.type === 'entity')) continue;
      const r = regionOf(e);
      (regionItems[r] = regionItems[r] || []).push(e);
    }
    for (const [r, items] of Object.entries(regionItems)) {
      const R = REG[r] || REG.main;
      const blocks = [];
      const loose = items.filter((e) => e.type === 'entity');
      if (loose.length) blocks.push({ id: `__row_${r}`, type: 'container', layout: { type: 'row' }, weight: 1, implicit: true, members: loose.map((e) => e.id) });
      for (const e of items) if (e.type !== 'entity') blocks.push(e);
      const horizontal = (spec.stack && spec.stack[r]) === 'row';
      const total = blocks.reduce((s, b) => s + (b.weight || 1), 0);
      let off = 0;
      for (const b of blocks) {
        const share = (b.weight || 1) / total;
        const rect = horizontal
          ? { x: R.x + off * R.w, y: R.y, w: share * R.w - 12, h: R.h }
          : { x: R.x, y: R.y + off * R.h, w: R.w, h: share * R.h - 12 };
        off += share;
        if (b.implicit) { els[b.id] = b; inside[b.id] = b.members; for (const m of b.members) els[m].in = b.id; }
        box[b.id] = rect;
      }
    }

    function entitySize(e) { const s = SIZE[e.size || 'm']; return e.shape === 'box' || e.shape === 'block' || e.shape === 'pill' ? { w: Math.max(s * 2.6, textWidth(e.label || '', 24) + 30), h: s * 1.3 } : { w: s * 2, h: s * 2 }; }

    function placeMembers(cid) {
      const c = els[cid], R0 = box[cid];
      if (!R0) return;
      const pad = c.implicit ? 6 : (c.style === 'none' ? 6 : 34);
      const R = inset({ ...R0, y: R0.y + (c.label && !c.implicit ? 22 : 0), h: R0.h - (c.label && !c.implicit ? 22 : 0) }, pad);
      const members = (inside[cid] || []).map((id) => els[id]).filter(Boolean);
      const L = c.layout || { type: 'row' };
      const n = members.length;
      const put = (m, x, y, w, h) => {
        if (BLOCK.has(m.type)) box[m.id] = { x: x - w / 2, y: y - h / 2, w, h };
        else { const s = entitySize(m); box[m.id] = { x: x - s.w / 2, y: y - s.h / 2, w: s.w, h: s.h }; }
        pos[m.id] = { x, y };
      };
      if (L.type === 'row' || L.type === 'column') {
        members.forEach((m, i) => {
          const f = (i + 0.5) / n;
          if (L.type === 'row') put(m, R.x + f * R.w, R.y + R.h / 2, R.w / n - 16, R.h);
          else put(m, R.x + R.w / 2, R.y + f * R.h, R.w, R.h / n - 16);
        });
      } else if (L.type === 'grid') {
        const cols = L.columns || Math.ceil(Math.sqrt(n)), rows = Math.ceil(n / cols);
        members.forEach((m, i) => put(m, R.x + ((i % cols) + 0.5) * R.w / cols, R.y + (Math.floor(i / cols) + 0.5) * R.h / rows, R.w / cols - 16, R.h / rows - 16));
      } else if (L.type === 'ring' || L.type === 'loop') {
        const cx = R.x + R.w / 2, cy = R.y + R.h / 2;
        if (L.type === 'loop') {
          // Members around a rectangle, one edge after another clockwise from the left edge:
          // circuits, circulation, cycles. Blocks (a readout) sit in the middle of the loop.
          const onLoop = members.filter((m) => !BLOCK.has(m.type)), mid = members.filter((m) => BLOCK.has(m.type));
          const LR = { x: R.x + 130, y: R.y + 46, w: R.w - 260, h: R.h - 92 };
          const pts = loopPoints(LR, onLoop.length);
          onLoop.forEach((m, i) => { const p = pts[i]; put(m, p.x, p.y, 160, 90); m._edge = p.edge; });
          mid.forEach((m, i) => put(m, LR.x + LR.w / 2, LR.y + LR.h * (i + 1) / (mid.length + 1), LR.w * 0.5, Math.min(120, LR.h / (mid.length + 1))));
          c._loop = LR;
        } else {
          const rx = R.w / 2 - 70, ry = R.h / 2 - 50;
          members.forEach((m, i) => { const a = -Math.PI / 2 + (2 * Math.PI * i) / n; put(m, cx + rx * Math.cos(a), cy + ry * Math.sin(a), 150, 80); });
        }
      } else if (L.type === 'orbit') {
        // First member at the centre, then members on rings given by member.ring (1, 2, ...).
        const cx = R.x + R.w / 2, cy = R.y + R.h / 2;
        const rings = Math.max(1, ...members.map((m) => m.ring || 0));
        const maxR = Math.min(R.w, R.h) / 2 - 20;
        const byRing = {};
        members.forEach((m) => { const k = m.ring || 0; (byRing[k] = byRing[k] || []).push(m); });
        c._orbit = { cx, cy, radii: [] };
        for (const [k, ms] of Object.entries(byRing)) {
          const rr = k === '0' ? 0 : (maxR * (0.35 + 0.65 * (Number(k) / rings)));
          c._orbit.radii[k] = rr;
          if (k === '0' && ms.length > 1) {
            // Several members at the centre (a nucleus) pack on a small spiral.
            const s0 = SIZE[ms[0].size || 's'];
            ms.forEach((m, i) => { const r = s0 * 1.5 * Math.sqrt(i), a = i * 2.39996; put(m, cx + r * Math.cos(a), cy + r * Math.sin(a), s0, s0); });
          } else ms.forEach((m, i) => { const a = -Math.PI / 2 + (2 * Math.PI * i) / ms.length; put(m, cx + rr * Math.cos(a), cy + rr * Math.sin(a), 60, 60); });
        }
      } else if (L.type === 'cluster') {
        // Packed blob (a nucleus): members on a sunflower spiral.
        const cx = R.x + R.w / 2, cy = R.y + R.h / 2, s = SIZE[members[0]?.size || 's'];
        members.forEach((m, i) => { const r = s * 0.9 * Math.sqrt(i), a = i * 2.39996; put(m, cx + r * Math.cos(a), cy + r * Math.sin(a), s, s); });
      } else if (L.type === 'split') {
        members.forEach((m, i) => put(m, R.x + (i + 0.5) * R.w / n, R.y + R.h / 2, R.w / n - 24, R.h));
      } else if (L.type === 'stack') {
        members.forEach((m, i) => put(m, R.x + R.w / 2, R.y + (i + 0.5) * R.h / n, R.w, R.h / n - 10));
      }
      for (const m of members) if (m.type === 'container') placeMembers(m.id);
    }
    for (const id of Object.keys(box)) if (els[id] && els[id].type === 'container' && !els[id].in) placeMembers(id);
    for (const id of Object.keys(box)) if (!pos[id]) pos[id] = center(box[id]);
    return { els, box, pos, inside };
  }

  function loopPoints(R, n) {
    // Edges in order left, top, right, bottom; members shared out over the edges, evenly spaced on each.
    const edges = ['left', 'top', 'right', 'bottom'], per = [0, 0, 0, 0], pts = [];
    for (let i = 0; i < n; i++) per[i % 4]++;
    let k = 0;
    edges.forEach((edge, e) => {
      for (let j = 0; j < per[e]; j++) {
        const f = (j + 1) / (per[e] + 1);
        if (edge === 'left') pts.push({ x: R.x, y: R.y + R.h * (1 - f), edge });
        else if (edge === 'top') pts.push({ x: R.x + R.w * f, y: R.y, edge });
        else if (edge === 'right') pts.push({ x: R.x + R.w, y: R.y + R.h * f, edge });
        else pts.push({ x: R.x + R.w * (1 - f), y: R.y + R.h, edge });
        k++;
      }
    });
    // Keep the members' order: member i goes to the i-th point in clockwise order.
    return pts;
  }

  // ------------------------------------------------------------------ renderer
  class Composition {
    constructor(svg, spec, options = {}) {
      this.svg = svg; this.spec = spec; this.level = options.level || spec.level || 'university';
      TH = THEMES[options.theme || 'board'];
      this.build();
    }

    build() {
      const { svg, spec } = this;
      svg.innerHTML = '';
      svg.setAttribute('viewBox', `0 0 ${SW} ${SH}`);
      const t = narrationTimes(spec, this.level);
      this.cues = t.cues; this.total = t.total;
      this.ops = buildOps(spec, this.cues);
      this.L = layoutSpec(spec);
      this.nodes = {};      // id -> {g, kind, update(state)}
      this.labelBoxes = [];
      mk('rect', { x: 0, y: 0, width: SW, height: SH, fill: TH.bg }, svg);
      const head = mk('g', {}, svg);
      richText(head, spec.title, { x: 50, y: 62, 'font-size': 40, 'font-weight': 700, fill: TH.ink, 'font-family': 'Segoe UI, sans-serif' });
      if (spec.objective) richText(head, 'Goal: ' + spec.objective, { x: 50, y: 94, 'font-size': 20, fill: TH.muted, 'font-family': 'Segoe UI, sans-serif' });
      this.layers = {};
      for (const name of ['containers', 'blocks', 'connectors', 'entities', 'flows', 'labels', 'notes']) this.layers[name] = mk('g', { 'font-family': 'Segoe UI, sans-serif' }, svg);
      const order = { container: 0, connector: 2, entity: 3, flow: 4, particles: 4, trajectory: 4, label: 5, annotation: 6 };
      const sorted = [...spec.elements].sort((a, b) => (order[a.type] ?? 1) - (order[b.type] ?? 1));
      for (const e of sorted) this.draw(e);
      // Caption band and notes.
      mk('rect', { x: 0, y: CAPTION_Y, width: SW, height: SH - CAPTION_Y, fill: TH.panel }, svg);
      this.caption = mk('text', { x: 50, y: CAPTION_Y + 48, 'font-size': 27, fill: TH.ink, 'font-family': 'Segoe UI, sans-serif' }, svg);
      this.caption2 = mk('text', { x: 50, y: CAPTION_Y + 84, 'font-size': 27, fill: TH.ink, 'font-family': 'Segoe UI, sans-serif' }, svg);
      if (spec.approximations && spec.approximations.length) {
        const n = mk('text', { x: SW - 30, y: SH - 14, 'font-size': 15, fill: TH.muted, 'text-anchor': 'end', 'font-family': 'Segoe UI, sans-serif' }, svg);
        n.textContent = 'Approximation: ' + spec.approximations[0];
      }
    }

    // Each draw returns an object with update(st, scope, tau, t), where st is the element state.
    draw(e) {
      const fn = this['draw_' + e.type];
      if (!fn) { console.warn('Unknown primitive', e.type); return; }
      const node = fn.call(this, e) || {};
      this.nodes[e.id] = node;
    }

    anchorPoint(ref) {
      // "id", "id.node" (a node inside a layout block), or "frame.point".
      const { box, pos } = this.L;
      if (box[ref]) return { ...pos[ref], box: box[ref] };
      const sub = this.subBoxes && this.subBoxes[ref];
      if (sub) return { ...center(sub), box: sub };
      return null;
    }

    registerSub(id, r) { (this.subBoxes = this.subBoxes || {})[id] = r; }

    // --- entity
    draw_entity(e) {
      const r = this.L.box[e.id]; if (!r) return;
      const g = mk('g', {}, this.layers.entities);
      const c = center(r), col = roleColor(e.role);
      let shape;
      const sym = e.symbol;
      if (CIRCUIT.has(sym)) {
        // A circuit symbol drawn across the loop wire; the wire is broken behind it.
        const vertical = e._edge === 'left' || e._edge === 'right';
        const sg = mk('g', { transform: `translate(${c.x} ${c.y}) rotate(${vertical ? 90 : 0})` }, g);
        mk('rect', { x: -52, y: -20, width: 104, height: 40, fill: TH.bg }, sg);
        const st = { stroke: col, 'stroke-width': 5, fill: 'none', 'stroke-linecap': 'round' };
        if (sym === 'resistor') mk('path', { d: 'M-52 0H-36L-28 -14L-14 14L0 -14L14 14L28 -14L36 0H52', ...st }, sg);
        else if (sym === 'capacitor') { mk('path', { d: 'M-52 0H-8M8 0H52', ...st }, sg); mk('path', { d: 'M-8 -24V24M8 -24V24', ...st, 'stroke-width': 6 }, sg); }
        else if (sym === 'battery') { mk('path', { d: 'M-52 0H-8M8 0H52', ...st }, sg); mk('path', { d: 'M-8 -26V26', ...st, 'stroke-width': 6 }, sg); mk('path', { d: 'M8 -13V13', ...st, 'stroke-width': 9 }, sg); mk('text', { x: -26, y: -26, 'font-size': 22, fill: col, transform: vertical ? 'rotate(-90 -26 -26)' : null }, sg).textContent = '+'; }
        else if (sym === 'switch') { mk('path', { d: 'M-52 0H-22M22 0H52', ...st }, sg); mk('circle', { cx: -22, cy: 0, r: 5, fill: col }, sg); mk('circle', { cx: 22, cy: 0, r: 5, fill: col }, sg); shape = mk('path', { d: 'M-22 0L18 -24', ...st, class: 'arm' }, sg); }
        else if (sym === 'lamp') { mk('path', { d: 'M-52 0H-18M18 0H52', ...st }, sg); mk('circle', { cx: 0, cy: 0, r: 18, ...st }, sg); mk('path', { d: 'M-12 -12L12 12M12 -12L-12 12', ...st, 'stroke-width': 3 }, sg); }
        shape = shape || sg.lastChild;
        // The label goes outside the loop, away from the wire.
        const out = { left: 'left', right: 'right', top: 'top', bottom: 'bottom' }[e._edge] || 'top';
        if (e.label) this.placeLabel(g, e.label, { x: c.x - 40, y: c.y - 40, w: 80, h: 80 }, e.label_side || out, 22, TH.ink, false);
        return { g, shape, base: { ...c }, role: e.role, kind: 'entity', symbol: sym, sg };
      }
      if (sym === 'charge+' || sym === 'charge-' || sym === 'charge0') {
        shape = mk('circle', { cx: c.x, cy: c.y, r: r.w / 2, fill: col, stroke: TH.bg, 'stroke-width': 2 }, g);
        const s = sym === 'charge+' ? '+' : sym === 'charge-' ? '−' : '';
        if (s) mk('text', { x: c.x, y: c.y + r.w * 0.2, 'font-size': r.w * 0.6, 'text-anchor': 'middle', fill: TH.bg, 'font-weight': 700 }, g).textContent = s;
      } else if (e.shape === 'box' || e.shape === 'block' || e.shape === 'pill') {
        shape = mk('rect', { x: r.x, y: r.y, width: r.w, height: r.h, rx: e.shape === 'pill' ? r.h / 2 : 12, fill: e.shape === 'block' ? col : TH.panel, stroke: col, 'stroke-width': 3 }, g);
      } else if (e.shape === 'cell') {
        shape = mk('ellipse', { cx: c.x, cy: c.y, rx: r.w / 2, ry: r.h / 2.6, fill: col, 'fill-opacity': 0.25, stroke: col, 'stroke-width': 3 }, g);
      } else if (e.shape === 'ring') {
        shape = mk('circle', { cx: c.x, cy: c.y, r: r.w / 2, fill: 'none', stroke: col, 'stroke-width': 4 }, g);
      } else {
        shape = mk('circle', { cx: c.x, cy: c.y, r: r.w / 2, fill: col, 'fill-opacity': e.shape === 'particle' ? 1 : 0.85, stroke: TH.bg, 'stroke-width': 2 }, g);
      }
      if (e.label && (e.shape === 'box' || e.shape === 'block' || e.shape === 'pill')) {
        richText(g, e.label, { x: c.x, y: c.y + 8, 'font-size': 24, 'text-anchor': 'middle', fill: e.shape === 'block' ? TH.bg : TH.ink, 'font-weight': 600 });
      } else if (e.label) {
        this.placeLabel(g, e.label, r, e.label_side, 22, TH.ink);
      }
      return { g, shape, base: { ...c }, role: e.role, kind: 'entity' };
    }

    // --- container (boundary, membrane, region, loop, orbit)
    draw_container(e) {
      const r = this.L.box[e.id]; if (!r || e.implicit) return { g: mk('g', {}, this.layers.containers) };
      const g = mk('g', {}, this.layers.containers);
      const col = roleColor(e.role || 'faint');
      if (e.layout && e.layout.type === 'orbit' && e._orbit) {
        for (const [k, rr] of Object.entries(e._orbit.radii)) if (rr > 0) mk('circle', { cx: e._orbit.cx, cy: e._orbit.cy, r: rr, fill: 'none', stroke: TH.faint, 'stroke-dasharray': '6 8', 'stroke-width': 2 }, g);
      } else if (e.layout && e.layout.type === 'loop' && e._loop) {
        const R = e._loop;
        mk('rect', { x: R.x, y: R.y, width: R.w, height: R.h, fill: 'none', stroke: roleColor(e.role || 'ink'), 'stroke-width': 4, rx: 4, class: 'loopwire' }, g);
      } else if (e.style !== 'none') {
        const attrs = { x: r.x, y: r.y, width: r.w, height: r.h, rx: e.style === 'membrane' ? 40 : 18, fill: e.style === 'region' ? col : TH.panel, 'fill-opacity': e.style === 'region' ? 0.12 : 0.55, stroke: col, 'stroke-width': e.style === 'membrane' ? 6 : 2 };
        if (e.style === 'membrane') attrs['stroke-dasharray'] = '14 6';
        mk('rect', attrs, g);
      }
      if (e.label) mk('text', { x: r.x + 18, y: r.y + 30, 'font-size': 22, fill: TH.muted, 'font-weight': 600 }, g).textContent = e.label;
      return { g, kind: 'container' };
    }

    // --- connector: line, arrow, wire with an inline component, bond, spring
    draw_connector(e) {
      const a = this.anchorPoint(e.from), b = this.anchorPoint(e.to); if (!a || !b) return;
      const g = mk('g', {}, this.layers.connectors);
      const col = roleColor(e.role || 'ink');
      const p1 = edgePoint(a, b), p2 = edgePoint(b, a);
      const len = Math.hypot(p2.x - p1.x, p2.y - p1.y);
      let d = `M${p1.x} ${p1.y} L${p2.x} ${p2.y}`;
      if (e.style === 'spring') d = springPath(p1, p2, 9);
      const path = mk('path', { d, fill: 'none', stroke: col, 'stroke-width': e.style === 'bond' ? 7 : 4, 'stroke-dasharray': e.style === 'dashed' ? '10 8' : null, 'stroke-linecap': 'round' }, g);
      if (e.style === 'double') mk('path', { d, fill: 'none', stroke: TH.bg, 'stroke-width': 2 }, g);
      let head = null;
      if (e.style === 'arrow' || e.arrow) head = arrowHead(g, p1, p2, col);
      if (e.label) {
        const m = { x: (p1.x + p2.x) / 2, y: (p1.y + p2.y) / 2 };
        const nx = -(p2.y - p1.y) / (len || 1), ny = (p2.x - p1.x) / (len || 1);
        richText(g, e.label, { x: m.x + nx * 22, y: m.y + ny * 22 + 6, 'font-size': 20, 'text-anchor': 'middle', fill: TH.muted });
      }
      return { g, path, len: e.style === 'spring' ? len * 3 : len, head, kind: 'connector', p1, p2 };
    }

    // --- label anchored to an element (never free floating)
    draw_label(e) {
      const a = this.anchorPoint(e.target); if (!a) return;
      const g = mk('g', {}, this.layers.labels);
      this.placeLabel(g, e.text, a.box, e.side, e.size || 22, roleColor(e.role || 'ink'), true);
      return { g, kind: 'label' };
    }

    placeLabel(g, text, r, side, size, color, leader) {
      const w = textWidth(text.replace(/[_^{}]/g, ''), size) + 10, h = size + 8;
      const c = center(r);
      const cands = {
        top: { x: c.x - w / 2, y: r.y - h - 10 }, bottom: { x: c.x - w / 2, y: r.y + r.h + 10 },
        right: { x: r.x + r.w + 14, y: c.y - h / 2 }, left: { x: r.x - w - 14, y: c.y - h / 2 },
      };
      const order = side && side !== 'auto' ? [side, 'top', 'right', 'bottom', 'left'] : ['top', 'right', 'bottom', 'left'];
      let pick = null;
      for (const s of order) {
        const b = { ...cands[s], w, h };
        const inStage = b.x > 10 && b.x + b.w < SW - 10 && b.y > TITLE_H && b.y + b.h < CAPTION_Y - 4;
        if (inStage && !this.labelBoxes.some((o) => overlaps(o, b))) { pick = { s, b }; break; }
      }
      if (!pick) { // shift down until free: still attached by its leader line
        let b = { ...cands[order[0]], w, h };
        for (let k = 0; k < 12 && this.labelBoxes.some((o) => overlaps(o, b)); k++) b = { ...b, y: b.y + h + 4 };
        pick = { s: order[0], b };
      }
      this.labelBoxes.push(pick.b);
      if (leader) {
        const lc = center(pick.b);
        const ep = edgePoint({ x: c.x, y: c.y, box: r }, lc);
        mk('line', { x1: ep.x, y1: ep.y, x2: lc.x, y2: pick.s === 'top' ? pick.b.y + pick.b.h : pick.s === 'bottom' ? pick.b.y : lc.y, stroke: TH.faint, 'stroke-width': 1.5 }, g);
      }
      richText(g, text, { x: pick.b.x + 5, y: pick.b.y + size, 'font-size': size, fill: color, 'font-weight': 600 });
    }

    // --- annotation: callout, brace, dimension, highlight ring, cross
    draw_annotation(e) {
      const g = mk('g', {}, this.layers.notes);
      const col = roleColor(e.role || 'highlight');
      const ts = (e.targets || [e.target]).map((id) => this.anchorPoint(id)).filter(Boolean);
      if (!ts.length) return { g };
      const r = ts[0].box;
      if (e.kind === 'highlight') mk('rect', { x: r.x - 10, y: r.y - 10, width: r.w + 20, height: r.h + 20, rx: 14, fill: 'none', stroke: col, 'stroke-width': 5 }, g);
      else if (e.kind === 'cross') { mk('path', { d: `M${r.x} ${r.y}L${r.x + r.w} ${r.y + r.h}M${r.x + r.w} ${r.y}L${r.x} ${r.y + r.h}`, stroke: roleColor('negative'), 'stroke-width': 7 }, g); }
      else if (e.kind === 'dimension' && ts.length > 1) {
        const a = ts[0], b = ts[1];
        const y = Math.max(a.box.y + a.box.h, b.box.y + b.box.h) + 30;
        mk('path', { d: `M${a.x} ${y}H${b.x}`, stroke: col, 'stroke-width': 3 }, g);
        arrowHead(g, { x: b.x, y }, { x: a.x, y }, col); arrowHead(g, { x: a.x, y }, { x: b.x, y }, col);
        richText(g, e.text || '', { x: (a.x + b.x) / 2, y: y + 30, 'text-anchor': 'middle', 'font-size': 22, fill: col, 'font-weight': 600 });
        return { g, kind: 'annotation' };
      } else if (e.kind === 'brace') {
        const x = r.x + r.w + 16;
        mk('path', { d: `M${x} ${r.y} q16 0 16 16 V${r.y + r.h / 2 - 12} q0 12 12 12 q-12 0 -12 12 V${r.y + r.h - 16} q0 16 -16 16`, fill: 'none', stroke: col, 'stroke-width': 3 }, g);
        richText(g, e.text || '', { x: x + 40, y: r.y + r.h / 2 + 8, 'font-size': 22, fill: col, 'font-weight': 600 });
        return { g, kind: 'annotation' };
      }
      const targetEl = this.L.els[(e.targets || [e.target])[0]];
      if (e.text && e.kind === 'callout' && targetEl && BLOCK.has(targetEl.type)) {
        // A note about a whole block (a plot, a table) sits inside it, at its top, on a panel.
        const w = textWidth(e.text, 22) + 24;
        const bx = targetEl.type === 'plot' ? r.x + 100 : r.x + r.w - w - 24, by = targetEl.type === 'plot' ? r.y + 40 : r.y + r.h - 64;
        mk('rect', { x: bx, y: by, width: w, height: 40, rx: 10, fill: TH.panel, stroke: col, 'stroke-width': 2 }, g);
        richText(g, e.text, { x: bx + 12, y: by + 27, 'font-size': 22, fill: col, 'font-weight': 600 });
        return { g, kind: 'annotation' };
      }
      if (e.text && e.kind !== 'brace') {
        // Callout box placed by the label placer, with a leader to the target.
        this.placeLabel(g, e.text, { x: r.x - 10, y: r.y - 10, w: r.w + 20, h: r.h + 20 }, e.side, 22, col, true);
      }
      return { g, kind: 'annotation' };
    }

    // --- coordinate frame (2d or oblique 3d) with vectors and points from source data
    draw_frame(e) {
      const R = inset(this.L.box[e.id], 30);
      const g = mk('g', {}, this.layers.blocks);
      const rng = e.range || [-1, 5];
      const three = e.kind === '3d';
      const xr = e.range_x || rng, yr = e.range_y || rng;
      // 2d: the data ranges fill the block; 3d: an oblique view around a fixed origin.
      const unit = three ? Math.min(R.w, R.h) / (rng[1] - rng[0] + 1) * 0.78 : Math.min(R.w / (xr[1] - xr[0]), R.h / (yr[1] - yr[0]));
      const c = three ? { x: R.x + R.w * 0.42, y: R.y + R.h * 0.74 } : { x: R.x + (R.w - unit * (xr[1] - xr[0])) / 2 - xr[0] * unit, y: R.y + R.h - (R.h - unit * (yr[1] - yr[0])) / 2 + yr[0] * unit };
      const proj = three
        ? (p) => ({ x: c.x + unit * (p[1] - 0.62 * p[0]), y: c.y - unit * (p[2] - 0.42 * p[0]) })
        : (p) => ({ x: c.x + unit * p[0], y: c.y - unit * p[1] });
      // Everything drawn in this frame is clipped to its block, so paths never cross the title or a panel.
      const clipId = `clip_${e.id}`, defs = mk('defs', {}, this.svg), cp = mk('clipPath', { id: clipId }, defs);
      const B = this.L.box[e.id]; mk('rect', { x: B.x, y: B.y, width: B.w, height: B.h }, cp);
      this.frames = this.frames || {}; this.frames[e.id] = { proj, unit, c, clip: `url(#${clipId})` };
      const axes = e.axes === false ? [] : three ? [['x', [rng[1], 0, 0]], ['y', [0, rng[1], 0]], ['z', [0, 0, rng[1]]]] : [['x', [xr[1], 0]], ['y', [0, yr[1]]]];
      for (const [name, end] of axes) {
        const start = three ? [0, 0, 0] : (name === 'x' ? [Math.min(0, xr[0]), 0] : [0, Math.min(0, yr[0])]);
        const o = proj(start), p = proj(end);
        mk('line', { x1: o.x, y1: o.y, x2: p.x, y2: p.y, stroke: TH.muted, 'stroke-width': 2.5 }, g);
        arrowHead(g, o, p, TH.muted);
        richText(g, (e.axis_labels && e.axis_labels[name]) || name, { x: p.x + 10, y: p.y - 8, 'font-size': 24, fill: TH.muted, 'font-style': 'italic' });
        for (let k = 1; k < Math.max(...end); k++) {
          const q = proj(end.map((v) => (v ? k : 0)));
          mk('circle', { cx: q.x, cy: q.y, r: 2.5, fill: TH.muted }, g);
        }
      }
      return { g, kind: 'frame' };
    }

    // --- point, segment and polygon at data coordinates of a frame (molecules, geometry)
    draw_point(e) {
      const F = this.frames && this.frames[e.frame]; if (!F) return;
      const g = mk('g', {}, this.layers.entities), p = F.proj(e.at), r = SIZE[e.size || 's'];
      const shape = mk('circle', { cx: p.x, cy: p.y, r, fill: roleColor(e.role || 'a'), stroke: TH.bg, 'stroke-width': 2 }, g);
      if (e.text) mk('text', { x: p.x, y: p.y + r * 0.35, 'font-size': r * 0.9, 'text-anchor': 'middle', fill: TH.bg, 'font-weight': 700 }, g).textContent = e.text;
      this.L.box[e.id] = { x: p.x - r, y: p.y - r, w: 2 * r, h: 2 * r }; this.L.pos[e.id] = p;
      return { g, shape, base: p, kind: 'entity' };
    }

    draw_segment(e) {
      const F = this.frames && this.frames[e.frame]; if (!F) return;
      const g = mk('g', {}, this.layers.connectors), a = F.proj(e.from), b = F.proj(e.to);
      const path = mk('path', { d: `M${a.x} ${a.y}L${b.x} ${b.y}`, stroke: roleColor(e.role || 'ink'), 'stroke-width': e.width || 6, 'stroke-dasharray': e.style === 'dashed' ? '10 8' : null, 'stroke-linecap': 'round' }, g);
      if (e.label) richText(g, e.label, { x: (a.x + b.x) / 2 + 12, y: (a.y + b.y) / 2 - 12, 'font-size': 21, fill: TH.muted });
      return { g, path, len: Math.hypot(b.x - a.x, b.y - a.y), kind: 'connector' };
    }

    draw_polygon(e) {
      const F = this.frames && this.frames[e.frame]; if (!F) return;
      const g = mk('g', {}, this.layers.flows), col = roleColor(e.role || 'a');
      g.setAttribute('clip-path', F.clip);
      const toD = (pts) => pts.map((p, i) => `${i ? 'L' : 'M'}${F.proj(p).x.toFixed(1)} ${F.proj(p).y.toFixed(1)}`).join('') + 'Z';
      if (e.ghost) mk('path', { d: toD(e.points), fill: 'none', stroke: TH.faint, 'stroke-width': 3, 'stroke-dasharray': '8 6' }, g);
      const path = mk('path', { d: toD(e.points), fill: col, 'fill-opacity': 0.3, stroke: col, 'stroke-width': 4 }, g);
      const tags = (e.vertex_labels || []).map((t) => richText(g, t, { 'font-size': 22, fill: TH.ink, 'font-weight': 600 }));
      return { g, kind: 'polygon', path, F, toD, tags };
    }

    draw_vector(e) {
      const F = this.frames && this.frames[e.frame]; if (!F) return;
      const g = mk('g', {}, this.layers.flows);
      const col = roleColor(e.role || 'a');
      const from = e.from || (e.to.length === 3 ? [0, 0, 0] : [0, 0]);
      const a = F.proj(from), b = F.proj(e.to);
      const parts = [];
      if (e.components) {
        // Walk along each axis in turn: dashed component legs, then the vector itself.
        let cur = from.slice();
        e.to.forEach((v, k) => {
          const nxt = cur.slice(); nxt[k] = v;
          const p = F.proj(cur), q = F.proj(nxt);
          parts.push(mk('path', { d: `M${p.x} ${p.y}L${q.x} ${q.y}`, stroke: roleColor(['b', 'd', 'c'][k]), 'stroke-width': 3, 'stroke-dasharray': '8 6', fill: 'none' }, g));
          cur = nxt;
        });
      }
      const line = mk('path', { d: `M${a.x} ${a.y}L${b.x} ${b.y}`, stroke: col, 'stroke-width': 5, fill: 'none' }, g);
      const head = arrowHead(g, a, b, col, 18);
      if (e.point_label) { mk('circle', { cx: b.x, cy: b.y, r: 6, fill: col }, g); richText(g, e.point_label, { x: b.x + 12, y: b.y - 12, 'font-size': 24, fill: TH.ink, 'font-weight': 600 }); }
      if (e.label) {
        // Beside the arrow, on whichever side and position is free of other labels.
        const len = Math.hypot(b.x - a.x, b.y - a.y) || 1, nx = -(b.y - a.y) / len, ny = (b.x - a.x) / len;
        const w = textWidth(e.label, 24) + 8, h = 30;
        let pick = null;
        for (const f of [0.6, 0.8, 0.4, 0.95]) for (const side of [1, -1]) {
          if (pick) break;
          const cx = a.x + (b.x - a.x) * f + nx * side * (w / 2 + 10), cy = a.y + (b.y - a.y) * f + ny * side * 24;
          const box = { x: cx - w / 2, y: cy - h / 2, w, h };
          if (!this.labelBoxes.some((o) => overlaps(o, box))) pick = box;
        }
        pick = pick || { x: b.x + 8, y: b.y - 34, w, h };
        this.labelBoxes.push(pick);
        mk('rect', { x: pick.x - 2, y: pick.y, width: pick.w + 4, height: pick.h, rx: 6, fill: TH.bg, 'fill-opacity': 0.75 }, g);
        richText(g, e.label, { x: pick.x + 4, y: pick.y + 23, 'font-size': 24, fill: col, 'font-weight': 700 });
      }
      this.registerSub(e.id, { x: Math.min(a.x, b.x), y: Math.min(a.y, b.y), w: Math.abs(b.x - a.x) + 1, h: Math.abs(b.y - a.y) + 1 });
      return { g, kind: 'vector', line, head, parts, len: Math.hypot(b.x - a.x, b.y - a.y) };
    }

    // --- plot: axes, model-driven series, data points with a least squares fit, bars, cursor
    draw_plot(e) {
      const R0 = this.L.box[e.id];
      const R = { x: R0.x + 80, y: R0.y + 30, w: R0.w - 120, h: R0.h - 90 };
      const g = mk('g', {}, this.layers.blocks);
      const X = e.x, Y = e.y;
      const sx = (v) => R.x + (v - X.min) / (X.max - X.min) * R.w;
      const sy = (v) => R.y + R.h - (v - Y.min) / (Y.max - Y.min) * R.h;
      mk('line', { x1: R.x, y1: R.y + R.h, x2: R.x + R.w, y2: R.y + R.h, stroke: TH.muted, 'stroke-width': 2.5 }, g);
      mk('line', { x1: R.x, y1: R.y, x2: R.x, y2: R.y + R.h, stroke: TH.muted, 'stroke-width': 2.5 }, g);
      for (const [v, horiz] of [...niceTicks(X.min, X.max).map((v) => [v, true]), ...niceTicks(Y.min, Y.max).map((v) => [v, false])]) {
        if (horiz) { mk('text', { x: sx(v), y: R.y + R.h + 26, 'font-size': 18, fill: TH.muted, 'text-anchor': 'middle' }, g).textContent = fmt(v); }
        else { mk('text', { x: R.x - 10, y: sy(v) + 6, 'font-size': 18, fill: TH.muted, 'text-anchor': 'end' }, g).textContent = fmt(v); mk('line', { x1: R.x, y1: sy(v), x2: R.x + R.w, y2: sy(v), stroke: TH.faint, 'stroke-opacity': 0.25 }, g); }
      }
      richText(g, X.label + (X.unit ? ` (${X.unit})` : ''), { x: R.x + R.w, y: R.y + R.h + 56, 'font-size': 21, fill: TH.muted, 'text-anchor': 'end' });
      richText(g, Y.label + (Y.unit ? ` (${Y.unit})` : ''), { x: R.x - 60, y: R.y - 10, 'font-size': 21, fill: TH.muted });
      const series = (e.series || []).map((s) => {
        const col = roleColor(s.role || 'a');
        const sg = mk('g', {}, g);
        if (s.kind === 'bars') {
          const bars = [];
          const lo = s.range ? s.range[0] : X.min, hi = s.range ? s.range[1] : X.max;
          const bw = R.w / (X.max - X.min + 1) * 0.7;
          const pairs = s.data ? s.data : Array.from({ length: hi - lo + 1 }, (_, i) => [lo + i, evaluate(s.expr, { ...(this.spec.model?.params || {}), k: lo + i, x: lo + i })]);
          for (const [k, v] of pairs) {
            const r = mk('rect', { x: sx(k) - bw / 2, y: sy(v), width: bw, height: Math.max(0, sy(Y.min) - sy(v)), fill: col }, sg);
            bars.push({ r, k, v });
            if (s.values) mk('text', { x: sx(k), y: sy(v) - 8, 'font-size': 16, fill: TH.muted, 'text-anchor': 'middle' }, sg).textContent = fmt(v, 3);
          }
          return { s, sg, bars };
        }
        if (s.cumulative_of) {
          // A step function built by code from another series' data: F(x) = sum of f(k) for k <= x.
          const base = e.series.find((o) => o.id === s.cumulative_of);
          let acc = 0, d = '';
          base.data.forEach(([k, v], i) => { const y0 = acc; acc += v; d += `${i ? `L${sx(k)} ${sy(y0)}` : `M${sx(X.min)} ${sy(0)}L${sx(k)} ${sy(0)}`}L${sx(k)} ${sy(acc)}L${sx(i + 1 < base.data.length ? base.data[i + 1][0] : X.max)} ${sy(acc)}`; });
          const path = mk('path', { d, fill: 'none', stroke: col, 'stroke-width': 4 }, sg);
          if (s.label) richText(sg, s.label, { x: R.x + R.w - 6, y: sy(acc) - 12, 'font-size': 21, fill: col, 'text-anchor': 'end', 'font-weight': 600 });
          return { s, sg, steps: path };
        }
        if (s.points) {
          const dots = s.points.map(([x, y]) => mk('circle', { cx: sx(x), cy: sy(y), r: 7, fill: col }, sg));
          let fit = null;
          if (s.fit === 'linear') {
            const n = s.points.length, mx = s.points.reduce((a, p) => a + p[0], 0) / n, my = s.points.reduce((a, p) => a + p[1], 0) / n;
            const slope = s.points.reduce((a, p) => a + (p[0] - mx) * (p[1] - my), 0) / s.points.reduce((a, p) => a + (p[0] - mx) ** 2, 0);
            const icpt = my - slope * mx;
            fit = mk('path', { d: `M${sx(X.min)} ${sy(icpt + slope * X.min)}L${sx(X.max)} ${sy(icpt + slope * X.max)}`, stroke: col, 'stroke-width': 3, 'stroke-dasharray': '10 8', fill: 'none' }, sg);
            mk('text', { x: R.x + R.w - 10, y: R.y + 26, 'font-size': 21, fill: col, 'text-anchor': 'end' }, sg).textContent = `fitted slope ${fmt(slope, 3)} ${s.slope_unit || ''}`;
          }
          return { s, sg, dots, fit };
        }
        const path = mk('path', { fill: 'none', stroke: col, 'stroke-width': 4.5 }, sg);
        if (s.label) {
          // Series labels at the right end of their curve, moved apart when two ends meet.
          let y = sy(evaluate(s.expr, this.scopeFor(X.max, s.var))) - 12;
          this._plotLabels = this._plotLabels || [];
          while (this._plotLabels.some((u) => Math.abs(u - y) < 26)) y += 28;
          this._plotLabels.push(y);
          richText(sg, s.label, { x: R.x + R.w - 6, y, 'font-size': 21, fill: col, 'text-anchor': 'end', 'font-weight': 600 });
        }
        return { s, sg, path };
      });
      const cursor = e.cursor ? mk('circle', { r: 9, fill: roleColor(e.cursor.role || 'highlight'), stroke: TH.bg, 'stroke-width': 3 }, g) : null;
      const cursorText = e.cursor ? mk('text', { 'font-size': 20, fill: TH.ink, 'font-weight': 600 }, g) : null;
      const marks = (e.marks || []).map((m) => {
        const mg = mk('g', {}, g);
        const y = typeof m.y === 'string' ? evaluate(m.y, this.scopeFor(m.x)) : m.y;
        mk('line', { x1: sx(m.x), y1: sy(Y.min), x2: sx(m.x), y2: sy(y), stroke: TH.faint, 'stroke-dasharray': '6 6', 'stroke-width': 2 }, mg);
        mk('line', { x1: sx(X.min), y1: sy(y), x2: sx(m.x), y2: sy(y), stroke: TH.faint, 'stroke-dasharray': '6 6', 'stroke-width': 2 }, mg);
        mk('circle', { cx: sx(m.x), cy: sy(y), r: 6, fill: roleColor(m.role || 'highlight') }, mg);
        richText(mg, m.label, { x: sx(m.x) + 12, y: sy(y) + 28, 'font-size': 20, fill: TH.ink, 'font-weight': 600 });
        return { id: m.id, mg };
      });
      return { g, kind: 'plot', R, sx, sy, series, cursor, cursorText, marks };
    }

    scopeFor(v, name = 't') { return scopeAt(this.spec, name === 't' ? v : (this._tau || 0), name === 't' ? {} : { [name]: v }); }

    // --- expression board: derivation steps, each a line, terms coloured by role
    draw_expression(e) {
      const R = inset(this.L.box[e.id], 16);
      const g = mk('g', {}, this.layers.blocks);
      mk('rect', { x: R.x, y: R.y, width: R.w, height: R.h, rx: 16, fill: TH.panel, 'fill-opacity': 0.6 }, g);
      const n = e.steps.length;
      const lineH = Math.min(70, (R.h - 30) / n);
      const size = Math.min(e.size || 34, lineH * 0.6);
      const lines = e.steps.map((s, i) => {
        const lg = mk('g', {}, g);
        const y = R.y + 30 + lineH * (i + 0.7);
        const txt = typeof s === 'string' ? s : s.math;
        const t = richText(lg, txt, { x: R.x + 26, y, 'font-size': size, fill: TH.ink, 'font-family': 'Cambria Math, Cambria, serif' });
        if (s.note) mk('text', { x: R.x + R.w - 20, y, 'font-size': size * 0.55, fill: TH.muted, 'text-anchor': 'end' }, lg).textContent = s.note;
        if (s.role) t.setAttribute('fill', roleColor(s.role));
        this.registerSub(`${e.id}.${i + 1}`, { x: R.x + 20, y: y - size, w: Math.min(R.w - 40, textWidth(txt, size)), h: size * 1.3 });
        return lg;
      });
      return { g, kind: 'expression', lines };
    }

    // --- quantity: gauge, bar, counter, level, bound to a model variable
    draw_quantity(e) {
      const R = inset(this.L.box[e.id], 14);
      const g = mk('g', {}, this.layers.blocks);
      const col = roleColor(e.role || 'a');
      const c = center(R);
      let upd;
      if (e.kind === 'bar' || e.kind === 'level') {
        const w = Math.min(90, R.w * 0.4), h = R.h - 80, x = c.x - w / 2, y = R.y + 20;
        mk('rect', { x, y, width: w, height: h, rx: 10, fill: 'none', stroke: TH.muted, 'stroke-width': 2.5 }, g);
        const fill = mk('rect', { x: x + 4, width: w - 8, rx: 7, fill: col }, g);
        const txt = mk('text', { x: c.x, y: y + h + 34, 'font-size': 22, fill: TH.ink, 'text-anchor': 'middle', 'font-weight': 600 }, g);
        upd = (v) => { const f = clamp((v - e.min) / (e.max - e.min)); fill.setAttribute('y', y + 4 + (h - 8) * (1 - f)); fill.setAttribute('height', (h - 8) * f); setRich(txt, `${e.label} = ${fmt(v)} ${e.unit || ''}`); };
      } else if (e.kind === 'gauge') {
        const rr = Math.min(R.w, R.h) * 0.42, cy = c.y + rr * 0.4;
        mk('path', { d: `M${c.x - rr} ${cy} A${rr} ${rr} 0 0 1 ${c.x + rr} ${cy}`, fill: 'none', stroke: TH.muted, 'stroke-width': 6 }, g);
        const needle = mk('line', { x1: c.x, y1: cy, stroke: col, 'stroke-width': 6, 'stroke-linecap': 'round' }, g);
        const txt = mk('text', { x: c.x, y: cy + 44, 'font-size': 24, fill: TH.ink, 'text-anchor': 'middle', 'font-weight': 600 }, g);
        upd = (v) => { const a = Math.PI * (1 - clamp((v - e.min) / (e.max - e.min))); needle.setAttribute('x2', c.x + rr * 0.9 * Math.cos(a)); needle.setAttribute('y2', cy - rr * 0.9 * Math.sin(a)); setRich(txt, `${e.label} = ${fmt(v)} ${e.unit || ''}`); };
      } else {
        const txt = richText(g, '', { x: c.x, y: c.y + 14, 'font-size': 40, fill: col, 'text-anchor': 'middle', 'font-weight': 700 });
        upd = (v) => { setRich(txt, `${e.label} = ${e.integer ? Math.round(v) : fmt(v)} ${e.unit || ''}`); };
      }
      return { g, kind: 'quantity', upd };
    }

    // --- layouts of named nodes: sequence, hierarchy, network, state machine
    nodeBox(g, id, label, x, y, w, h, role, shape) {
      const col = roleColor(role || 'b');
      const ng = mk('g', {}, g);
      if (shape === 'circle') mk('circle', { cx: x, cy: y, r: Math.min(w, h) / 2, fill: TH.panel, stroke: col, 'stroke-width': 3 }, ng);
      else mk('rect', { x: x - w / 2, y: y - h / 2, width: w, height: h, rx: 14, fill: TH.panel, stroke: col, 'stroke-width': 3 }, ng);
      const size = Math.min(22, (w - 16) / Math.max(4, label.length) / 0.54);
      richText(ng, label, { x, y: y + size * 0.35, 'font-size': size, fill: TH.ink, 'text-anchor': 'middle', 'font-weight': 600 });
      this.registerSub(id, { x: x - w / 2, y: y - h / 2, w, h });
      return ng;
    }

    draw_sequence(e) {
      const R = inset(this.L.box[e.id], 20), g = mk('g', {}, this.layers.blocks);
      const n = e.items.length, vertical = e.orientation === 'vertical';
      const nodes = {};
      e.items.forEach((it, i) => {
        const x = vertical ? R.x + R.w / 2 : R.x + (i + 0.5) * R.w / n, y = vertical ? R.y + (i + 0.5) * R.h / n : R.y + R.h / 2;
        const w = vertical ? Math.min(R.w, 420) : R.w / n - 40, h = vertical ? Math.min(110, R.h / n - (it.detail ? 64 : 26)) : Math.min(110, R.h * 0.5);
        nodes[it.id] = this.nodeBox(g, `${e.id}.${it.id}`, it.label, x, y, w, h, it.role);
        if (it.detail) mk('text', { x, y: y + h / 2 + 26, 'font-size': 17, fill: TH.muted, 'text-anchor': 'middle' }, nodes[it.id]).textContent = it.detail;
        if (i > 0) {
          const a = this.subBoxes[`${e.id}.${e.items[i - 1].id}`], b = this.subBoxes[`${e.id}.${it.id}`];
          const p = edgePoint({ ...center(a), box: a }, center(b)), q = edgePoint({ ...center(b), box: b }, center(a));
          const ag = mk('g', {}, nodes[it.id]);
          mk('line', { x1: p.x, y1: p.y, x2: q.x, y2: q.y, stroke: TH.muted, 'stroke-width': 3 }, ag); arrowHead(ag, p, q, TH.muted);
        }
      });
      return { g, kind: 'nodes', nodes };
    }

    draw_hierarchy(e) {
      const R = inset(this.L.box[e.id], 16), g = mk('g', {}, this.layers.blocks);
      const levels = [];
      (function walk(n, d) { (levels[d] = levels[d] || []).push(n); (n.children || []).forEach((c) => { c._p = n; walk(c, d + 1); }); })(e.root, 0);
      const nodes = {}, at = {};
      levels.forEach((row, d) => row.forEach((n, i) => {
        const x = R.x + (i + 0.5) * R.w / row.length, y = R.y + (d + 0.5) * R.h / levels.length;
        const w = Math.min(230, R.w / row.length - 14), h = Math.min(64, R.h / levels.length - 30);
        at[n.id] = { x, y, h };
        if (n._p) { const p = at[n._p.id]; mk('path', { d: `M${p.x} ${p.y + p.h / 2}C${p.x} ${(p.y + y) / 2} ${x} ${(p.y + y) / 2} ${x} ${y - h / 2}`, fill: 'none', stroke: TH.muted, 'stroke-width': 2.5 }, g); }
        nodes[n.id] = this.nodeBox(g, `${e.id}.${n.id}`, n.label, x, y, w, h, n.role || (d === 0 ? 'a' : 'b'));
      }));
      return { g, kind: 'nodes', nodes };
    }

    draw_network(e) {
      const R = inset(this.L.box[e.id], 20), g = mk('g', {}, this.layers.blocks);
      const L = e.layers.length, nodes = {}, at = {};
      e.layers.forEach((layer, li) => layer.nodes.forEach((n, i) => {
        at[n.id] = { x: R.x + (li + 0.5) * R.w / L, y: R.y + (i + 0.5) * R.h / layer.nodes.length };
      }));
      const edgeG = mk('g', {}, g);
      const edges = e.edges === 'full'
        ? e.layers.slice(1).flatMap((layer, li) => e.layers[li].nodes.flatMap((a) => layer.nodes.map((b) => [a.id, b.id])))
        : e.edges;
      const w = Math.min(200, R.w / L - 50);
      for (const [a, b] of edges) {
        const p = at[a], q = at[b];
        const x1 = p.x + w / 2, x2 = q.x - w / 2;
        mk('path', { d: `M${x1} ${p.y}C${(x1 + x2) / 2} ${p.y} ${(x1 + x2) / 2} ${q.y} ${x2} ${q.y}`, fill: 'none', stroke: TH.faint, 'stroke-width': 2.5 }, edgeG);
      }
      e.layers.forEach((layer, li) => {
        if (layer.label) mk('text', { x: R.x + (li + 0.5) * R.w / L, y: R.y - 2, 'font-size': 19, fill: TH.muted, 'text-anchor': 'middle' }, g).textContent = layer.label;
        layer.nodes.forEach((n) => { nodes[n.id] = this.nodeBox(g, `${e.id}.${n.id}`, n.label, at[n.id].x, at[n.id].y, w, Math.min(72, R.h / layer.nodes.length - 20), n.role || layer.role, n.shape); });
      });
      return { g, kind: 'nodes', nodes };
    }

    draw_state_machine(e) {
      const R = inset(this.L.box[e.id], 30), g = mk('g', {}, this.layers.blocks);
      const n = e.states.length, c = center(R), rx = R.w / 2 - 110, ry = R.h / 2 - 60, at = {};
      e.states.forEach((s, i) => { const a = Math.PI + (2 * Math.PI * i) / n; at[s.id] = { x: c.x + rx * Math.cos(a), y: c.y - ry * Math.sin(a) }; });
      if (e.layout === 'row') e.states.forEach((s, i) => { at[s.id] = { x: R.x + (i + 0.5) * R.w / n, y: c.y }; });
      const edges = {};
      for (const tr of e.transitions) {
        const p = at[tr.from], q = at[tr.to];
        const eg = mk('g', {}, g);
        const mx = (p.x + q.x) / 2, my = (p.y + q.y) / 2, dx = q.x - p.x, dy = q.y - p.y, len = Math.hypot(dx, dy) || 1;
        const bend = tr.bend === undefined ? 0.18 : tr.bend;
        const cx = mx - dy * bend, cy = my + dx * bend;
        const s = { x: p.x + (cx - p.x) * 95 / Math.hypot(cx - p.x, cy - p.y), y: p.y + (cy - p.y) * 95 / Math.hypot(cx - p.x, cy - p.y) };
        const t2 = { x: q.x + (cx - q.x) * 95 / Math.hypot(cx - q.x, cy - q.y), y: q.y + (cy - q.y) * 95 / Math.hypot(cx - q.x, cy - q.y) };
        mk('path', { d: `M${s.x} ${s.y}Q${cx} ${cy} ${t2.x} ${t2.y}`, fill: 'none', stroke: TH.muted, 'stroke-width': 3 }, eg);
        arrowHead(eg, { x: cx, y: cy }, t2, TH.muted);
        if (tr.label) mk('text', { x: (s.x + 2 * cx + t2.x) / 4, y: (s.y + 2 * cy + t2.y) / 4 - 8, 'font-size': 18, fill: TH.muted, 'text-anchor': 'middle' }, eg).textContent = tr.label;
        edges[`${tr.from}>${tr.to}`] = eg;
      }
      const nodes = {};
      e.states.forEach((s) => { nodes[s.id] = this.nodeBox(g, `${e.id}.${s.id}`, s.label, at[s.id].x, at[s.id].y, 170, 70, s.role || 'b'); });
      return { g, kind: 'states', nodes, edges };
    }

    // --- array of values with named pointers, one state per step (algorithm traces)
    draw_array(e) {
      const R = inset(this.L.box[e.id], 20), g = mk('g', {}, this.layers.blocks);
      const n = e.values.length, w = Math.min(90, R.w / n - 8), x0 = R.x + (R.w - n * (w + 8)) / 2, y = R.y + R.h * 0.35;
      const cells = e.values.map((v, i) => {
        const cg = mk('g', {}, g);
        const rect = mk('rect', { x: x0 + i * (w + 8), y, width: w, height: w, rx: 10, fill: TH.panel, stroke: TH.muted, 'stroke-width': 2.5 }, cg);
        mk('text', { x: x0 + i * (w + 8) + w / 2, y: y + w * 0.62, 'font-size': w * 0.4, fill: TH.ink, 'text-anchor': 'middle', 'font-weight': 600 }, cg).textContent = v;
        mk('text', { x: x0 + i * (w + 8) + w / 2, y: y - 12, 'font-size': 16, fill: TH.muted, 'text-anchor': 'middle' }, cg).textContent = i;
        return rect;
      });
      const pointers = {};
      for (const name of e.pointers || []) {
        const pg = mk('g', {}, g);
        mk('path', { d: 'M0 0l-12 22h24z', fill: roleColor(name.role), class: 'tri' }, pg);
        mk('text', { x: 0, y: 50, 'font-size': 20, fill: roleColor(name.role), 'text-anchor': 'middle', 'font-weight': 700 }, pg).textContent = name.name;
        pointers[name.name] = pg;
      }
      const note = mk('text', { x: R.x + R.w / 2, y: R.y + R.h - 10, 'font-size': 24, fill: TH.ink, 'text-anchor': 'middle' }, g);
      return { g, kind: 'array', cells, pointers, note, geom: { x0, w, y } };
    }

    // --- comparison: two panels of points, side by side
    draw_comparison(e) {
      const R = inset(this.L.box[e.id], 10), g = mk('g', {}, this.layers.blocks);
      const sides = [e.left, e.right], nodes = {};
      sides.forEach((s, i) => {
        const x = R.x + i * (R.w / 2 + 10), w = R.w / 2 - 10, col = roleColor(s.role || (i ? 'b' : 'a'));
        const sg = mk('g', {}, g);
        mk('rect', { x, y: R.y, width: w, height: R.h, rx: 18, fill: TH.panel, stroke: col, 'stroke-width': 3 }, sg);
        richText(sg, s.title, { x: x + 24, y: R.y + 46, 'font-size': 30, fill: col, 'font-weight': 700 });
        const longest = Math.max(...s.items.map((it) => it.length + 2));
        const size = Math.min(23, (w - 50) / (longest * 0.52));
        s.items.forEach((it, k) => richText(sg, '• ' + it, { x: x + 24, y: R.y + 100 + k * size * 1.9, 'font-size': size, fill: TH.ink }));
        nodes[i ? 'right' : 'left'] = sg;
        this.registerSub(`${e.id}.${i ? 'right' : 'left'}`, { x, y: R.y, w, h: R.h });
      });
      return { g, kind: 'nodes', nodes };
    }

    // --- table: rows of source values
    draw_table(e) {
      const R = inset(this.L.box[e.id], 14), g = mk('g', {}, this.layers.blocks);
      const rows = [e.header, ...e.rows], nr = rows.length, nc = e.header.length;
      const rh = Math.min(54, R.h / nr), cw = R.w / nc;
      const rowsG = rows.map((row, r) => {
        const rg = mk('g', {}, g);
        mk('rect', { x: R.x, y: R.y + r * rh, width: R.w, height: rh, fill: r === 0 ? TH.panel : 'none', stroke: TH.faint, 'stroke-width': 1 }, rg);
        row.forEach((cell, c) => richText(rg, String(cell), { x: R.x + (c + 0.5) * cw, y: R.y + r * rh + rh * 0.64, 'font-size': Math.min(22, rh * 0.45), fill: r === 0 ? TH.muted : TH.ink, 'text-anchor': 'middle', 'font-weight': r === 0 ? 700 : 500 }));
        if (r > 0) this.registerSub(`${e.id}.r${r}`, { x: R.x, y: R.y + r * rh, w: R.w, h: rh });
        return rg;
      });
      return { g, kind: 'table', rows: rowsG };
    }

    // --- flow: carriers moving along a path of element ids (or a loop container)
    draw_flow(e) {
      const g = mk('g', {}, this.layers.flows);
      let pts;
      if (e.along) {
        const c = this.L.els[e.along];
        if (c && c._loop) { const R = c._loop; pts = [{ x: R.x, y: R.y + R.h }, { x: R.x, y: R.y }, { x: R.x + R.w, y: R.y }, { x: R.x + R.w, y: R.y + R.h }, { x: R.x, y: R.y + R.h }]; }
      }
      if (!pts) pts = (e.path || []).map((id) => this.anchorPoint(id)).filter(Boolean).map((a) => ({ x: a.x, y: a.y }));
      if (e.reverse) pts = pts.slice().reverse();
      const seg = [], acc = [0];
      for (let i = 1; i < pts.length; i++) { const d = Math.hypot(pts[i].x - pts[i - 1].x, pts[i].y - pts[i - 1].y); seg.push(d); acc.push(acc[i - 1] + d); }
      const total = acc[acc.length - 1] || 1;
      const at = (f) => { const d = (((f % 1) + 1) % 1) * total; let i = 1; while (i < acc.length - 1 && acc[i] < d) i++; const p = (d - acc[i - 1]) / (seg[i - 1] || 1); return { x: lerp(pts[i - 1].x, pts[i].x, p), y: lerp(pts[i - 1].y, pts[i].y, p) }; };
      const n = e.carriers || 8;
      const dots = Array.from({ length: n }, () => mk('circle', { r: e.size || 9, fill: roleColor(e.role || 'a'), stroke: TH.bg, 'stroke-width': 1.5 }, g));
      return { g, kind: 'flow', dots, at, n };
    }

    // --- particles: many small entities with seeded motion, optional crossing and decay
    draw_particles(e) {
      const g = mk('g', {}, this.layers.flows);
      const home = this.L.box[e.from || e.in];
      const dest = e.to ? this.L.box[e.to] : null;
      const dots = Array.from({ length: e.count }, (_, i) => mk('circle', { r: e.size || 7, fill: roleColor(e.role || 'a') }, g));
      return { g, kind: 'particles', dots, home, dest };
    }

    // --- trajectory: paths integrated from a force law (classical, inverse square here)
    draw_trajectory(e) {
      const F = this.frames && this.frames[e.frame]; if (!F) return;
      const g = mk('g', {}, this.layers.flows);
      g.setAttribute('clip-path', F.clip);
      const paths = e.impact.map((b, i) => {
        const pts = integrate(e.law, e.params, b, e.x0, e.steps || 1600);
        const d = pts.map((p, k) => `${k ? 'L' : 'M'}${F.proj(p).x.toFixed(1)} ${F.proj(p).y.toFixed(1)}`).join('');
        const path = mk('path', { d, fill: 'none', stroke: roleColor(e.role || 'a'), 'stroke-width': 3, 'stroke-opacity': 0.9 }, g);
        const dot = mk('circle', { r: 7, fill: roleColor(e.role || 'a') }, g);
        const end = pts[pts.length - 1], prev = pts[pts.length - 40];
        const angle = Math.atan2(end[1] - prev[1], end[0] - prev[0]) * 180 / Math.PI;
        return { path, dot, pts, angle };
      });
      if (e.show_angles) paths.forEach((p) => { const q = F.proj(p.pts[p.pts.length - 1]); p.tag = mk('text', { x: q.x + 8, y: q.y, 'font-size': 18, fill: TH.muted }, g); p.tag.textContent = `${Math.round(Math.abs(p.angle))}°`; });
      return { g, kind: 'trajectory', paths, F };
    }

    // ------------------------------------------------------------------ frame at time t
    render(t) {
      const { spec, ops } = this;
      const tau = modelTime(spec, ops, t); this._tau = tau;
      const scope = scopeAt(spec, tau);
      const st = {};
      const S = (id) => (st[id] = st[id] || { op: spec.elements.find((e) => e.id === id)?.initial === 'shown' ? 1 : 0, draw: spec.elements.find((e) => e.id === id)?.initial === 'shown' ? 1 : 0, hl: 0, role: null, step: 0, active: null, emit: 0, dim: 0, move: null });
      for (const e of spec.elements) S(e.id);
      let focus = null;
      for (const op of ops) {
        if (t < op.start) break;
        const p = ease(clamp((op.dur ? (t - op.start) / op.dur : 1)));
        for (const id of op.targets || (op.target ? [op.target] : [])) {
          const base = id.split('.')[0], s = S(base);
          switch (op.op) {
            case 'show': if (id === base) { s.op = Math.max(s.op, p); s.draw = 1; } else { (s.subShow = s.subShow || {})[id] = p; s.op = 1; s.draw = 1; } break;
            case 'draw': s.op = 1; s.draw = Math.max(s.draw, p); break;
            case 'hide': s.op = Math.min(s.op, 1 - p); break;
            case 'highlight': s.hl = (t - op.start) < op.dur + 1.6 ? 1 : 0; s.hlId = id; break;
            case 'set_role': if (p >= 0.5) s.role = op.role; break;
            case 'step': s.step = op.value !== undefined ? op.value : s.step + (p > 0 && !s['_s' + op.i] ? (s['_s' + op.i] = 1) : 0); s.active = op.state || s.active; s.note = op.note || s.note; break;
            case 'emit': s.emit = 1; s.op = 1; break;
            case 'stop': s.emit = 0; break;
            case 'move': s.move = { to: op.to, p }; break;
            case 'focus': focus = { ids: op.targets, p }; break;
            case 'unfocus': focus = null; break;
          }
        }
        if (op.op === 'unfocus') focus = null;
      }
      for (const e of spec.elements) this.apply(e, st[e.id], scope, tau, t, focus);
      // Connectors marked dynamic follow a moving end (a spring on an oscillating mass).
      for (const e of spec.elements) if (e.type === 'connector' && e.dynamic) {
        const n = this.nodes[e.id], tgt = this.nodes[e.to]; if (!n || !tgt) continue;
        const m = /translate\(([-\d.]+) ([-\d.]+)\)/.exec(tgt.g.getAttribute('transform') || '');
        const dx = m ? Number(m[1]) : 0, dy = m ? Number(m[2]) : 0;
        const q = { x: n.p2.x + dx, y: n.p2.y + dy };
        n.path.setAttribute('d', e.style === 'spring' ? springPath(n.p1, q, 9) : `M${n.p1.x} ${n.p1.y}L${q.x} ${q.y}`);
        n.path.removeAttribute('stroke-dasharray');
      }
      // Caption: the current cue, with the spoken part brighter.
      const cue = Object.values(this.cues).find((c) => t >= c.start && t < c.start + c.dur) || null;
      const text = cue ? cue.text : '';
      let lines = wrap(text, 100), size = 27;
      if (lines.length > 2) { lines = wrap(text, 122); size = 22; }
      this.caption.setAttribute('font-size', size); this.caption2.setAttribute('font-size', size);
      this.caption.textContent = lines[0] || ''; this.caption2.textContent = lines.slice(1).join(' ');
      return { tau, cue };
    }

    apply(e, s, scope, tau, t, focus) {
      const n = this.nodes[e.id]; if (!n || !n.g) return;
      let op = s.op;
      if (focus && focus.p > 0 && !focus.ids.some((f) => f.split('.')[0] === e.id) && e.type !== 'container') op *= 1 - 0.7 * focus.p;
      n.g.setAttribute('opacity', op.toFixed(3));
      n.g.style.display = op <= 0.001 ? 'none' : '';
      if (op <= 0.001) return;
      const role = s.role || e.role;
      if (n.kind === 'entity' && n.symbol === 'switch') {
        const arm = n.sg.querySelector('.arm'); const closed = s.step >= 1;
        arm.setAttribute('d', closed ? 'M-22 0L22 0' : 'M-22 0L18 -24');
      }
      if (n.kind === 'entity' && n.symbol) { n.g.setAttribute('opacity', op.toFixed(3)); return; }
      if (n.kind === 'entity') {
        if (s.role) { const c = roleColor(s.role); n.shape.setAttribute(e.shape === 'box' || e.shape === 'ring' ? 'stroke' : 'fill', c); }
        let dx = 0, dy = 0;
        if (s.move) { const target = this.anchorPoint(s.move.to); if (target) { dx = (target.x - n.base.x) * s.move.p; dy = (target.y - n.base.y) * s.move.p; } }
        if (e.motion) { const v = evaluate(e.motion.expr, scope); if (e.motion.axis === 'x') dx += v * (e.motion.scale || 1); else dy -= v * (e.motion.scale || 1); }
        n.g.setAttribute('transform', `translate(${dx.toFixed(1)} ${dy.toFixed(1)})`);
        n.shape.setAttribute('stroke-width', s.hl ? 7 : (e.shape === 'box' || e.shape === 'ring' ? 3 : 2));
        if (s.hl) n.shape.setAttribute('stroke', roleColor('highlight'));
      } else if (n.kind === 'connector') {
        n.path.setAttribute('stroke-dasharray', e.style === 'dashed' ? '10 8' : `${n.len * s.draw} ${n.len + 10}`);
        if (n.head) n.head.setAttribute('opacity', s.draw > 0.97 ? 1 : 0);
        if (s.role) n.path.setAttribute('stroke', roleColor(s.role));
      } else if (n.kind === 'vector') {
        const parts = n.parts.length, total = parts + 1, k = s.draw * total;
        n.parts.forEach((p, i) => p.setAttribute('opacity', clamp(k - i)));
        n.line.setAttribute('stroke-dasharray', `${n.len * clamp(k - parts)} ${n.len + 10}`);
        n.head.setAttribute('opacity', k >= total - 0.02 ? 1 : 0);
      } else if (n.kind === 'expression') {
        const shown = Math.max(1, s.step || 1);
        n.lines.forEach((l, i) => l.setAttribute('opacity', i + 1 < shown ? 0.4 : i + 1 === shown ? 1 : 0));
      } else if (n.kind === 'quantity') {
        n.upd(evaluate(e.var, scope));
      } else if (n.kind === 'plot') {
        for (const ser of n.series) {
          if (ser.path) {
            const s2 = ser.s, X = e.x, steps = 220, upto = s2.follow_clock ? clamp((tau - X.min) / (X.max - X.min)) : s.draw;
            let d = '';
            for (let i = 0; i <= steps * upto; i++) { const x = X.min + (X.max - X.min) * i / steps; const y = evaluate(s2.expr, this.scopeFor(x, s2.var || 't')); d += `${i ? 'L' : 'M'}${n.sx(x).toFixed(1)} ${n.sy(clamp(y, e.y.min - 1e9, e.y.max + 1e9)).toFixed(1)}`; }
            ser.path.setAttribute('d', d || 'M0 0');
          }
          if (ser.steps) ser.steps.setAttribute('opacity', s.step >= 1 ? 1 : 0);
          if (ser.bars) ser.bars.forEach((b, i) => b.r.setAttribute('opacity', clamp(s.draw * ser.bars.length - i)));
          if (ser.dots) { ser.dots.forEach((d, i) => d.setAttribute('opacity', clamp(s.draw * ser.dots.length - i))); if (ser.fit) ser.fit.setAttribute('opacity', s.step >= 1 ? 1 : 0); }
        }
        if (n.cursor) {
          const x = evaluate(e.cursor.x || 't', scope), y = evaluate(e.cursor.y, scope);
          n.cursor.setAttribute('cx', n.sx(x)); n.cursor.setAttribute('cy', n.sy(y));
          n.cursorText.setAttribute('x', n.sx(x) + 14); n.cursorText.setAttribute('y', n.sy(y) - 14);
          setRich(n.cursorText, e.cursor.label ? `${e.cursor.label} = ${fmt(y)}` : '');
        }
        n.marks.forEach((m) => m.mg.setAttribute('opacity', s.subShow && s.subShow[`${e.id}.${m.id}`] !== undefined ? s.subShow[`${e.id}.${m.id}`] : 0));
      } else if (n.kind === 'nodes' || n.kind === 'states') {
        const ids = Object.keys(n.nodes);
        const anySub = s.subShow && Object.keys(s.subShow).length;
        ids.forEach((id, i) => {
          let o = 1;
          if (anySub) o = s.subShow[`${e.id}.${id}`] !== undefined ? s.subShow[`${e.id}.${id}`] : 0;
          else if (e.reveal === 'progressive') o = clamp(s.draw * ids.length - i);
          n.nodes[id].setAttribute('opacity', o);
          const rect = n.nodes[id].firstChild;
          const on = (s.active && s.active === id) || (s.hl && s.hlId === `${e.id}.${id}`);
          rect.setAttribute('stroke-width', on ? 7 : 3);
          rect.setAttribute('stroke', on ? roleColor('highlight') : roleColor((findNode(e, id) || {}).role || (n.kind === 'states' ? 'b' : 'b')));
        });
      } else if (n.kind === 'polygon') {
        const ang = e.rotate ? evaluate(e.rotate, scope) * Math.PI / 180 : 0, sc = e.scale ? evaluate(e.scale, scope) : 1;
        const pts = e.points.map(([x, y]) => [sc * (x * Math.cos(ang) - y * Math.sin(ang)), sc * (x * Math.sin(ang) + y * Math.cos(ang))]);
        n.path.setAttribute('d', n.toD(pts));
        n.tags.forEach((tg, i) => { const q = n.F.proj(pts[i]); tg.setAttribute('x', q.x + 10); tg.setAttribute('y', q.y - 10); });
      } else if (n.kind === 'array') {
        const stp = e.steps[Math.min(e.steps.length - 1, Math.max(0, s.step))];
        if (stp && stp.values) n.cells.forEach((c, i) => { c.nextSibling.textContent = stp.values[i] === null || stp.values[i] === undefined ? '' : stp.values[i]; });
        for (const [name, pg] of Object.entries(n.pointers)) {
          const i = stp && stp.pointers ? stp.pointers[name] : undefined;
          pg.style.display = i === undefined ? 'none' : '';
          if (i !== undefined) pg.setAttribute('transform', `translate(${n.geom.x0 + i * (n.geom.w + 8) + n.geom.w / 2} ${n.geom.y + n.geom.w + 12})`);
        }
        n.cells.forEach((c, i) => { const out = stp && stp.discard && stp.discard.includes(i); const hit = stp && stp.found === i; c.setAttribute('opacity', out ? 0.3 : 1); c.setAttribute('stroke', hit ? roleColor('positive') : TH.muted); c.setAttribute('stroke-width', hit ? 6 : 2.5); });
        n.note.textContent = (stp && stp.note) || '';
      } else if (n.kind === 'table') {
        n.rows.forEach((r, i) => r.setAttribute('opacity', i === 0 ? 1 : (e.reveal === 'progressive' ? clamp(s.draw * (n.rows.length - 1) - (i - 1)) : 1)));
      } else if (n.kind === 'flow') {
        const speed = e.speed === undefined ? 0.12 : evaluate(e.speed, scope);
        const clockT = e.use_clock ? tau : t;
        n.dots.forEach((d, i) => {
          if (!s.emit) { d.style.display = 'none'; return; }
          d.style.display = '';
          const f = (i / n.n) + clockT * speed;
          const p = n.at(f); d.setAttribute('cx', p.x); d.setAttribute('cy', p.y);
          // Carriers between named nodes pass behind the nodes, so labels stay readable.
          if (e.path) d.setAttribute('opacity', e.path.some((id) => { const b = this.subBoxes && this.subBoxes[id]; return b && p.x > b.x && p.x < b.x + b.w && p.y > b.y && p.y < b.y + b.h; }) ? 0 : 1);
          const frac = ((f % 1) + 1) % 1;
          if (e.change) { const c = e.change.find((ch) => frac >= ch.from && frac < ch.to); d.setAttribute('fill', roleColor(c ? c.role : e.role)); }
        });
      } else if (n.kind === 'particles') {
        const H = inset(n.home, 24), D = n.dest ? inset(n.dest, 24) : null;
        const crossed = e.cross ? clamp(evaluate(e.cross, scope)) : 0;
        n.dots.forEach((d, i) => {
          const u = rand(i + 1), v = rand(i + 101), ph = rand(i + 201) * 6.28;
          const jx = Math.sin(t * (0.6 + u) + ph) * 0.06, jy = Math.cos(t * (0.5 + v) + ph) * 0.06;
          let R = H, k = 0;
          if (D && rand(i + 301) < crossed) { R = D; k = 1; }
          const x = R.x + clamp(u + jx, 0.02, 0.98) * R.w, y = R.y + clamp(v + jy, 0.02, 0.98) * R.h;
          d.setAttribute('cx', x); d.setAttribute('cy', y);
          if (e.decay) {
            const life = -Math.log(1 - rand(i + 401) * 0.9999) / evaluate(e.decay, scope);
            const gone = tau > life;
            d.setAttribute('fill', roleColor(gone ? (e.decayed_role || 'muted') : (s.role || e.role)));
            d.setAttribute('r', gone ? (e.size || 7) * 0.6 : (e.size || 7));
          } else d.setAttribute('fill', roleColor(k && e.crossed_role ? e.crossed_role : (s.role || e.role)));
        });
      } else if (n.kind === 'trajectory') {
        const upto = e.use_clock ? clamp(tau / (this.spec.model?.clock?.to || 1)) : s.draw;
        n.paths.forEach((p) => {
          const len = p.path.getTotalLength ? p.path.getTotalLength() : 1000;
          p.path.setAttribute('stroke-dasharray', `${len * upto} ${len + 10}`);
          const q = p.path.getPointAtLength ? p.path.getPointAtLength(len * upto) : { x: 0, y: 0 };
          p.dot.setAttribute('cx', q.x); p.dot.setAttribute('cy', q.y);
          if (p.tag) p.tag.setAttribute('opacity', upto > 0.98 ? 1 : 0);
        });
      }
    }
  }

  function findNode(e, id) {
    if (e.items) return e.items.find((i) => i.id === id);
    if (e.states) return e.states.find((i) => i.id === id);
    if (e.layers) for (const l of e.layers) { const n = l.nodes.find((i) => i.id === id); if (n) return { ...n, role: n.role || l.role }; }
    if (e.root) { let f = null; (function w(n) { if (n.id === id) f = n; (n.children || []).forEach(w); })(e.root); return f; }
    return null;
  }

  function integrate(law, P, b, x0, steps) {
    // Classical inverse square repulsion from a fixed centre at the origin (Rutherford scattering).
    let x = x0, y = b, vx = P.v0, vy = 0;
    const out = [[x, y]], dt = P.dt || 0.004;
    for (let i = 0; i < steps; i++) {
      const r2 = x * x + y * y, r = Math.sqrt(r2) + 1e-9;
      const a = law === 'inverse_square_repulsive' ? P.k / r2 : -P.k / r2;
      vx += a * x / r * dt; vy += a * y / r * dt; x += vx * dt; y += vy * dt;
      if (i % 4 === 0) out.push([x, y]);
      if (Math.abs(x) > P.limit || Math.abs(y) > P.limit) break;
    }
    return out;
  }

  function niceTicks(a, b) {
    const span = b - a, raw = span / 5, mag = 10 ** Math.floor(Math.log10(raw)), step = [1, 2, 5, 10].map((m) => m * mag).find((s) => span / s <= 6);
    const out = []; for (let v = Math.ceil(a / step) * step; v <= b + 1e-9; v += step) out.push(Math.round(v / step) * step);
    return out;
  }
  function wrap(text, n) { const out = []; let cur = ''; for (const w of text.split(/\s+/)) { if ((cur + ' ' + w).trim().length > n) { out.push(cur.trim()); cur = w; } else cur += ' ' + w; } if (cur.trim()) out.push(cur.trim()); return out; }
  function overlaps(a, b) { return a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h; }
  function edgePoint(a, b) {
    const r = a.box; if (!r) return { x: a.x, y: a.y };
    const dx = b.x - a.x, dy = b.y - a.y; if (!dx && !dy) return { x: a.x, y: a.y };
    const sx = (r.w / 2) / Math.abs(dx || 1e-9), sy = (r.h / 2) / Math.abs(dy || 1e-9), s = Math.min(sx, sy);
    return { x: a.x + dx * s, y: a.y + dy * s };
  }
  function arrowHead(g, p, q, col, size = 14) {
    const a = Math.atan2(q.y - p.y, q.x - p.x);
    return mk('path', { d: `M${q.x} ${q.y}L${q.x - size * Math.cos(a - 0.4)} ${q.y - size * Math.sin(a - 0.4)}L${q.x - size * Math.cos(a + 0.4)} ${q.y - size * Math.sin(a + 0.4)}Z`, fill: col }, g);
  }
  function springPath(p, q, coils) {
    const dx = q.x - p.x, dy = q.y - p.y, len = Math.hypot(dx, dy), nx = -dy / len, ny = dx / len;
    let d = `M${p.x} ${p.y}`;
    for (let i = 1; i < coils * 2; i++) { const f = i / (coils * 2), s = i % 2 ? 14 : -14; d += `L${p.x + dx * f + nx * s} ${p.y + dy * f + ny * s}`; }
    return d + `L${q.x} ${q.y}`;
  }

  // ------------------------------------------------------------------ player
  function mount(host, spec, options = {}) {
    host.innerHTML = '';
    const svg = mk('svg', { width: '100%', role: 'img', 'aria-label': spec.title }, host);
    const comp = new Composition(svg, spec, options);
    const params = new URLSearchParams(location.search);
    const bar = document.createElement('div'); bar.className = 'bar'; host.appendChild(bar);
    bar.innerHTML = `<button class="play">Play</button><input class="scrub" type="range" min="0" max="${comp.total.toFixed(2)}" step="0.01" value="0"><span class="time"></span>
      <select class="level">${['beginner', 'intermediate', 'university', 'advanced', 'professional'].map((l) => `<option ${l === comp.level ? 'selected' : ''}>${l}</option>`).join('')}</select>
      <select class="theme"><option value="board">board theme</option><option value="paper">paper theme</option></select>`;
    let t = Number(params.get('t') || 0), playing = false, last = 0;
    if (params.get('cue') && comp.cues[params.get('cue')]) { const c = comp.cues[params.get('cue')]; t = c.start + c.dur - 0.2; }
    const scrub = bar.querySelector('.scrub'), time = bar.querySelector('.time'), play = bar.querySelector('.play');
    const show = () => { comp.render(t); scrub.value = t; time.textContent = `${t.toFixed(1)} / ${comp.total.toFixed(1)} s`; };
    const frame = (now) => { if (!playing) return; t += (now - last) / 1000; last = now; if (t >= comp.total) { t = comp.total; playing = false; play.textContent = 'Play'; } show(); requestAnimationFrame(frame); };
    play.onclick = () => { playing = !playing; play.textContent = playing ? 'Pause' : 'Play'; last = performance.now(); if (t >= comp.total) t = 0; requestAnimationFrame(frame); };
    scrub.oninput = () => { t = Number(scrub.value); show(); };
    bar.querySelector('.level').onchange = (ev) => { mount(host, spec, { ...options, level: ev.target.value }); };
    bar.querySelector('.theme').onchange = (ev) => { mount(host, spec, { ...options, theme: ev.target.value }); };
    bar.querySelector('.theme').value = options.theme || 'board';
    show();
    window.__composition = comp;
    return comp;
  }

  window.SlideShiftCompose = { mount, Composition, evaluate, narrationTimes };
})();
