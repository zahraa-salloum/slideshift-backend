"""The editable PowerPoint download: each slide rebuilt from its page, as PowerPoint objects.

The page is opened in the browser that checks the layout, and READ_JS reads where everything sits
and how it looks: every text with its font, size, weight and colour, every list with its bullets or
numbers, every table cell, every coloured box and line, every picture. Each one becomes the same
object in PowerPoint at the same place: text boxes with real runs and paragraphs, lists with
PowerPoint's own bullets and numbering (so a new line gets its bullet), native tables, shapes and
pictures. The slide title goes in the title placeholder, so PowerPoint's outline, Google Slides'
slide list and screen readers know it.

What can not be an editable object is kept as a picture of exactly that part: a drawn diagram or a
chart (rebuilding them as PowerPoint shapes is a project of its own), and a picture in a format
PowerPoint can not hold. Lines are wrapped by PowerPoint, so a line may break one word earlier or
later than on the page when the font is not the same on the lecturer's computer.

1 px of the 1280 by 720 page is 9525 EMU, the 13.333 by 7.5 inch slide PowerPoint calls 16:9.
"""
from __future__ import annotations

import base64
import io
import re
from typing import Any

from .checks import LayoutChecker

EMU_PER_PX = 9525
PT_PER_PX = 0.75
# A text box gets a little more room than its text took on the page, so a font that runs a bit
# wider in PowerPoint or Google Slides does not push a word to a new line.
SLACK_PX = 12
NO_STYLE_TABLE = "{2D5ABB26-0587-4C30-8999-92F81FD0307C}"   # PowerPoint's "No Style, No Grid"
PICTURE_TYPES = ("image/png", "image/jpeg", "image/jpg", "image/gif", "image/bmp")

