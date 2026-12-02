"""Motion graphics selected from the checked lesson content."""
from __future__ import annotations

import re

from . import board_math, math_scenes, vector_scenes, video_art, video_render as draw, video_visuals
from .checks import equations
from .checks.narration import MARK
from .checks.text_source import tokens

HELPERS_JS = r"""
function SS_ICON(p, kind, x, y, size, start = 0, duration = 0) {
  const g = SS_LIFT(G(p, {x, y, s: size}));
  const circle = (cx,cy,r,fill) => mk('circle', {cx,cy,r,fill}, g);
  const rect = (x,y,width,height,rx,fill) => mk('rect', {x,y,width,height,rx,fill}, g);
  const stroke = (d, color = COL.task) => path(g,d,{fill:'none',stroke:color,'stroke-width':4,
    'stroke-linecap':'round','stroke-linejoin':'round'});
  circle(0,0,75,COL.whole).style.opacity = '.21';
  if (kind === 'code' || kind === 'folder') {
    rect(-54,-39,108,80,12,COL.chalk);
    for (const x of [-40,-31,-22]) circle(x,-25,2.4,COL.whole);
    if (kind === 'folder') { rect(-28,-9,26,12,4,COL.whole); rect(-28,-3,56,30,4,COL.whole); }
    else stroke('M-20 -4L-31 6L-20 16M20 -4L31 6L20 16M7 -9L-7 22',COL.board);
  } else if (kind === 'agent') {
    stroke('M0 -40V-57');
    circle(0,-57,6,COL.whole);
    rect(-46,-25,92,53,13,COL.task); rect(-38,-40,76,77,21,COL.task);
    rect(-30,-27,60,49,13,COL.chalk);
    circle(-13,-10,5,COL.board); circle(13,-10,5,COL.board);
    stroke('M-9 7Q0 17 9 7',COL.whole);
  } else if (kind === 'book') {
    stroke('M0 -24Q-19 -40 -46 -27V31Q-21 19 0 35Q19 19 46 31V-27Q20 -40 0 -24V35');
    stroke('M-34 -14Q-21 -19 -10 -10M-34 -1Q-21 -6 -10 3M10 -10Q24 -19 34 -14M10 3Q24 -6 34 -1');
  } else if (kind === 'atom' || kind === 'nucleus') {
    const nucleus = G(g);
    const nucleon = (cx, cy, fill) => mk('circle', {cx, cy, r:11, fill, stroke:COL.board, 'stroke-width':2}, nucleus);
    if (kind === 'atom') {
      for (const angle of [-32, 32, 90]) {
        const orbit = G(g, {r:angle});
        mk('ellipse', {cx:0, cy:0, rx:64, ry:24, fill:'none', stroke:COL.task, 'stroke-width':2}, orbit);
        const moving = G(orbit);
        mk('circle', {cx:-64, cy:0, r:6, fill:COL.whole, stroke:COL.board, 'stroke-width':2}, moving);
        if (duration > 0) prog(q => put(moving,{x:64-64*Math.cos(q*2*Math.PI),y:24*Math.sin(q*2*Math.PI)}),
                               start,duration,lin);
      }
    }
    nucleon(-8,-7,COL.task); nucleon(8,-7,COL.whole); nucleon(0,8,COL.task);
    g.append(nucleus);
  } else if (kind === 'proton' || kind === 'neutron' || kind === 'electron') {
    circle(0,0,kind === 'electron' ? 22 : 45,kind === 'proton' ? COL.task : COL.whole);
    if (kind !== 'neutron') {
      stroke(kind === 'proton' ? 'M-12 0H12M0 -12V12' : 'M-9 0H9',COL.board);
    }
  } else if (kind === 'dial') {
    stroke('M-43 26A44 44 0 0 1 43 26');
    for (const x of [-29, 0, 29]) circle(x, x ? 0 : -18, 4, COL.whole);
    const needle = G(g, {y:22, r:-42});
    path(needle, 'M0 0V-42', {stroke:COL.task,'stroke-width':5});
    if (duration > 0) tw(needle, {r:42}, start, duration);
    circle(0,22,6,COL.task);
  } else if (kind === 'layers') {
    stroke('M-46 -17L0 -40L46 -17L0 6ZM-46 1L0 24L46 1M-46 19L0 42L46 19');
  } else if (kind === 'branch') {
    stroke('M-40 0H-10L21 -24H40M-10 0L21 24H40');
    circle(-41,0,6,COL.task); circle(41,-24,6,COL.whole); circle(41,24,6,COL.whole);
  } else if (kind === 'target') {
    stroke('M-42 0A42 42 0 1 1 42 0A42 42 0 1 1 -42 0M-22 0A22 22 0 1 1 22 0A22 22 0 1 1 -22 0');
    circle(0,0,8,COL.whole);
  } else if (kind === 'chart') {
    stroke('M-43 -34V39H43');
    rect(-32,9,15,23,3,COL.whole); rect(-9,-2,15,34,3,COL.task); rect(14,-18,15,50,3,COL.task);
    stroke('M-30 -9L-8 -25L6 -22L33 -45M21 -45H33V-33');
  } else {
    circle(0,0,41,COL.board);
    stroke('M0 -43A43 43 0 1 1 0 43A43 43 0 1 1 0 -43M-16 15L-7 -8L18 -19L7 6Z');
    circle(0,0,4,COL.task);
  }
  return g;
}
function SS_CARD(p, str, opts) {
  // An equation from the book on a light card, sized to its text, with the lift shadow.
  const g = SS_LIFT(G(p, {o: opts.o || 0}));
  const card = mk('rect', {rx: 22, fill: COL.board, stroke: COL.faint, 'stroke-width': 2, 'stroke-opacity': .3}, g);
  const text = LINES(g, str, {...opts, o: 1});
  const [x, y, w, h] = text._box, used = Math.min(w, Math.max(...[...text.querySelectorAll('text')]
    .map(t => t.getComputedTextLength())) + 96);
  const left = opts.anchor === 'middle' ? opts.x - used / 2 : x;
  for (const [k, v] of Object.entries({x: left, y: y - 26, width: used, height: h + 52})) card.setAttribute(k, v);
  g._box = [left, y - 26, used, h + 52];
  return g;
}
function SS_EQ(p, pieces, { y = 420, size = 76, t0 = 0, dur = 2, from = pieces.length, error = false, o = 0 } = {}) {
  // An equation built piece by piece on a card (row R44): "6²", then "= 6", "× 6", then the result
  // "= 36" in the theme's colour. A common error is struck through and labelled once it is complete.
  const g = SS_LIFT(G(p, {o})), maxW = 1340;
  const widths = (k) => { SS_MEASURE.font = '700 ' + k + 'px ' + UI; return pieces.map(t => SS_MEASURE.measureText(t).width); };
  let s = size;
  const span = (k) => widths(k).reduce((a, b) => a + b, 0) + k * .32 * (pieces.length - 1);
  while (s > 30 && span(s) > maxW) s -= 2;
  const each = widths(s), gap = s * .32, total = span(s), left = 800 - total / 2;
  mk('rect', {x: left - 48, y: y - s * 1.05, width: total + 96, height: s * 1.6, rx: 22, fill: COL.board,
              stroke: COL.faint, 'stroke-width': 2, 'stroke-opacity': .3}, g);
  const step = pieces.length > 1 ? dur / pieces.length : 0;
  let x = left;
  pieces.forEach((text, i) => {
    const t = T(g, text, {x, y, size: s, weight: 700, fill: i >= from ? COL.task : COL.chalk, o: 0});
    show(t, t0 + i * step, .3);
    x += each[i] + gap;
  });
  g._box = [left - 48, y - s * 1.05, total + 96, s * 1.6];
  if (error) {
    const strike = path(g, 'M' + (left - 20) + ' ' + (y - s * .32) + 'H' + (left + total + 20),
                        {stroke: COL.bad, 'stroke-width': 6}, {d: 0});
    draw(strike, t0 + dur + .2, .5);
    const label = T(g, 'Common error', {x: 800, y: y - s * 1.05 - 24, size: 30, weight: 700, fill: COL.bad,
                                        anchor: 'middle', o: 0});
    show(label, t0 + dur + .2, .3);
  }
  return g;
}
function SS_FOCUS(p, id, box, from, to, t0, dur) {
  // A picture in a frame, the camera gliding from one region to another (row R45). from and to are
  // [x share, y share, zoom]. The picture is cut to its frame (a nested svg), so it never leaves it.
  const src = SS_FIGURES[id];
  if (!src) throw new Error('no figure ' + String(id).slice(0, 20));
  const [x, y, w, h] = box, g = SS_LIFT(G(p, {o: 0}));
  g.setAttribute('data-clip', '1');           // the stage check measures what is inside the frame
  mk('rect', {x, y, width: w, height: h, rx: 18, fill: COL.board, 'data-frame': '1'}, g);
  const view = mk('svg', {x, y, width: w, height: h, viewBox: '0 0 ' + w + ' ' + h}, g);
  view.style.overflow = 'hidden';
  mk('image', {href: src, x: 0, y: 0, width: w, height: h, preserveAspectRatio: 'xMidYMid meet'}, view);
  const frame = (c) => {
    const vw = w / c[2], vh = h / c[2];
    return [Math.min(w - vw, Math.max(0, c[0] * w - vw / 2)), Math.min(h - vh, Math.max(0, c[1] * h - vh / 2)), vw, vh];
  };
  const a = frame(from), b = frame(to);
  const set = (q) => view.setAttribute('viewBox', a.map((v, i) => (v + (b[i] - v) * q).toFixed(2)).join(' '));
  set(0);
  if (String(from) !== String(to)) prog(set, t0, dur);
  g._box = box;
  return g;
}
function SS_RICH(p, html, {x, y, w, size = 30, weight = 500, fill = COL.chalk, align = 'left', o = 1} = {}) {
  // A line with maths in it: the book's words and its equations as MathML (board_math), so a formula is written
  // the same way on every scene (logarithms sheet: some scenes showed maths, others "log_b" as typed).
  const g = G(p, {o});
  const fo = mk('foreignObject', {x, y, width: w, height: 400}, g);
  const div = document.createElementNS('http://www.w3.org/1999/xhtml', 'div');
  div.style.cssText = `font: ${weight} ${size}px 'Segoe UI', sans-serif; font-size: ${size}px; line-height: 1.3;` +
                      `color: ${fill}; width: ${w}px; text-align: ${align}`;
  div.innerHTML = html;
  div.querySelectorAll('math').forEach((m) => { m.setAttribute('display', 'inline');
    m.style.fontFamily = "'Cambria Math', Cambria, serif"; m.style.fontSize = '1.08em'; });
  fo.appendChild(div);
  while (div.scrollWidth > w + 2 && size > 14) { size -= 2; div.style.fontSize = size + 'px'; }   // a long equation fits its room
  let high = div.offsetHeight || div.scrollHeight || size * 1.4;
  while (high > 400 && size > 16) {               // never taller than its room
    size -= 2; div.style.fontSize = size + 'px'; high = div.offsetHeight || high;
  }
  fo.setAttribute('height', high + 6);
  g._box = [x, y, w, high + 6];
  g._high = high;
  return g;
}
function SS_MATHCARD(p, mathml, { y = 420, size = 64, error = false, o = 0 } = {}) {
  // An equation of the book written as maths on a card, centred (it replaces the piece-by-piece build when the
  // line can be written as maths: "log_b(M^k) = k · log_b(M)").
  const g = SS_LIFT(G(p, {o})), maxW = 1340;
  const card = mk('rect', {x: 0, y: 0, width: 10, height: 10, rx: 22, fill: COL.board, stroke: COL.faint,
                           'stroke-width': 2, 'stroke-opacity': .3}, g);
  const fo = mk('foreignObject', {x: 130, y: y - size, width: maxW, height: 400}, g);
  const div = document.createElementNS('http://www.w3.org/1999/xhtml', 'div');
  div.style.cssText = `font: 600 ${size}px 'Cambria Math', Cambria, serif; font-size: ${size}px; color: ` +
                      `${error ? COL.bad : COL.task}; width: max-content; white-space: nowrap`;
  div.innerHTML = mathml;
  fo.appendChild(div);
  let wide = div.offsetWidth || maxW, s = size;
  if (wide > maxW) { s = Math.max(24, Math.floor(size * maxW / wide * .96)); div.style.fontSize = s + 'px'; wide = div.offsetWidth || maxW; }
  const high = div.offsetHeight || s * 1.5, left = 800 - wide / 2;
  fo.setAttribute('x', left); fo.setAttribute('y', y - high / 2); fo.setAttribute('width', wide + 4); fo.setAttribute('height', high + 4);
  for (const [k, v] of Object.entries({x: left - 48, y: y - high / 2 - 24, width: wide + 96, height: high + 48})) card.setAttribute(k, v);
  g._box = [left - 48, y - high / 2 - 24, wide + 96, high + 48];
  if (error) {
    const label = T(g, 'Common error', {x: 800, y: y - high / 2 - 40, size: 30, weight: 700, fill: COL.bad, anchor: 'middle'});
  }
  return g;
}
function SS_COLUMN(p, items, box, t0, D) {
  // The book's points of a part, one by one in a column beside its picture, in pages that fit. A point with
  // maths in it comes as {text, html} and is written by SS_RICH.
  const [x, y, w, h] = box, gap = 18, pages = [];
  let page = [], used = 0;
  for (const item of items) {
    const text = typeof item === 'string' ? item : item.text;
    const html = typeof item === 'string' ? '' : (item.html || '');
    const fit = SS_fit(text, w - 34, h, 30, 500);
    const height = html ? fit.lines.length * fit.step * 1.25 : fit.lines.length * fit.step;
    if (page.length && used + gap + height > h) { pages.push(page); page = []; used = 0; }
    used += (page.length ? gap : 0) + height;
    page.push({text, html, fit});
  }
  if (page.length) pages.push(page);
  const slot = Math.max(.5, D - t0) / Math.max(1, pages.length);
  pages.forEach((pg, i) => {
    const g = G(p, {o: 0}), start = t0 + i * slot + (i ? .35 : 0);
    let top = y;
    pg.forEach(({text, html, fit}, j) => {
      const item = SS_LIFT(G(g, {o: 0}), true);
      mk('circle', {cx: x + 8, cy: top + fit.size * .62, r: 7, fill: COL.whole}, item);
      if (html) {
        const rich = SS_RICH(item, html, {x: x + 34, y: top + 2, w: w - 34, size: fit.size});
        top += rich._high + gap;
      } else {
        LINES(item, text, {x: x + 34, y: top + fit.size, w: w - 34, h, size: fit.size, o: 1});
        top += fit.lines.length * fit.step + gap;
      }
      show(item, start + .1 + .6 * slot * j / pg.length, .35);
    });
    show(g, start, .25);
    if (i < pages.length - 1) hide(g, t0 + (i + 1) * slot, .25);
  });
}
// ---------------------------------------------------------- storyboard templates (row R47)
// Drawn by code from a storyboard the director writes: which template, which objects (an icon, an
// AI image or a book figure, all pictures keyed in SS_FIGURES) and which words of the book. Styled
// after the hand made C3 preview: big objects on soft circles, short labels in pills, drawn arrows.
function SS_PILL(p, text, x, y, {size = 26, on = true, o = 0} = {}) {
  SS_MEASURE.font = '700 ' + size + 'px ' + UI;
  const w = Math.min(560, SS_MEASURE.measureText(text).width + size * 1.4), h = size * 1.7, g = G(p, {o});
  mk('rect', {x: x - w / 2, y: y - h / 2, width: w, height: h, rx: h / 2, fill: on ? COL.task : COL.board,
              stroke: COL.task, 'stroke-width': 2}, g);
  LINES(g, text, {x, y, w: w - size, h, size, weight: 700, anchor: 'middle', middle: true, fill: on ? COL.board : COL.task, o: 1});
  g._box = [x - w / 2, y - h / 2, w, h];
  return g;
}
function SS_OBJ(p, key, cx, cy, r, {o = 0} = {}) {
  // An object on a soft circle: an icon fills most of it, a picture sits in a rounded frame on it.
  const g = SS_LIFT(G(p, {o}));
  mk('circle', {cx, cy, r, fill: COL.whole}, g).style.opacity = '.18';
  const side = key.startsWith('icon:') ? Math.max(220, r * 1.35) : r * 1.62;
  FIGURE(g, key, {x: cx - side / 2, y: cy - side / 2, w: side, h: side, o: 1});
  g._box = [cx - r, cy - r, 2 * r, 2 * r];
  return g;
}
function SS_TITLE(p, text) {
  const t = LINES(p, text, {x: 800, y: 130, w: 1340, h: 90, size: 48, weight: 700, anchor: 'middle', middle: true,
                            fill: COL.task});
  show(t, 0, .3);
  return t;
}
function SS_TRANSFORM(p, s, D) {
  // A becomes B: A comes in, an arrow is drawn, B comes in on its cue; B's label may change with the voice.
  SS_TITLE(p, s.title);
  const a = SS_OBJ(p, s.a.key, 450, 410, 190), b = SS_OBJ(p, s.b.key, 1150, 410, 190);
  show(a, s.a.at, .45);
  const la = SS_PILL(p, s.a.label, 450, 650); show(la, s.a.at + .2, .3);
  if (s.a.note) { const n = LINES(p, s.a.note, {x: 450, y: 735, w: 660, h: 110, size: 30, anchor: 'middle'}); show(n, s.a.at + .5, .3); }
  const arrow = path(p, 'M680 410H900M872 384L904 410L872 436', {stroke: COL.task, 'stroke-width': 7, fill: 'none'}, {d: 0});
  draw(arrow, Math.max(0, s.b.at - .5), .45);
  show(b, s.b.at, .45);
  const labels = [s.b.label, ...(s.b.cycle || []).map(c => c.label)], times = [s.b.at, ...(s.b.cycle || []).map(c => c.at)];
  labels.forEach((text, i) => {
    const pill = SS_PILL(p, text, 1150, 650); show(pill, times[i] + .2, .3);
    if (i < labels.length - 1) hide(pill, times[i + 1] - .1, .2);
  });
  if (s.b.note) { const n = LINES(p, s.b.note, {x: 1150, y: 735, w: 660, h: 110, size: 30, anchor: 'middle'}); show(n, s.b.at + .5, .3); }
}
function SS_COMPARE(p, s, D) {
  // Two sides, the left one first, the right one on its cue, a quiet line between them.
  SS_TITLE(p, s.title);
  const line = path(p, 'M800 240V830', {stroke: COL.faint, 'stroke-width': 3, fill: 'none'}, {d: 0});
  draw(line, .3, .5);
  [[s.left, 420], [s.right, 1180]].forEach(([side, x]) => {
    const obj = SS_OBJ(p, side.key, x, 380, 170); show(obj, side.at, .4);
    if (side.key.startsWith('ai:')) {
      const caption = LINES(p, 'AI generated image', {x, y: 540, w: 340, h: 32, size: 20, anchor: 'middle',
                                                    middle: true, fill: COL.dim});
      show(caption, side.at, .4);
    }
    const pill = SS_PILL(p, side.label, x, 580); show(pill, side.at + .2, .3);
    SS_COLUMN(p, side.points || [], [x - 350, 632, 700, 210], side.at + .5, D);
  });
}
function SS_TIMELINE(p, s, D) {
  // Steps on a track, numbered, one after the other; the current one ("You are here") stands out.
  SS_TITLE(p, s.title);
  const n = s.steps.length, left = 190, right = 1410, gap = (right - left) / Math.max(1, n - 1), y = 430;
  const track = path(p, 'M' + left + ' ' + y + 'H' + right, {stroke: COL.faint, 'stroke-width': 6, fill: 'none'}, {d: 0});
  draw(track, .2, .6);
  s.steps.forEach((text, i) => {
    const x = n > 1 ? left + i * gap : 800, here = i === s.here, at = .5 + i * Math.min(.45, D * .5 / n);
    const dot = G(p, {o: 0});
    // No step numbers: a number code adds is not in the book, and the stage check refuses it.
    mk('circle', {cx: x, cy: y, r: here ? 34 : 20, fill: here ? COL.task : COL.board, stroke: COL.task, 'stroke-width': 4}, dot);
    show(dot, at, .3);
    const label = LINES(p, text, {x, y: y + 95, w: Math.min(220, gap - 16), h: 90, size: 24, weight: here ? 700 : 500,
                                  anchor: 'middle', fill: here ? COL.task : COL.chalk});
    show(label, at + .1, .3);
  });
  if (s.here !== null && s.here !== undefined) {
    const x = n > 1 ? left + s.here * gap : 800, pill = SS_PILL(p, 'You are here', x, y - 95, {size: 22});
    show(pill, s.here_at, .35);
  }
}
function SS_ANATOMY(p, s, D) {
  // A picture with its parts named: pointer lines are drawn only when code located the part (row R54).
  SS_TITLE(p, s.title);
  const box = [140, 210, 820, 620], [bx, by, bw, bh] = box;
  const pic = SS_FOCUS(p, s.subject.key, box, [.5, .5, 1], [.5, .5, 1], 0, .1);
  show(pic, .1, .4);
  if (s.subject.ai) { const c = LINES(p, 'AI generated image', {x: bx + bw / 2, y: by + bh + 30, w: 600, h: 34, size: 22, anchor: 'middle', middle: true, fill: COL.dim}); show(c, .1, .4); }
  s.labels.forEach((item, i) => {
    const y = 270 + i * Math.min(140, 540 / Math.max(1, s.labels.length));
    const pill = SS_PILL(p, item.text, 1230, y, {size: 24, on: false});
    show(pill, item.at, .3);
    if (item.anchored) {
      const px = bx + item.x * bw, py = by + item.y * bh;
      const lead = path(p, 'M' + (pill._box[0] - 8) + ' ' + y + 'L' + px + ' ' + py, {stroke: COL.task, 'stroke-width': 3, fill: 'none'}, {d: 0});
      const dot = mk('circle', {cx: px, cy: py, r: 9, fill: COL.task}, p);
      put(dot, {o: 0});
      draw(lead, item.at + .1, .4); show(dot, item.at + .4, .2);
    }
  });
}
function SS_ANNOTATED(p, s, D) {
  // Persistent figure that stays visible across beats while on-figure values and step equations layer on.
  SS_TITLE(p, s.title);
  const hasSide = (s.equations && s.equations.length) || (s.points && s.points.length);
  const box = hasSide ? [70, 165, 860, 620] : [180, 165, 1240, 620];
  const [fx, fy, fw, fh] = box;
  const pic = SS_FOCUS(p, s.subject.key, box, [.5, .5, 1], [.5, .5, 1], 0, .1);
  // Where the picture really is inside its frame (fitted with margins): marks are placed on the picture.
  let [bx, by, bw, bh] = box;
  if (s.aspect > 0) {
    if (fw / fh > s.aspect) { bw = fh * s.aspect; bx = fx + (fw - bw) / 2; }
    else { bh = fw / s.aspect; by = fy + (fh - bh) / 2; }
  }
  show(pic, 0, .25);
  if (s.subject.ai) {
    const c = LINES(p, 'AI generated image', {x: bx + bw / 2, y: by + bh + 30, w: 600, h: 34, size: 22, anchor: 'middle', middle: true, fill: COL.dim});
    show(c, .05, .25);
  }
  // Nothing may cover the figure's own labels or another mark: each label is a small box to keep clear.
  const placed = (s.avoid || []).map((a) => [bx + a.x * bw, by + a.y * bh, Math.max(20, (a.w || .05) * bw),
                                              Math.max(16, (a.h || .04) * bh)]);
  (s.rings || []).forEach((r) => placed.push([bx + r.x * bw, by + r.y * bh, 64, 64]));
  const clear = (cx, cy, pw, ph) => !placed.some(([px, py, qw, qh]) =>
    Math.abs(cx - px) < (pw + qw) / 2 + 6 && Math.abs(cy - py) < (ph + qh) / 2 + 6);
  (s.badges || []).forEach((b) => {
    const size = b.past ? 20 : 22;
    SS_MEASURE.font = '700 ' + size + 'px ' + UI;
    const pw = Math.min(340, SS_MEASURE.measureText(b.text).width + size * 1.4), ph = size * 1.65;
    const ax = bx + b.x * bw, ay = by + b.y * bh;
    // Beside its node, not on it: above, below, right, left, then further out, the first spot that is clear.
    const spots = [[0, -48], [0, 48], [pw / 2 + 40, 0], [-pw / 2 - 40, 0], [0, -92], [0, 92],
                   [pw / 2 + 40, -48], [-pw / 2 - 40, -48], [pw / 2 + 40, 48], [-pw / 2 - 40, 48]];
    const fit = (dx, dy) => [Math.max(bx + pw / 2 + 8, Math.min(bx + bw - pw / 2 - 8, ax + dx)),
                             Math.max(by + ph / 2 + 8, Math.min(by + bh - ph / 2 - 8, ay + dy))];
    let [cx, cy] = fit(...spots[0]);
    for (const [dx, dy] of spots) {
      const [tx, ty] = fit(dx, dy);
      if (clear(tx, ty, pw, ph)) { cx = tx; cy = ty; break; }
    }
    placed.push([cx, cy, pw, ph]);
    const g = G(p, {o: 0});
    g.setAttribute('data-overlay', '1');
    if (!b.past) {
      const ring = mk('circle', {cx: bx + b.x * bw, cy: by + b.y * bh, r: 16, fill: 'none', stroke: COL.task, 'stroke-width': 4}, g);
      ring.style.opacity = '.65';
    }
    const pill = SS_PILL(g, b.text, cx, cy, {size, on: !b.past, o: 1});
    if (b.past) pill.style.opacity = '.72';
    show(g, b.past ? 0 : (b.at || .3), b.past ? .15 : .35);
  });
  // The parts this step uses, circled where their labels are on the figure (part_rings in Python).
  (s.rings || []).forEach((r, i) => {
    const ring = mk('circle', {cx: bx + r.x * bw, cy: by + r.y * bh, r: 30, fill: 'none', stroke: COL.task,
                               'stroke-width': 5}, p);
    ring.setAttribute('data-overlay', '1');
    put(ring, {o: 0});
    show(ring, .25 + i * .2, .3);
  });
  // The part of a slide the voice is explaining, boxed where it is on the slide (a slide tour, video_subject): the
  // parts explained before keep a faint box, so the student sees the diagram walked through part by part.
  (s.spots || []).forEach((r, i) => {
    const pad = 8, rx = bx + r.x * bw - pad, ry = by + r.y * bh - pad;
    const box = mk('rect', {x: rx, y: ry, width: r.w * bw + 2 * pad, height: r.h * bh + 2 * pad, rx: 10,
                            fill: r.past ? 'none' : COL.task, 'fill-opacity': r.past ? 0 : .12, stroke: COL.task,
                            'stroke-opacity': r.past ? .35 : 1, 'stroke-width': r.past ? 2 : 5}, p);
    box.setAttribute('data-overlay', '1');
    put(box, {o: 0});
    show(box, r.past ? 0 : .2 + i * .25, r.past ? .15 : .35);
  });
  // A part the step takes out of the circuit ("treat the capacitor as an open circuit"): crossed out where it
  // is, with the word "open" beside it, so the figure itself changes with the step.
  (s.opens || []).forEach((o, i) => {
    const ox = bx + o.x * bw, oy = by + o.y * bh + 28, r = 34;
    const g = G(p, {o: 0});
    g.setAttribute('data-overlay', '1');
    mk('rect', {x: ox - r, y: oy - r, width: 2 * r, height: 2 * r, rx: 12, fill: COL.board, opacity: .82}, g);
    mk('path', {d: `M${ox - r + 10} ${oy - r + 10}L${ox + r - 10} ${oy + r - 10}M${ox + r - 10} ${oy - r + 10}L${ox - r + 10} ${oy + r - 10}`,
                stroke: COL.bad, 'stroke-width': 7, 'stroke-linecap': 'round'}, g);
    placed.push([ox, oy, 2 * r, 2 * r]);
    // The tag goes where it covers no label, circle or mark: below, above, left or right of the cross.
    const tw = 72, th = 34;
    const spot = [[0, r + 24], [0, -r - 24], [-r - 48, 0], [r + 48, 0]]
      .map(([dx, dy]) => [ox + dx, oy + dy]).find(([tx, ty]) => clear(tx, ty, tw, th)) || [ox, oy + r + 24];
    SS_PILL(g, 'open', spot[0], spot[1], {size: 20, on: true, o: 1});
    placed.push([spot[0], spot[1], tw, th]);
    show(g, .3 + i * .2, .35);
  });
  if (s.equations && s.equations.length) {
    // The board, written as maths (MathML from board_math, else the plain line), no boxes: the lines written
    // before stay, faded, and the new lines are written in one after another. Lines never overlap: each is
    // measured and the next starts under it; a board taller than the room is scaled down as a whole.
    const sx = 965, sw = 590, top = 195, room = 680, gap = 22;
    const fresh = s.equations.filter((eq) => !eq.past);
    const slot = Math.max(1.2, (D - .4) / Math.max(1, fresh.length));
    const size = s.equations.length > 4 ? 26 : 32;
    const board = G(p);
    let y = top, k = 0, lastStep = -1;
    // One block of the board (a step's title or its maths) at y: its real size is measured in the stage's own
    // pixels (offsetWidth and offsetHeight), never on screen: the player shrinks the stage to the window, and
    // a size measured on screen let the Vth fraction overlap the next line and run off the edge.
    const block = (g, css, fill) => {
      const fo = mk('foreignObject', {x: sx, y, width: sw, height: 400}, g);
      const div = document.createElementNS('http://www.w3.org/1999/xhtml', 'div');
      div.style.cssText = css + ';width:max-content;white-space:nowrap';
      fill(div);
      fo.appendChild(div);
      const px = parseFloat(div.style.fontSize || size);
      const wide = div.offsetWidth || div.scrollWidth || 0;
      if (wide > sw) div.style.fontSize = Math.max(15, Math.floor(px * sw / wide * .96)) + 'px';
      div.style.width = sw + 'px';
      div.style.whiteSpace = 'normal';
      const high = div.offsetHeight || div.scrollHeight || px * 1.5;
      fo.setAttribute('height', high + 8);
      y += high + 8;
      return fo;
    };
    s.equations.forEach((eq) => {
      const g = G(board, {o: 0});
      const at = eq.past ? 0 : .35 + k * slot * .6;
      const group = eq.head || eq.step || 0;
      if (group && group !== lastStep) {
        // The book's own step, or the name of the table row the line is from, written above its maths.
        y += lastStep === -1 ? 0 : 10;
        const title = block(g, `font: 700 ${Math.round(size * .66)}px 'Segoe UI', sans-serif; font-size: ${Math.round(size * .66)}px;` +
                               `color: ${COL.dim}`,
                            (div) => { div.textContent = eq.head ? eq.head : (eq.step_text ? `Step ${eq.step} · ${eq.step_text}` : `Step ${eq.step}`); });
        if (eq.past) title.style.opacity = '.55';
        lastStep = group;
      }
      const fo = block(g, `font: ${eq.past ? 400 : 600} ${size}px 'Cambria Math', 'Cambria', serif; font-size: ${size}px;` +
                          `line-height: 1.25; color: ${eq.error ? COL.bad : (eq.past ? COL.dim : COL.task)}`,
                       (div) => { if (eq.mathml) div.innerHTML = eq.mathml; else div.textContent = eq.equation; });
      if (eq.past) fo.style.opacity = '.5';
      show(g, at, eq.past ? .15 : .35);
      if (!eq.past) k += 1;
      y += gap - 8;
    });
    if (y - top > room) {
      const scale = room / (y - top);
      board.setAttribute('transform', `translate(${sx} ${top}) scale(${scale.toFixed(3)}) translate(${-sx} ${-top})`);
    }
  } else if (s.points && s.points.length) {
    SS_COLUMN(p, s.points, [965, 185, 565, 600], .4, D);
  }
}
function SS_POWER(p, base, exponent, duration) {
  const cell = base === 2 ? 145 : base === 3 ? 110 : 82;
  const levels = exponent === 3 ? base : 1;
  for (let h = 0; h < levels; h++) {
    for (let row = 0; row < base; row++) {
      for (let col = 0; col < base; col++) {
        const x = 800 + (col - row) * cell * .63;
        const y = 510 + (row + col - base + 1) * cell * .31 - h * cell * .50 + (levels-1)*cell*.23;
        const cube = G(p,{x,y,o:0});
        const edge = {stroke:COL.board,'stroke-width':3, 'stroke-linejoin':'round'};
        const a = cell * .63, b = cell * .31, z = exponent === 3 ? cell * .5 : 11;
        const face = (points, fill) => mk('polygon',{points:points.join(' '),fill,...edge},cube);
        face([[0,-b],[a,0],[0,b],[-a,0]],COL.whole);
        face([[0,b],[a,0],[a,z],[0,b+z]],COL.task);
        face([[-a,0],[0,b],[0,b+z],[-a,z]],COL.dim);
        const progress = (h*base*base+row*base+col)/(levels*base*base);
        show(cube, duration * (.10 + .65 * progress), .18);
      }
    }
  }
}
function SS_TRACK(p, x, y, route, start, duration) {
  path(p, 'M'+(x-170)+' '+y+'h340', {fill:'none',stroke:COL.faint,'stroke-width':7});
  mk('rect',{x:x-18,y:y-21,width:36,height:42,rx:6,fill:COL.task},p);
  const points = route ? [[-170,0],[-78,0],[-78,-41],[82,-41],[82,0],[170,0]] : [[-170,0],[-34,0]];
  path(p, points.map(([dx,dy],i)=>(i?'L':'M')+(x+dx)+' '+(y+dy)).join(' '), {
    fill:'none',stroke:COL.whole,'stroke-width':7,'stroke-linecap':'round','stroke-linejoin':'round'
  });
  const moving = G(p,{x:x+points[0][0],y:y+points[0][1]});
  mk('circle',{cx:0,cy:0,r:10,fill:COL.chalk},moving);
  for (let i=1;i<points.length;i++) {
    const [dx,dy]=points[i];
    tw(moving,{x:x+dx,y:y+dy},start+duration*(i-1)/(points.length-1),duration/(points.length-1),lin);
  }
}
"""

