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
# wider in PowerPoint does not push a word to a new line.
SLACK_PX = 6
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

  // The paragraphs of an element: runs of text with their look. A block inside starts a new
  // paragraph when `blocks` is true (a table cell), and is left out otherwise (it is read on its own).
  function paragraphs(el, blocks, rects) {
    const out = [[]];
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
          if (i) out.push([]);
          if (line) out[out.length - 1].push({ text: line, ...font(s) });
        });
        if (rects && text.trim()) {
          const range = document.createRange();
          range.selectNodeContents(node);
          for (const r of range.getClientRects()) if (r.width > 0) rects.push(r);
        }
        return;
      }
      if (node.nodeType !== 1) return;
      const s = style(node);
      if (hidden(s)) return;
      if (node.tagName === 'BR') { out.push([]); return; }
      if (node.tagName === 'IMG' || node.tagName === 'svg' || node.tagName === 'CANVAS') return;
      if (!inline(node)) {
        if (!blocks) return;
        out.push([]);
        node.childNodes.forEach(walk);
        out.push([]);
        return;
      }
      node.childNodes.forEach(walk);
    };
    el.childNodes.forEach(walk);
    // Trim each paragraph's ends and drop the empty ones a block boundary left.
    const kept = [];
    for (const runs of out) {
      if (!pre) {
        while (runs.length && !runs[0].text.trim()) runs.shift();
        while (runs.length && !runs[runs.length - 1].text.trim()) runs.pop();
        if (runs.length) {
          runs[0].text = runs[0].text.replace(/^\s+/, '');
          runs[runs.length - 1].text = runs[runs.length - 1].text.replace(/\s+$/, '');
        }
      }
      if (runs.length || (pre && kept.length)) kept.push(runs);
    }
    return kept;
  }

  const textLike = el => [...el.childNodes].some(n =>
    (n.nodeType === 3 && n.textContent.trim()) ||
    (n.nodeType === 1 && n.tagName === 'BR') ||
    (n.nodeType === 1 && inline(n) && !hidden(style(n)) && n.textContent.trim()));

  const paraLook = s => ({ align: s.textAlign, line: lineHeight(s) });

  function shapeOf(el, s) {
    const b = box(el);
    if (off(b)) return;
    const radius = px(s.borderTopLeftRadius);
    if (!/rgba?\(.*,\s*0\)$/.test(s.backgroundColor) && s.backgroundColor !== 'transparent') {
      items.push({ kind: 'box', box: b, fill: s.backgroundColor, radius });
    }
    const sides = [
      ['Top', [b[0], b[1], b[2], px(s.borderTopWidth)]],
      ['Bottom', [b[0], b[1] + b[3] - px(s.borderBottomWidth), b[2], px(s.borderBottomWidth)]],
      ['Left', [b[0], b[1], px(s.borderLeftWidth), b[3]]],
      ['Right', [b[0] + b[2] - px(s.borderRightWidth), b[1], px(s.borderRightWidth), b[3]]],
    ];
    for (const [side, line] of sides) {
      const color = s['border' + side + 'Color'];
      if (px(s['border' + side + 'Width']) > 0 && s['border' + side + 'Style'] !== 'none'
          && !/rgba?\(.*,\s*0\)$/.test(color)) {
        items.push({ kind: 'box', box: line, fill: color, radius: 0 });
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

  function list(el, s) {
    const top = content(el, s);
    const paras = [];
    const add = (listEl, level) => {
      const listStyle = style(listEl);
      let first = true;
      for (const li of listEl.children) {
        const ls = style(li);
        if (li.tagName !== 'LI' || hidden(ls)) continue;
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
            marker = { kind: 'number', style: kind, color: circle ? before.backgroundColor : before.color,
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
        const runsList = paragraphs(li, false, null);
        const subs = [...li.children].filter(c => (c.tagName === 'UL' || c.tagName === 'OL') && !hidden(style(c)));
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
    items.push({ kind: 'list', box: top, paras });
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

  function visit(el, textDone) {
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
    if (tag === 'svg' || tag === 'CANVAS' || tag === 'IFRAME' || tag === 'VIDEO'
        || (el.classList.contains('fig') && !el.matches('[data-kind="code"]')
            && el.querySelector('svg,canvas,[class^="dg-"],[class*=" dg-"]'))) {
      if (!off(b)) picture(el, b);
      return;
    }
    if (tag === 'TABLE') { if (!off(b)) table(el); return; }
    if ((tag === 'UL' || tag === 'OL') && !textDone) {
      if (off(b)) return;
      // A grid of boxed items (the cards layout, row 251) is not one column of text: each card is
      // drawn as its own box, then its title as text and its sub-points as a list.
      const cards = s.display === 'grid' && [...el.children].some(li => drawsBox(style(li)));
      if (!cards) { list(el, s); return; }
      for (const li of el.children) {
        const ls = style(li);
        if (li.tagName !== 'LI' || hidden(ls)) continue;
        shapeOf(li, ls);
        for (const child of li.children) visit(child, false);
      }
      return;
    }
    let done = textDone;
    if (!textDone && textLike(el)) {
      const rects = [];
      const paras = paragraphs(el, false, rects);
      if (paras.length && rects.length) {
        const c = content(el, s);
        const top = Math.min(...rects.map(r => r.top)), bottom = Math.max(...rects.map(r => r.bottom));
        const left = Math.min(c[0], ...rects.map(r => r.left));
        const right = Math.max(c[0] + c[2], ...rects.map(r => r.right));
        const t = [left, top, right - left, bottom - top];
        if (!off(t)) {
          items.push({
            kind: 'text', box: t, paras: paras.map(runs => ({ runs })), ...paraLook(s),
            title: tag === 'H1', size: px(s.fontSize), nowrap: /nowrap|pre$/.test(s.whiteSpace),
          });
        }
      }
      done = true;
    }
    for (const child of el.children) visit(child, done && inline(child));
  }

  visit(document.body, false);
  return { background: style(document.body).backgroundColor, items, pictures };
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
    generic = {"sans-serif": "Arial", "serif": "Times New Roman", "monospace": "Consolas",
               "system-ui": "Segoe UI", "ui-sans-serif": "Arial", "ui-monospace": "Consolas"}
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
        add("a:buAutoNum").set("type", {"alphaUc": "alphaUcPeriod", "alphaLc": "alphaLcPeriod",
                                        "romanUc": "romanUcPeriod"}.get(marker["style"], "arabicPlain"))


def _frame(text_frame, wrap: bool = True) -> None:
    from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE

    text_frame.word_wrap = wrap
    text_frame.auto_size = MSO_AUTO_SIZE.NONE
    text_frame.vertical_anchor = MSO_ANCHOR.TOP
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
    width = min(width + SLACK_PX, size[0] - left) if wrap else width + SLACK_PX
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
    _frame(shape.text_frame, wrap)
    _fill_paragraphs(shape.text_frame, item["paras"], item)


def _list_box(slide, item: dict, size: tuple[float, float]) -> None:
    left, top, width, height = item["box"]
    box = [left, top, min(width + SLACK_PX, size[0] - left), height]
    shape = slide.shapes.add_textbox(*_fit(box, *size))
    _frame(shape.text_frame)
    _fill_paragraphs(shape.text_frame, item["paras"], {})


def _shape(slide, item: dict, size: tuple[float, float]) -> None:
    from pptx.enum.shapes import MSO_SHAPE

    left, top, width, height = item["box"]
    radius = item.get("radius", 0)
    kind = MSO_SHAPE.ROUNDED_RECTANGLE if radius > 0.5 else MSO_SHAPE.RECTANGLE
    shape = slide.shapes.add_shape(kind, *_fit([left, top, max(width, 1), max(height, 1)], *size))
    if kind == MSO_SHAPE.ROUNDED_RECTANGLE:
        shape.adjustments[0] = min(radius / max(min(width, height), 1), 0.5)
    _fill(shape.fill, item["fill"])
    shape.line.fill.background()
    # No theme style: it would add a shadow and an outline the page does not have.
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

def add_slide(deck, data: dict[str, Any], shots: dict[int, tuple[bytes, tuple]]) -> None:
    """One slide from what READ_JS read on its page."""
    size = (1280.0, 720.0)
    has_title = any(item["kind"] == "text" and item.get("title") for item in data["items"])
    layout = deck.slide_layouts[5 if has_title else 6]          # "Title Only" or "Blank"
    slide = deck.slides.add_slide(layout)
    background = _color(data.get("background"))
    if background:
        _fill(slide.background.fill, data["background"])
    title_used = [False]
    for item in data["items"]:
        kind = item["kind"]
        if kind == "box":
            _shape(slide, item, size)
        elif kind == "text":
            _text_box(slide, item, size, title_used)
        elif kind == "list":
            _list_box(slide, item, size)
        elif kind == "table":
            _table(slide, item, size)
        elif kind == "image":
            _image(slide, item, size)
        elif kind == "shot" and item["n"] in shots:
            png, box = shots[item["n"]]
            _picture(slide, png, box, size, item.get("alt", ""))
    if has_title and not title_used[0]:
        slide.shapes.title._element.getparent().remove(slide.shapes.title._element)


def build(pages: list[str], browser: LayoutChecker) -> bytes:
    """The editable .pptx of `pages`, each a 1280 by 720 slide page. Raises RuntimeError with no browser."""
    from pptx import Presentation
    from pptx.util import Emu

    if not browser.available:
        raise RuntimeError(browser.reason or "No browser is available to read the slides")
    deck = Presentation()
    deck.slide_width, deck.slide_height = Emu(_emu(1280)), Emu(_emu(720))
    for html in pages:
        data, shots = browser.slide_parts(html, READ_JS)
        add_slide(deck, data, shots)
    out = io.BytesIO()
    deck.save(out)
    return out.getvalue()