READ_JS = r"""
() => {
  const W = innerWidth, H = innerHeight;
  const px = v => parseFloat(v) || 0;
  const items = [];
  let pictures = 0;
  const style = el => getComputedStyle(el);
  const hidden = s => s.display === 'none' || s.visibility === 'hidden' || px(s.opacity) < 0.02;
  // An inline-block heading or pill with its own background or border is a box of its own, not
  // words of its parent: read as the parent's text, a template's title pill was drawn over its
  // own words in PowerPoint (row 239, ember template).
  const drawsBox = s => (!/rgba?\(.*,\s*0\)$/.test(s.backgroundColor) && s.backgroundColor !== 'transparent')
    || ['Top', 'Right', 'Bottom', 'Left'].some(side => px(s['border' + side + 'Width']) > 0 && s['border' + side + 'Style'] !== 'none');
  const inline = el => {
    if (el.tagName === 'IMG') return false;
    const s = style(el);
    if (!s.display.startsWith('inline')) return false;
    return s.display === 'inline' || !(/^H[1-6]$/.test(el.tagName) || drawsBox(s));
  };
  const box = el => { const r = el.getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; };
  const off = b => b[2] < 1 || b[3] < 1 || b[0] >= W || b[1] >= H || b[0] + b[2] <= 0 || b[1] + b[3] <= 0;
  const content = (el, s) => {
    const b = box(el);
    const l = px(s.paddingLeft) + px(s.borderLeftWidth), r = px(s.paddingRight) + px(s.borderRightWidth);
    const t = px(s.paddingTop) + px(s.borderTopWidth), d = px(s.paddingBottom) + px(s.borderBottomWidth);
    return [b[0] + l, b[1] + t, Math.max(b[2] - l - r, 1), Math.max(b[3] - t - d, 1)];
  };
  const lineHeight = s => s.lineHeight === 'normal' ? px(s.fontSize) * 1.2 : px(s.lineHeight);
  const font = s => ({
    size: px(s.fontSize), bold: parseInt(s.fontWeight, 10) >= 600, italic: s.fontStyle === 'italic',
    underline: s.textDecorationLine.includes('underline'), color: s.color, family: s.fontFamily,
  });

  const SUP_MAP = {'0':'⁰','1':'¹','2':'²','3':'³','4':'⁴','5':'⁵','6':'⁶','7':'⁷','8':'⁸','9':'⁹','+':'⁺','-':'⁻','−':'⁻','n':'ⁿ','i':'ⁱ','x':'ˣ','y':'ʸ','k':'ᵏ'};
  const SUB_MAP = {'0':'₀','1':'₁','2':'₂','3':'₃','4':'₄','5':'₅','6':'₆','7':'₇','8':'₈','9':'₉','+':'₊','-':'₋','−':'₋','a':'ₐ','e':'ₑ','h':'ₕ','i':'ᵢ','k':'ₖ','l':'ₗ','m':'ₘ','n':'ₙ','o':'ₒ','p':'ₚ','r':'ᵣ','s':'ₛ','t':'ₜ','u':'ᵤ','v':'ᵥ','x':'ₓ'};
  const mapChars = (str, tbl) => [...str].every(c => tbl[c]) ? [...str].map(c => tbl[c]).join('') : null;

  function mathToUnicode(node) {
    if (!node) return '';
    if (node.nodeType === 3) return node.textContent || '';
    if (node.nodeType !== 1) return '';
    const tag = node.tagName.toLowerCase();
    const kids = [...node.children];
    if (tag === 'msup' && kids.length >= 2) {
      const base = mathToUnicode(kids[0]);
      const sup = mathToUnicode(kids[1]).trim();
      const mapped = mapChars(sup, SUP_MAP);
      return base + (mapped || '^' + (sup.length > 1 ? '(' + sup + ')' : sup));
    }
    if (tag === 'msub' && kids.length >= 2) {
      const base = mathToUnicode(kids[0]);
      const sub = mathToUnicode(kids[1]).trim();
      const mapped = mapChars(sub, SUB_MAP);
      return base + (mapped || '_' + sub);
    }
    if (tag === 'msubsup' && kids.length >= 3) {
      const base = mathToUnicode(kids[0]);
      const sub = mathToUnicode(kids[1]).trim();
      const sup = mathToUnicode(kids[2]).trim();
      return base + (mapChars(sub, SUB_MAP) || '_' + sub) + (mapChars(sup, SUP_MAP) || '^' + sup);
    }
    if (tag === 'mfrac' && kids.length >= 2) {
      const num = mathToUnicode(kids[0]).trim();
      const den = mathToUnicode(kids[1]).trim();
      const nWrap = /[+\-− ]/.test(num) ? '(' + num + ')' : num;
      const dWrap = /[+\-− ]/.test(den) ? '(' + den + ')' : den;
      return nWrap + ' / ' + dWrap;
    }
    if (tag === 'msqrt') return '√(' + kids.map(mathToUnicode).join('') + ')';
    if (tag === 'mo') {
      const t = (node.textContent || '').trim();
      if (t === '=' || t === '+' || t === '-' || t === '−' || t === '·' || t === '×' || t === '≈' || t === '≤' || t === '≥' || t === '→') return ' ' + t + ' ';
      return t;
    }
    if (kids.length) return kids.map(mathToUnicode).join('');
    return (node.textContent || '').trim();
  }

  const EDITABLE_EQ = /*EDITABLE_EQ*/true;
  const isBlockMath = node => node.nodeType === 1 && node.classList && node.classList.contains('math-eq')
    && (node.classList.contains('block') || !!node.querySelector('mfrac,mtable')
      || (EDITABLE_EQ && !!node.querySelector('msqrt')));

  // The paragraphs of an element: runs of text with their look. A block inside starts a new
  // paragraph when `blocks` is true (a table cell), and is left out otherwise (it is read on its own).
  function paragraphs(el, blocks, rects, fragments) {
    const out = [[]];
    const bounds = [[]];
    const newParagraph = () => { out.push([]); bounds.push([]); };
    const measure = range => {
      for (const rect of range.getClientRects()) {
        if (rect.width <= 0) continue;
        if (rects) rects.push(rect);
        if (fragments) bounds[bounds.length - 1].push(rect);
      }
    };
    const pre = /^pre/.test(style(el).whiteSpace);
    const walk = node => {
      if (node.nodeType === 3) {
        const parent = node.parentElement, s = style(parent);
        let text = node.textContent;
        if (!/^pre/.test(s.whiteSpace)) text = text.replace(/\s+/g, ' ');
        if (s.textTransform === 'uppercase') text = text.toUpperCase();
        if (!text) return;
        const lines = text.split('\n');
        lines.forEach((line, i) => {
          if (i) newParagraph();
          if (line) out[out.length - 1].push({ text: line, ...font(s) });
        });
        if ((rects || fragments) && text.trim()) {
          const range = document.createRange();
          range.selectNodeContents(node);
          measure(range);
        }
        return;
      }
      if (node.nodeType !== 1) return;
      const s = style(node);
      if (hidden(s)) return;
      if (node.tagName === 'BR') { newParagraph(); return; }
      if (node.tagName === 'IMG' || node.tagName === 'svg' || node.tagName === 'CANVAS') return;
      // Standalone block equations (.math-eq.block) are exported as crisp positioned pictures/OMML;
      // inline equations (.math-eq without .block) stay INLINE as clean Unicode text so they NEVER collide with reflowed text!
      if (isBlockMath(node)) {
        if (fragments) newParagraph();
        return;
      }
      if (node.tagName === 'MATH' || (node.classList && node.classList.contains('math-eq'))) {
        const uni = mathToUnicode(node).replace(/\s+/g, ' ').trim();
        if (uni) {
          out[out.length - 1].push({ text: uni, ...font(s) });
          if (rects || fragments) measure(node);
        }
        return;
      }
      if (!inline(node)) {
        if (!blocks) return;
        newParagraph();
        node.childNodes.forEach(walk);
        newParagraph();
        return;
      }
      node.childNodes.forEach(walk);
    };
    el.childNodes.forEach(walk);
    // Trim each paragraph's ends and drop the empty ones a block boundary left.
    const kept = [];
    for (const [index, runs] of out.entries()) {
      if (!pre) {
        while (runs.length && !runs[0].text.trim()) runs.shift();
        while (runs.length && !runs[runs.length - 1].text.trim()) runs.pop();
        if (runs.length) {
          runs[0].text = runs[0].text.replace(/^\s+/, '');
          runs[runs.length - 1].text = runs[runs.length - 1].text.replace(/\s+$/, '');
        }
      }
      if (runs.length || (pre && kept.length)) {
        kept.push(runs);
        if (fragments) fragments.push(bounds[index]);
      }
    }
    return kept;
  }

  const textLike = el => [...el.childNodes].some(n =>
    (n.nodeType === 3 && n.textContent.trim()) ||
    (n.nodeType === 1 && n.tagName === 'BR') ||
    (n.nodeType === 1 && n.tagName !== 'MATH' && !(n.classList && n.classList.contains('math-eq'))
      && inline(n) && !hidden(style(n)) && n.textContent.trim()));

  const paraLook = s => ({ align: s.textAlign, line: lineHeight(s) });

  function shapeOf(el, s) {
    const b = box(el);
    if (off(b)) return;
    const radius = px(s.borderTopLeftRadius);
    const hasFill = !/rgba?\(.*,\s*0\)$/.test(s.backgroundColor) && s.backgroundColor !== 'transparent';
    const sideSpec = name => {
      const w = px(s['border' + name + 'Width']);
      const st = s['border' + name + 'Style'];
      const col = s['border' + name + 'Color'];
      const vis = w > 0 && st !== 'none' && st !== 'hidden' && !/rgba?\(.*,\s*0\)$/.test(col);
      return { w: vis ? w : 0, st: vis ? st : 'none', col: vis ? col : '' };
    };
    const T = sideSpec('Top'), R = sideSpec('Right'), B = sideSpec('Bottom'), L = sideSpec('Left');
    const allSameBorder = T.w > 0 && T.w === R.w && T.w === B.w && T.w === L.w
      && T.st === R.st && T.st === B.st && T.st === L.st
      && T.col === R.col && T.col === B.col && T.col === L.col;

    // SmartArt polygon shapes (e.g. Alternating Hexagons or Chevron Process) use their native PowerPoint AutoShape.
    const parent = el.parentElement;
    const shapeKind = (el.tagName === 'LI' && parent && parent.classList.contains('hexagons')) ? 'hexagon'
      : (el.tagName === 'LI' && parent && parent.classList.contains('chevrons')) ? 'chevron'
      : 'box';

    if (allSameBorder) {
      items.push({
        kind: shapeKind, box: b, fill: hasFill ? s.backgroundColor : null, radius,
        stroke: { width: T.w, color: T.col, style: T.st },
      });
      return;
    }
    if (hasFill) {
      items.push({ kind: shapeKind, box: b, fill: s.backgroundColor, radius });
    }
    const sides = [
      [T, [b[0], b[1], b[2], T.w]],
      [B, [b[0], b[1] + b[3] - B.w, b[2], B.w]],
      [L, [b[0], b[1], L.w, b[3]]],
      [R, [b[0] + b[2] - R.w, b[1], R.w, b[3]]],
    ];
    for (const [spec, line] of sides) {
      if (spec.w > 0) {
        if (spec.st === 'dashed' || spec.st === 'dotted') {
          items.push({ kind: 'box', box: line, fill: null, radius: 0, stroke: { width: spec.w, color: spec.col, style: spec.st } });
        } else {
          items.push({ kind: 'box', box: line, fill: spec.col, radius: 0 });
        }
      }
    }
  }

  // A part kept as a picture, as big as what it draws: a chart's title or axis labels may reach
  // past its box.
  function picture(el, b) {
    let [l, t, r, d] = [b[0], b[1], b[0] + b[2], b[1] + b[3]];
    for (const child of el.querySelectorAll('*')) {
      const c = child.getBoundingClientRect();
      if (c.width < 1 || c.height < 1 || hidden(style(child))) continue;
      l = Math.min(l, c.left); t = Math.min(t, c.top); r = Math.max(r, c.right); d = Math.max(d, c.bottom);
    }
    b = [Math.max(l, 0), Math.max(t, 0), Math.min(r, W) - Math.max(l, 0), Math.min(d, H) - Math.max(t, 0)];
    items.push({ kind: 'shot', box: b, n: pictures, alt: el.getAttribute('aria-label') || '' });
    pictures += 1;
  }

  function equation(el, b) {
    const m = el.tagName === 'MATH' ? el : el.querySelector('math');
    const es = style(el);
    if (EDITABLE_EQ && m && m.outerHTML) {
      items.push({
        kind: 'omml', box: b, mathml: m.outerHTML,
        size: px(es.fontSize) || 24, color: es.color, alt: (el.textContent || '').trim(),
      });
      return;
    }
    picture(el, b);
  }

  function textFragment(rects, right, equationBoxes) {
    const left = Math.min(...rects.map(rect => rect.left));
    const textRight = Math.max(...rects.map(rect => rect.right));
    const top = Math.min(...rects.map(rect => rect.top));
    const bottom = Math.max(...rects.map(rect => rect.bottom));
    const limit = equationBoxes.reduce((edge, eq) =>
      eq.left >= textRight - 1 && rects.some(rect => eq.top < rect.bottom && eq.bottom > rect.top)
        ? Math.min(edge, eq.left) : edge, right);
    return {left, top, height: bottom - top, right: limit};
  }

  function list(el, s) {
    const top = content(el, s);
    const blockEquations = [...el.querySelectorAll('.math-eq')].filter(eq => isBlockMath(eq) && !hidden(style(eq)));
    const equationBoxes = blockEquations.map(eq => eq.getBoundingClientRect());
    const hasBlockEq = blockEquations.length > 0;
    const paras = [];
    const add = (listEl, level) => {
      const listStyle = style(listEl);
      let first = true;
      let numIndex = 0;
      for (const li of listEl.children) {
        const ls = style(li);
        if (li.tagName !== 'LI' || hidden(ls)) continue;
        numIndex += 1;
        const before = getComputedStyle(li, '::before');
        let marker = null;
        if (before.content && before.content !== 'none' && before.content !== 'normal') {
          if (listEl.tagName === 'OL' || /counter/.test(before.content)) {
            const kind = /upper-alpha|upper-latin/.test(before.content) ? 'alphaUc'
              : /lower-alpha|lower-latin/.test(before.content) ? 'alphaLc'
              : /upper-roman/.test(before.content) ? 'romanUc' : 'arabic';
            // A number drawn white in a filled circle (the steps layout) takes the circle's colour: PowerPoint
            // draws no circle, and the white numbers of EENG798S C2 slide 2 vanished on the white slide (row 365).
            const circle = before.backgroundColor && before.backgroundColor !== 'transparent'
              && !/rgba?\(.*,\s*0\)$/.test(before.backgroundColor);
            marker = { kind: 'number', style: kind, startAt: numIndex, color: circle ? before.backgroundColor : before.color,
                       bold: circle || parseInt(before.fontWeight, 10) >= 600 };
          } else {
            const hollow = px(before.borderTopWidth) > 0;
            marker = {
              kind: 'bullet', char: hollow ? '□' : '■',
              color: hollow ? before.borderTopColor : before.backgroundColor,
              scale: Math.max(px(before.width) / Math.max(px(ls.fontSize), 1), 0.3),
            };
            if (!hollow && /rgba?\(.*,\s*0\)$/.test(before.backgroundColor)) marker = null;
          }
        }
        const lb = box(li);
        const pad = px(ls.paddingLeft);
        const fragments = hasBlockEq ? [] : null;
        const runsList = paragraphs(li, false, null, fragments);
        const subs = [...li.children].filter(c => (c.tagName === 'UL' || c.tagName === 'OL') && !hidden(style(c)));
        if (hasBlockEq) {
          // Text before and after a display equation must keep its own position in PowerPoint.
          runsList.forEach((runs, i) => {
            if (!fragments[i].length) return;
            const part = textFragment(fragments[i], lb[0] + lb[2], equationBoxes);
            const bullet = i === 0 ? marker : null;
            const left = bullet ? lb[0] : part.left;
            items.push({ kind: 'list', box: [left, part.top, part.right - left, part.height],
              rightLimit: part.right, paras: [{ runs, level, left: bullet ? pad : 0,
                indent: bullet ? -pad : 0, marker: bullet, after: 0, before: 0,
                size: px(ls.fontSize), ...paraLook(ls) }] });
          });
          first = false;
          subs.forEach(sub => add(sub, level + 1));
          continue;
        }
        const textLeft = lb[0] + pad - top[0];
        (runsList.length ? runsList : [[]]).forEach((runs, i) => {
          paras.push({
            runs, level, left: textLeft, indent: marker && i === 0 ? -pad : 0, marker: i === 0 ? marker : null,
            after: i === runsList.length - 1 && !subs.length ? px(ls.marginBottom) : 0,
            before: first && i === 0 ? px(listStyle.marginTop) * (level ? 1 : 0) : 0,
            size: px(ls.fontSize), ...paraLook(ls),
          });
        });
        first = false;
        // An item's own space below comes after its sub-list, as on the page.
        subs.forEach(sub => add(sub, level + 1));
        if (subs.length) paras[paras.length - 1].after += px(ls.marginBottom);
      }
    };
    add(el, 0);
    if (!hasBlockEq && paras.length) {
      items.push({ kind: 'list', box: top, paras });
    }
    // Export ONLY standalone display equations (isBlockMath) as separate positioned pictures/OMML;
    // inline .math-eq expressions are already rendered inline inside the text runs above!
    for (const eq of [...el.querySelectorAll('.math-eq')].filter(isBlockMath)) {
      if (!hidden(style(eq))) {
        const eb = box(eq);
        if (!off(eb)) equation(eq, eb);
      }
    }
  }

  function table(el) {
    const rows = [];
    for (const tr of el.rows) {
      if (hidden(style(tr))) continue;
      const cells = [];
      for (const cell of tr.cells) {
        const s = style(cell);
        const border = side => (px(s['border' + side + 'Width']) > 0 && s['border' + side + 'Style'] !== 'none')
          ? [px(s['border' + side + 'Width']), s['border' + side + 'Color']] : null;
        cells.push({
          box: box(cell), span: cell.colSpan || 1, rows: cell.rowSpan || 1, fill: s.backgroundColor,
          pad: [px(s.paddingLeft), px(s.paddingTop), px(s.paddingRight), px(s.paddingBottom)],
          valign: s.verticalAlign, paras: paragraphs(cell, true, null), ...paraLook(s),
          borders: { L: border('Left'), R: border('Right'), T: border('Top'), B: border('Bottom') },
        });
      }
      rows.push({ box: box(tr), cells });
    }
    items.push({ kind: 'table', box: box(el), rows });
  }


  const smartArt = [];

  function visit(el, textDone) {
    const start = items.length;
    visitNode(el, textDone);
    if (!/*NATIVE_DIAGRAMS*/true || !el.classList.contains('dia') || items.length === start) return;
    // Timed builds and equations need their own PowerPoint objects.
    if (el.querySelector('.math-eq, math, [data-at], img')) return;
    const ring = ['cycle', 'hub'].find(name => el.classList.contains(name));
    const layout = ring || ['process', 'blocks', 'timeline', 'matrix', 'pyramid', 'hexagons'].find(name =>
      [...el.children].some(child => child.classList.contains(name)));
    if (!layout) return;
    const center = el.querySelector(':scope > .core');
    if ((layout === 'hub') !== Boolean(center)) return;
    const list = el.querySelector(ring ? ':scope > .points' : ':scope > .' + layout);
    if (!list) return;
    const b = box(el);
    if (b[2] < 440 || b[3] < 200 || b[0] < 0 || b[1] < 0 || b[0] + b[2] > W || b[1] + b[3] > H) return;
    const labelText = node => (node?.innerText ?? '').replace(/\s+/g, ' ').trim();
    const rows = [...list.children];
    const labels = rows.map(row => {
      const point = row.querySelector('.pt');
      const subs = [...row.querySelectorAll('.subs > li')];
      return [point, ...subs].map(labelText);
    });
    if (center) labels.unshift([labelText(center)]);
    if (labels.length < 2 || labels.some(lines => lines.length > 3 || lines.some(line => !line)
        || lines.join(' ').length > 100)) return;
    smartArt.push({ start, end: items.length, layout, labels, box: b });
  }

  function visitNode(el, textDone) {
    const s = style(el);
    if (hidden(s)) return;
    const tag = el.tagName;
    // A rebuilt code panel is text in PowerPoint (row 264); its buttons and hidden original are not.
    if (el.classList.contains('dg-tools') || el.classList.contains('dg-orig')) return;
    if (el !== document.body && el !== document.documentElement && tag !== 'TABLE') shapeOf(el, s);
    const b = box(el);
    if (tag === 'IMG') {
      if (off(b)) return;
      const src = el.currentSrc || el.src || '';
      if (/^data:image\/(png|jpe?g|gif|bmp);base64,/.test(src) && el.naturalWidth) {
        items.push({ kind: 'image', box: b, src, alt: el.alt || '' });
      } else picture(el, b);
      return;
    }
    if (isBlockMath(el)) {
      if (!off(b)) equation(el, b);
      return;
    }
    if (tag === 'MATH' || el.classList.contains('math-eq')) {
      // Inline math inside a text container was already emitted inline via mathToUnicode();
      // only export as standalone picture/OMML if it wasn't inside an already-emitted text block.
      if (!textDone && !off(b)) equation(el, b);
      return;
    }
    if (tag === 'svg' || tag === 'CANVAS' || tag === 'IFRAME' || tag === 'VIDEO'
        || (el.classList.contains('fig') && !el.matches('[data-kind="code"]')
            && el.querySelector('svg,canvas,[class^="dg-"],[class*=" dg-"]'))) {
      if (!off(b)) picture(el, b);
      return;
    }
    if (el.classList.contains('dot') && el.closest('.timeline')) {
      if (!off(b)) items.push({ kind: 'oval', box: b, fill: s.backgroundColor, border: s.borderTopColor });
      return;
    }
    if (tag === 'TABLE') { if (!off(b)) table(el); return; }
    if ((tag === 'UL' || tag === 'OL') && !textDone) {
      if (off(b)) return;
      // The portable path preserves each diagram's boxes and text as individual PowerPoint objects.
      const isSmart = el.closest('.dia') !== null || el.classList.contains('rows') || el.classList.contains('cards');
      const cards = isSmart || (s.display === 'grid' && [...el.children].some(li => drawsBox(style(li))));
      if (!cards) { list(el, s); return; }
      if (el.classList.contains('timeline')) {
        const lineColor = getComputedStyle(el, '::before').backgroundColor || s.color;
        items.push({ kind: 'box', box: [b[0], b[1] + b[3] / 2 - 3, b[2], 6], fill: lineColor, radius: 3 });
      }
      const listItems = [...el.children].filter(li => li.tagName === 'LI' && !hidden(style(li)));
      listItems.forEach((li, idx) => {
        const ls = style(li);
        shapeOf(li, ls);
        // Process fallback: a step-number badge and arrow between each pair of steps.
        if (el.classList.contains('process')) {
          const lb = box(li);
          const before = getComputedStyle(li, '::before');
          const bw = px(before.width) || 36, bh = px(before.height) || 36;
          const bx = lb[0] + (lb[2] - bw) / 2, by = lb[1] + px(ls.paddingTop);
          items.push({ kind: 'oval', box: [bx, by, bw, bh], fill: before.backgroundColor });
          items.push({
            kind: 'text', box: [bx, by, bw, bh], align: 'center', valign: 'middle', line: bh,
            size: px(before.fontSize) || 18, nowrap: true,
            paras: [{ runs: [{ text: String(idx + 1), size: px(before.fontSize) || 18, bold: true,
                               italic: false, underline: false, color: before.color, family: ls.fontFamily }] }],
          });
          if (idx < listItems.length - 1) {
            const after = getComputedStyle(li, '::after');
            const arrowColor = after.borderLeftColor || before.backgroundColor;
            items.push({ kind: 'arrow', box: [lb[0] + lb[2] + 5, lb[1] + lb[3] / 2 - 12, 24, 24], fill: arrowColor });
          }
        }
        for (const child of li.children) visit(child, false);
      });
      return;
    }
    let done = textDone;
    if (!textDone && textLike(el)) {
      const rects = [];
      const equations = [...el.children].filter(isBlockMath).map(eq => eq.getBoundingClientRect());
      const fragments = equations.length ? [] : null;
      const paras = paragraphs(el, false, rects, fragments);
      if (paras.length && rects.length) {
        const c = content(el, s);
        if (fragments) {
          paras.forEach((runs, index) => {
            if (!fragments[index].length) return;
            const part = textFragment(fragments[index], c[0] + c[2], equations);
            const t = [part.left, part.top, part.right - part.left, part.height];
            if (!off(t)) items.push({ kind: 'text', box: t, rightLimit: part.right,
              paras: [{runs}], ...paraLook(s), size: px(s.fontSize), title: tag === 'H1' && index === 0 });
          });
        } else {
          const top = Math.min(...rects.map(r => r.top)), bottom = Math.max(...rects.map(r => r.bottom));
          const left = Math.min(c[0], ...rects.map(r => r.left));
          const right = Math.max(c[0] + c[2], ...rects.map(r => r.right));
          const t = [left, top, right - left, bottom - top];
          const centered = s.display.includes('flex') && s.alignItems.includes('center') && s.justifyContent.includes('center');
          if (!off(t)) {
            items.push({
              kind: 'text', box: t, paras: paras.map(runs => ({ runs })), ...paraLook(s),
              valign: centered ? 'middle' : 'top',
              title: tag === 'H1', size: px(s.fontSize), nowrap: /nowrap|pre$/.test(s.whiteSpace),
            });
          }
        }
      }
      done = true;
    }
    for (const child of el.children) visit(child, done && inline(child));
  }

  visit(document.body, false);
  // The timed builds of an explained slide (render.explained_html): each part's box and when it appears.
  const builds = Array.from(document.querySelectorAll('[data-at]')).map(el => ({ box: box(el), at: parseFloat(el.dataset.at) || 0 }));
  return { background: style(document.body).backgroundColor, items, pictures, builds, smartArt };
}
"""