SCIENCE_MOTIFS = (
    ("proton", r"^\s*proton\b"),
    ("neutron", r"^\s*neutron\b"),
    ("electron", r"^\s*electron\b"),
    ("nucleus", r"\b(nucleus|nuclei|atomic number|mass number)\b"),
    ("atom", r"\b(atoms?|atomic)\b"),
)

MOTIFS = (
    ("dial", r"\b(temperature|configuration|settings|parameters?|thresholds?)\b"),
    ("layers", r"\b(layers?|architecture|stack)\b"),
    ("branch", r"\b(decisions?|choices?|routes?|reasoning)\b"),
    ("target", r"\b(goals?|objectives?|targets?)\b"),
    ("agent", r"\b(agents?|robots?|autonom\w*)\b"),
    ("code", r"\b(code|program\w*|software|scripts?|algorithms?)\b"),
    ("book", r"\b(book|courses?|reading|literature|references?)\b"),
    ("chart", r"\b(data|results?|scalability|performance|metrics?|evaluation)\b"),
)

def motif(label: str) -> str:
    return next((name for name, pattern in MOTIFS if re.search(pattern, label, re.I)), "compass")


def choose_icon(label: str, suggested: str | None = None) -> str:
    # Prefer a subject-specific drawing to a generic icon suggested for the same term.
    return next((icon for icon, pattern in SCIENCE_MOTIFS if re.search(pattern, label, re.I)),
                suggested or motif(label))


