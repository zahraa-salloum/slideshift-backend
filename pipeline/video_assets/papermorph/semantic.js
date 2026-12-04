/* The trusted renderer for version 1 of the source-grounded scene envelope. */
function SS_SEMANTIC(panelGroup, scene, D) {
  if (scene.version !== 1) throw Error('Unsupported semantic scene version');
  const g = G(panelGroup);
  function label(text, x, y, size = 28, fill = COL.chalk, anchor = 'middle') {
    return T(g, text, {x, y, size, fill, anchor, weight: 650});
  }
  function trace(points, color = COL.chalk, width = 5) {
    return path(g, points, {fill: 'none', stroke: color, 'stroke-width': width,
      'stroke-linecap': 'round', 'stroke-linejoin': 'round'});
  }
  function rect(x, y, width, height, color = COL.faint, fill = COL.board) {
    return mk('rect', {x, y, width, height, rx: 16, stroke: color, fill, 'stroke-width': 3}, g);
  }
  function moveLine(x1, x2, y, color = COL.task) {
    return trace('M' + x1 + ' ' + y + 'H' + x2 + 'm-12 -10l12 10 -12 10', color, 5);
  }

  if (scene.system === 'visual') {
    // The general explanatory visual (pipeline/visual_scene.py): ten reusable parts on a 100 x 100 grid, revealed
    // and changed by steps timed to the narration. Positions are the model's rough plan; drawing is code's.
    mk('rect', {x: 150, y: 165, width: 1300, height: 640, rx: 22, fill: COL.board, stroke: COL.faint, 'stroke-width': 2}, g);
    const X = v => 170 + v * 12.6, Y = v => 180 + v * 6.1, R = v => Math.max(6, v * 6.1), W = v => Math.max(20, v * 12.6);
    // Tones that contrast in every theme: a theme's accent can be pale, so negative takes the ink colour.
    const lum = hex => { const m = String(hex).match(/[0-9a-f]{2}/gi); if (!m || m.length < 3) return .5;
      const [r, g2, b] = m.slice(0, 3).map(v => { const c = parseInt(v, 16) / 255; return c <= .03928 ? c / 12.92 : ((c + .055) / 1.055) ** 2.4; });
      return .2126 * r + .7152 * g2 + .0722 * b; };
    const contrast = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + .05) / (y + .05); };
    const strong = c => contrast(c, COL.board) >= 2.2 ? c : COL.chalk;
    const TONE = {positive: COL.task, negative: COL.chalk, neutral: COL.dim, accent: strong(COL.bad), muted: COL.faint};
    const tone = t => TONE[t] || COL.dim;
    const byId = {}, groups = {}, live = {};
    scene.parts.forEach(p => { byId[p.id] = p; });
    const ui = mk('g', {'data-role': 'ui'}, g);
    const text = (parent, s, x, y, size = 26, fill = COL.chalk, anchor = 'middle', weight = 650) =>
      T(parent, s, {x, y, size, fill, anchor, weight});
    // Words broken into lines that fit a width (box text overflowed its box, LLM deck run 21732bae9bf0).
    function wrapLines(s, width, size) {
      const max = Math.max(6, Math.floor(width / (size * .56))), out = [];
      String(s || '').split(/\s+/).filter(Boolean).forEach(w => {
        const last = out[out.length - 1];
        if (last && (last + ' ' + w).length <= max) out[out.length - 1] = last + ' ' + w; else out.push(w);
      });
      return out;
    }
    function wrapped(parent, s, x, y, width, size = 26, fill = COL.chalk, anchor = 'middle', weight = 650) {
      let lines = wrapLines(s, width, size);
      if (lines.length > 2) { size = Math.max(18, size * .82); lines = wrapLines(s, width, size); }
      const lh = size * 1.18, top = y - (lines.length - 1) * lh / 2;
      lines.forEach((line, k) => text(parent, line, x, top + k * lh, size, fill, anchor, weight));
      return lines.length * lh;
    }
    function glyph(parent, x, y, r, sign, color) {
      mk('circle', {cx: x, cy: y, r, fill: color, stroke: COL.board, 'stroke-width': Math.max(2, r * .08)}, parent);
      const fs = Math.max(11, Math.min(r * 1.0, r * 1.4 / Math.max(1, String(sign || '').length * .62)));   // "ATP" fits
      if (sign) text(parent, sign === '-' ? '−' : sign, x, y + fs * .36, fs, COL.board, 'middle', 800);
    }
    function arrowLine(parent, x1, y1, x2, y2) {
      path(parent, 'M' + x1 + ' ' + y1 + 'L' + x2 + ' ' + y2, {stroke: COL.chalk, 'stroke-width': 3});
      const dx = x2 - x1, dy = y2 - y1, l = Math.hypot(dx, dy) || 1, ux = dx / l, uy = dy / l;
      path(parent, 'M' + x2 + ' ' + y2 + 'l' + (-ux * 16 - uy * 8) + ' ' + (-uy * 16 + ux * 8) + 'M' + x2 + ' ' + y2 +
        'l' + (-ux * 16 + uy * 8) + ' ' + (-uy * 16 - ux * 8), {stroke: COL.chalk, 'stroke-width': 3});
    }
    // A circle node is wide enough for its label (a stage name overflowed a small circle).
    const circleR = (p, w, h) => Math.max(Math.min(w, h) / 2 + 10, Math.min(String(p.text || '').length * 7.6 + 16, 120));
    function extent(p) {
      // Half width and half height of a part, for stopping arrows at its edge.
      if (p.kind === 'particle' && p.crowd) { const half = Math.max(40, W(p.size || 16) / 2); return [half, Math.min(half, 150)]; }
      if (p.kind === 'particle') return [Math.min(34, R(p.size)), Math.min(34, R(p.size))];
      if (['ring', 'cluster'].includes(p.kind)) return [R(p.size), R(p.size)];
      if (p.kind === 'box') { const slab = p.size <= 10 && p.shape === 'rect', w = slab ? Math.max(26, W(p.size) * .4) : W(p.size);
        const h = slab ? 420 : Math.max(80, wrapLines(p.text, w - 28, 26).length * 31 + 34, Math.min(200, w * .45));
        return p.shape === 'diamond' ? [w / 2, h * .7] : p.shape === 'circle' ? [circleR(p, w, h), circleR(p, w, h)] : [w / 2, h / 2]; }
      if (p.kind === 'card') return [Math.max(280, W(p.size || 22)) / 2, (p.sign ? 70 : 20) + 40 + p.rows.length * 35];
      if (p.kind === 'grid') { const cols = Math.max(1, ...p.cells.map(r => r.length)), w = W(p.size || 50), ch = Math.min(110, Math.max(54, w / cols * .55));
        return [w / 2, p.cells.length * ch / 2]; }
      if (p.kind === 'code') return [W(p.size || 60) / 2, (p.lines.length * 40 + 36) / 2];
      if (p.kind === 'image') { const w = W(p.size || 55); return [w / 2, Math.min(540, w * .72) / 2]; }
      if (p.kind === 'equation') return [Math.min(560, W(p.size || 60) / 2), 60];
      return [30, 30];
    }
    function centre(id, toward) {
      const p = byId[id];
      if (!p) return [800, 480, 0];
      if (p.kind === 'arrow' || p.kind === 'path') {        // a label points at the middle of a line
        const a = p.from && byId[p.from] ? [X(byId[p.from].x), Y(byId[p.from].y)] : [X(p.start[0] ?? 10), Y(p.start[1] ?? 50)];
        const b = p.to && byId[p.to] ? [X(byId[p.to].x), Y(byId[p.to].y)] : [X(p.end[0] ?? 90), Y(p.end[1] ?? 50)];
        return [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2, 6];
      }
      const [hw, hh] = extent(p), x = X(p.x), y = Y(p.y);
      if (!toward) return [x, y, Math.max(hw, hh)];
      const dx = toward[0] - x, dy = toward[1] - y, len = Math.hypot(dx, dy) || 1, ux = Math.abs(dx / len), uy = Math.abs(dy / len);
      const round = ['particle', 'ring', 'cluster'].includes(p.kind) || p.shape === 'circle';
      return [x, y, round ? hw : Math.min(ux > 1e-6 ? hw / ux : 1e9, uy > 1e-6 ? hh / uy : 1e9)];
    }
    function draw(p, count) {
      const el = groups[p.id];
      while (el.firstChild) el.removeChild(el.firstChild);
      const x = X(p.x), y = Y(p.y), c = tone(p.tone);
      if (p.kind === 'particle' && p.crowd) {
        // A crowd: particles spread over an area on a sunflower spiral (even, never overlapping), more or fewer.
        const n = Math.max(1, Math.min(12, count ?? p.count ?? 6));
        (p._spots || []).slice(0, n).forEach(([sx, sy]) => glyph(el, sx, sy, 19, p.sign, c));
      } else if (p.kind === 'particle') glyph(el, x, y, Math.min(34, R(p.size)), p.sign, c);
      else if (p.kind === 'cluster') {
        const list = [];
        const members = p.members.map(m => ({...m, left: m.count}));
        while (members.some(m => m.left > 0)) members.forEach(m => { if (m.left > 0) { list.push(m); m.left--; } });
        // Packed on a hexagonal grid, nearest the centre first: touching, never overlapping.
        const shown = count == null ? list : list.slice(0, count), N = Math.max(1, shown.length);
        const pr = Math.max(16, Math.min(46, R(p.size) * 1.6 / Math.sqrt(N))), d = pr * 2.04, spots = [];
        for (let i = -6; i <= 6; i++) for (let j = -6; j <= 6; j++) {
          const sx = (i + j / 2) * d, sy = j * d * .866;
          spots.push([sx, sy, Math.hypot(sx, sy) + (i * 7 + j * 3) * 1e-3]);
        }
        spots.sort((a, b) => a[2] - b[2]);
        shown.forEach((m, k) => glyph(el, x + spots[k][0], y + spots[k][1], pr, m.sign, tone(m.tone)));
      } else if (p.kind === 'ring') {
        const r = R(p.size), n = count ?? p.count ?? 0;
        mk('circle', {cx: x, cy: y, r, fill: 'none', stroke: c, 'stroke-width': 3, 'stroke-dasharray': '10 8'}, el);
        for (let k = 0; k < n; k++) {
          const a = -Math.PI / 2 + 2 * Math.PI * k / n;
          glyph(el, x + r * Math.cos(a), y + r * Math.sin(a), 18, p.sign || '-', p.tone === 'neutral' ? COL.whole : c);
        }
        if (p.text) text(el, p.text, x, y - r - 14, 24, COL.dim);
      } else if (p.kind === 'box') {
        // A narrow box is a slab (a foil, a membrane, a wall): tall, its label above it.
        const slab = p.size <= 10 && p.shape === 'rect', w = slab ? Math.max(26, W(p.size) * .4) : W(p.size);
        const need = slab ? 0 : wrapLines(p.text, w - 28, 26).length * 31 + 34;
        const h = slab ? 420 : Math.max(80, need, Math.min(200, w * .45));
        const body = {fill: c, 'fill-opacity': .18, stroke: c, 'stroke-width': 3};
        if (p.shape === 'diamond') path(el, 'M' + x + ' ' + (y - h * .7) + 'L' + (x + w / 2) + ' ' + y + 'L' + x + ' ' + (y + h * .7) +
          'L' + (x - w / 2) + ' ' + y + 'Z', body);
        else if (p.shape === 'circle') mk('circle', {cx: x, cy: y, r: circleR(p, w, h), ...body}, el);
        else if (p.shape === 'cylinder') {
          mk('rect', {x: x - w / 2, y: y - h / 2 + 14, width: w, height: h - 14, ...body}, el);
          mk('ellipse', {cx: x, cy: y - h / 2 + 14, rx: w / 2, ry: 16, ...body, 'fill-opacity': .3}, el);
        } else mk('rect', {x: x - w / 2, y: y - h / 2, width: w, height: h, rx: p.shape === 'round' ? h / 2 : 12, ...body}, el);
        if (p.text && (slab || p.label_top)) text(el, p.text, x, y - (p.shape === 'circle' ? circleR(p, w, h) : p.shape === 'diamond' ? h * .7 : h / 2) - 18, 26);
        else if (p.text) wrapped(el, p.text, x, y + 9, p.shape === 'circle' ? circleR(p, w, h) * 1.5 : p.shape === 'diamond' ? w * .62 : w - 28, 26);
      } else if (p.kind === 'label') {
        // The text sits on the far side of its point from the target; the pointer stops at the text's edge.
        let anchor = 'middle', ex = x, ey = y + 8;
        const target = p.to && byId[p.to];
        if (target && target.kind === 'image' && p.point && p.point.length === 2) {
          // A part of a real image: a dot on it, a line to the label in the margin.
          const [hw, hh] = extent(target), px = X(target.x) - hw + 2 * hw * p.point[0] / 100, py = Y(target.y) - hh + 2 * hh * p.point[1] / 100;
          anchor = x < px ? 'end' : 'start';
          ex = x + (x < px ? 10 : -10); ey = y - 9;
          mk('circle', {cx: px, cy: py, r: 9, fill: COL.task, stroke: COL.board, 'stroke-width': 3}, el);
          path(el, 'M' + px + ' ' + py + 'L' + ex + ' ' + ey, {stroke: COL.task, 'stroke-width': 3});
          text(el, p.text, x, y, 26, COL.chalk, anchor);
          return;
        }
        if (p.to && byId[p.to]) {
          const [tx, ty, reach] = centre(p.to, [x, y]), dx = x - tx, dy = y - ty, len = Math.hypot(dx, dy) || 1;
          if (Math.abs(dx) > Math.abs(dy) * .6) { anchor = dx > 0 ? 'start' : 'end'; ex = x + (dx > 0 ? -10 : 10); ey = y - 9; }
          else { ey = dy > 0 ? y - 30 : y + 10; }
          path(el, 'M' + (tx + dx / len * (reach + 6)) + ' ' + (ty + dy / len * (reach + 6)) + 'L' + ex + ' ' + ey,
            {stroke: COL.task, 'stroke-width': 3});
        }
        const tl = text(el, p.text, x, y, 28, COL.chalk, anchor);
        try {                                         // inside the board: a left label ran past its edge
          const b = tl.getBBox(), at = tl._st || {x: 0}, left = b.x + (at.x || 0), right = left + b.width;
          if (left < 160) put(tl, {x: (at.x || 0) + 160 - left}); else if (right > 1440) put(tl, {x: (at.x || 0) - (right - 1440)});
        } catch (e) { /* not laid out */ }
      } else if (p.kind === 'arrow' || p.kind === 'path') {
        const a0 = p.from ? [X(byId[p.from]?.x ?? 50), Y(byId[p.from]?.y ?? 50)] : [X(p.start[0] ?? 10), Y(p.start[1] ?? 50)];
        const b0 = p.to ? [X(byId[p.to]?.x ?? 50), Y(byId[p.to]?.y ?? 50)] : [X(p.end[0] ?? 90), Y(p.end[1] ?? 50)];
        const [ax, ay, ra] = p.from ? centre(p.from, b0) : [...a0, 0];
        let [bx, by, rb] = p.to ? centre(p.to, a0) : [...b0, 0];
        const dx = bx - ax, dy = by - ay, len = Math.hypot(dx, dy) || 1, ux = dx / len, uy = dy / len;
        const sx = ax + ux * ra, sy = ay + uy * ra, ex = bx - ux * rb, ey = by - uy * rb;
        const qx = (sx + ex) / 2 - uy * p.bend * len * .5, qy = (sy + ey) / 2 + ux * p.bend * len * .5;
        path(el, 'M' + sx + ' ' + sy + 'Q' + qx + ' ' + qy + ' ' + ex + ' ' + ey, {stroke: c === COL.dim ? COL.task : c, 'stroke-width': 5});
        const hx = ex - qx, hy = ey - qy, hl = Math.hypot(hx, hy) || 1, vx = hx / hl, vy = hy / hl;
        path(el, 'M' + ex + ' ' + ey + 'l' + (-vx * 20 - vy * 11) + ' ' + (-vy * 20 + vx * 11) + 'M' + ex + ' ' + ey + 'l' +
          (-vx * 20 + vy * 11) + ' ' + (-vy * 20 - vx * 11), {stroke: c === COL.dim ? COL.task : c, 'stroke-width': 5});
        // Beside the line, on its upper side, not across it.
        let nx = -uy, ny = ux; if (ny > 0) { nx = -nx; ny = -ny; }
        if (p.textSide === -1) { nx = -nx; ny = -ny; }
        const off = 16 + (p.textShift || 0), tx = (sx + 2 * qx + ex) / 4 + nx * off;
        const ty = Math.max(200, Math.min(790, (sy + 2 * qy + ey) / 4 + ny * off));     // never off the board
        if (p.text) text(el, p.text, tx, ty, 24, COL.chalk, Math.abs(nx) > .5 ? (nx < 0 ? 'end' : 'start') : 'middle');
      } else if (p.kind === 'dimension') {
        const w = W(p.size);
        path(el, 'M' + (x - w / 2) + ' ' + y + 'H' + (x + w / 2) + 'M' + (x - w / 2) + ' ' + (y - 16) + 'v32M' + (x + w / 2) +
          ' ' + (y - 16) + 'v32', {stroke: COL.chalk, 'stroke-width': 4});
        text(el, p.text, x, y + 48, 30);
      } else if (p.kind === 'notation') {
        const size = Math.max(60, R(p.size) * 1.6);
        text(el, p.text, x, y + size * .35, size, COL.chalk, 'middle', 700);
        if (p.sup) text(el, p.sup, x - size * .55, y - size * .2, size * .55, COL.bad, 'end', 700);
        if (p.sub) text(el, p.sub, x - size * .55, y + size * .62, size * .55, COL.whole, 'end', 700);
      } else if (p.kind === 'chart') {
        // Axes, the source's curves (formulas sampled on the server) and labelled points. No tick numbers: the only
        // numbers on screen are the ones the source gives, in marks.
        const w = W(p.size || 60), h = Math.min(520, w * .6), left = x - w / 2, top = y - h / 2;
        const [x0, x1] = p.xr.length === 2 ? p.xr : [0, 1], [y0, y1] = p.yr.length === 2 ? p.yr : [0, 1];
        const px = v => left + (v - x0) / (x1 - x0) * w, py = v => top + h - (v - y0) / (y1 - y0) * h;
        const ax = Math.min(Math.max(0, x0), x1), ay = Math.min(Math.max(0, y0), y1);
        arrowLine(el, left - 10, py(ay), left + w + 22, py(ay));
        arrowLine(el, px(ax), top + h + 10, px(ax), top - 22);
        if (p.xlabel) text(el, p.xlabel, left + w + 30, py(ay) + 34, 24, COL.chalk, 'end');
        if (p.ylabel) text(el, p.ylabel, px(ax) + 14, top - 24, 24, COL.chalk, 'start');
        (p.drawn || []).forEach((ser, k) => {
          const pts = ser.points.filter(q => q[1] >= y0 - (y1 - y0) && q[1] <= y1 + (y1 - y0));
          const col = tone(ser.tone || (k ? 'positive' : 'accent'));
          const clip = q => [px(q[0]), Math.max(top - 10, Math.min(top + h + 10, py(q[1])))];
          if (ser.style === 'points') pts.forEach(q => { const [cx, cy] = clip(q); mk('circle', {cx, cy, r: 9, fill: col}, el); });
          else if (ser.style === 'bars') pts.forEach(q => { const [bx, by] = clip(q), bw = Math.max(14, w / Math.max(4, pts.length * 1.6));
            mk('rect', {x: bx - bw / 2, y: Math.min(by, py(ay)), width: bw, height: Math.abs(py(ay) - by), fill: col, 'fill-opacity': .7}, el); });
          else {
            let d = '', open = false;
            for (const q of ser.points) {
              const inside = q[1] >= y0 && q[1] <= y1;
              if (inside) { d += (open ? 'L' : 'M') + px(q[0]) + ' ' + py(q[1]); open = true; } else open = false;
            }
            if (k === 0 && p.fill.length === 2) {
              const inside = pts.filter(q => q[0] >= p.fill[0] && q[0] <= p.fill[1]);
              if (inside.length > 1) path(el, 'M' + px(inside[0][0]) + ' ' + py(ay) + inside.map(q => 'L' + clip(q).join(' ')).join('') +
                'L' + px(inside[inside.length - 1][0]) + ' ' + py(ay) + 'Z', {fill: col, 'fill-opacity': .22, stroke: 'none'});
            }
            path(el, d, {stroke: col, 'stroke-width': 5, fill: 'none'});
          }
          if (ser.label && pts.length) { const q = clip(pts[pts.length - 1]); text(el, ser.label, q[0] + 10, q[1] - 12, 22, col, 'start'); }
        });
        (p.marks || []).forEach(m => {
          const mx = px(m.x), my = py(m.y);
          path(el, 'M' + mx + ' ' + my + 'V' + py(ay) + 'M' + mx + ' ' + my + 'H' + px(ax), {stroke: COL.faint, 'stroke-width': 2, 'stroke-dasharray': '6 6'});
          mk('circle', {cx: mx, cy: my, r: 10, fill: COL.task}, el);
          if (m.text) text(el, m.text, mx + 16, my - 16, 24, COL.chalk, 'start');
        });
      } else if (p.kind === 'grid') {
        // A matrix or table: equal cells, values centred, highlighted cells tinted.
        const rows = p.cells.length || 1, cols = Math.max(1, ...p.cells.map(r => r.length));
        const w = W(p.size || 50), cw = w / cols, ch = Math.min(110, Math.max(54, cw * .55)), left = x - w / 2, top = y - rows * ch / 2;
        const hot = new Set((p.hi || []).map(q => q[0] + ',' + q[1]));
        p.cells.forEach((row, r) => row.forEach((cell, k) => {
          const head = (r === 0 || k === 0) && p.cells.length > 1 && !/^[-+]?[\d.,/]+$/.test(cell) && cell !== '';
          mk('rect', {x: left + k * cw, y: top + r * ch, width: cw, height: ch, fill: hot.has(r + ',' + k) ? COL.task : COL.board,
            'fill-opacity': hot.has(r + ',' + k) ? .35 : 1, stroke: COL.faint, 'stroke-width': 2}, el);
          const fit = Math.max(14, Math.min(head ? 22 : 30, (cw - 12) / Math.max(1, String(cell).length * .58)));
          if (cell) text(el, cell, left + k * cw + cw / 2, top + r * ch + ch / 2 + fit * .33, fit, head ? COL.dim : COL.chalk, 'middle', head ? 600 : 750);
        }));
      } else if (p.kind === 'code') {
        // Code from the source, one line lit at a time (a step's count names the line).
        const w = W(p.size || 60), lh = 40, h = p.lines.length * lh + 36, left = x - w / 2, top = y - h / 2;
        mk('rect', {x: left, y: top, width: w, height: h, rx: 14, fill: COL.chalk, 'fill-opacity': .07, stroke: COL.faint, 'stroke-width': 2}, el);
        if (count) mk('rect', {x: left + 6, y: top + 18 + (count - 1) * lh - 4, width: w - 12, height: lh, rx: 6, fill: COL.task, 'fill-opacity': .25}, el);
        p.lines.forEach((line, k) => {
          text(el, String(k + 1), left + 30, top + 18 + k * lh + 24, 20, COL.dim, 'end', 500);
          const t = text(el, line, left + 48, top + 18 + k * lh + 24, 24, COL.chalk, 'start', 500);
          t.setAttribute('font-family', 'ui-monospace, Consolas, monospace');
        });
      } else if (p.kind === 'equation') {
        // The source's formula typeset as maths (MathML built by code from the formula), shrunk to its width.
        const maxW = Math.min(1120, W(p.size || 60)), fo = mk('foreignObject', {x: x - maxW / 2, y: y - 60, width: maxW, height: 160}, el);
        const div = document.createElementNS('http://www.w3.org/1999/xhtml', 'div');
        let size = 52;
        div.style.cssText = `font: 600 ${size}px 'Cambria Math', Cambria, serif; color: ${COL.chalk}; width: max-content; white-space: nowrap`;
        if (p.mathml) div.innerHTML = p.mathml; else div.textContent = p.math;
        fo.appendChild(div);
        let wide = div.offsetWidth || maxW;
        if (wide > maxW) { size = Math.max(22, Math.floor(size * maxW / wide * .96)); div.style.fontSize = size + 'px'; wide = div.offsetWidth || maxW; }
        const high = div.offsetHeight || size * 1.5;
        fo.setAttribute('x', x - wide / 2); fo.setAttribute('y', y - high / 2); fo.setAttribute('width', wide + 6); fo.setAttribute('height', high + 6);
        mk('rect', {x: x - wide / 2 - 30, y: y - high / 2 - 18, width: wide + 66, height: high + 36, rx: 16, fill: 'none',
                    stroke: COL.faint, 'stroke-width': 2}, el);
      } else if (p.kind === 'image') {
        // A real diagram or photo (a book figure, or a credited Commons image), explained by the labels around it.
        if (!SS_FIGURES[p.figure]) return;
        const [hw, hh] = extent(p);
        FIGURE(el, p.figure, {x: x - hw, y: y - hh, w: 2 * hw, h: 2 * hh, o: 1});
        if (p.credit) text(ui, p.credit, x, y + hh + 26, 17, COL.dim, 'middle', 500);
      } else if (p.kind === 'card') {
        // A card fits its rows: at least 280 wide, and tall enough for each key and value.
        // A card shows a symbol only when it has one (identical "0" and "+" badges scored 2 of 5, run 21732bae9bf0).
        const head = p.sign ? 140 : 40, w = Math.max(280, W(p.size || 22));
        const rowsH = p.rows.reduce((a, row) => a + 26 + wrapLines(row.v, w - 30, 26).length * 31, 0);
        const titleH = wrapLines(p.text, w - 30, 28).length * 33, h = head + titleH + rowsH + 40, top = Math.max(175, y - h / 2);
        mk('rect', {x: x - w / 2, y: top, width: w, height: h, rx: 18, fill: COL.board, stroke: p.sign ? COL.faint : c, 'stroke-width': 3}, el);
        if (p.sign) glyph(el, x, top + 78, 50, p.sign, c);
        wrapped(el, p.text, x, top + head + titleH / 2 + 8, w - 30, 28);
        let ry = top + head + titleH + 30;
        p.rows.forEach(row => {
          text(el, row.k, x, ry, 20, COL.dim, 'middle', 600);
          const n = wrapLines(row.v, w - 30, 26).length;
          wrapped(el, row.v, x, ry + 26 + (n - 1) * 31 / 2, w - 30, 26, COL.chalk, 'middle', 700);
          ry += 26 + n * 31;
        });
      }
    }
    // Crowd spots, claimed once for the most particles each crowd shows: two crowds in one area ("+" and "−")
    // never land on each other (BMEN 610 run 1ff03c7d14c5).
    (function claimSpots() {
      const taken = [], most = {};
      scene.parts.forEach(p => { most[p.id] = p.count || 6; });
      scene.steps.forEach(st => Object.entries(st.counts || {}).forEach(([id, n]) => { most[id] = Math.max(most[id] || 0, n); }));
      scene.parts.filter(p => p.kind === 'particle' && p.crowd).forEach(p => {
        const x = X(p.x), y = Y(p.y), half = Math.max(40, W(p.size || 16) / 2), hy = Math.min(half, 150), r = 19;
        const want = Math.max(1, Math.min(12, most[p.id] || 6)), spots = [];
        for (let k = 0; spots.length < want && k < 400; k++) {
          const f = Math.sqrt((k + .5) / Math.max(want * 3, 30)), a = k * 2.39996;
          const sx = x + Math.cos(a) * f * (half - r), sy = y + Math.sin(a) * f * (hy - r);
          if (taken.every(([tx, ty]) => Math.hypot(tx - sx, ty - sy) >= 2 * r + 8)) { spots.push([sx, sy]); taken.push([sx, sy]); }
        }
        p._spots = spots;
      });
    })();
    // Draw order: rings and boxes under particles and clusters, labels and paths on top.
    const order = {image: 0, equation: 1, ring: 0, box: 0, chart: 0, grid: 0, code: 0, dimension: 1, cluster: 2, particle: 2, card: 2, notation: 2,
      arrow: 3, path: 3, label: 4};
    [...scene.parts].sort((a, b) => order[a.kind] - order[b.kind]).forEach(p => {
      groups[p.id] = G(g, {o: p.visible ? 1 : 0});
      live[p.id] = {count: p.kind === 'cluster' || p.kind === 'code' ? (p.kind === 'code' ? 0 : null) : p.count};
      draw(p, live[p.id].count);
    });
    // Texts that cover each other are moved apart with their real sizes: two "Na" ions on one spot, an ion on an
    // arrow's words, a label on a box's name made the stage check show a page of text instead (BMEN 610 run
    // 41dfa4e60172). A loose part (an ion, a symbol, a label) moves away from what it covers; an arrow's words move
    // up; boxes, grids, charts and images stay. Arrows are drawn again to the new places.
    (function untangle() {
      const full = scene.parts.filter(p => p.kind === 'particle' && p.crowd);
      full.forEach(p => draw(p, (p._spots || []).length));
      const loose = p => ['particle', 'cluster', 'notation', 'label', 'dimension'].includes(p.kind) && !p.crowd && !(p.point && p.point.length);
      const share = (a, b) => { const w = Math.min(a.x + a.width, b.x + b.width) - Math.max(a.x, b.x),
        h = Math.min(a.y + a.height, b.y + b.height) - Math.max(a.y, b.y);
        return w > 0 && h > 0 ? w * h / Math.max(1, Math.min(a.width * a.height, b.width * b.height)) : 0; };
      for (let pass = 0; pass < 8; pass++) {
        const items = [];
        scene.parts.forEach(p => {
          if (p.kind === 'particle' && p.crowd) {           // each particle of a crowd is its own obstacle
            groups[p.id].querySelectorAll('circle').forEach(c => {
              try { const b = c.getBBox(); if (b.width > 0) items.push({p, b, fixed: true}); } catch (e) { /* not laid out */ } });
            return;
          }
          if (p.kind === 'image') {                            // a picture is an obstacle labels move off
            try { const b = groups[p.id].getBBox(); if (b.width > 0) items.push({p, b, fixed: true}); } catch (e) { /* not laid out */ }
            return;
          }
          if (['particle', 'cluster', 'notation'].includes(p.kind)) {
            try { const b = groups[p.id].getBBox(); if (b.width > 0) items.push({p, b}); } catch (e) { /* not laid out */ }
            return;
          }
          groups[p.id].querySelectorAll('text').forEach(t => {
            // A text is placed by its transform (engine T()): its own box is at the origin, so add where it sits.
            try { const b = t.getBBox(), at = t._st || {x: 0, y: 0};
              if (b.width > 0) items.push({p, b: {x: b.x + (at.x || 0), y: b.y + (at.y || 0), width: b.width, height: b.height}}); }
            catch (e) { /* not laid out */ } });
        });
        let moved = false;
        for (let i = 0; i < items.length && !moved; i++) for (let j = i + 1; j < items.length && !moved; j++) {
          const a = items[i], b = items[j];
          if (a.p === b.p || share(a.b, b.b) <= .03) continue;
          const [q, other] = loose(b.p) ? [b, a] : loose(a.p) ? [a, b] : (b.p.kind === 'arrow' || b.p.kind === 'path') ? [b, a]
            : (a.p.kind === 'arrow' || a.p.kind === 'path') ? [a, b] : [null, null];
          if (!q) continue;
          if (q.p.kind === 'arrow' || q.p.kind === 'path') {
            // Further out on its side, then the other side of the line, then left where it is.
            if ((q.p.textShift || 0) < 50) q.p.textShift = (q.p.textShift || 0) + other.b.height + 6;
            else if (q.p.textSide !== -1) { q.p.textSide = -1; q.p.textShift = 0; }
            else continue;
          }
          else if (other.p.crowd && (other.p._spots || []).length) {
            // Out of the crowd's whole area, below it (or above when there is no room), not one particle at a time.
            const ys = other.p._spots.map(sp => sp[1]), below = Math.max(...ys) + 19 + q.b.height + 10, above = Math.min(...ys) - 19 - 12;
            q.p.y = Math.max(3, Math.min(97, ((below < 790 ? below : above) - 180) / 6.1));
          } else {
            const up = q.b.y + q.b.height / 2 < other.b.y + other.b.height / 2;
            const gap = up ? q.b.y + q.b.height - other.b.y : other.b.y + other.b.height - q.b.y;
            let y = q.p.y + (up ? -1 : 1) * (gap + 8) / 6.1;
            if (y < 3 || y > 97) y = q.p.y + (up ? 1 : -1) * (q.b.height + other.b.height + 8) / 6.1;
            q.p.y = Math.max(3, Math.min(97, y));
          }
          moved = true;
        }
        if (!moved) break;
        scene.parts.forEach(p => draw(p, p.crowd ? (p._spots || []).length : live[p.id].count));
      }
      full.forEach(p => draw(p, live[p.id].count));
    })();
    const caption = text(ui, '', 800, 778, 26, COL.task);
    if (scene.note) text(ui, scene.note, 1440, 860, 18, COL.dim, 'end', 600);
    const steps = scene.steps.map((s, i) => ({...s,
      at: Math.min(D - .3, s.at ?? D * (.1 + .75 * i / Math.max(1, scene.steps.length - 1)))}));
    for (let k = 1; k < steps.length; k++) steps[k].at = Math.max(steps[k].at, steps[k - 1].at);
    function layout(seconds) {
      const visible = {}, counts = {};
      scene.parts.forEach(p => { visible[p.id] = p.visible; counts[p.id] = p.kind === 'cluster' ? null : p.kind === 'code' ? 0 : p.count; });
      let words = '';
      for (const s of steps) {
        if (seconds < s.at) break;
        s.show.forEach(id => { visible[id] = true; });
        s.hide.forEach(id => { visible[id] = false; });
        Object.entries(s.counts || {}).forEach(([id, n]) => { counts[id] = n; });
        if (s.caption) words = s.caption;
      }
      scene.parts.forEach(p => {
        put(groups[p.id], {o: visible[p.id] ? 1 : 0});
        if (counts[p.id] !== live[p.id].count) { live[p.id].count = counts[p.id]; draw(p, counts[p.id]); }
      });
      caption.textContent = words;
    }
    layout(0);
    prog(q => layout(q * D), 0, D, q => q);
    g.dataset.visual = scene.parts.map(p => p.kind).join(',');
    return;
  }

  if (scene.system === 'illustration') {
    // An illustration on every beat (pipeline/illustration.py): the server planned and checked the parts and their
    // source labels; this fixed code lays them out, colours them from the theme and reveals each when it is said.
    mk('rect', {x: 150, y: 165, width: 1300, height: 640, rx: 22, fill: COL.board, stroke: COL.faint, 'stroke-width': 2}, g);
    const items = scene.items, n = items.length;
    const at = (item, i) => Math.min(D - .3, item.at ?? D * (.08 + .72 * i / Math.max(1, n - 1)));
    const wrap = (text, max) => {
      const words = String(text).split(' '), lines = [''];
      for (const w of words) {
        const line = lines[lines.length - 1];
        if (line && (line + ' ' + w).length > max) lines.push(w); else lines[lines.length - 1] = line ? line + ' ' + w : w;
      }
      return lines.slice(0, 3);
    };
    function words(parent, text, x, y, size, fill, max = 16) {
      const lines = wrap(text, max), top = y - (lines.length - 1) * size * .6;
      lines.forEach((line, k) => T(parent, line, {x, y: top + k * size * 1.2 + size * .35, size, fill, anchor: 'middle', weight: 650}));
    }
    function card(parent, x, y, w, h, text, color, fill = COL.board, size = 27) {
      mk('rect', {x: x - w / 2, y: y - h / 2, width: w, height: h, rx: 18, fill, stroke: color, 'stroke-width': 4}, parent);
      words(parent, text, x, y, size, COL.chalk, Math.max(8, Math.floor(w / (size * .55))));
    }
    function bubble(parent, x, y, r, text, color, fill = COL.board, size = 26) {
      mk('circle', {cx: x, cy: y, r, fill, stroke: color, 'stroke-width': 5}, parent);
      words(parent, text, x, y, size, COL.chalk, Math.max(6, Math.floor(2 * r / (size * .6))));
    }
    function arrow(parent, x1, y1, x2, y2, color = COL.task, pad = 0) {
      const dx = x2 - x1, dy = y2 - y1, len = Math.hypot(dx, dy) || 1, ux = dx / len, uy = dy / len;
      const ax = x1 + ux * pad, ay = y1 + uy * pad, bx = x2 - ux * pad, by = y2 - uy * pad;
      path(parent, 'M' + ax + ' ' + ay + 'L' + bx + ' ' + by, {stroke: color, 'stroke-width': 5});
      path(parent, 'M' + bx + ' ' + by + 'l' + (-ux * 18 - uy * 10) + ' ' + (-uy * 18 + ux * 10) +
        'M' + bx + ' ' + by + 'l' + (-ux * 18 + uy * 10) + ' ' + (-uy * 18 - ux * 10), {stroke: color, 'stroke-width': 5});
    }
    const groups = {}, centres = {};
    const palette = [COL.task, COL.whole, COL.good, COL.int, COL.rat, COL.irr];
    const group = (item, i) => { const el = G(g, {o: 0}); groups[item.id] = el; show(el, at(item, i), .45); return el; };
    const L = scene.layout, cx = 800, cy = 492;
    if (L === 'structure') {
      const center = items.find(i => i.role === 'center'), rings = items.filter(i => i.role === 'ring');
      const parts = items.filter(i => i.role === 'part');
      const R0 = 70, step = rings.length ? Math.min(85, 230 / rings.length) : 0;
      rings.forEach((ring, k) => {
        const r = R0 + step * (k + 1) + 10, el = group(ring, items.indexOf(ring)), color = palette[(k + 1) % palette.length];
        mk('circle', {cx, cy, r, fill: 'none', stroke: color, 'stroke-width': 4}, el);
        for (let d = 0; d < (ring.count || 0); d++) {
          const a = -Math.PI / 2 + 2 * Math.PI * d / ring.count;
          mk('circle', {cx: cx + r * Math.cos(a), cy: cy + r * Math.sin(a), r: 9, fill: color}, el);
        }
        const lx = cx + r * Math.cos(-.35) + 18, ly = cy + r * Math.sin(-.35);
        path(el, 'M' + (cx + r * Math.cos(-.35)) + ' ' + ly + 'L' + (lx + 30) + ' ' + (ly - 26), {stroke: color, 'stroke-width': 3});
        words(el, ring.label, Math.min(1330, lx + 120), ly - 34, 25, COL.chalk, 18);
        centres[ring.id] = [cx, cy - r];
      });
      if (center) { const el = group(center, items.indexOf(center)); bubble(el, cx, cy, R0, center.label, COL.task, COL.board, 24); centres[center.id] = [cx, cy]; }
      const outer = R0 + step * rings.length + 10;
      parts.forEach((part, k) => {
        const a = Math.PI * (.8 + .6 * k / Math.max(1, parts.length - 1)) + (rings.length ? 0 : -.3);
        const px = cx + (outer + 170) * Math.cos(a), py = cy + Math.min(240, (outer + 110) * Math.sin(a));
        const el = group(part, items.indexOf(part)), [tx, ty] = centres[part.parent] || [cx, cy];
        arrow(el, px, py, tx + (px - tx) * .0, ty + (py - ty) * .0, COL.faint, 0);
        card(el, px, py, 230, 76, part.label, palette[(k + 2) % palette.length], COL.board, 24);
      });
    } else if (L === 'process' || L === 'cycle') {
      const steps = items.filter(i => i.role === 'step'), m = steps.length;
      const pos = steps.map((s, k) => L === 'cycle'
        ? [cx + 360 * Math.cos(-Math.PI / 2 + 2 * Math.PI * k / m), cy + 215 * Math.sin(-Math.PI / 2 + 2 * Math.PI * k / m)]
        : (m <= 4 ? [300 + 1000 * k / Math.max(1, m - 1), cy] : [330 + 940 * (k % 3) / 2, k < 3 ? 380 : 610]));
      const w = L === 'cycle' ? 250 : (m <= 4 ? Math.min(250, 900 / m) : 260), h = 108;
      steps.forEach((s, k) => {
        const el = group(s, items.indexOf(s));
        if (k > 0 || L === 'cycle') {
          const [px, py] = pos[(k - 1 + m) % m], [qx, qy] = pos[k];
          if (k > 0 || m > 2) arrow(el, px, py, qx, qy, COL.task, Math.max(w, h) * .62);
        }
        card(el, pos[k][0], pos[k][1], w, h, s.label, palette[k % palette.length]);
        T(el, String(k + 1), {x: pos[k][0] - w / 2 + 22, y: pos[k][1] - h / 2 + 30, size: 22, fill: COL.dim, anchor: 'middle', weight: 700});
      });
    } else if (L === 'comparison') {
      ['side_a', 'side_b'].forEach((side, s) => {
        const list = items.filter(i => i.role === side), x = s ? 1110 : 490, color = s ? COL.whole : COL.task;
        list.forEach((item, k) => {
          const el = group(item, items.indexOf(item));
          if (k === 0) card(el, x, 255, 470, 92, item.label, color, COL.board, 30);
          else card(el, x, 255 + 125 * k, 440, 92, item.label, COL.faint, COL.board, 25);
        });
      });
      path(g, 'M800 215V760', {stroke: COL.faint, 'stroke-width': 3, 'stroke-dasharray': '10 10'});
    } else if (L === 'layers') {
      const bands = items.filter(i => i.role === 'layer'), h = Math.min(105, 560 / bands.length - 12);
      bands.forEach((b, k) => {
        const el = group(b, items.indexOf(b)), y = 215 + k * (h + 12) + h / 2;
        mk('rect', {x: 330 - k * 10, y: y - h / 2, width: 940 + k * 20, height: h, rx: 14,
          fill: palette[k % palette.length], opacity: .22, stroke: palette[k % palette.length], 'stroke-width': 4}, el);
        words(el, b.label, cx, y, 28, COL.chalk, 40);
      });
    } else {
      const center = items.find(i => i.role === 'center') || items[0], parts = items.filter(i => i !== center);
      const elc = group(center, items.indexOf(center));
      bubble(elc, cx, cy, 100, center.label, COL.task, COL.board, 27);
      centres[center.id] = [cx, cy];
      parts.forEach((p, k) => {
        const a = -Math.PI / 2 + 2 * Math.PI * k / parts.length, px = cx + 470 * Math.cos(a), py = cy + 225 * Math.sin(a);
        const el = group(p, items.indexOf(p));
        path(el, 'M' + (cx + 100 * Math.cos(a)) + ' ' + (cy + 100 * Math.sin(a)) + 'L' + (px - 120 * Math.cos(a)) + ' ' +
          (py - 40 * Math.sin(a)), {stroke: palette[(k + 1) % palette.length], 'stroke-width': 4});
        card(el, px, py, 250, 84, p.label, palette[(k + 1) % palette.length]);
      });
    }
    g.dataset.illustration = L;
    return;
  }

  if (scene.system === 'series_charge') {
    rect(100, 188, 685, 473);
    rect(815, 188, 685, 473);
    label('Circuit', 445, 236, 33, COL.task);
    const switchArm = trace('M296 337L389 299', COL.task, 7);
    trace('M206 437V337H296 M389 337H454L467 320L485 354L503 320L521 354L539 320L557 354L575 337H680V454');
    trace('M206 493V556H680V481 M173 437H239 M189 493H223 M647 454H713 M647 481H713');
    [296, 389].forEach(x => mk('circle', {cx:x, cy:337, r:8, stroke:COL.task, fill:COL.board, 'stroke-width':4}, g));
    label('Switch', 344, 278, 26);
    label('Resistor', 515, 393, 26);
    label('DC source', 290, 465, 24);
    label('+', 165, 421, 24, COL.task);
    label('−', 169, 515, 24, COL.task);
    label('Capacitor', 564, 476, 25);
    const switchLabel = label('Open switch', 445, 620, 30, COL.task);
    const currentArrow = moveLine(484, 578, 292, COL.whole);
    const cue = scene.at ?? D * .43;
    const setup = scene.step === 'setup', closes = scene.step === 'switch';
    function circuitState(seconds) {
      const closed = !setup && (!closes || seconds >= cue);
      switchArm.setAttribute('d', closed ? 'M296 337H389' : 'M296 337L389 299');
      switchLabel.textContent = closed ? 'Closed switch' : 'Open switch';
      g.dataset.switch = closed ? 'closed' : 'open';
      return closed;
    }
    if (!scene.samples.length) {
      label('Circuit behavior', 1158, 236, 33, COL.task);
      if (scene.math) {
        show(SS_MATHCARD(g, scene.math, {y: 732, size: 42}), .14, .32);
      }
      const state = label('', 1158, 400, 31, COL.task);
      if (scene.step === 'charge') label('Capacitor voltage rises', 1158, 487, 29);
      if (scene.step === 'approach') label('Voltage approaches the source voltage', 1158, 487, 25);
      const drawState = seconds => {
        const closed = circuitState(seconds);
        state.textContent = closed ? 'Current flows through the resistor' : 'The switch is open';
        currentArrow.setAttribute('opacity', closed ? 1 : 0);
      };
      drawState(0);
      prog(q => drawState(q * D), 0, D, q => q);
      return;
    }
    label('Charging curve', 1158, 236, 33, COL.task);
    const cx = 921, cy = 567, width = 481, height = 260;
    trace('M' + cx + ' 299V' + cy + 'h' + width, COL.chalk, 3);
    trace('M' + cx + ' 307h' + width, COL.dim, 2);
    label('Source voltage', 1302, 295, 23, COL.dim);
    label('Time', 1382, 620, 26);
    label('Capacitor voltage', 1198, 373, 23, COL.task);
    label('Current', 1089, 530, 23, COL.whole);
    const voltage = trace('', COL.task, 6);
    const current = trace('', COL.whole, 5);
    const point = mk('circle', {cx, cy, r:8, fill:COL.task}, g);
    const markX = cx + width / 4, markY = cy - height * scene.reference.voltage;
    const reference = trace('M' + cx + ' ' + markY + 'H' + markX + 'V' + cy, COL.dim, 2);
    reference.setAttribute('stroke-dasharray', '7 6');
    const marker = label(scene.printed_reference ? 'About 63%' : '', markX + 94, markY + 40, 23);
    const tauLabel = label('One time constant', markX + 75, 595, 21, COL.dim);
    label('Normalized voltage and current', 1158, 646, 20, COL.dim);
    if (scene.math) {
      const equation = SS_MATHCARD(g, scene.math, {y: 732, size: 42});
      show(equation, .14, .32);
    } else label('Initially uncharged', 800, 732, 34, COL.task);
    if (scene.tau_math) {
      const tau = SS_MATHCARD(g, scene.tau_math, {y: 814, size: 32});
      show(tau, scene.step === 'reference' ? Math.max(0, (scene.at ?? D * .45) - 2.1) : .18, .25);
    }

    const target = scene.until, from = scene.from;
    const start = setup ? D : closes ? cue : Math.max(0, cue - Math.min(2.75, D * .32));
    const end = scene.step === 'reference' ? Math.max(.5, cue) : Math.max(start + .15, D - .3);
    const span = Math.max(.1, end - start);

    function sample(value) {
      const index = Math.min(64, Math.floor(value * 16));
      const first = scene.samples[index], next = scene.samples[Math.min(64, index + 1)], q = value * 16 - index;
      return {voltage: first.voltage + q * (next.voltage - first.voltage),
        current: first.current + q * (next.current - first.current)};
    }
    function pointAt(value, field) {
      return (cx + width * value / 4) + ' ' + (cy - height * sample(value)[field]);
    }
    function lineAt(value, field) {
      const last = Math.floor(value * 16), pts = [];
      for (let i = 0; i <= last; i++) pts.push(pointAt(i / 16, field));
      pts.push(pointAt(value, field));
      return 'M' + pts.join('L');
    }
    function render(seconds) {
      const closed = circuitState(seconds);
      const elapsed = from + (target - from) * Math.max(0, Math.min(1, (seconds - start) / span));
      const data = sample(elapsed);
      currentArrow.setAttribute('opacity', closed ? .25 + data.current * .75 : 0);
      voltage.setAttribute('d', lineAt(elapsed, 'voltage'));
      current.setAttribute('d', closed ? lineAt(elapsed, 'current') : '');
      point.setAttribute('cx', String(cx + width * elapsed / 4));
      point.setAttribute('cy', String(cy - height * data.voltage));
      const marked = elapsed >= .9999 && scene.step === 'reference';
      reference.setAttribute('opacity', marked ? 1 : 0);
      marker.setAttribute('opacity', marked ? 1 : 0);
      tauLabel.setAttribute('opacity', marked ? 1 : 0);
      g.dataset.voltage = String(data.voltage);
      g.dataset.current = String(closed ? data.current : 0);
      g.dataset.reference = String(marked);
    }
    render(0);
    prog(q => render(q * D), 0, D, q => q);
    return;
  }

  if (scene.system === 'feedforward_net') {
    // Phase 5: the network of the source. Code places nodes and weights; every number comes from the scene data,
    // which the server checked (structure, direction, order, labels, values) before this runs.
    const sizes = scene.sizes, L = sizes.length;
    const SUB = '₀₁₂₃₄₅₆₇₈₉', SUP = '⁰¹²³⁴⁵⁶⁷⁸⁹';
    const sub = n => String(n).split('').map(d => SUB[+d]).join('');
    const sup = n => '⁽' + String(n).split('').map(d => SUP[+d]).join('') + '⁾';
    const fmt = v => String(v);          // exactly the source's number (or its recomputed value), never rounded
    // The video's own colours, not the slide theme (Razan, 3 December 2026): the goal in green, the backward pass
    // in blue, and each product of the equation in its own colour on the figure (weight and input together).
    const C = scene.colors || {}, GOAL = C.goal || COL.good, BACK = C.back || COL.whole, PAIRS = C.pairs || [COL.task];
    const givens = scene.givens || [], hasPanel = givens.length > 0 || !!scene.goal_label;
    // A card behind the network: the stage check measures what is drawn, and thin lines alone covered 21%.
    mk('rect', {x: hasPanel ? 70 : 150, y: 165, width: hasPanel ? 1110 : 1300, height: scene.math ? 640 : 630, rx: 22,
      fill: COL.board, stroke: COL.faint, 'stroke-width': 2}, g);
    const ui = mk('g', {'data-role': 'ui'}, g);         // the renderer's own words, not claims about the book
    const uiLabel = (text, x, y, size, fill, anchor = 'middle') => T(ui, text, {x, y, size, fill, anchor, weight: 650});
    const x0 = hasPanel ? 200 : 300, x1 = hasPanel ? 1050 : 1300, top = 250, bottom = scene.math ? 560 : 650;
    const mid = (x0 + x1) / 2;
    // One line of maths (MathML, as the card under the network) or of text, never wider than maxW: a long given
    // ran outside its box as plain text (Razan, backprop part 3, 4 December 2026). Returns the height it takes.
    const fitLine = (parent, mathml, text, x, top, maxW, size, color, weight) => {
      if (mathml) {
        const fo = mk('foreignObject', {x, y: top, width: 1000, height: 300}, parent);
        const div = document.createElementNS('http://www.w3.org/1999/xhtml', 'div');
        div.style.cssText = `font: 400 ${size}px 'Cambria Math', Cambria, serif; color: ${color}; width: max-content; white-space: nowrap`;
        div.innerHTML = mathml;
        fo.appendChild(div);
        let w = div.offsetWidth || maxW, h = div.offsetHeight || size * 1.4;
        if (w > maxW) {
          div.style.fontSize = Math.max(14, Math.floor(size * maxW / w)) + 'px';
          w = div.offsetWidth || maxW; h = div.offsetHeight || size * 1.4;
        }
        fo.setAttribute('width', w + 4); fo.setAttribute('height', h + 4);
        return h;
      }
      const t = T(parent, text, {x, y: top + size, size, fill: color, anchor: 'start', weight});
      const length = t.getComputedTextLength ? t.getComputedTextLength() : 0;
      if (length > maxW) t.setAttribute('font-size', Math.max(14, Math.floor(size * maxW / length)));
      return size * 1.3;
    };
    if (hasPanel) {
      // "Given" and "Find": what the step starts from and what it is after, chosen by the model, checked by the server.
      const box = mk('rect', {x: 1210, y: 165, width: 330, height: 200, rx: 22,
        fill: COL.board, stroke: COL.faint, 'stroke-width': 2}, g);
      uiLabel('Given', 1240, 215, 28, COL.dim, 'start');
      let y = 236;
      givens.forEach((text, k) => { y += fitLine(g, (scene.givens_math || [])[k], text, 1240, y, 270, 27, COL.chalk, 650) + 12; });
      if (scene.goal_label) {
        uiLabel('Find', 1240, y + 34, 28, GOAL, 'start');
        y += fitLine(g, scene.goal_math, scene.goal_label, 1240, y + 48, 270, 30, GOAL, 750) + 48;
      }
      box.setAttribute('height', Math.max(150, y - 165 + 28));
    }
    const pos = {};
    for (let l = 0; l < L; l++) {
      uiLabel(l === 0 ? 'Input layer' : l === L - 1 ? 'Output layer' : (L > 3 ? 'Hidden layer ' + l : 'Hidden layer'),
        x0 + (x1 - x0) * l / (L - 1), 205, 26, COL.dim);
      for (let i = 0; i < sizes[l]; i++) {
        pos['L' + (l + 1) + 'N' + (i + 1)] = [x0 + (x1 - x0) * l / (L - 1), top + (bottom - top) * (i + .5) / sizes[l]];
      }
    }
    const edges = {}, weightText = {}, backArrow = {};
    for (let l = 0; l < L - 1; l++) for (let j = 1; j <= sizes[l]; j++) for (let i = 1; i <= sizes[l + 1]; i++) {
      const id = 'L' + (l + 1) + ':' + j + '-' + i;
      const [ax, ay] = pos['L' + (l + 1) + 'N' + j], [bx, by] = pos['L' + (l + 2) + 'N' + i];
      edges[id] = trace('M' + ax + ' ' + ay + 'L' + bx + ' ' + by, COL.faint, 3);
      // Where a weight's name sits: the middle of a straight or lone line; on two crossing lines, a quarter of the way
      // along the one going down and three quarters along the one going up, so the two names never meet.
      const crossing = sizes[l] > 1 && sizes[l + 1] > 1 && ay !== by;
      const t = crossing ? (by > ay ? .25 : .75) : .5, wx = ax + (bx - ax) * t, wy = ay + (by - ay) * t - 14;
      weightText[id] = label('', wx, wy, 21, COL.dim);
      // A halo in the card's colour: a weight's name never sits on a line it crosses (run ea36e814d2e9).
      weightText[id].setAttribute('stroke', COL.board);
      weightText[id].setAttribute('stroke-width', 7);
      weightText[id].setAttribute('paint-order', 'stroke');
      weightText[id].setAttribute('stroke-linejoin', 'round');
      const ux = ax - bx, uy = ay - by, n = Math.hypot(ux, uy) || 1, px = ax + (bx - ax) * .6, py = ay + (by - ay) * .6;
      const dx = ux / n * 18, dy = uy / n * 18;
      // The arrow head points back toward the earlier layer: a gradient flows from the error to the weights.
      backArrow[id] = path(g, 'M' + (px + dx) + ' ' + (py + dy) + 'L' + (px - dy * .6) + ' ' + (py + dx * .6) +
        'L' + (px + dy * .6) + ' ' + (py - dx * .6) + 'Z', {fill: COL.whole, opacity: 0});
    }
    // Each weight carries its name from the sheet's forward formula: Θ_ij^(l) goes from node j of layer l to node i.
    const theta = id => { const m = id.match(/L(\d+):(\d+)-(\d+)/); return 'Θ' + sub(m[3]) + sub(m[2]) + sup(m[1]); };
    const sheetName = text => { const m = String(text).match(/Θ(\d+)\((\d+)\)/); return m ? 'Θ' + sub(m[1]) + sup(m[2]) : text; };
    const weightLabel = (id, value) => theta(id) + (value !== undefined ? ' = ' + fmt(value) : '');
    const circles = {}, values = {};
    for (const id in pos) {
      const [x, y] = pos[id], m = id.match(/L(\d+)N(\d+)/);
      circles[id] = mk('circle', {cx: x, cy: y, r: 44, stroke: COL.dim, fill: COL.board, 'stroke-width': 4}, g);
      label('a' + sub(m[2]) + sup(m[1]), x, y + 10, 28);
      values[id] = label('', x, y + 76, 22, COL.chalk);
    }
    // The goal of the step: a green ring around its node, or its weight's line and name in green.
    if (scene.goal && pos[scene.goal]) {
      const [x, y] = pos[scene.goal];
      mk('circle', {cx: x, cy: y, r: 58, fill: 'none', stroke: GOAL, 'stroke-width': 6, 'stroke-dasharray': '12 8'}, g);
    } else if (scene.goal && edges[scene.goal]) {
      // A weight to find: a wide green band under its line, so the line's own colour still shows each step.
      const band = edges[scene.goal].cloneNode();
      band.setAttribute('stroke', GOAL); band.setAttribute('stroke-width', 22); band.setAttribute('opacity', .35);
      edges[scene.goal].parentNode.insertBefore(band, edges[scene.goal]);
    }
    const status = uiLabel('', mid, scene.math ? 650 : 720, 30, COL.task);
    // The same line when it names maths ("Backward pass: ∂J/∂Θ₂₁⁽²⁾ = 0.049241"): its expression typeset like the card.
    const statusFo = mk('foreignObject', {x: mid - 560, y: (scene.math ? 650 : 720) - 56, width: 1120, height: 96}, ui);
    const statusDiv = document.createElementNS('http://www.w3.org/1999/xhtml', 'div');
    statusDiv.style.cssText = `display: flex; align-items: center; justify-content: center; gap: 10px; height: 96px; ` +
      `font: 650 30px ${UI}; color: ${COL.task}; white-space: nowrap`;
    statusFo.appendChild(statusDiv);
    const thetaMath = id => { const m = id.match(/L(\d+):(\d+)-(\d+)/);
      return `<math><msubsup><mi>Θ</mi><mn>${m[3]}${m[2]}</mn><mn>(${m[1]})</mn></msubsup></math>`; };
    const mathSpan = ml => `<span style="font: 400 34px 'Cambria Math', Cambria, serif">${ml}</span>`;
    const note = uiLabel('', mid, scene.math ? 690 : 760, 23, COL.bad);
    // One product of the forward sum: the weight and the input it multiplies, in the same colour.
    const factor = (id) => {
      const m = id.match(/L(\d+):(\d+)-(\d+)/), src = 'L' + m[1] + 'N' + m[2];
      return {edge: id, node: src, weight: scene.weights[id], input: m[1] === '1' ? null : src + 'a'};
    };
    if (scene.math) {
      // Centred under the network: a group of its own holds the shift, the card's own transform is animated.
      const holder = mk('g', {transform: hasPanel ? `translate(${mid - 800} 0)` : ''}, g);
      show(SS_MATHCARD(holder, scene.math, {y: 760, size: 38}), .14, .32);
    }
    const scheduled = scene.events.map((event, i) => ({...event,
      at: Math.min(D - .1, event.at ?? D * (.15 + .7 * i / Math.max(1, scene.events.length - 1)))}));
    for (let k = 1; k < scheduled.length; k++) scheduled[k].at = Math.max(scheduled[k].at, scheduled[k - 1].at);
    function nodeText(id, known) {
      const z = known[id], a = known[id + 'a'];
      if (id.startsWith('L1N')) return z !== undefined ? fmt(z) : '';
      return [z !== undefined ? 'z = ' + fmt(z) : '', a !== undefined ? 'a = ' + fmt(a) : ''].filter(Boolean).join('   ');
    }
    // Highlight by width as well as colour: a theme can make every colour a shade of one brand colour.
    const on = (el, color, width) => { el.setAttribute('stroke', color); el.setAttribute('stroke-width', width); };
    function layout(seconds) {
      const known = {...scene.values};
      for (const id in edges) {
        on(edges[id], COL.faint, 3);
        edges[id].setAttribute('stroke-dasharray', '');
        backArrow[id].setAttribute('opacity', 0);
        weightText[id].setAttribute('fill', COL.dim);
        weightText[id].textContent = weightLabel(id, id in (scene.updated || {}) ? scene.updated[id] : scene.weights[id]);
      }
      for (const id in circles) on(circles[id], COL.dim, 4);
      for (const id in values) values[id].setAttribute('fill', COL.chalk);
      let say = '', warn = '', last = '', products = null, sayMath = '';
      for (const event of scheduled) {
        if (seconds < event.at) break;
        last = event.action;
        const v = event.value;
        products = null;
        if (event.action === 'forward') {
          on(circles[event.node], COL.task, 9);
          // Each product of the sum lights up in turn on the figure: the weight's line and name and the input's
          // node and value in one colour, the same colour as that product written under the network.
          const step = Math.min(1.2, Math.max(.4, (D - event.at) / (event.edges.length + 1)));
          products = [];
          event.edges.forEach((id, k) => {
            if (seconds < event.at + k * step) { on(edges[id], COL.task, 5); return; }
            const f = factor(id), color = PAIRS[k % PAIRS.length];
            const input = f.input ? known[f.input] : known[f.node];
            on(edges[id], color, 8);
            weightText[id].setAttribute('fill', color);
            on(circles[f.node], color, 8);
            values[f.node].setAttribute('fill', color);
            if (f.weight !== undefined && input !== undefined) products.push([fmt(f.weight) + ' × ' + fmt(input), color]);
          });
          if (products.length && scene.bias && scene.bias[event.node] !== undefined
              && seconds >= event.at + event.edges.length * step) products.push([fmt(scene.bias[event.node]), COL.chalk]);
          if (v != null) known[event.node] = v;
          say = 'Forward pass: weighted sum into this node' + (v != null ? ' = ' + fmt(v) : '');
        } else if (event.action === 'activate') {
          on(circles[event.node], COL.good, 9);
          if (v != null) known[event.node + 'a'] = v;
          say = 'Sigmoid activation' + (v != null ? ' = ' + fmt(v) : '');
        } else if (event.action === 'error') {
          on(circles[event.node], COL.bad, 9);
          if (v != null) known.error = v;
          say = 'Error' + (v != null ? ' = ' + fmt(v) : '');
        } else if (event.action === 'backward') {
          event.path.forEach(p => {
            if (p.node) on(circles[p.node], BACK, 9);
            if (p.edge) {
              on(edges[p.edge], BACK, 7);
              edges[p.edge].setAttribute('stroke-dasharray', '14 9');
              backArrow[p.edge].setAttribute('opacity', 1);
            }
          });
          say = event.name || v != null
            ? 'Backward pass: ' + (event.name || 'chain rule step') + (v != null ? ' = ' + fmt(v) : '')
            : 'Backward pass: the gradient flows back from the error';
          sayMath = event.name_math ? '<span>Backward pass:</span>' + mathSpan(event.name_math) +
            (v != null ? mathSpan(`<math><mo>=</mo><mn>${fmt(v)}</mn></math>`) : '') : '';
        } else if (event.action === 'update') {
          on(edges[event.edge], COL.good, 8);
          weightText[event.edge].textContent = theta(event.edge) + ': ' + fmt(event.old) + ' → ' + fmt(v);
          weightText[event.edge].setAttribute('fill', COL.good);
          say = 'Weight update: ' + theta(event.edge) + ' = ' + fmt(event.old) + ' → ' + fmt(v);
          sayMath = '<span>Weight update:</span>' + mathSpan(thetaMath(event.edge)) +
            mathSpan(`<math><mo>=</mo><mn>${fmt(event.old)}</mn><mo>→</mo><mn>${fmt(v)}</mn></math>`);
          const called = (scene.sheet_names || {})[event.edge];
          if (called) warn = 'The sheet writes ' + sheetName(called) + ' for this weight.';
        }
        // "Recomputed, it is undefined" (run ea36e814d2e9): a correction is told only with its value.
        if (event.printed && v != null && String(event.printed) !== fmt(v)) warn = (warn && event.action === 'update' ? warn + ' ' : '') +
          'The source prints ' + event.printed + '. Recomputed, it is ' + fmt(v) + '.';
      }
      for (const id in values) values[id].textContent = nodeText(id, known);
      status.replaceChildren();
      statusDiv.innerHTML = products && products.length ? '' : sayMath;
      if (sayMath && !(products && products.length)) say = '';
      if (products && products.length) {
        // The sum written with each product in its figure's colour: 0.5 × 0.1 + 0.1 × 0.3 + 0.4
        products.forEach(([text, color], k) => {
          const span = document.createElementNS('http://www.w3.org/2000/svg', 'tspan');
          span.setAttribute('fill', color);
          span.textContent = (k ? (text.startsWith('-') ? '  −  ' : '  +  ') : 'z = ') + (k && text.startsWith('-') ? text.slice(1) : text);
          status.appendChild(span);
        });
      } else {
        status.textContent = say || (scene.events.length ? '' : 'The network of this exercise');
      }
      note.textContent = warn;
      g.dataset.network = sizes.join('-');
      g.dataset.networkAction = last;
    }
    layout(0);
    prog(q => layout(q * D), 0, D, q => q);
    return;
  }

  if (scene.system !== 'bounded_fifo') throw Error('Unsupported semantic system');
  rect(76, 334, 277, 226, COL.task);
  rect(1247, 334, 277, 226, COL.task);
  rect(413, 280, 774, 320, COL.task);
  label('Producer', 214, 391, 34, COL.task);
  label('Consumer', 1385, 391, 34, COL.task);
  label('Queue', 800, 340, 36, COL.task);
  moveLine(355, 409, 475);
  moveLine(1188, 1243, 475);
  const span = 676 / scene.capacity;
  const slot = index => 462 + span * (scene.capacity - index - .5);
  // FIFO's head is at the right, next to the consumer. New entries join its left end.
  for (let i = 0; i < scene.capacity; i++) {
    rect(slot(i) - span * .37, 410, span * .74, 130, COL.dim);
  }
  const tailLabel = label('Tail', 516, 572, 25);
  const headLabel = label('Head', 1084, 572, 25);
  const status = label('', 800, 695, 36, COL.task);
  const subhead = label('', 800, 232, 30, COL.dim);
  const applied = label('', 800, 755, 26, COL.chalk);
  const symbols = new Set([...scene.initial, ...scene.events.map(event => event.message).filter(Boolean)]);
  const groups = new Map();
  for (const value of symbols) {
    const token = G(g);
    mk('rect', {x:-30, y:-31, width:60, height:62, rx:10, fill:COL.task}, token);
    T(token, value, {x:0, y:11, size:31, weight:750, anchor:'middle', fill:COL.board});
    groups.set(value, token);
  }
  const scheduled = scene.events.map((event, i) => {
    const at = event.at ?? D * (.25 + .5 * i / Math.max(1, scene.events.length - 1));
    return {...event, at: Math.min(D - .1, at)};
  });
  for (let index = 1; index < scheduled.length; index++) {
    scheduled[index].at = Math.min(D - .1, Math.max(scheduled[index].at, scheduled[index - 1].at));
  }
  function layout(seconds) {
    let displayed = scene.initial, active = null, progress = 1, lastRemoved = '', waiting = '';
    let description = '';
    for (let index = 0; index < scheduled.length; index++) {
      const event = scheduled[index];
      if (seconds < event.at) break;
      active = event;
      const nextAt = scheduled[index + 1]?.at ?? D;
      progress = Math.max(0, Math.min(1, (seconds - event.at) /
        Math.max(.08, Math.min(.78, nextAt - event.at))));
      if (event.action === 'example') { waiting = ''; lastRemoved = ''; description = 'Empty case'; }
      else if (event.action === 'dequeue' && event.accepted) lastRemoved = event.message;
      else if (event.action === 'enqueue') waiting = event.accepted ? '' : event.message;
      displayed = progress >= 1 || !event.accepted || event.action === 'example' ? event.after : event.before;
    }
    for (const [name, token] of groups) {
      let x = displayed.includes(name) ? slot(displayed.indexOf(name)) : null;
      if (name === lastRemoved) x = 1385;
      if (name === waiting) x = 214;
      if (active?.accepted && active.action !== 'example' && progress < 1) {
        const from = active.before.indexOf(name), to = active.after.indexOf(name);
        if (from >= 0 && to >= 0) x = slot(from) + (slot(to) - slot(from)) * progress;
        if (active.message === name) {
          const a = active.action === 'enqueue' ? 214 : slot(from);
          const b = active.action === 'enqueue' ? slot(to) : 1385;
          x = a + (b - a) * progress;
        }
      }
      token.setAttribute('visibility', x === null ? 'hidden' : 'visible');
      token.setAttribute('transform', 'translate(' + (x ?? 0) + ' 475)');
    }
    const occupied = displayed.length;
    put(tailLabel, {x: occupied ? slot(occupied - 1) - (occupied === 1 ? 38 : 0) : 516});
    put(headLabel, {x: occupied ? slot(0) + (occupied === 1 ? 38 : 0) : 1084});
    subhead.textContent = description;
    status.textContent = active && !active.accepted ?
      (active.action === 'enqueue' ? 'Queue full. Producer waits.' : 'Queue empty. Consumer waits.') : '';
    applied.textContent = active?.accepted && active.action === 'enqueue' ? 'Message enters at the tail' :
      active?.accepted && active.action === 'dequeue' ? 'Oldest message leaves at the head' : '';
    g.dataset.queue = displayed.join(',');
    g.dataset.queueAction = active?.action ?? '';
    g.dataset.queueAccepted = active ? String(active.accepted) : '';
  }
  layout(0);
  prog(q => layout(q * D), 0, D, q => q);
}