# --------------------------------------------------------------------------- reading values

def _color(value: str | None) -> tuple[str, float] | None:
    """("RRGGBB", alpha) of a computed CSS colour, or None when it is see-through or unknown."""
    numbers = re.findall(r"[\d.]+", value or "")
    if not (value or "").startswith("rgb") or len(numbers) < 3:
        return None
    alpha = float(numbers[3]) if len(numbers) > 3 else 1.0
    if alpha <= 0.02:
        return None
    return "".join(f"{min(int(float(n)), 255):02X}" for n in numbers[:3]), alpha


def _family(value: str) -> str:
    first = (value or "").split(",")[0].strip().strip("'\"")
    # Map Windows-only Segoe UI / generic fonts to Arial so PowerPoint and Google Slides keep identical metrics.
    generic = {"sans-serif": "Arial", "serif": "Times New Roman", "monospace": "Consolas",
               "system-ui": "Arial", "Segoe UI": "Arial", "ui-sans-serif": "Arial", "ui-monospace": "Consolas"}
    return generic.get(first, first) or "Arial"


def _emu(value: float) -> int:
    return int(round(value * EMU_PER_PX))


def _fit(box: list[float], width: float, height: float) -> tuple[int, int, int, int]:
    """A box cut to the slide, in EMU."""
    left, top = max(box[0], 0), max(box[1], 0)
    right, bottom = min(box[0] + box[2], width), min(box[1] + box[3], height)
    return _emu(left), _emu(top), _emu(max(right - left, 1)), _emu(max(bottom - top, 1))