def labels_of(section: dict) -> list[str]:
    """Choose exact, concise source labels. Longer explanations stay in the narration."""
    candidates = [group.get("label", "") for group in section.get("groups") or []]
    candidates += [(item.get("title") or item.get("text") or "") if isinstance(item, dict) else item
                   for item in section.get("items") or []]
    labels = []
    for item in candidates:
        if isinstance(item, str):
            label = " ".join(item.split())
            if 1 <= len(label.split()) <= 6 and label not in labels:
                labels.append(label)
    return labels[:4]


def reveal_time(beat: dict, label: str, index: int) -> str:
    for mark, action in beat["marks"].items():
        highlight = action.get("highlight", "")
        if (highlight and label.lower() in highlight.lower()) or action.get("reveal") == index + 1:
            return f"m({draw.js_string(mark)})"
    return f"D * {index * .13:.2f}"


POWER = re.compile(r"(?<![\w.])([2-4])(?:\s*\^\s*([23])|([²³]))(?![\w.])")

def narrated_power(narration: str, source: str) -> tuple[int, int] | None:
    # Illustrate only a power that occurs in both the source and narration.
    def values(text: str) -> set[tuple[int, int]]:
        return {(int(match[1]), int(match[2] or {"²": "2", "³": "3"}[match[3]]))
                for match in POWER.finditer(text)}
    matching = values(narration) & values(source)
    return next(iter(matching)) if len(matching) == 1 else None


