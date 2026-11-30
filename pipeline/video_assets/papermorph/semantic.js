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