# --------------------------------------------------------------------------- writing objects

def _fill(shape_fill, value: str | None) -> bool:
    from pptx.dml.color import RGBColor

    color = _color(value)
    if not color:
        shape_fill.background()
        return False
    shape_fill.solid()
    shape_fill.fore_color.rgb = RGBColor.from_string(color[0])
    if color[1] < 0.99:
        _alpha(shape_fill._xPr.find(_qn("a:solidFill"))[0], color[1])
    return True


def _qn(tag: str) -> str:
    from pptx.oxml.ns import qn

    return qn(tag)


def _alpha(color_element, alpha: float) -> None:
    from lxml import etree

    element = etree.SubElement(color_element, _qn("a:alpha"))
    element.set("val", str(int(alpha * 100000)))


def _run(paragraph, run: dict) -> None:
    from pptx.dml.color import RGBColor
    from pptx.util import Pt

    out = paragraph.add_run()
    out.text = run["text"]
    font = out.font
    font.size = Pt(round(run["size"] * PT_PER_PX * 2) / 2)
    font.bold = run["bold"]
    font.italic = run["italic"]
    if run.get("underline"):
        font.underline = True
    font.name = _family(run["family"])
    color = _color(run["color"])
    if color:
        font.color.rgb = RGBColor.from_string(color[0])
        if color[1] < 0.99:
            _alpha(out._r.get_or_add_rPr().find(_qn("a:solidFill"))[0], color[1])