def draw_scene(beat: dict, section: dict | None, title: str, figures: list[str]) -> str:
    section = section or {}
    heading = section.get("heading") or title
    quoted = draw.js_string
    lines = [
        "const p = panel(0);",
        f"LINES(p, {quoted(heading)}, {{x: 800, y: 180, w: 1320, h: 115, size: 57,"
        " weight: 700, anchor: 'middle', middle: true, fill: COL.task, o: 1});",
    ]
    if power := beat.get("power"):
        lines.append(f"SS_POWER(p, {power[0]}, {power[1]}, D);")
        factors = " × ".join([str(power[0])] * power[1])
        lines += [
            f"const factors = LINES(p, {quoted(factors)}, {{x:800,y:785,w:900,h:72,size:49,"
            "weight:700,anchor:'middle',middle:true,fill:COL.task});",
            "show(factors, D * .38, .28);",
        ]
        return "\n".join(lines)
    library = beat.get("library_asset")
    if library:
        width, height = (1040, 476) if library["kind"] == "diagram" else (300, 300)
        x, y = (1600 - width) // 2, 325
        if library["kind"] == "icon":
            lines.append("mk('circle',{cx:800,cy:475,r:186,fill:COL.whole},p).style.opacity='.16';")
        lines += [
            f"const libraryArt = FIGURE(p, {quoted(library['key'])}, "
            f"{{x:{x},y:{y},w:{width},h:{height}}});",
            "show(libraryArt, .12, .34);",
        ]
        if library.get("ai"):
            lines += [
                f"const caption = LINES(p, {quoted(video_visuals.AI_CAPTION)}, "
                "{x:800,y:835,w:600,h:34,size:22,anchor:'middle',middle:true,fill:COL.dim});",
                "show(caption, .12, .34);",
            ]
        return "\n".join(lines)
    source = f"{heading} {beat['say']}"
    static = re.search(r"\bstatic code\b", source, re.I)
    agents = re.search(r"\bintelligent agents\b", source, re.I)
    repo = re.search(r"\bgithub repo(?:sitory)?\b", source, re.I)
    if static and agents:
        lines += [
            "SS_ICON(p, 'code', 410, 405, 1.72);",
            "const agent = SS_ICON(p, 'agent', 1190, 405, 1.72); put(agent, {o: 0}); show(agent, D * .1, .35);",
            "SS_TRACK(p, 410, 680, false, D * .12, Math.max(.2, D * .42));",
            "SS_TRACK(p, 1190, 680, true, D * .12, Math.max(.2, D * .55));",
        ]
        nodes = [(410, static.group(), "0"), (1190, agents.group(), "D * .1")]
    elif repo:
        marker = next((mark for mark, action in beat["marks"].items()
                       if "github" in action.get("highlight", "").lower()), None)
        at = f"m({quoted(marker)})" if marker else "D * .62"
        lines += [
            "SS_ICON(p, 'book', 410, 450, 2.05);",
            f"const repo = SS_ICON(p, 'folder', 1190, 450, 2.05); put(repo, {{o: 0}}); show(repo, {at}, .4);",
            "const route = path(p, 'M595 450H995L975 430M995 450L975 470', "
            "{fill:'none',stroke:COL.whole,'stroke-width':8},{d:0});"
            f"draw(route, Math.max(0, {at} - .35), .38);",
        ]
        nodes = [(1190, repo.group(), at)]
    elif figures:
        lines += [
            f"const figure = FIGURE(p, {quoted(figures[0])}, {{x: 340, y: 260, w: 920, h: 545}});",
            "show(figure, 0, .38);",
        ]
        return "\n".join(lines)
    else:
        plan = beat.get("visual") or {}
        planned = plan.get("nodes") or []
        labels = [node["label"] for node in planned] or labels_of(section)
        palette = {node["label"]: node["icon"] for node in planned}
        if len(labels) < 2 or plan.get("kind") == "concept":
            lines += [
                f"const icon = SS_ICON(p, {quoted(choose_icon(labels[0] if labels else source, palette.get(labels[0]) if labels else None))}, "
                "800, 505, 2.75, D * .15, Math.max(.25, D * .48));",
                "put(icon, {o: 0, y: 535}); show(icon, 0, .4); tw(icon, {y: 495}, 0, .48);",
            ]
            if labels and labels[0].casefold() != heading.casefold():
                lines.append(f"LINES(p, {quoted(labels[0])}, {{x: 800, y: 748, w: 720, h: 85, size: 39, "
                             "anchor: 'middle', middle: true, o: 1});")
            return "\n".join(lines)
        xs = [round(800 + (index - (len(labels) - 1) / 2) * 325) for index in range(len(labels))]
        nodes = [(x, label, reveal_time(beat, label, index)) for index, (x, label) in enumerate(zip(xs, labels))]
        for index, (x, label, at) in enumerate(nodes):
            if index and (plan.get("kind") == "steps" or not planned and section.get("component") == "steps"):
                lines.append(
                    f"const link{index} = path(p, 'M{xs[index-1]+76} 460H{x-76}', "
                    "{fill:'none',stroke:COL.whole,'stroke-width':7},{d:0});"
                    f"draw(link{index}, {at}, .4);"
                )
            lines += [
                f"const node{index} = SS_ICON(p, {quoted(choose_icon(label, palette.get(label)))}, {x}, 460, 1.06);",
                f"put(node{index}, {{o: 0}}); show(node{index}, {at}, .38);",
            ]
    for index, (x, label, at) in enumerate(nodes):
        lines += [
            f"const label{index} = LINES(p, {quoted(label)}, {{x: {x}, y: 753, w: 288, h: 79,"
            " size: 33, weight: 700, anchor: 'middle', middle: true, fill: COL.task});",
            f"show(label{index}, {at}, .32);",
        ]
    return "\n".join(lines)

