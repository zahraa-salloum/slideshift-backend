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
    // A card behind the network: the stage check measures what is drawn, and thin lines alone covered 21%.
    mk('rect', {x: 150, y: 165, width: 1300, height: scene.math ? 640 : 630, rx: 22, fill: COL.board,
      stroke: COL.faint, 'stroke-width': 2}, g);
    const ui = mk('g', {'data-role': 'ui'}, g);         // the renderer's own words, not claims about the book
    const uiLabel = (text, x, y, size, fill, anchor = 'middle') => T(ui, text, {x, y, size, fill, anchor, weight: 650});
    const x0 = 300, x1 = 1300, top = 250, bottom = scene.math ? 560 : 650;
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
    const status = uiLabel('', 800, scene.math ? 650 : 720, 30, COL.task);
    const note = uiLabel('', 800, scene.math ? 690 : 760, 23, COL.bad);
    uiLabel('Schematic. Values from the source.', 1440, 860, 18, COL.dim, 'end');
    if (scene.math) show(SS_MATHCARD(g, scene.math, {y: 760, size: 38}), .14, .32);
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
      let say = '', warn = '', last = '';
      for (const event of scheduled) {
        if (seconds < event.at) break;
        last = event.action;
        const v = event.value;
        if (event.action === 'forward') {
          event.edges.forEach(id => on(edges[id], COL.task, 7));
          on(circles[event.node], COL.task, 9);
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
            if (p.node) on(circles[p.node], COL.whole, 9);
            if (p.edge) {
              on(edges[p.edge], COL.whole, 7);
              edges[p.edge].setAttribute('stroke-dasharray', '14 9');
              backArrow[p.edge].setAttribute('opacity', 1);
            }
          });
          say = 'Backward pass: the gradient flows back from the error';
        } else if (event.action === 'update') {
          on(edges[event.edge], COL.good, 8);
          weightText[event.edge].textContent = theta(event.edge) + ': ' + fmt(event.old) + ' → ' + fmt(v);
          weightText[event.edge].setAttribute('fill', COL.good);
          say = 'Weight update: ' + theta(event.edge) + ' = ' + fmt(event.old) + ' → ' + fmt(v);
          const called = (scene.sheet_names || {})[event.edge];
          if (called) warn = 'The sheet writes ' + sheetName(called) + ' for this weight.';
        }
        if (event.printed) warn = (warn && event.action === 'update' ? warn + ' ' : '') +
          'The source prints ' + event.printed + '. Recomputed, it is ' + fmt(v) + '.';
      }
      for (const id in values) values[id].textContent = nodeText(id, known);
      status.textContent = say || (scene.events.length ? '' : 'The network of this exercise');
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