def _paragraph_look(paragraph, align: str, line: float, before: float = 0, after: float = 0) -> None:
    from pptx.enum.text import PP_ALIGN
    from pptx.util import Pt

    paragraph.alignment = {"center": PP_ALIGN.CENTER, "right": PP_ALIGN.RIGHT, "end": PP_ALIGN.RIGHT,
                           "justify": PP_ALIGN.JUSTIFY}.get(align, PP_ALIGN.LEFT)
    if line > 0:
        paragraph.line_spacing = Pt(round(line * PT_PER_PX, 1))
    paragraph.space_before = Pt(round(before * PT_PER_PX, 1))
    paragraph.space_after = Pt(round(after * PT_PER_PX, 1))


def _marker(paragraph, para: dict) -> None:
    """PowerPoint's own bullet or number, hanging where the page's marker hangs."""
    from lxml import etree

    p_pr = paragraph._p.get_or_add_pPr()
    p_pr.set("marL", str(_emu(max(para["left"], 0))))
    p_pr.set("indent", str(_emu(para["indent"])))
    p_pr.set("lvl", str(min(para["level"], 8)))
    successors = [child for child in p_pr if child.tag in (_qn("a:tabLst"), _qn("a:defRPr"), _qn("a:extLst"))]

    def add(tag: str):
        element = etree.Element(_qn(tag))
        if successors:
            successors[0].addprevious(element)
        else:
            p_pr.append(element)
        return element

    marker = para.get("marker")
    if not marker:
        add("a:buNone")
        return
    color = _color(marker.get("color"))
    if color:
        clr = etree.SubElement(add("a:buClr"), _qn("a:srgbClr"))
        clr.set("val", color[0])
    if marker["kind"] == "bullet":
        add("a:buSzPct").set("val", str(int(min(max(marker["scale"] * 200, 40), 100) * 1000)))
        font = add("a:buFont")
        font.set("typeface", "Arial")
        add("a:buChar").set("char", marker["char"])
    else:
        add("a:buFontTx")
        auto = add("a:buAutoNum")
        auto.set("type", {"alphaUc": "alphaUcPeriod", "alphaLc": "alphaLcPeriod",
                          "romanUc": "romanUcPeriod"}.get(marker["style"], "arabicPlain"))
        if marker.get("startAt") and int(marker["startAt"]) > 1:
            auto.set("startAt", str(int(marker["startAt"])))


def _frame(text_frame, wrap: bool = True, valign: str = "top") -> None:
    from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE

    text_frame.word_wrap = wrap
    text_frame.auto_size = MSO_AUTO_SIZE.NONE
    text_frame.vertical_anchor = MSO_ANCHOR.MIDDLE if valign == "middle" else MSO_ANCHOR.TOP
    text_frame.margin_left = text_frame.margin_right = 0
    text_frame.margin_top = text_frame.margin_bottom = 0


def _fill_paragraphs(text_frame, paras: list[dict], look: dict) -> None:
    for index, para in enumerate(paras):
        paragraph = text_frame.paragraphs[0] if index == 0 else text_frame.add_paragraph()
        _paragraph_look(paragraph, para.get("align", look.get("align", "left")), para.get("line", look.get("line", 0)),
                        para.get("before", 0), para.get("after", 0))
        if "level" in para:
            _marker(paragraph, para)
        for run in para["runs"]:
            _run(paragraph, run)