def scene_of(beat: dict, section: dict | None, assets: list[dict]) -> dict:
    """The scene draw_with_assets draws for this beat, named for the measurement report.
    Follows the same branches as draw_scene, so a change there must change this too."""
    section = section or {}
    library = beat.get("library_asset") or {}
    source = f"{section.get('heading') or ''} {beat['say']}"
    plan = beat.get("visual") or {}
    labels = [node["label"] for node in plan.get("nodes") or []] or labels_of(section)
    if beat.get("power"):
        scene = "power blocks"
    elif library:
        scene = "web image" if library["key"].startswith("web:") else f"library {library['kind']}"
    elif (re.search(r"\bstatic code\b", source, re.I) and re.search(r"\bintelligent agents\b", source, re.I)
          or re.search(r"\bgithub repo(?:sitory)?\b", source, re.I)):
        scene = "topic motion"
    elif len(labels) < 2 or plan.get("kind") == "concept":
        scene = "icon and label"
    elif plan.get("kind") == "steps" or not plan.get("nodes") and section.get("component") == "steps":
        scene = "steps row"
    else:
        scene = "icon row"
    extras = (["book figure"] * any("figure" in a for a in assets) + ["equation build"] * any("equation" in a for a in assets)
              + ["callout"] * bool(beat.get("callout")))
    return {"scene": scene, "extras": extras}


def part_scene(heading: str, key: str, previous: tuple, region: tuple, ai: bool, points: list[str]) -> str:
    """A beat of a part planned by the visual director (row R45): the part's picture, the camera moving
    from the previous beat's region to this one's, and the book's points beside it. With no points the
    picture takes the width of the stage."""
    box = [200, 160, 1200, 640] if not points else [80, 160, 900, 640]
    if not ai:
        # A book figure is shown whole: its own labels were cut when the camera zoomed in ("usiness",
        # "Plan Execut", C3 run caedeef22c1f). Only an AI image, which has no writing, is zoomed into.
        previous = region = (0.5, 0.5, 1.0)
    quoted = draw.js_string
    lines = ["const p = panel(0);",
             f"const t = LINES(p, {quoted(heading)}, {{x: 800, y: 95, w: 1360, h: 80, size: 46, weight: 700, "
             "anchor: 'middle', middle: true, fill: COL.task});",
             "show(t, 0, .3);",
             f"const pic = SS_FOCUS(p, {quoted(key)}, {list(box)}, {list(previous)}, {list(region)}, .4, Math.max(.6, D * .5));",
             "show(pic, .1, .4);"]
    if ai:
        lines += [f"const caption = LINES(p, {quoted(video_visuals.AI_CAPTION)}, {{x: {box[0] + box[2] // 2}, "
                  f"y: {box[1] + box[3] + 30}, w: 600, h: 34, size: 22, anchor: 'middle', middle: true, fill: COL.dim}});",
                  "show(caption, .1, .4);"]
    if points:
        lines.append(f"SS_COLUMN(p, {draw.js_json(rich_points(points))}, [1020, 175, 500, 640], .6, D);")
    return "\n".join(lines)


VISUAL_KINDS = {"concept", "steps", "compare"}
ICONS = {"agent", "code", "book", "chart", "compass", "dial", "layers", "branch", "target", "atom", "nucleus", "proton", "neutron", "electron"}