def _text_box(slide, item: dict, size: tuple[float, float], title_used: list[bool]) -> None:
    left, top, width, height = item["box"]
    wrap = not item.get("nowrap")
    right = min(size[0], item.get("rightLimit") or size[0])
    width = min(width + SLACK_PX, right - left) if wrap else width + SLACK_PX
    box = [left, top, max(width, 1), height]
    title = slide.shapes.title if item.get("title") and not title_used[0] else None
    if title is not None:
        title_used[0] = True
        shape = title
        shape.left, shape.top, shape.width, shape.height = _fit(box, *size)
        # The placeholder sits first on the slide; move it up to where the title is on the page,
        # so a box drawn under it does not hide it.
        tree = shape._element.getparent()
        tree.remove(shape._element)
        tree.append(shape._element)
    else:
        shape = slide.shapes.add_textbox(*_fit(box, *size))
    _frame(shape.text_frame, wrap, item.get("valign", "top"))
    _fill_paragraphs(shape.text_frame, item["paras"], item)


def _list_box(slide, item: dict, size: tuple[float, float]) -> None:
    left, top, width, height = item["box"]
    right = min(size[0], item.get("rightLimit") or size[0])
    box = [left, top, min(width + SLACK_PX, right - left), height]
    shape = slide.shapes.add_textbox(*_fit(box, *size))
    _frame(shape.text_frame)
    _fill_paragraphs(shape.text_frame, item["paras"], {})


def _apply_stroke(shape, stroke: dict | None) -> None:
    """Apply native PowerPoint / Google Slides outline including dashed and dotted borders."""
    if not stroke or not stroke.get("width"):
        shape.line.fill.background()
        return
    from pptx.dml.color import RGBColor
    from pptx.enum.dml import MSO_LINE_DASH_STYLE
    from pptx.util import Pt

    color = _color(stroke.get("color"))
    if not color:
        shape.line.fill.background()
        return
    shape.line.color.rgb = RGBColor.from_string(color[0])
    shape.line.width = Pt(max(0.75, round(float(stroke["width"]) * PT_PER_PX, 2)))
    dash = str(stroke.get("style") or "solid").lower()
    if dash == "dashed":
        shape.line.dash_style = MSO_LINE_DASH_STYLE.DASH
    elif dash == "dotted":
        shape.line.dash_style = MSO_LINE_DASH_STYLE.ROUND_DOT


def _shape(slide, item: dict, size: tuple[float, float]) -> None:
    from pptx.enum.shapes import MSO_SHAPE

    left, top, width, height = item["box"]
    radius = item.get("radius", 0)
    kind = MSO_SHAPE.ROUNDED_RECTANGLE if radius > 0.5 else MSO_SHAPE.RECTANGLE
    shape = slide.shapes.add_shape(kind, *_fit([left, top, max(width, 1), max(height, 1)], *size))
    if kind == MSO_SHAPE.ROUNDED_RECTANGLE:
        shape.adjustments[0] = min(radius / max(min(width, height), 1), 0.5)
    if not _fill(shape.fill, item.get("fill")):
        shape.fill.background()
    _apply_stroke(shape, item.get("stroke"))
    # No theme style: it would add a shadow and an outline the page does not have.
    style = shape._element.find(_qn("p:style"))
    if style is not None:
        shape._element.remove(style)


def _preset_shape(slide, kind, item: dict, size: tuple[float, float]) -> None:
    left, top, width, height = item["box"]
    shape = slide.shapes.add_shape(kind, *_fit([left, top, max(width, 1), max(height, 1)], *size))
    if not _fill(shape.fill, item.get("fill")):
        shape.fill.background()
    _apply_stroke(shape, item.get("stroke"))
    style = shape._element.find(_qn("p:style"))
    if style is not None:
        shape._element.remove(style)


def _cell_border(cell, side: str, border: list | None) -> None:
    from lxml import etree

    if not border:
        return
    color = _color(border[1])
    if not color:
        return
    tc_pr = cell._tc.get_or_add_tcPr()
    line = etree.Element(_qn(f"a:ln{side}"))
    line.set("w", str(_emu(border[0])))
    solid = etree.SubElement(line, _qn("a:solidFill"))
    etree.SubElement(solid, _qn("a:srgbClr")).set("val", color[0])
    # Lines come first in a cell's properties, in the order left, right, top, bottom.
    order = ["L", "R", "T", "B"]
    later = [child for child in tc_pr
             if child.tag in {_qn(f"a:ln{s}") for s in order[order.index(side) + 1:]}]
    if later:
        later[0].addprevious(line)
    else:
        tc_pr.insert(len([c for c in tc_pr if c.tag.startswith(_qn("a:ln"))]), line)


def _table(slide, item: dict, size: tuple[float, float]) -> None:
    from pptx.enum.text import MSO_ANCHOR

    rows = [row for row in item["rows"] if row["cells"]]
    if not rows:
        return
    # Columns from where the cells start and end, so cells that span columns line up too.
    edges = sorted({round(cell["box"][0]) for row in rows for cell in row["cells"]}
                   | {round(cell["box"][0] + cell["box"][2]) for row in rows for cell in row["cells"]})
    merged: list[float] = []
    for edge in edges:
        if not merged or edge - merged[-1] > 2:
            merged.append(edge)
    columns = max(len(merged) - 1, 1)

    def column(x: float) -> int:
        return min(range(len(merged)), key=lambda i: abs(merged[i] - x))

    left, top, width, height = item["box"]
    frame = slide.shapes.add_table(len(rows), columns, *_fit([left, top, width, height], *size))
    table = frame.table
    tbl_pr = frame._element.graphic.graphicData.tbl.tblPr
    for flag in ("firstRow", "bandRow", "firstCol", "lastRow", "lastCol", "bandCol"):
        tbl_pr.set(flag, "0")
    style_id = tbl_pr.find(_qn("a:tableStyleId"))
    if style_id is not None:
        style_id.text = NO_STYLE_TABLE
    for index in range(columns):
        table.columns[index].width = _emu(max(merged[index + 1] - merged[index], 1))
    for index, row in enumerate(rows):
        table.rows[index].height = _emu(max(row["box"][3], 1))
    taken: set[tuple[int, int]] = set()
    for r, row in enumerate(rows):
        for cell_data in row["cells"]:
            c = column(cell_data["box"][0])
            if c >= columns or (r, c) in taken:
                continue
            end = max(column(cell_data["box"][0] + cell_data["box"][2]) - 1, c)
            last_row = min(r + cell_data["rows"] - 1, len(rows) - 1)
            cell = table.cell(r, c)
            if end > c or last_row > r:
                cell.merge(table.cell(last_row, min(end, columns - 1)))
            for rr in range(r, last_row + 1):
                for cc in range(c, min(end, columns - 1) + 1):
                    taken.add((rr, cc))
            pad = cell_data["pad"]
            cell.margin_left, cell.margin_top = _emu(pad[0]), _emu(pad[1])
            cell.margin_right, cell.margin_bottom = _emu(pad[2]), _emu(pad[3])
            cell.vertical_anchor = {"top": MSO_ANCHOR.TOP, "bottom": MSO_ANCHOR.BOTTOM}.get(
                cell_data["valign"], MSO_ANCHOR.MIDDLE)
            for side in ("L", "R", "T", "B"):
                _cell_border(cell, side, cell_data["borders"].get(side))
            _fill(cell.fill, cell_data["fill"])
            cell.text_frame.word_wrap = True
            paras = [{"runs": runs} for runs in cell_data["paras"]] or [{"runs": []}]
            _fill_paragraphs(cell.text_frame, paras, cell_data)


def _picture(slide, data: bytes, box: tuple[float, ...] | list[float], size: tuple[float, float],
             alt: str = "") -> None:
    picture = slide.shapes.add_picture(io.BytesIO(data), *_fit(list(box), *size))
    if alt:
        picture._element.nvPicPr.cNvPr.set("descr", alt[:500])


def _image(slide, item: dict, size: tuple[float, float]) -> bool:
    header, _, payload = item["src"].partition(",")
    media = header[5:].split(";")[0].lower()
    if media not in PICTURE_TYPES:
        return False
    try:
        data = base64.b64decode(payload)
        _picture(slide, data, item["box"], size, item.get("alt", ""))
    except Exception:  # noqa: BLE001 - a picture PowerPoint can not read is left out, not the deck
        return False
    return True


# --------------------------------------------------------------------------- the deck

def add_slide(deck, data: dict[str, Any], shots: dict[int, tuple[bytes, tuple]], note: str = "",
              *, source_diagrams=()) -> None:
    """One slide from what READ_JS read on its page, with optional native PowerPoint speaker notes."""
    size = (1280.0, 720.0)
    has_title = any(item["kind"] == "text" and item.get("title") for item in data["items"])
    layout = deck.slide_layouts[5 if has_title else 6]          # "Title Only" or "Blank"
    slide = deck.slides.add_slide(layout)
    background = _color(data.get("background"))
    if background:
        _fill(slide.background.fill, data["background"])
    title_used = [False]
    from pptx.enum.shapes import MSO_SHAPE

    timed: list[tuple[int, float]] = []          # (shape id, seconds) of the parts that build one by one
    candidates = {item["start"]: item for item in data.get("smartArt", [])}
    next_item = 0
    for index, item in enumerate(data["items"]):
        if index < next_item:
            continue
        candidate = candidates.get(index)
        if candidate is not None:
            from . import smartart

            if smartart.add_for_export(slide, candidate["layout"], candidate["labels"],
                                       _fit(candidate["box"], *size), sources=source_diagrams):
                next_item = candidate["end"]
                continue
        before = {shape.shape_id for shape in slide.shapes}
        _add_item(slide, item, size, title_used, shots, MSO_SHAPE)
        at = build_time(item.get("box"), data.get("builds") or [])
        if at is not None:
            timed += [(shape.shape_id, at) for shape in slide.shapes if shape.shape_id not in before]
    if timed:
        animate(slide, timed)
    if has_title and not title_used[0]:
        slide.shapes.title._element.getparent().remove(slide.shapes.title._element)
    if note and note.strip():
        notes_tf = slide.notes_slide.notes_text_frame
        notes_tf.text = note.strip()


def _omml_box(slide, item: dict, size: tuple[float, float]) -> None:
    from . import omml

    color = _color(item.get("color"))
    color_hex = color[0] if color else None
    ok = omml.add_omml_textbox(
        slide,
        item["box"],
        size,
        item.get("mathml") or "",
        font_px=float(item.get("size") or 24.0),
        color_hex=color_hex,
        fallback_text=str(item.get("alt") or ""),
        emu_fn=_emu,
    )
    if not ok and item.get("alt"):
        # Clean plain-text fallback if MathML conversion could not produce OMML.
        fallback = {
            "kind": "text",
            "box": item["box"],
            "align": "left",
            "valign": "middle",
            "line": float(item.get("size") or 24.0) * 1.2,
            "size": float(item.get("size") or 24.0),
            "paras": [{"runs": [{"text": item["alt"], "size": float(item.get("size") or 24.0),
                                 "bold": False, "italic": False, "underline": False,
                                 "color": item.get("color") or "rgb(15, 23, 42)", "family": "Cambria Math"}]}],
        }
        _text_box(slide, fallback, size, [True])


def _add_item(slide, item: dict, size: tuple[float, float], title_used: list[bool], shots: dict, MSO_SHAPE) -> None:
    """One object of the page as a PowerPoint object."""
    for item in (item,):
        kind = item["kind"]
        if kind == "box":
            _shape(slide, item, size)
        elif kind == "oval":
            _preset_shape(slide, MSO_SHAPE.OVAL, item, size)
        elif kind == "arrow":
            _preset_shape(slide, MSO_SHAPE.RIGHT_ARROW, item, size)
        elif kind == "hexagon":
            _preset_shape(slide, MSO_SHAPE.HEXAGON, item, size)
        elif kind == "chevron":
            _preset_shape(slide, MSO_SHAPE.CHEVRON, item, size)
        elif kind == "trapezoid":
            _preset_shape(slide, MSO_SHAPE.TRAPEZOID, item, size)
        elif kind == "text":
            _text_box(slide, item, size, title_used)
        elif kind == "list":
            _list_box(slide, item, size)
        elif kind == "table":
            _table(slide, item, size)
        elif kind == "image":
            _image(slide, item, size)
        elif kind == "omml":
            _omml_box(slide, item, size)
        elif kind == "shot" and item["n"] in shots:
            png, box = shots[item["n"]]
            _picture(slide, png, box, size, item.get("alt", ""))


def build_time(box: list | None, builds: list[dict]) -> float | None:
    """When the object in `box` appears: the time of the smallest timed build its centre sits in, or None."""
    if not box or not builds:
        return None
    cx, cy = box[0] + box[2] / 2, box[1] + box[3] / 2
    inside = [b for b in builds if b["box"][0] <= cx <= b["box"][0] + b["box"][2]
              and b["box"][1] <= cy <= b["box"][1] + b["box"][3]]
    if not inside:
        return None
    return min(inside, key=lambda b: b["box"][2] * b["box"][3])["at"]