def visual_plan(value: object) -> dict:
    """Accept a tiny vocabulary of drawing instructions. Labels are checked against the source later."""
    if isinstance(value, dict) and value.get("kind") == "math":
        return math_scenes.parse(value)            # a maths scene drawn by code (math_scenes.py)
    if not isinstance(value, dict) or not isinstance(value.get("kind"), str) or value["kind"] not in VISUAL_KINDS:
        return {}
    raw = value.get("nodes")
    if not isinstance(raw, list):
        return {}
    nodes = []
    for node in raw[:4]:
        if not isinstance(node, dict) or not isinstance(node.get("label"), str):
            continue
        label = " ".join(node["label"].split())
        icon = node.get("icon")
        if label and len(label) <= 65 and len(label.split()) <= 6 and isinstance(icon, str) and icon in ICONS:
            nodes.append({"label": label, "icon": icon})
    plan = {"kind": value["kind"], "nodes": nodes}
    callout = value.get("callout")
    if isinstance(callout, dict) and isinstance(callout.get("text"), str):
        text = " ".join(callout["text"].split())
        mark = callout.get("mark")
        if text and len(text) <= 100 and len(text.split()) <= 12:
            plan["callout"] = {"text": text, "mark": mark if isinstance(mark, str) and MARK.fullmatch(f"[[{mark}]]") else ""}
    asset_id = value.get("asset")
    if isinstance(asset_id, str) and len(asset_id) <= 100 and video_art.ASSET_ID.fullmatch(asset_id):
        plan["asset"] = asset_id
    return plan if nodes or "callout" in plan or "asset" in plan else {}


def checked_callout(beat: dict, source_words: str, heading: str) -> dict:
    """Keep a short phrase grounded in this section. A verified highlight is a fallback."""
    candidates = [(beat.get("visual") or {}).get("callout") or {}]
    candidates += [{"text": value["highlight"], "mark": mark} for mark, value in beat["marks"].items()
                   if value.get("highlight")]
    heading_words = tokens(heading)
    spoken_words = f" {' '.join(tokens(MARK.sub('', beat['say'])))} "
    for candidate in candidates:
        text = candidate.get("text", "")
        parts = tokens(text)
        phrase = f" {' '.join(parts)} "
        mark = candidate.get("mark")
        if (2 <= len(parts) <= 12 and parts != heading_words and phrase in source_words
                and (mark in beat["marks"] or phrase in spoken_words)):
            return {"text": text, "mark": mark if mark in beat["marks"] else ""}
    return {}


_MATH = re.compile(r"[=≈≠≤≥∝]")
_MATH_LHS = re.compile(r"(?:^|[\s:])(?:[A-Za-zΑ-ω][\w′']{0,2})(?:\([^=]{1,30}\)|[₀-₉²³⁴⁵⁶⁷⁸⁹]*)\s*$")

def equation_text(text: str) -> bool:
    operator = _MATH.search(text)
    if not operator or not text[operator.end():].strip():
        return False
    if not equations.sound(text):
        return False        # a cut or false equation is never drawn large (row R32)
    return bool(_MATH_LHS.search(text[:operator.start()]) or
                re.search(r"[×÷∑∫√∞±²³⁰-⁹₀-₉]|\\(?:frac|sum|sqrt)\b", text))


# ------------------------------------------------ equations out of book text (row R44)
# A paragraph of the book was drawn whole when it held an equation, so the stage showed
# "√79 = 8.8882, to four decimal places. Your calculator will" (powers rerun). Now the equation is
# taken out on its own, and only complete sentences of the paragraph are shown beside it.
_MATHY = re.compile(r"[\d√∛∜=≈×÷+−·*()/\[\]|⁰¹²³⁴⁵⁶⁷⁸⁹₀-₉βΩπμµωα]")
_CLAUSE_END = re.compile(r"[,.;:!?]$")
_SENTENCE = re.compile(r"(?<=[.!?])\s+")
_WRONG = re.compile(r"\bcommon (?:error|mistake)|\bcannot be right|\bnot true\b|\bis wrong\b|\bincorrect\b", re.I)
_OP_CHARS = set("=≈×÷+−-*/|()[]")
_MATH_FUNCS = {"sin", "cos", "tan", "log", "ln", "exp", "sqrt"}
_PROSE_SHORT = {
    "a", "an", "as", "at", "be", "by", "do", "go", "he", "if", "in", "is", "it", "me", "my", "no", "of",
    "on", "or", "so", "to", "up", "us", "we", "and", "are", "but", "can", "for", "get", "has", "not",
    "now", "one", "our", "out", "put", "see", "set", "the", "two", "use", "via", "was", "why", "you",
    "find", "from", "give", "here", "into", "next", "only", "over", "show", "step", "that", "then",
    "this", "uses", "when", "with", "where", "since", "note", "notice", "volts", "ohms",
}
_VAR_IDENT = re.compile(r"^[A-Za-zΑ-ω][A-Za-z0-9_′']{0,6}$")
MAX_EQUATION_PIECES = 9
MAX_WORDS_BESIDE = 30


def _strip_quote_punct(token: str) -> str:
    return _CLAUSE_END.sub("", token.strip("‘’'\"“”"))


def _has_op(token: str) -> bool:
    bare = _strip_quote_punct(token)
    return bool(bare) and (any(ch in _OP_CHARS for ch in bare) or bare in ("||",))


def _math_token(token: str, prev_token: str = "", next_token: str = "") -> bool:
    bare = _strip_quote_punct(token)
    if not bare:
        return False
    if bool(_MATHY.search(bare)) or bare in _MATH_FUNCS or bare == "-":
        return True
    if len(bare) == 1 and bare.isalpha():
        return True
    # Multi-letter engineering variables (VE, VB, VCC, VRC, Vth, Rth, gm, re, IC, IE) when adjacent
    # to a math operator, so "VE = VB - 0.7V = 0.66V" never loses its left-hand variables.
    if not _VAR_IDENT.fullmatch(bare) or bare.lower() in _PROSE_SHORT:
        return False
    if bare.islower() and len(bare) >= 3:
        return False
    return _has_op(prev_token) or _has_op(next_token)


def equation_parts(text: str) -> list[tuple[str, str]]:
    """[(equation, words)] in a paragraph of the book: each run of maths with an "=" in it, and the
    complete sentences of the paragraph that are not just the equation, at most 30 words. A sentence
    cut off by the page ("…the cube root of 64 is 4, written") is never one of them."""
    tokens_ = text.split()
    found, run = [], []

    def close() -> None:
        while run and run[0] in "=≈×÷+−-*/":
            run.pop(0)
        while run and run[-1] in "=≈×÷+−-*/":
            run.pop()
        equation = " ".join(run)
        if (run and any("=" in t or "≈" in t for t in run)
                and run[0] not in "=≈" and equation not in found
                and not equations.cut(equation)):
            found.append(equation)
        run.clear()

    for idx, token in enumerate(tokens_):
        prev_tok = tokens_[idx - 1] if idx > 0 else ""
        next_tok = tokens_[idx + 1] if idx + 1 < len(tokens_) else ""
        if _math_token(token, prev_tok, next_tok):
            run.append(_strip_quote_punct(token))
            if _CLAUSE_END.search(token.strip("‘’'\"“”")):
                close()                       # a comma or full stop ends the equation
        else:
            close()
    close()
    sentences = [s.strip() for s in _SENTENCE.split(text) if s.strip()]
    whole = [s for s in sentences if s[-1] in ".!?"]
    parts = []
    for equation in found:
        words, count = [], 0
        for sentence in whole:
            rest = sentence.replace(equation, " ")
            if len(re.findall(r"[A-Za-z]{2,}", rest)) < 3:
                continue                      # the sentence is only the equation
            size = len(sentence.split())
            if count + size > MAX_WORDS_BESIDE:
                break
            words.append(sentence)
            count += size
        parts.append((equation, " ".join(words)))
    return parts


def equation_pieces(equation: str) -> list[str]:
    """The pieces an equation is built from on the stage, one after the other: "6² = 6 × 6 = 36" is
    "6²", "= 6", "× 6", "= 36". More than nine pieces are joined at the end, so it stays readable."""
    split = [piece for piece in re.split(r"\s+(?=[=≈×÷+−] )", equation.strip()) if piece.strip()]
    pieces = []
    depth = 0
    for piece in split:
        if depth > 0:
            pieces[-1] += " " + piece
        else:
            pieces.append(piece)
        depth += sum(piece.count(mark) for mark in "([{") - sum(piece.count(mark) for mark in ")]}")
    if len(pieces) > MAX_EQUATION_PIECES:
        pieces = pieces[:MAX_EQUATION_PIECES - 1] + [" ".join(pieces[MAX_EQUATION_PIECES - 1:])]
    return pieces


def book_equations(texts: list[str]) -> list[dict]:
    """The equations of a slide's texts, as assets: sound ones only (row R37), each with the complete
    sentences beside it and whether the book calls it a common error (the text next to it says so)."""
    found: list[dict] = []
    for index, text in enumerate(texts):
        near = " ".join(texts[max(0, index - 1):index + 3])
        # A table row is read cell by cell: its name ("Product Rule") is the title above its maths, each formula
        # cell its own line. Whole rows went to the board as one equation, the name drawn as "R_ule" (logarithms).
        cells = [c.strip() for c in re.split(r"\s+\|\s+", " ".join(text.split()))]
        head = cells[0] if len(cells) > 1 and not re.search(r"[=≈]", cells[0]) else ""
        for cell in (cells[1:] if head else cells):
            parts = equation_parts(cell) or [(equation, "") for equation in plain_equations(cell)]
            for equation, words in parts:
                equation = EQUATION_TAG.sub("", equation).strip()
                if not equations.sound(equation) or any(item["equation"] == equation for item in found):
                    continue
                found.append({"equation": equation, "words": words, "error": bool(_WRONG.search(near)),
                              **({"head": head[:60]} if head else step_of(text, equation))})
    return found