def animate(slide, timed: list[tuple[int, float]]) -> None:
    """PowerPoint entrance animations (Fade, 0.5 s) for the shapes of an explained slide, each at its time,
    starting by themselves when the slide is shown (no click), as the slide plays them in the editor.
    python-pptx has no animation API, so the slide's <p:timing> is written here, as PowerPoint writes it."""
    from lxml import etree

    ns = "http://schemas.openxmlformats.org/presentationml/2006/main"
    ids = iter(range(3, 10_000))
    effects = []
    for shape_id, at in sorted(timed, key=lambda pair: pair[1]):
        delay = int(round(at * 1000))
        a, b, c, d = next(ids), next(ids), next(ids), next(ids)
        effects.append(
            f'<p:par><p:cTn id="{a}" fill="hold"><p:stCondLst><p:cond delay="{delay}"/></p:stCondLst><p:childTnLst>'
            f'<p:par><p:cTn id="{b}" presetID="10" presetClass="entr" presetSubtype="0" fill="hold" nodeType="withEffect">'
            f'<p:stCondLst><p:cond delay="0"/></p:stCondLst><p:childTnLst>'
            f'<p:set><p:cBhvr><p:cTn id="{c}" dur="1" fill="hold"><p:stCondLst><p:cond delay="0"/></p:stCondLst></p:cTn>'
            f'<p:tgtEl><p:spTgt spid="{shape_id}"/></p:tgtEl><p:attrNameLst><p:attrName>style.visibility</p:attrName>'
            f'</p:attrNameLst></p:cBhvr><p:to><p:strVal val="visible"/></p:to></p:set>'
            f'<p:animEffect transition="in" filter="fade"><p:cBhvr><p:cTn id="{d}" dur="500"/>'
            f'<p:tgtEl><p:spTgt spid="{shape_id}"/></p:tgtEl></p:cBhvr></p:animEffect>'
            f'</p:childTnLst></p:cTn></p:par></p:childTnLst></p:cTn></p:par>')
    xml = (f'<p:timing xmlns:p="{ns}"><p:tnLst><p:par><p:cTn id="1" dur="indefinite" restart="never" nodeType="tmRoot">'
           f'<p:childTnLst><p:seq concurrent="1" nextAc="seek"><p:cTn id="2" dur="indefinite" nodeType="mainSeq">'
           f'<p:childTnLst><p:par><p:cTn id="{next(ids)}" fill="hold"><p:stCondLst><p:cond delay="indefinite"/>'
           f'<p:cond evt="onBegin" delay="0"><p:tn val="2"/></p:cond></p:stCondLst><p:childTnLst>'
           + "".join(effects) +
           '</p:childTnLst></p:cTn></p:par></p:childTnLst></p:cTn>'
           '<p:prevCondLst><p:cond evt="onPrev" delay="0"><p:tgtEl><p:sldTgt/></p:tgtEl></p:cond></p:prevCondLst>'
           '<p:nextCondLst><p:cond evt="onNext" delay="0"><p:tgtEl><p:sldTgt/></p:tgtEl></p:cond></p:nextCondLst>'
           '</p:seq></p:childTnLst></p:cTn></p:par></p:tnLst></p:timing>')
    timing = etree.fromstring(xml)
    root = slide._element
    old = root.find(f"{{{ns}}}timing")
    if old is not None:
        root.remove(old)
    # <p:timing> comes after <p:clrMapOvr> and <p:transition>, before <p:extLst>.
    ext = root.find(f"{{{ns}}}extLst")
    if ext is not None:
        ext.addprevious(timing)
    else:
        root.append(timing)


def build_perfect_fidelity(
    pages: list[str],
    browser: LayoutChecker,
    notes: list[str] | None = None,
) -> bytes:
    """Perfect Fidelity export profile: renders each slide as a crisp high-resolution PNG
    embedded in a minimal, 100% standard PPTX (preserving speaker notes)."""
    from pptx import Presentation
    from pptx.util import Emu

    if not browser.available:
        raise RuntimeError(browser.reason or "No browser is available to render slides")
    deck = Presentation()
    deck.slide_width, deck.slide_height = Emu(_emu(1280)), Emu(_emu(720))
    blank = deck.slide_layouts[6]
    for idx, html in enumerate(pages):
        png, _ = browser.shoot(html, "() => null", None)
        slide = deck.slides.add_slide(blank)
        slide.shapes.add_picture(io.BytesIO(png), Emu(0), Emu(0), width=Emu(_emu(1280)), height=Emu(_emu(720)))
        note = notes[idx] if notes and idx < len(notes) else ""
        if note and note.strip():
            slide.notes_slide.notes_text_frame.text = note.strip()
    out = io.BytesIO()
    deck.save(out)
    return out.getvalue()


def _diagram_theme(deck, theme: dict[str, str] | None) -> None:
    """Use the current deck's locked brand colors in native SmartArt."""
    from lxml import etree

    if not theme:
        return
    relation = next((r for r in deck.slide_masters[0].part.rels.values() if r.reltype.endswith("/theme")), None)
    if relation is None:
        return
    part = relation.target_part
    root = etree.fromstring(part.blob)
    for number, key in enumerate(("primary", "accent", "primary", "accent", "primary", "accent"), 1):
        value = theme.get(key, "")
        slot = root.find(f".//{_qn('a:clrScheme')}/{_qn('a:accent' + str(number))}")
        if slot is not None and re.fullmatch(r"#[0-9a-fA-F]{6}", value):
            del slot[:]
            etree.SubElement(slot, _qn("a:srgbClr"), val=value[1:])
    part._blob = etree.tostring(root, encoding="utf-8", xml_declaration=True, standalone=True)


def build(
    pages: list[str],
    browser: LayoutChecker,
    notes: list[str] | None = None,
    editable_equations: bool = False,
    profile: str = "universal",
    *,
    native_diagrams: bool = True,
    source_diagrams: dict[int, list] | None = None,
    theme: dict[str, str] | None = None,
) -> bytes:
    """Build a validated .pptx from `pages` using one of three export profiles:
    - 'universal' (DEFAULT): PowerPoint + Google Slides + LibreOffice compatible.
      Editable text, lists, tables, shapes, and high-DPI transparent PNG equations (0 OMML).
    - 'native_powerpoint': Editable OMML equations and native SmartArt for supported diagrams,
      with validation and the portable representation as a fallback.
    - 'perfect_fidelity': High-resolution full-slide PNGs inside a minimal valid PPTX.
    """
    from pptx import Presentation
    from pptx.util import Emu
    from . import pptx_validate

    if not browser.available:
        raise RuntimeError(browser.reason or "No browser is available to read the slides")

    eff_profile = profile if profile in ("universal", "native_powerpoint", "perfect_fidelity") else "universal"
    if eff_profile == "perfect_fidelity":
        return build_perfect_fidelity(pages, browser, notes=notes)

    use_omml = (eff_profile == "native_powerpoint") or (eff_profile == "native_powerpoint" and editable_equations)

    use_smartart = eff_profile == "native_powerpoint" and native_diagrams

    def _serialize(with_omml: bool, with_smartart: bool) -> bytes:
        deck = Presentation()
        deck.slide_width, deck.slide_height = Emu(_emu(1280)), Emu(_emu(720))
        if with_smartart:
            _diagram_theme(deck, theme)
        js = READ_JS
        if not with_omml:
            js = js.replace("/*EDITABLE_EQ*/true", "/*EDITABLE_EQ*/false", 1)
        if not with_smartart:
            js = js.replace("/*NATIVE_DIAGRAMS*/true", "/*NATIVE_DIAGRAMS*/false", 1)
        for idx, html in enumerate(pages):
            data, shots = browser.slide_parts(html, js)
            note = notes[idx] if notes and idx < len(notes) else ""
            add_slide(deck, data, shots, note=note, source_diagrams=(source_diagrams or {}).get(idx, ()))
        out = io.BytesIO()
        deck.save(out)
        return out.getvalue()

    data = _serialize(use_omml, use_smartart)
    if use_omml and not pptx_validate.validate_pptx(data, profile=eff_profile)["passed"]:
        data = _serialize(False, use_smartart)
        if use_smartart and not pptx_validate.validate_pptx(data, profile=eff_profile)["passed"]:
            data = _serialize(False, False)
    return data