# A book's equation numbers after a formula: "(5.93), (4)", "(5.98),(10)", "(5)". Not part of the maths.
EQUATION_TAG = re.compile(r"((?:\s+|\s*,\s*)\(\d{1,2}(\.\d{1,3})?\))+\s*$")
PROSE_AFTER = re.compile(r"\s+(?:as|which|where|so|then|and|since|because|with|for|is|are|this|that|from|using)\s+[a-z]{2,}")
_QUANTITY_FIRST = re.compile(r"^(?:[A-Za-zα-ωΑ-Ω][\w,πα-ω]{0,8}(\([A-Za-z,]{1,8}\))?"
                             r"|(?:log|ln|sin|cos|tan|exp)(?:_\{?\w+\}?)?\([^()=]{1,30}\))\s*=")


def plain_equations(text: str) -> list[str]:
    """Equations of a book line in any notation, when the stricter reader found none: "(1) i_B = i_C/β = ...",
    "rπ = vbe / ib (5.92), (3)", "g_m = I_C / V_T ⇒ V_T / I_E = α / g_m" (a BJT derivation, run bjtvideo01).
    A leading step number "(1)" is the step, not the maths; "⇒" starts another equation. Only a line whose left
    side is one quantity is kept, so a sentence with "=" in it ("then v_e = −v_be and") is left out."""
    body = re.sub(r"^\s*\(\d{1,2}\)\s*", "", str(text))
    out = []
    for piece in re.split(r"\s*⇒\s*", body):
        # The sentence after a formula is not maths: "i_c = g_m v_be as required by" became "a_s r_required b_y".
        piece = PROSE_AFTER.split(piece, 1)[0]
        piece = EQUATION_TAG.sub("", piece).strip(" ,;:")
        if _QUANTITY_FIRST.match(piece) and len(piece) <= 160 and not re.search(r"\b(and|then|so|where|is)\s*$", piece):
            out.append(piece)
    return out


def step_of(text: str, equation: str) -> dict:
    """The book's own step before an equation on its line, for the board: "(2) Determine the Open-Circuit
    (Thevenin) Voltage of the divider: Vth = ..." -> step 2, "Determine the Open-Circuit (Thevenin) Voltage of
    the divider". Nothing when the line does not start with a numbered step."""
    lhs = re.split(r"[=≈]", equation, 1)[0].strip()
    start = re.search(re.escape(lhs) + r"\s*[=≈]", text) if lhs else None
    head = text[:start.start()] if start else ""
    bare = re.fullmatch(r"\s*\((\d{1,2})\)\s*", head)
    if bare:            # "(1) i_B = ...": a numbered step that is only its equation
        return {"step": int(bare.group(1)), "step_text": ""}
    found = re.match(r"\s*\((\d{1,2})\)\s*(.+)", head)
    if not found:
        return {}
    words = re.split(r"(?<=[.?!])\s", found.group(2).strip())[0].strip(" :;,")
    words = re.sub(r"\s*(If so|so)\s*,?\s*$", "", words).strip(" :;,")
    return {"step": int(found.group(1)), "step_text": words[:90]} if len(words) >= 4 else {}


def _eq_match_score(item: dict, beat: dict, section: dict) -> int:
    """How closely an equation matches a specific beat's narration (variables, numbers, words)."""
    eq = item.get("equation") or ""
    say = MARK.sub("", beat.get("say") or "")
    say_low = say.casefold()
    score = 0
    # Match engineering identifiers (VE, VRC, Vth, Rth, gm, re, VOUT, IC, IE, etc.)
    eq_vars = {v.casefold() for v in re.findall(r"\b[A-Za-z][A-Za-z0-9_]{1,8}\b", eq)}
    say_vars = {v.casefold() for v in re.findall(r"\b[A-Za-z][A-Za-z0-9_]{1,8}\b", say)}
    score += 6 * len(eq_vars & say_vars)
    # Match LHS specifically (highest signal: "Determine VE" -> "VE = ...")
    lhs = eq.split("=", 1)[0].strip()
    lhs_base = re.sub(r"\([^)]*\)", "", lhs).strip().casefold()
    if lhs_base and len(lhs_base) >= 2 and re.search(rf"\b{re.escape(lhs_base)}\b", say_low):
        score += 12
    # Match exact numbers appearing in both equation and narration.
    eq_nums = set(re.findall(r"\d+(?:\.\d+)?", eq))
    say_nums = set(re.findall(r"\d+(?:\.\d+)?", say))
    score += 4 * len(eq_nums & say_nums)
    # Match nearby explanatory words (e.g. "Thevenin", "voltage across RC").
    eq_words = set(tokens(item.get("words") or ""))
    say_words = set(tokens(say))
    score += 2 * len(eq_words & say_words)
    return score


def extract_figure_badges(equations_list: list[dict], say_text: str,
                          label_map: dict[str, tuple[float, float]]) -> list[dict]:
    """Build compact on-figure badges ('VE = 0.66V', 'VOUT(DC) = 8.5V') anchored to located nodes."""
    if not label_map:
        return []
    norm_map = {k.strip().casefold(): (k, pos) for k, pos in label_map.items() if k.strip()}

    def find_pos(lhs: str) -> tuple[float, float] | None:
        clean = lhs.strip().casefold()
        base = re.sub(r"\([^)]*\)", "", clean).strip()
        for cand in (clean, base):
            if cand in norm_map:
                return norm_map[cand][1]
        # Fallback: e.g. VRC -> RC, VBE -> VB, IC -> T1/RC if prefix matches
        for cand in (base, base[1:] if len(base) >= 3 and base[0] in "vi" else ""):
            if cand and cand in norm_map:
                return norm_map[cand][1]
        for klow, (_, pos) in norm_map.items():
            if len(klow) >= 2 and (klow == base or (base and base.startswith(klow))):
                return pos
        return None

    badges: list[dict] = []
    seen_text: set[str] = set()
    for idx, item in enumerate(equations_list):
        eq = str(item.get("equation") or "").strip()
        if "=" not in eq:
            continue
        parts = [p.strip() for p in eq.split("=") if p.strip()]
        if len(parts) < 2:
            continue
        lhs, rhs = parts[0], parts[-1]
        # A badge is a value of a named quantity ("VE = 0.66V"): "DC (ω = 0)" landed on the words "2. DC
        # Analysis" printed under the circuit (run boardvideo03).
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9]{0,5}(\([A-Za-z]{1,4}\))?", lhs) or \
                not re.fullmatch(r"[−-]?\d+(\.\d+)?\s*[a-zA-ZΩµ/]{0,4}", rhs):
            continue
        pos = find_pos(lhs)
        if not pos:
            continue
        compact = f"{lhs} = {rhs}"
        if len(compact) > 26:
            compact = rhs[:26]
        if compact in seen_text:
            continue
        seen_text.add(compact)
        badges.append({"text": compact, "x": round(pos[0], 3), "y": round(pos[1], 3),
                       "at": round(0.35 + idx * 0.6, 2), "past": False})
    return badges


def opened_parts(text: str, label_map: dict[str, tuple[float, float]]) -> list[dict]:
    """The capacitors a step takes out of the circuit: "treat the capacitor as an open-circuit" (DC analysis)
    crosses out C1, C2... at their labels. Only what the step says, and only parts named on the figure."""
    if not (re.search(r"capacitor|\bC\d\b", text, re.I) and re.search(r"\bopen", text, re.I)):
        return []
    return [{"x": round(x, 3), "y": round(y, 3), "name": name} for name, (x, y) in label_map.items()
            if re.fullmatch(r"C\d{1,2}", name)][:4]


def part_rings(eqs: list[dict], label_map: dict[str, tuple[float, float]]) -> list[dict]:
    """Where to circle the parts a step's equations use (R1, R2, RC, C1...), at their labels on the figure."""
    names = {k.strip().casefold(): pos for k, pos in label_map.items() if len(k.strip()) >= 2 and not k.startswith("__")}
    rings, seen = [], set()
    for item in eqs:
        for name in re.findall(r"\b[A-Za-z][A-Za-z0-9]{1,5}\b", str(item.get("equation") or "")):
            # A part (R1, C1, T1) or a node (VB, Vcc, Vout); not "DC", which circled the words "2. DC Analysis".
            if name.upper() in ("DC", "AC") or not re.fullmatch(r"[A-Z][A-Za-z]?\d{1,2}|[VvIi][A-Za-z]{1,4}", name):
                continue
            pos = names.get(name.casefold())
            if pos and name.casefold() not in seen:
                seen.add(name.casefold())
                rings.append({"x": round(pos[0], 3), "y": round(pos[1], 3)})
    return rings[:6]


def math_scene(heading: str, scene: dict, equations: list[dict]) -> str:
    """A beat drawn as a maths scene (math_scenes.py): the heading, the scene built over the beat, and the beat's
    equations written as maths beside it, one after the other."""
    quoted = draw.js_string
    eqs = [{"text": e["equation"], "html": f'<span class="math-eq">{m}</span>' if (m := board_math.mathml(e["equation"]))
            else board_math.inline_html(e["equation"])} for e in equations[:5]]
    if scene["scene"] == "urn":
        scene = {**scene, "groups": [{**group, "color": math_scenes.NAMED.get(group["color"], "")}
                                    for group in scene["groups"]]}
    elif scene["scene"] == "intervals":
        scene = {**scene, "ranges": [{**segment, "math": board_math.mathml(segment["expression"])}
                                     for segment in scene["ranges"]]}
    box = [60, 150, 860, 690] if eqs else [260, 150, 1080, 690]
    lines = ["const p = panel(0);",
             f"const head = LINES(p, {quoted(heading)}, {{x: 800, y: 95, w: 1360, h: 80, size: 44, weight: 700, "
             "anchor: 'middle', middle: true, fill: COL.task, o: 1});",
             f"{'SS_GEOMETRY' if scene['scene'] in vector_scenes.TITLES else 'SS_MATH'}"
             f"(p, {draw.js_json(scene)}, D, {box});"]
    if eqs:
        lines.append(f"SS_COLUMN(p, {draw.js_json(eqs)}, [960, 190, 580, 620], Math.min(D * .52, 7), D);")
    return "\n".join(lines)


def rich_points(points: list[str]) -> list:
    """The book's points for SS_COLUMN: a point with maths in it ("Example 1: log_2(8) = 3 because 2³ = 8") goes
    with its MathML (board_math.inline_html, escaped), so every scene writes maths the same way."""
    out = []
    for point in points:
        html = board_math.inline_html(point)
        out.append({"text": point, "html": html} if "<math" in html else point)
    return out


def annotated_figure_scene(heading: str, key: str, ai: bool, badges: list[dict],
                           eqs: list[dict], points: list[str], rings: list[dict] | None = None,
                           aspect: float = 0.0, opens: list[dict] | None = None,
                           avoid: list[dict] | None = None, spots: list[dict] | None = None) -> str:
    """Persistent figure with on-figure value badges and matched step equations beside it: the lines written
    before (past, faded) stay above the new ones, and the parts the new lines use are circled."""
    data = {
        "title": heading,
        "subject": {"key": key, "ai": ai},
        "badges": badges,
        "rings": rings or [],
        # Boxes around the parts of a slide the voice explains (x, y, w, h as shares of the picture; past: faint).
        "spots": spots or [],
        "aspect": round(aspect, 4),
        # Parts the step takes out of the circuit ("treat the capacitor as an open circuit"), crossed out.
        "opens": opens or [],
        # The figure's own labels: a value badge is never put on one.
        "avoid": avoid or [],
        # Written as maths is written: fractions, subscripts, units (board_math); the plain line, with a
        # centred dot for "*", when it can not be written as maths.
        # Only equations of quantities: "DC (ω = 0)" is a condition the book writes, not a step of the board.
        "equations": [{"equation": re.sub(r"\s*\*\s*", " · ", e["equation"]), "mathml": board_math.mathml(e["equation"]),
                       "error": bool(e.get("error")), "past": bool(e.get("past")),
                       # The book's own step above its maths: "Step 2 · Determine the ... of the divider".
                       "step": e.get("step") or 0, "step_text": e.get("step_text") or "", "head": e.get("head") or ""}
                      for e in [e for e in eqs if not re.match(r"\s*(DC|AC)\b", e["equation"])][-6:]],
        "points": [] if eqs else rich_points(points[:5]),
    }
    return f"const p = panel(0);\nSS_ANNOTATED(p, {draw.js_json(data)}, D);"


def source_assets(beats: list[dict], sections: list[dict], slides: list, figures: dict) -> list[list[dict]]:
    """Assign extracted figures and plain source equations to narrated scenes, matched to each beat."""
    if not beats:
        return []
    assets: list[list[dict]] = [[] for _ in beats]
    for slide in slides:
        matching = [index for index, beat in enumerate(beats) if beat["section"] and
                    slide.number in (sections[beat["section"] - 1].get("source_slides") or [])]
        own = [{"figure": figure.id} for figure in slide.figures
               if figure.id in figures and not (figure.logo or figure.slot or figure.cover)]
        # Text that is the text of a figure shown as the picture is left out, as before.
        texts = [text for text in dict.fromkeys(slide.source_texts(False))
                 if not any(e.figure and e.text == text and e.figure in figures for e in slide.elements)]
        own += book_equations(texts)
        if not own:
            continue
        # A plan can omit a slide. Its visuals still appear on the nearest narrated source section.
        if not matching:
            def distance(index: int) -> int:
                number = beats[index]["section"]
                sources = sections[number - 1].get("source_slides") or [] if number else []
                return min((abs(slide.number - source) for source in sources), default=10_000)
            matching = [min(range(len(beats)), key=distance)]
        for item in own:
            if "figure" in item:
                preferred = next((i for i in matching if beats[i]["section"] and item.get("figure") in
                                  (sections[beats[i]["section"] - 1].get("figures") or [])), None)
                index = preferred if preferred is not None else min(matching, key=lambda i: len(assets[i]))
            else:
                scored = [(i, _eq_match_score(item, beats[i], sections[beats[i]["section"] - 1] if beats[i]["section"] else {}))
                          for i in matching]
                best_idx, best_score = max(scored, key=lambda pair: (pair[1], -len(assets[pair[0]])))
                if best_score > 0 or len(matching) == 1:
                    index = best_idx
                else:
                    index = min(matching, key=lambda i: len(assets[i]))
            if item not in assets[index]:
                assets[index].append(item)
    return assets


def draw_with_assets(beat: dict, section: dict | None, title: str, assets: list[dict]) -> str:
    code = draw_scene(beat, section, title, [])
    callout = beat.get("callout") or {}
    if not assets and not callout:
        return code
    # Keep the callout above the drawing and visible as a source image takes its place.
    code = code.replace("const p = panel(0);", "const root = panel(0); const p = G(root);", 1)
    lines = [code]
    if assets:
        # The section's heading stays on top while its pictures and equations follow each other, so
        # the student always sees what the scene is about (powers rerun: formulas floated alone).
        heading = (section or {}).get("heading") or title
        lines += ["const slot = Math.max(1.8, D / " + str(len(assets) + 1) + ");", "hide(p, slot, .13);",
                  f"const topic = LINES(root, {draw.js_string(heading)}, {{x: 800, y: 95, w: 1300, h: 70, "
                  "size: 40, weight: 700, anchor: 'middle', middle: true, fill: COL.task});",
                  "show(topic, slot + .14, .2);"]
    for index, asset in enumerate(assets, 1):
        start = f"slot * {index}"
        caption = ""
        if "figure" in asset:
            top, height = (300, 470) if callout else (165, 610)
            visual = f"FIGURE(root, {draw.js_string(asset['figure'])}, {{x: 160, y: {top}, w: 1280, h: {height}}})"
            if asset.get("ai"):
                caption = (f"LINES(root, {draw.js_string(video_visuals.AI_CAPTION)}, {{x: 800, y: {top + height + 32}, "
                           "w: 600, h: 36, size: 22, anchor: 'middle', middle: true, fill: COL.dim})")
        else:
            # Built piece by piece, then its complete sentences below it (row R44).
            pieces = equation_pieces(asset["equation"])
            last_equals = max((i for i, piece in enumerate(pieces) if piece[:1] in "=≈"), default=len(pieces))
            y = 470 if callout else 420
            build = "Math.max(.6, slot * .55)"
            # Plain arithmetic ("6² = 6 × 6 = 36") still builds piece by piece (row R44); a line with notation plain
            # text can not show (a subscript, a ^ power, a fraction) is written as maths.
            written = board_math.mathml(asset["equation"]) if re.search(r"[_^/]", asset["equation"]) else None
            if written:
                # Written as maths, as on the board (logarithms sheet: "log_b(M^k)" was built from typed pieces).
                visual = (f"SS_MATHCARD(root, {draw.js_string(written)}, {{y: {y}, "
                          f"error: {'true' if asset.get('error') else 'false'}}})")
            else:
                visual = (f"SS_EQ(root, {draw.js_json(pieces)}, {{y: {y}, t0: {start} + .14, dur: {build}, "
                          f"from: {last_equals}, error: {'true' if asset.get('error') else 'false'}}})")
            if asset.get("words"):
                caption = (f"LINES(root, {draw.js_string(asset['words'])}, {{x: 800, y: {y + 120}, w: 1300, h: 150, "
                           "size: 34, anchor: 'middle'})")
                lines += [f"const asset{index} = {visual};", f"show(asset{index}, {start} + .14, .15);",
                          f"const caption{index} = {caption};",
                          f"show(caption{index}, {start} + .14 + {build} + .3, .3);"]
                if index < len(assets):
                    lines += [f"hide(asset{index}, slot * {index+1}, .13);", f"hide(caption{index}, slot * {index+1}, .13);"]
                continue
        lines += [f"const asset{index} = {visual};", f"show(asset{index}, {start} + .14, .15);"]
        if caption:
            lines += [f"const caption{index} = {caption};", f"show(caption{index}, {start} + .14, .15);"]
        if index < len(assets):
            lines.append(f"hide(asset{index}, slot * {index+1}, .13);")
            if caption:
                lines.append(f"hide(caption{index}, slot * {index+1}, .13);")
    if callout:
        at = f"m({draw.js_string(callout['mark'])})" if callout["mark"] else "D * .28"
        lines += [f"const phraseAt = Math.min({at}, Math.max(0, D - .65));",
                  f"const phrase = LINES(root, {draw.js_string(callout['text'])}, {{x: 800, y: 255, "
                  "w: 1250, h: 46, size: 34, weight: 650, anchor: 'middle', middle: true, fill: COL.task});",
                  "show(phrase, phraseAt, .18);",
                  "hide(phrase, Math.min(D, phraseAt + 3.4), .15);"]
    return "\n".join(lines)

