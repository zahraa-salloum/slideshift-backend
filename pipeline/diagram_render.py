"""Diagram renderer: draws a figure again from the diagram spec the model read from it.

The model only said what the figure shows (diagrams.py). Everything visual is decided
here: positions come from fixed layout rules, and colors only from the theme variables,
so a rebuilt chart can not bring in a wrong red or overlapping boxes.

Each chart and flow is drawn twice, a wide version and a narrow one, and the page shows
the one that fits its width. SVG text shrinks with its picture, so one drawing can not
be readable on a phone and on a desktop at the same time. The width at which the wide
version is swapped out is worked out per figure, so its text never falls under
TARGET_FONT_PX on screen. The layout check measures the real size of SVG text.

Every label is inside data-role="figure". The text checks skip that role, because the
labels come from the picture, not from the slide text. The diagrams check verifies them
against the text inside the figure instead (diagrams.check_labels).
"""
from __future__ import annotations

import json
import math
import re
from html import escape

TARGET_FONT_PX = 14       # the smallest SVG text allowed on screen (the default smallest text setting)
FONT = 19                 # SVG text size in drawing units: 16 px on a capped chart, room for automatic fit
CHAR = 0.56               # average character width, as a share of the font size
LABEL_SAFETY = 1.15       # text can come out wider than CHAR says, so label room is taken this much wider
MAX_ACROSS_ROWS = 12      # a bar chart whose names do not fit under its bars runs across, up to this many bars
FIXED_SLIDE_WIDTH_PX = 1100   # room for a figure across a 1280 px template slide
FIXED_SLIDE_FIGURE_PX = 480   # the tallest a figure may be on a template slide, as for pictures (render.py)
WIDE = {"chart": (640, 300), "flow": 820, "plot": (640, 300)}
NARROW = {"chart": (330, 280), "flow": 330, "plot": (330, 280)}
# In slides style a chart or plot is capped in height like a picture, but never under this,
# which keeps a 300 unit tall drawing's text near 16 px, so automatic fit can still shrink it. Flows keep their own height,
# since a tall flow squeezed into the cap would have text too small to read.
SLIDES_MIN_HEIGHT_PX = 250
SERIES_CLASSES = 4        # dg-c0 to dg-c3, see CSS
EQUATION_MIN_PX = 14      # an equation shrinks to fit its box down to this size, then scrolls inside it

CSS = """
.diagram{position:relative;container-type:inline-size;width:100%;min-width:0;margin:16px 0 0}
.figs .fig.diagram{margin-top:0}
.diagram .dg-title{font-weight:600;margin-bottom:6px}
.diagram .dg-axis-y{font-size:16px;margin-bottom:2px}
.diagram .dg-axis-x{font-size:16px;text-align:center;margin-top:2px}
.diagram svg{display:block;width:100%;height:auto;margin:0 auto;overflow:visible;fill:var(--text)}
.diagram .dg-narrow{display:none}
.slides .diagram:not([data-kind="flow"]) svg:not(.dg-across){max-height:max(FLOOR_PX,calc(56vh - 150px))}
.dg-c0{--dg:var(--primary)}.dg-c1{--dg:var(--accent)}.dg-c2{--dg:var(--text)}.dg-c3{--dg:var(--primary)}
.dg-line{fill:none;stroke:var(--dg);stroke-width:3;stroke-linejoin:round;stroke-linecap:round}
.dg-c3 .dg-line,.dg-line.dg-c3{stroke-dasharray:8 6}
.dg-dot{fill:var(--dg);stroke:var(--background);stroke-width:2}
.dg-bar{fill:var(--dg)}
.dg-grid{stroke:var(--text);stroke-opacity:.14;stroke-width:1}
.dg-base{stroke:var(--text);stroke-opacity:.55;stroke-width:1.5}
.dg-tick{fill:var(--text);font-size:19px}
.dg-box{fill:var(--background);stroke:var(--primary);stroke-width:2}
.dg-panel{fill:var(--primary);fill-opacity:.06;stroke:var(--primary);stroke-opacity:.5;stroke-width:2}
.dg-head{font-weight:700}
.dg-node{fill:var(--text);font-size:19px}
.dg-edge{fill:none;stroke:var(--text);stroke-opacity:.7;stroke-width:2}
.dg-back{stroke-dasharray:6 5}
.dg-arrow{fill:var(--text);fill-opacity:.7}
.dg-elabel{fill:var(--text);font-size:19px}
.dg-lbg{fill:var(--background)}
.dg-off{display:none}
.dg-keys{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:6px}
.dg-key{display:inline-flex;align-items:center;gap:8px;border:1px solid var(--primary);border-radius:99px;
  background:var(--background);color:var(--text);padding:3px 12px;font-size:16px}
.dg-key .sw{width:14px;height:14px;border-radius:4px;background:var(--dg)}
.dg-key[aria-pressed="false"]{opacity:.45}
.dg-tip{position:absolute;pointer-events:none;background:var(--text);color:var(--background);
  padding:3px 9px;border-radius:6px;font-size:16px;white-space:nowrap;display:none}
.dg-tip.on{display:block}
.dg-eq{padding:8px 0;max-width:100%;overflow-x:auto;overflow-y:hidden;container-type:inline-size}
.dg-eq math{display:block;font-size:clamp(EQ_MIN_PX,calc(100cqi / var(--eqw,0.01)),1.25em)}
.diagram[data-kind="equation"]{display:flex;flex-wrap:wrap;align-items:center;column-gap:16px}
.dg-eqs{flex:1 1 260px;min-width:0}
.diagram[data-kind="equation"]>.dg-tools{margin-top:0}
.diagram[data-kind="equation"]>.dg-orig{flex-basis:100%}
.dg-params{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:8px 18px;margin-top:8px}
.dg-param{display:flex;flex-direction:column;font-size:16px}
.dg-param input{accent-color:var(--primary);width:100%}
.cb{border-radius:10px;overflow:hidden;background:var(--text);color:var(--background);text-align:left;
  font-family:Consolas,"Cascadia Code","Courier New",monospace}
.cb-head{padding:5px 14px;font-size:max(14px,.62em);font-weight:700;letter-spacing:.04em;text-transform:uppercase;
  color:var(--accent);border-bottom:1px solid var(--line)}
.cb-code,.cb-out{margin:0;padding:10px 14px;font:inherit;line-height:1.45;
  white-space:pre-wrap;overflow-wrap:anywhere;counter-reset:cbl}
.cb-l{display:block;padding-left:3.2em;text-indent:-3.2em;counter-increment:cbl}
.cb-l::before{content:counter(cbl);display:inline-block;width:2.4em;margin-right:.8em;text-indent:0;
  text-align:right;opacity:.45}
.cb-k{color:var(--accent);font-weight:700}
.cb-s{color:var(--accent);opacity:.8}
.cb-m{color:var(--accent)}
.cb-f{font-weight:700}
.cb-c{opacity:.55;font-style:italic}
.cb-out{border-top:1px dashed var(--accent);opacity:.9}
.dg-tools{display:flex;gap:8px;flex-wrap:wrap;margin-top:8px}
.dg-btn{border:1px solid var(--primary);border-radius:99px;background:var(--background);color:var(--primary);
  padding:4px 14px;font-size:16px;font-weight:600}
.dg-orig,.dg-data{display:none;margin-top:10px}
.dg-orig.on{display:block}.dg-data.on{display:table}
.dg-orig img{display:block;max-width:100%;height:auto;margin:0 auto}
.dg-data{border-collapse:collapse;font-size:16px}
.dg-data th,.dg-data td{border:1px solid var(--primary);padding:3px 10px;text-align:left}
@media print{
  .diagram{break-inside:avoid}
  .dg-keys,.dg-tools,.dg-tip,.dg-params input{display:none}
  .dg-data{display:table}
}
"""

# The print styles above are for lesson PDFs. A template slide prints as it looks on screen: with
# the table of numbers shown and the legend hidden, the chart rose over the title and ran off the
# slide in the downloaded PDF (run 83c64b455b2a, slides 11 and 14).
SLIDE_PRINT = "@media print{body .dg-data,body .dg-data.on{display:none}body .dg-keys{display:flex}}"

CSS = CSS.replace("FLOOR_PX", f"{SLIDES_MIN_HEIGHT_PX}px").replace("EQ_MIN_PX", f"{EQUATION_MIN_PX}px")

SCRIPT = """
(function(){
// Copy code (row 264): the lines of the panel, without their numbers, as plain text.
document.querySelectorAll('.dg-btn[data-copy]').forEach(function(b){b.onclick=function(){
  var f=b.closest('.diagram'),t=Array.prototype.map.call(f.querySelectorAll('.cb-l'),function(l){
    return l.textContent;}).join('\\n');
  if(navigator.clipboard){navigator.clipboard.writeText(t).then(function(){b.textContent='Copied';
    setTimeout(function(){b.textContent='Copy code';},1500);});}};});
function evalRpn(rpn,x,p){var s=[];for(var i=0;i<rpn.length;i++){var t=rpn[i],k=t[0],v=t[1],b,a;
  if(k==='n'){s.push(v);}else if(k==='v'){s.push(v==='x'?x:p[v]);}
  else if(k==='u'){s.push(-s.pop());}
  else if(k==='f'){a=s.pop();s.push(v==='sin'?Math.sin(a):v==='cos'?Math.cos(a):v==='tan'?Math.tan(a):
    v==='exp'?Math.exp(a):v==='ln'||v==='log'?Math.log(a):v==='sqrt'?Math.sqrt(a):Math.abs(a));}
  else{b=s.pop();a=s.pop();s.push(v==='+'?a+b:v==='-'?a-b:v==='*'?a*b:v==='/'?a/b:Math.pow(a,b));}}
  return s[0];}
function plotPath(c,p){var x0=c.x[0],x1=c.x[1],y0=c.y[0],y1=c.y[1],b=c.box,d='',pen=false,n=c.samples;
  for(var i=0;i<=n;i++){var x=x0+(x1-x0)*i/n,y=evalRpn(c.rpn,x,p);
    if(!isFinite(y)||y<y0-(y1-y0)||y>y1+(y1-y0)){pen=false;continue;}
    var px=b[0]+(x-x0)/(x1-x0)*b[2],py=b[1]+b[3]-(y-y0)/(y1-y0)*b[3];
    d+=(pen?'L':'M')+px.toFixed(1)+' '+py.toFixed(1);pen=true;}
  return d;}
// Each equation's natural width in em, measured once off screen (hidden slides measure as 0).
// CSS then sizes it to its box: 100cqi / --eqw, between EQUATION_MIN_PX and its normal size.
var eqs=document.querySelectorAll('.dg-eq');
if(eqs.length){var probe=document.createElement('div');
  probe.style.cssText='position:absolute;left:-99999px;top:0;visibility:hidden;width:max-content;font-size:100px';
  document.body.appendChild(probe);
  eqs.forEach(function(box){var m=box.querySelector('math');if(!m){return;}
    var c=m.cloneNode(true);c.style.fontSize='100px';probe.appendChild(c);
    var w=c.getBoundingClientRect().width;probe.removeChild(c);
    if(w>0){box.style.setProperty('--eqw',(w/100*1.02).toFixed(3));}});
  probe.remove();}
// A stacked chart with a series hidden: the shown segments close up, on the same axis.
function restack(f){f.querySelectorAll('svg[data-stack]').forEach(function(svg){
  var p=svg.getAttribute('data-stack').split(','),up=p[0]==='up',zero=+p[1],per=+p[2],base={};
  svg.querySelectorAll('g[data-series]').forEach(function(g){if(g.classList.contains('dg-off')){return;}
    g.querySelectorAll('rect[data-v]').forEach(function(r){var i=r.getAttribute('data-i'),v=+r.getAttribute('data-v'),s=base[i]||0;
      base[i]=s+v;
      if(up){r.setAttribute('y',(zero-(s+v)*per).toFixed(1));r.setAttribute('height',Math.max(1,v*per).toFixed(1));}
      else{r.setAttribute('x',(zero+s*per).toFixed(1));r.setAttribute('width',Math.max(1,v*per).toFixed(1));}});});});}
document.querySelectorAll('.diagram').forEach(function(f){
  var tip=f.querySelector('.dg-tip');
  f.addEventListener('pointerover',function(e){var t=e.target.closest&&e.target.closest('[data-tip]');
    if(!t||!tip){return;}tip.textContent=t.getAttribute('data-tip');tip.classList.add('on');
    var r=f.getBoundingClientRect(),q=t.getBoundingClientRect();
    tip.style.left=Math.max(0,Math.min(r.width-tip.offsetWidth,q.left-r.left+q.width/2-tip.offsetWidth/2))+'px';
    tip.style.top=Math.max(0,q.top-r.top-tip.offsetHeight-6)+'px';});
  f.addEventListener('pointerout',function(e){if(tip&&e.target.closest&&e.target.closest('[data-tip]')){tip.classList.remove('on');}});
  f.querySelectorAll('.dg-key').forEach(function(k){k.onclick=function(){
    var on=k.getAttribute('aria-pressed')!=='false';k.setAttribute('aria-pressed',on?'false':'true');
    f.querySelectorAll('[data-series="'+k.dataset.series+'"]').forEach(function(s){s.classList.toggle('dg-off',on);});
    restack(f);};});
  f.querySelectorAll('.dg-btn').forEach(function(b){b.onclick=function(){
    var t=f.querySelector('.'+b.dataset.show);if(t){var on=t.classList.toggle('on');b.setAttribute('aria-expanded',on);
      b.textContent=b.textContent.replace(on?/^Show/:/^Hide/,on?'Hide':'Show');}};});
  var inputs=f.querySelectorAll('.dg-params input');
  if(inputs.length){var update=function(){var p={};inputs.forEach(function(i){p[i.dataset.param]=+i.value;
      var o=i.parentNode.querySelector('output');if(o){o.textContent=i.value;}});
    f.querySelectorAll('[data-plot]').forEach(function(path){path.setAttribute('d',plotPath(JSON.parse(path.getAttribute('data-plot')),p));});};
    inputs.forEach(function(i){i.oninput=update;});}
});
})();
"""


class DiagramError(ValueError):
    """The spec can not be drawn as it is. The figure falls back to its picture."""


# ---------------------------------------------------------------- helpers
def _num(value: float) -> str:
    """A number as short as it can be written: 2, 2.5, 0.125, 1200000 as 1.2M."""
    if value == 0:
        return "0"
    size = abs(value)
    if size >= 1e4:
        # Round amounts are shortened (20K, 1.5M), any other amount is written out (123,456).
        for divisor, suffix in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
            short = float(f"{value / divisor:.3g}")
            if size >= divisor and abs(short * divisor - value) < 1e-6 * size:
                return f"{short:g}{suffix}"
        return f"{value:,.0f}" if value == int(value) else f"{value:,.2f}"
    return f"{value:.4g}" if size >= 1e-3 else f"{value:.2e}"


def _with_unit(value: float, unit: str) -> str:
    """84%, but 0.86 trillion U.S. dollars: a unit that is a word gets a space."""
    return _num(value) + (" " if unit[:1].isalnum() else "") + unit if unit else _num(value)


def tick_texts(ticks: list[float]) -> list[str]:
    """Tick labels in one style per axis: when any is shortened (20K), all thousands are (5K, not 5000)."""
    texts = [_num(t) for t in ticks]
    if any(text.endswith("K") for text in texts) and all(t % 1000 == 0 for t in ticks):
        texts = [_num(t) if abs(t) >= 1e4 or t == 0 else f"{t / 1000:g}K" for t in ticks]
    return texts


def nice_ticks(low: float, high: float, count: int = 5) -> list[float]:
    """Round tick values covering low to high."""
    if high <= low:
        high = low + 1
    raw = (high - low) / max(1, count)
    power = 10 ** math.floor(math.log10(raw))
    step = next(s * power for s in (1, 2, 2.5, 5, 10) if s * power >= raw)
    start = math.floor(low / step) * step
    ticks = []
    value = start
    while (value < high + step * 0.999 or len(ticks) < 2) and len(ticks) < 20:
        ticks.append(round(value, 10))
        value += step
    return ticks         # the last tick is always at or above high, so no data point is drawn off the axis


def text_width(text: str, size: float = FONT) -> float:
    return len(text) * size * CHAR


def wrap(text: str, chars: int) -> list[str]:
    """Words into lines of at most `chars` characters. A longer single word keeps its own line."""
    lines: list[str] = []
    for word in text.split():
        if lines and len(lines[-1]) + 1 + len(word) <= chars:
            lines[-1] += " " + word
        else:
            lines.append(word)
    return lines or [""]


def _svg(width: float, height: float, inner: str, variant: str, label: str, extra: str = "", attrs: str = "") -> str:
    return (f'<svg class="dg-{variant}{extra}"{attrs} viewBox="0 0 {width:.0f} {height:.0f}" style="max-width:{width:.0f}px" '
            f'role="img" aria-label="{escape(label)}" xmlns="http://www.w3.org/2000/svg">{inner}</svg>')


def _swap_rule(figure_id: str, wide_width: float) -> str:
    """Show the narrow drawing where the wide one would make its text too small."""
    need = math.ceil(wide_width * TARGET_FONT_PX / FONT)
    selector = f'[data-figure="{escape(figure_id)}"]'
    return (f"<style>@container (max-width:{need - 1}px){{{selector} .dg-wide{{display:none}}"
            f"{selector} .dg-narrow{{display:block}}}}</style>")


# ---------------------------------------------------------------- charts
def _category_labels(categories: list[str], left: float, slot: float, right_edge: float, baseline: float) -> list[str]:
    """Labels under the slots: every n-th one, with n as small as it can be while no two touch.
    Each is centred under its slot, but never out over the axis numbers or past the right edge.
    The width is an estimate per character, so it is taken a little wide (row 95)."""
    for every in range(1, len(categories) + 1):
        spots = []
        for index in range(0, len(categories), every):
            half = text_width(categories[index]) * LABEL_SAFETY / 2
            cx = min(max(left + slot * (index + 0.5), left + half), right_edge - half)
            spots.append((cx - half, cx + half, cx, categories[index]))
        if all(a[1] + 8 <= b[0] for a, b in zip(spots, spots[1:])):
            break
    return [f'<text class="dg-tick" x="{cx:.1f}" y="{baseline:.1f}" text-anchor="middle">{escape(text)}</text>'
            for _, _, cx, text in spots]


def _value_axis(spec, count: int) -> tuple[list[float], list[str]]:
    """Ticks and their texts for the value axis. A stacked axis reaches the top of the tallest stack."""
    values = [v for series in spec.series for v in series.values if v is not None]
    if spec.kind == "bar_chart" and spec.stacked:
        values = [sum(s.values[i] or 0 for s in spec.series) for i in range(len(spec.categories))]
    ticks = nice_ticks(min(values + [0.0]), max(values + [0.0]), count)
    return ticks, tick_texts(ticks)


def _names_fit_under(spec, width: int, variant: str) -> bool:
    """Whether every category name fits under its own bar, as _chart_svg would draw it."""
    _, labels = _value_axis(spec, 5 if variant == "wide" else 4)
    left = max(text_width(text) for text in labels) + 16
    slot = (width - left - 12) / len(spec.categories)
    return all(text_width(name) * LABEL_SAFETY + 8 <= slot for name in spec.categories)


def _stack_data(stacked: bool, value: float, index: int) -> str:
    """A stacked segment's value and category, so the page can restack when a series is hidden."""
    return f' data-v="{value!r}" data-i="{index}"' if stacked else ""


def _stack_axis(spec, direction: str, zero: float, per: float) -> str:
    """Where value 0 is and drawing units per value, for restacking in the page (SCRIPT). Only for
    stacks with no negative values, which grow one way from 0."""
    values = [v for series in spec.series for v in series.values if v is not None]
    if not spec.stacked or any(v < 0 for v in values):
        return ""
    # Written in full: a chart in billions has about 1.7e-07 units per value, which six decimals made 0.
    return f' data-stack="{direction},{zero!r},{per!r}"'


def _bars_across_svg(spec, width: int, variant: str) -> str:
    """A bar chart with its bars running across: one row per category, its name on the left,
    wrapped onto more lines when it is long, and the value axis along the bottom (row 95)."""
    stacked = spec.stacked
    ticks, labels = _value_axis(spec, 4 if variant == "wide" else 3)
    low, high = ticks[0], ticks[-1]
    line_h = FONT * 1.2
    names_w = width * (0.42 if variant == "wide" else 0.4)
    chars = max(6, int(names_w / (FONT * CHAR * LABEL_SAFETY)))
    names = [wrap(name, chars) for name in spec.categories]
    names_w = min(names_w, max(text_width(line) * LABEL_SAFETY for lines in names for line in lines))
    gap = max(text_width(labels[0]) / 2, 12) + 8           # the first axis number is centred under the start
    left, top = names_w + gap, 8
    right = text_width(labels[-1]) / 2 + 6
    plot_w = width - left - right
    rows = [len(lines) * line_h + 9 for lines in names]
    plot_h = sum(rows)
    x = lambda v: left + (v - low) / (high - low) * plot_w         # noqa: E731
    parts: list[str] = []
    for tick, text in zip(ticks, labels):
        parts.append(f'<line class="dg-grid" x1="{x(tick):.1f}" x2="{x(tick):.1f}" y1="{top:.1f}" y2="{top + plot_h:.1f}"/>'
                     f'<text class="dg-tick" x="{x(tick):.1f}" y="{top + plot_h + FONT * 1.35:.1f}" text-anchor="middle">{text}</text>')
    starts = [top + sum(rows[:i]) for i in range(len(rows))]
    for lines, start, row in zip(names, starts, rows):
        first = start + row / 2 - (len(lines) - 1) * line_h / 2 + FONT * 0.35
        parts += [f'<text class="dg-tick" x="{names_w:.1f}" y="{first + i * line_h:.1f}" text-anchor="end">{escape(line)}</text>'
                  for i, line in enumerate(lines)]
    thick = min(min(rows) - 6, 30.0)
    bar = thick if stacked else thick / len(spec.series)
    base = [0.0] * len(spec.categories)
    for s_index, series in enumerate(spec.series):
        bars = []
        for index, value in enumerate(series.values):
            if value is None:
                continue
            y0 = starts[index] + (rows[index] - thick) / 2 + (0 if stacked else bar * s_index)
            begin = base[index] if stacked else 0.0
            if stacked:
                base[index] += value
            x0, x1 = sorted((x(begin), x(begin + value)))
            tip = f"{series.name + ': ' if series.name else ''}{spec.categories[index]}: {_with_unit(value, spec.unit)}"
            bars.append(f'<rect class="dg-bar" x="{x0:.1f}" y="{y0 + 1:.1f}" width="{max(1.0, x1 - x0):.1f}" '
                        f'height="{max(1.0, bar - 2):.1f}" data-tip="{escape(tip)}"{_stack_data(stacked, value, index)}/>')
        parts.append(f'<g class="dg-c{s_index % SERIES_CLASSES}" data-series="{s_index}">{"".join(bars)}</g>')
    zero = x(0 if low <= 0 <= high else low)
    parts.append(f'<line class="dg-base" x1="{zero:.1f}" x2="{zero:.1f}" y1="{top:.1f}" y2="{top + plot_h:.1f}"/>')
    height = top + plot_h + FONT * 1.9
    return _svg(width, height, "".join(parts), variant, spec.title or spec.y_label or "Chart", " dg-across",
                _stack_axis(spec, "right", x(0), plot_w / (high - low)))


def _chart_svg(spec, width: int, height: int, variant: str) -> str:
    if (spec.kind == "bar_chart" and len(spec.categories) <= MAX_ACROSS_ROWS
            and not _names_fit_under(spec, width, variant)):
        return _bars_across_svg(spec, width, variant)
    stacked = spec.kind == "bar_chart" and spec.stacked
    ticks, labels = _value_axis(spec, 5 if variant == "wide" else 4)
    low, high = ticks[0], ticks[-1]
    label_width = max(text_width(text) for text in labels) + 12
    left, top, right, bottom = label_width + 4, 12, 12, FONT * 2.2
    plot_w, plot_h = width - left - right, height - top - bottom
    y = lambda v: top + plot_h - (v - low) / (high - low) * plot_h       # noqa: E731
    parts: list[str] = []
    for tick, text in zip(ticks, labels):
        parts.append(f'<line class="dg-grid" x1="{left:.1f}" x2="{left + plot_w:.1f}" y1="{y(tick):.1f}" y2="{y(tick):.1f}"/>'
                     f'<text class="dg-tick" x="{left - 8:.1f}" y="{y(tick) + FONT * 0.35:.1f}" text-anchor="end">{text}</text>')
    count = len(spec.categories)
    slot = plot_w / count
    parts += _category_labels(spec.categories, left, slot, width - right, top + plot_h + FONT * 1.35)
    if spec.kind == "bar_chart":
        group = slot * 0.78
        bar = group if stacked else group / len(spec.series)
        base = [0.0] * len(spec.categories)          # where the next segment of each stack starts
        for s_index, series in enumerate(spec.series):
            bars = []
            for index, value in enumerate(series.values):
                if value is None:
                    continue
                x = left + slot * index + (slot - group) / 2 + (0 if stacked else bar * s_index)
                start = base[index] if stacked else 0.0
                if stacked:
                    base[index] += value
                y0, y1 = sorted((y(start), y(start + value)))
                tip = f"{series.name + ': ' if series.name else ''}{spec.categories[index]}: {_with_unit(value, spec.unit)}"
                bars.append(f'<rect class="dg-bar" x="{x + 1:.1f}" y="{y0:.1f}" width="{max(1.0, bar - 2):.1f}" '
                            f'height="{max(1.0, y1 - y0):.1f}" data-tip="{escape(tip)}"{_stack_data(stacked, value, index)}/>')
            parts.append(f'<g class="dg-c{s_index % SERIES_CLASSES}" data-series="{s_index}">{"".join(bars)}</g>')
    else:
        for s_index, series in enumerate(spec.series):
            segments: list[list[tuple[float, float]]] = [[]]
            dots = []
            for index, value in enumerate(series.values):
                if value is None:
                    segments.append([])
                    continue
                point = (left + slot * (index + 0.5), y(value))
                segments[-1].append(point)
                tip = f"{series.name + ': ' if series.name else ''}{spec.categories[index]}: {_with_unit(value, spec.unit)}"
                dots.append(f'<circle class="dg-dot" cx="{point[0]:.1f}" cy="{point[1]:.1f}" r="5" data-tip="{escape(tip)}"/>')
            lines = "".join('<polyline class="dg-line" points="' + " ".join(f"{px:.1f},{py:.1f}" for px, py in seg) + '"/>'
                            for seg in segments if len(seg) > 1)
            parts.append(f'<g class="dg-c{s_index % SERIES_CLASSES}" data-series="{s_index}">{lines}{"".join(dots)}</g>')
    parts.append(f'<line class="dg-base" x1="{left:.1f}" x2="{left + plot_w:.1f}" y1="{y(0 if low <= 0 <= high else low):.1f}" '
                 f'y2="{y(0 if low <= 0 <= high else low):.1f}"/>')
    return _svg(width, height, "".join(parts), variant, spec.title or spec.y_label or "Chart", "",
                _stack_axis(spec, "up", y(0), plot_h / (high - low)) if spec.kind == "bar_chart" else "")


def _chart(spec, figure_id: str) -> str:
    keys = ""
    if len(spec.series) > 1:
        keys = '<div class="dg-keys">' + "".join(
            f'<button type="button" class="dg-key dg-c{i % SERIES_CLASSES}" data-series="{i}" aria-pressed="true">'
            f'<span class="sw"></span>{escape(series.name or f"Series {i + 1}")}</button>'
            for i, series in enumerate(spec.series)) + "</div>"
    head = (f'<div class="dg-title">{escape(spec.title)}</div>' if spec.title else "") + keys
    if spec.y_label:
        # The unit goes after the axis name, unless the name already says it.
        unit = f" ({spec.unit})" if spec.unit and spec.unit.lower() not in spec.y_label.lower() else ""
        head += f'<div class="dg-axis-y">{escape(spec.y_label + unit)}</div>'
    foot = f'<div class="dg-axis-x">{escape(spec.x_label)}</div>' if spec.x_label else ""
    wide = _chart_svg(spec, *WIDE["chart"], "wide")
    narrow = _chart_svg(spec, *NARROW["chart"], "narrow")
    header = "<tr><th>" + escape(spec.x_label or "") + "</th>" + "".join(
        f"<th>{escape(s.name or spec.y_label or '')}</th>" for s in spec.series) + "</tr>"
    rows = "".join("<tr><td>" + escape(category) + "</td>" + "".join(
        f"<td>{'' if s.values[i] is None else _num(s.values[i])}</td>" for s in spec.series) + "</tr>"
        for i, category in enumerate(spec.categories))
    table = f'<table class="dg-data"><thead>{header}</thead><tbody>{rows}</tbody></table>'
    return (_swap_rule(figure_id, WIDE["chart"][0]) + head + wide + narrow + foot
            + '<div class="dg-tip" aria-hidden="true"></div>', table)


# ---------------------------------------------------------------- equations
MATHML_TAGS = {"math", "mrow", "mi", "mn", "mo", "mfrac", "msup", "msub", "msubsup", "msqrt", "mroot",
               "mover", "munder", "munderover", "mtext", "mspace", "mtable", "mtr", "mtd", "mfenced",
               "mstyle", "mpadded", "mphantom", "menclose", "semantics", "annotation"}
MATHML_ATTRIBUTES = {"xmlns", "display", "mathvariant", "stretchy", "fence", "separator", "lspace", "rspace",
                     "columnalign", "rowspacing", "columnspacing", "accent", "accentunder", "linethickness",
                     "minsize", "maxsize", "movablelimits", "symmetric", "form", "width", "height", "depth",
                     "open", "close", "separators", "notation", "displaystyle", "scriptlevel", "columnlines",
                     "rowlines", "frame", "equalrows", "equalcolumns", "align", "encoding", "largeop"}
# LaTeX that brings its own colors, links or styling. The theme decides colors, so these are refused.
FORBIDDEN_LATEX = re.compile(r"\\(color|textcolor|colorbox|fcolorbox|pagecolor|href|url|style|class|html|"
                             r"includegraphics|cssId|require|def|newcommand|input|include)\b")
_TAG = re.compile(r"<\s*/?\s*([a-zA-Z][\w:-]*)([^>]*)>")
_ATTRIBUTE = re.compile(r'([a-zA-Z][\w:-]*)\s*=\s*"([^"]*)"')
# Commands whose argument is copied into the MathML as it is, with no escaping.
_TEXT_COMMAND = re.compile(r"\\(?:text\w*|mbox|hbox|operatorname\*?)\s*\{")


def _text_arguments(latex: str) -> list[str]:
    """The arguments of the text commands, braces matched."""
    found = []
    for match in _TEXT_COMMAND.finditer(latex):
        depth, start = 1, match.end()
        for position in range(start, len(latex)):
            if latex[position] == "{" and latex[position - 1] != "\\":
                depth += 1
            elif latex[position] == "}" and latex[position - 1] != "\\":
                depth -= 1
                if depth == 0:
                    found.append(latex[start:position])
                    break
        else:
            found.append(latex[start:])
    return found


def latex_to_mathml(latex: str) -> str:
    """MathML for one equation, or DiagramError. Only plain MathML with no colors or links is kept.

    In math the converter writes ' < > as entities (a prime, less than, greater than), so they are
    allowed. Inside \\text{} it copies text as it is, so < and > there are refused (an apostrophe
    in text is harmless, it never reaches an attribute).
    A prime was refused before, so every g'(z) fell back to its picture (run c857eb6220db)."""
    has_math_env = bool(re.search(r"\\begin\{(?:cases|aligned|matrix|pmatrix|bmatrix|vmatrix)\}", latex))
    if (FORBIDDEN_LATEX.search(latex) or '"' in latex or ("&" in latex and not has_math_env)
            or any(c in argument for argument in _text_arguments(latex) for c in "<>&")):
        raise DiagramError("the equation uses commands that are not allowed (colors, links or markup)")
    latex = latex.replace("<", r" \lt ").replace(">", r" \gt ")
    depth = 0
    for brace in re.findall(r"(?<!\\)[{}]", latex):     # the converter quietly accepts a missing brace
        depth += 1 if brace == "{" else -1
        if depth < 0:
            break
    if depth != 0:
        raise DiagramError("the LaTeX has unbalanced braces")
    try:
        from latex2mathml.converter import convert
        markup = convert(latex, display="block")
    except Exception as error:  # noqa: BLE001 - any parse error means the LaTeX can not be drawn
        raise DiagramError(f"the LaTeX could not be read ({type(error).__name__})") from error
    for tag, attributes in _TAG.findall(markup):
        if tag.lower() not in MATHML_TAGS:
            raise DiagramError(f"the equation produced the tag <{tag}>, which is not allowed")
        for name, value in _ATTRIBUTE.findall(attributes):
            if name.lower() not in MATHML_ATTRIBUTES or "javascript" in value.lower() or "(" in value:
                raise DiagramError(f"the equation produced the attribute {name}, which is not allowed")
    # TeX puts a thin space after \log, \sin and the like unless a bracket follows. The browser
    # does not, so "\log h" came out as "logh".
    return _limits_above_and_below(_FUNCTION_NAME.sub(r'\1<mspace width="0.1667em"></mspace>', markup))


_SCRIPTS = {"msubsup": "munderover", "msub": "munder", "msup": "mover"}
_BIG_OPERATOR = re.compile(r"<(msubsup|msub|msup)><mo>&#x(?:02211|0220F|02210|022C3|022C2);</mo>")


def _limits_above_and_below(markup: str) -> str:
    """A sum or product in a displayed equation has its limits above and below it. Inside
    \\left[ ... \\right] the converter puts them beside it instead, so those are moved."""
    while match := _BIG_OPERATOR.search(markup):
        tag = match.group(1)
        depth, position = 0, match.start()
        for found in re.finditer(rf"<(/?){tag}>", markup[match.start():]):
            depth += -1 if found.group(1) else 1
            if depth == 0:
                position = match.start() + found.start()
                break
        new = _SCRIPTS[tag]
        markup = (markup[:match.start()] + f"<{new}>" + markup[match.start() + len(tag) + 2:position]
                  + f"</{new}>" + markup[position + len(tag) + 3:])
    return markup


_FUNCTION_NAME = re.compile(r"(<mi>(?:log|ln|lg|exp|sin|cos|tan|cot|sec|csc|sinh|cosh|tanh|arcsin|arccos|arctan|"
                            r"max|min|sup|inf|lim|det|dim|ker|arg|deg|gcd|Pr)</mi>)"
                            r"(?!<mo[^>]*>(?:\(|\[|&#x00028;|&#x0005B;|\|))")


def _equation(spec, figure_id: str) -> tuple[str, str]:
    title = f'<div class="dg-title">{escape(spec.title)}</div>' if spec.title else ""
    # data-scroll: on a screen too narrow even at the smallest size, the equation scrolls inside
    # its own box instead of running into the page (the layout check notes it, it does not fail).
    # One box for all lines, so the buttons can sit beside them (a row of buttons under each
    # equation made a slide of four equations 28% too tall, run 996411ca6fc3).
    return ('<div class="dg-eqs">' + title
            + "".join(f'<div class="dg-eq" data-scroll="x">{latex_to_mathml(latex)}</div>'
                      for latex in spec.equations) + "</div>"), ""


# ---------------------------------------------------------------- flows
def _ranks(spec) -> tuple[dict[str, int], set[tuple[str, str]]]:
    """Rank of each node by longest path, and the back edges that close a loop (drawn as dashed curves)."""
    ids = [node.id for node in spec.nodes]
    out: dict[str, list[str]] = {node_id: [] for node_id in ids}
    for edge in spec.edges:
        out[edge.source].append(edge.target)
    back: set[tuple[str, str]] = set()
    state: dict[str, int] = {}

    def visit(node_id: str) -> None:
        state[node_id] = 1
        for target in out[node_id]:
            if state.get(target) == 1 or target == node_id:
                back.add((node_id, target))
            elif target not in state:
                visit(target)
        state[node_id] = 2

    for node_id in ids:
        if node_id not in state:
            visit(node_id)
    rank = {node_id: 0 for node_id in ids}
    for _ in ids:                                   # longest path over the forward edges
        for edge in spec.edges:
            if (edge.source, edge.target) not in back and rank[edge.target] < rank[edge.source] + 1:
                rank[edge.target] = rank[edge.source] + 1
    return rank, back


def _groups(spec) -> list[tuple[str, list[str]]] | None:
    """[(main box, its items)] when the flow is groups: two or more main boxes, each item joined to
    exactly one of them and to nothing else, with no arrow labels. None for any other flow."""
    targets = [edge.target for edge in spec.edges]
    sources = {edge.source for edge in spec.edges}
    roots = [node.id for node in spec.nodes if node.id not in targets]
    if (len(roots) < 2 or not spec.edges or any(edge.label for edge in spec.edges)
            or len(set(targets)) != len(targets) or sources & set(targets) or not sources <= set(roots)):
        return None
    return [(root, [edge.target for edge in spec.edges if edge.source == root]) for root in roots]


def groups_layout(groups: list[tuple[str, list[str]]], spec, max_width: float) -> dict:
    """Groups as columns (ch01 slide 54, run 5db815cef571): each main box heads a column, its items
    are stacked under it, and one line runs down the side of the column with a short arrow into
    each item. Columns that do not fit across `max_width` wrap onto a new row of columns. In one
    wrapped row of items instead, the arrows to them crossed all over the drawing."""
    line_h, gap, indent, margin, spine = FONT * 1.25, 16.0, 40.0, 16.0, 14.0
    labels = {node.id: node.label for node in spec.nodes}

    def size(node_id: str, room: float) -> tuple[float, float, list[str]]:
        lines = wrap(labels[node_id], 16)
        return (min(max(84.0, max(text_width(line) for line in lines) + 26), room),
                len(lines) * line_h + 18, lines)

    room = max_width - 2 * margin
    columns = []
    for root, items in groups:
        head = size(root, room)
        sizes = [size(item, room - indent) for item in items]
        width = max([head[0]] + [indent + s[0] for s in sizes])
        height = head[1] + sum(gap + s[1] for s in sizes)
        columns.append((root, items, head, sizes, width, height))
    boxes: dict[str, tuple] = {}
    edges: list = []
    x, y, band, right = margin, margin, 0.0, 0.0
    for root, items, head, sizes, width, height in columns:
        if x > margin and x + width > max_width - margin:        # the next row of columns
            x, y, band = margin, y + band + 3 * gap, 0.0
        boxes[root] = (x, y, head[0], head[1], head[2])
        top = y + head[1] + gap
        for item, (w, h, lines) in zip(items, sizes):
            boxes[item] = (x + indent, top, w, h, lines)
            edges.append(([(x + spine, y + head[1]), (x + spine, top + h / 2), (x + indent, top + h / 2)],
                          "", False, root, item))
            top += h + gap
        right = max(right, x + width)
        band = max(band, height)
        x += width + 3 * gap
    return {"width": right + margin, "height": y + band + margin, "boxes": boxes, "edges": edges,
            "labels": [None] * len(edges)}


def panels_layout(spec, max_width: float) -> dict:
    """Boxes inside bigger labelled boxes (ch01 slides 41 and 64): each box another one sits "in" is a
    panel with its label on top and its boxes inside, in rows that wrap to fit. A panel may hold
    panels. The top level wraps the same way, so on a phone the panels stack."""
    line_h, gap, pad, margin = FONT * 1.25, 16.0, 14.0, 16.0
    chars = 16 if max_width < 500 else 20
    nodes = {node.id: node for node in spec.nodes}
    members: dict[str, list[str]] = {}
    for node in spec.nodes:
        if node.inside:
            members.setdefault(node.inside, []).append(node.id)

    def place(node_id: str, room: float) -> tuple[float, float, list[tuple]]:
        """(width, height, shapes) with shapes as (kind, id, x, y, w, h, lines) from the top left."""
        lines = wrap(nodes[node_id].label, chars)
        label_w = max(text_width(line) for line in lines) + 26
        if node_id not in members:
            w, h = min(max(84.0, label_w), room), len(lines) * line_h + 18
            return w, h, [("box", node_id, 0.0, 0.0, w, h, lines)]
        head = len(lines) * line_h + 12
        inner_w, inner_h, inner = arrange(members[node_id], room - 2 * pad)
        w = min(max(inner_w + 2 * pad, label_w), room)
        h = head + inner_h + pad
        left = (w - inner_w) / 2
        return w, h, [("panel", node_id, 0.0, 0.0, w, h, lines)] + [
            (kind, item, x + left, y + head, bw, bh, ls) for kind, item, x, y, bw, bh, ls in inner]

    def arrange(ids: list[str], room: float) -> tuple[float, float, list[tuple]]:
        placed = [place(item, room) for item in ids]
        rows: list[list] = [[]]
        used = 0.0
        for shape in placed:
            if rows[-1] and used + gap + shape[0] > room:
                rows.append([])
                used = 0.0
            used += (gap if rows[-1] else 0) + shape[0]
            rows[-1].append(shape)
        width = max(sum(s[0] for s in row) + gap * (len(row) - 1) for row in rows)
        shapes: list[tuple] = []
        y = 0.0
        for row in rows:
            x = (width - (sum(s[0] for s in row) + gap * (len(row) - 1))) / 2
            for w, h, parts in row:
                shapes += [(kind, item, x + px, y + py, bw, bh, ls) for kind, item, px, py, bw, bh, ls in parts]
                x += w + gap
            y += max(s[1] for s in row) + gap
        return width, y - gap, shapes

    width, height, shapes = arrange([node.id for node in spec.nodes if not node.inside], max_width - 2 * margin)
    boxes = {item: (x + margin, y + margin, w, h, lines) for kind, item, x, y, w, h, lines in shapes if kind == "box"}
    panels = {item: (x + margin, y + margin, w, h, lines) for kind, item, x, y, w, h, lines in shapes if kind == "panel"}
    return {"width": width + 2 * margin, "height": height + 2 * margin, "boxes": boxes, "edges": [], "labels": [],
            "panels": panels}


LONG_LABEL_CHARS = 40     # the widest a label of a downward flow wraps, in characters


def flow_layout(spec, max_width: float, down: bool) -> dict:
    """Boxes, arrow routes and label spots for a flow. Positions come only from these rules.

    Each rank (longest path from a start) is a row when the flow runs down, or a column when it
    runs right. A row too wide for `max_width` wraps onto more rows. Arrows only travel through
    the empty space between rows and through the gaps between boxes in a row, and a loop back
    goes round the outside, so no arrow can cross a box. flow_problems() checks that anyway.

    Returns {"width", "height", "boxes": {id: (x, y, w, h, lines)},
    "edges": [(points, label, back, source, target)], "labels": [(x, y, w, h) or None]}.
    """
    inside = {node.id: node.inside for node in spec.nodes}
    if any(inside.values()) and all(inside.get(edge.target) == edge.source for edge in spec.edges):
        return panels_layout(spec, max_width)       # an arrow into a box's own panel says nothing more
    groups = _groups(spec)
    if groups:
        return groups_layout(groups, spec, max_width)
    chars = 16 if max_width < 500 else 20
    line_h = FONT * 1.25
    gap_across, gap_along, margin = 26.0, 56.0, 16.0
    label_size = {id(edge): (text_width(edge.label) + 10, FONT * 1.35) for edge in spec.edges if edge.label}
    if not down and label_size:
        # Across a column gap a label lies flat, so the gap is made wide enough for the longest one.
        gap_along = max(gap_along, max(w for w, _ in label_size.values()) + 16)
    # Work in (across, along) units: along is the direction of the flow.
    size: dict[str, tuple[float, float, list[str]]] = {}
    for node in spec.nodes:
        # In a flow that runs down a long label wraps wider, about three lines: wrapped at 20 characters,
        # "Visualize the Data Plot the time series data to identify patterns." made a narrow box five lines
        # tall, and four of them ran off the screen (run 4ef6f323b279 screen 118, row 305).
        fits = int((max_width - 2 * margin - 26) / (FONT * CHAR))      # what a box as wide as the flow holds
        across = min(LONG_LABEL_CHARS, fits, max(chars, round(len(node.label) / 3))) if down else chars
        lines = wrap(node.label, across)
        w = min(max(84.0, max(text_width(line) for line in lines) + 26), max_width - 2 * margin)
        h = len(lines) * line_h + 18
        size[node.id] = (w, h, lines) if down else (h, w, lines)
    rank, back = _ranks(spec)
    chain: dict[int, list[str]] = {}
    for node in spec.nodes:
        chain.setdefault(rank[node.id], []).append(node.id)
    # Two sweeps of the barycenter rule, to cut crossings.
    order = {node.id: i for i, node in enumerate(spec.nodes)}
    parents: dict[str, list[str]] = {node.id: [] for node in spec.nodes}
    for edge in spec.edges:
        if (edge.source, edge.target) not in back:
            parents[edge.target].append(edge.source)
    for _ in range(2):
        for r in sorted(chain):
            chain[r].sort(key=lambda item: sum(order[p] for p in parents[item]) / len(parents[item])
                          if parents[item] else order[item])
            for i, item in enumerate(chain[r]):
                order[item] = r * 1000 + i
    limit = max_width - 2 * margin if down else 1e9
    rows: list[list[str]] = []
    for r in sorted(chain):
        current: list[str] = []
        used = 0.0
        for item in chain[r]:
            if current and used + gap_across + size[item][0] > limit:
                rows.append(current)
                current, used = [], 0.0
            used += (gap_across if current else 0) + size[item][0]
            current.append(item)
        rows.append(current)
    widths = [sum(size[i][0] for i in row) + gap_across * (len(row) - 1) for row in rows]
    total_a = max(widths) + 2 * margin
    place: dict[str, tuple[float, float, float, float]] = {}       # (across, along, extent across, extent along)
    bands: list[tuple[float, float, list[tuple[float, float]]]] = []   # (start, end, box spans across)
    along = margin
    for row, row_w in zip(rows, widths):
        a = (total_a - row_w) / 2
        depth = max(size[i][1] for i in row)
        spans = []
        for item in row:
            w, h, _ = size[item]
            place[item] = (a, along, w, h)      # aligned to the start of its band
            spans.append((a, a + w))
            a += w + gap_across
        bands.append((along, along + depth, spans))
        along += depth + gap_along
    total_l = along - gap_along + margin
    band_of = {item: index for index, row in enumerate(rows) for item in row}

    def gap_near(spans: list[tuple[float, float]], target: float) -> float:
        """The middle of the free corridor in a band nearest to `target`."""
        free = [spans[0][0] - gap_across / 2] + [(a[1] + b[0]) / 2 for a, b in zip(spans, spans[1:])]             + [spans[-1][1] + gap_across / 2]
        return min(free, key=lambda value: abs(value - target))

    corridor = total_a - margin / 2          # loops back run down the far side, outside every box
    loop_label = max((label_size[id(edge)][0 if down else 1] for edge in spec.edges
                      if id(edge) in label_size and ((edge.source, edge.target) in back
                                                     or band_of[edge.target] <= band_of[edge.source])), default=0)
    if loop_label:
        total_a = corridor + 6 + loop_label + margin / 2       # room for loop labels beside the corridor
    routes: list[tuple[list[tuple[float, float]], str, bool, str, str]] = []
    for edge in spec.edges:
        sa, sl, sw, sh = place[edge.source]
        ta, tl, tw, th = place[edge.target]
        s_band, t_band = band_of[edge.source], band_of[edge.target]
        out = bands[s_band][1] + gap_along / 2           # the free space just after the source's band
        if (edge.source, edge.target) in back or t_band <= s_band:
            above = bands[t_band][0] - gap_along / 2 if t_band > 0 else bands[t_band][0] - margin / 2
            points = [(sa + sw / 2, sl + sh), (sa + sw / 2, out), (corridor, out), (corridor, above),
                      (ta + tw / 2, above), (ta + tw / 2, tl)]
            routes.append((points, edge.label, True, edge.source, edge.target))
            total_l = max(total_l, out + margin / 2)
            continue
        points = [(sa + sw / 2, sl + sh)]
        if sl + sh < bands[s_band][1]:
            points.append((sa + sw / 2, bands[s_band][1]))     # out of its own band before turning
        for start, end, spans in bands[s_band + 1:t_band]:
            # Straight through a gap in each band in between.
            line = points[-1][0] + (ta + tw / 2 - points[-1][0]) * 0.5
            gap = gap_near(spans, line)
            points += [(gap, start - gap_along / 4), (gap, end + gap_along / 4)]
        points.append((ta + tw / 2, tl))
        routes.append((points, edge.label, False, edge.source, edge.target))
    labels = []
    for points, label, is_back, *_ in routes:
        if not label:
            labels.append(None)
            continue
        w, h = text_width(label) + 10, FONT * 1.35
        if is_back:
            # Beside the corridor, on the outside, where there are no boxes.
            p, q = points[2], points[3]
            labels.append((corridor + 6 + (w if down else h) / 2, (p[1] + q[1]) / 2, w, h))
            continue
        # On the longest stretch of the arrow that runs along the flow.
        p, q = max(zip(points, points[1:]), key=lambda pair: abs(pair[1][1] - pair[0][1]))
        labels.append(((p[0] + q[0]) / 2, (p[1] + q[1]) / 2, w, h))

    def to_xy(a: float, l: float) -> tuple[float, float]:
        return (a, l) if down else (l, a)

    boxes = {}
    for node in spec.nodes:
        a, l, ea, el = place[node.id]
        x, y = to_xy(a, l)
        boxes[node.id] = (x, y, ea, el, size[node.id][2]) if down else (x, y, el, ea, size[node.id][2])
    edges = [([to_xy(a, l) for a, l in points], label, is_back, source, target)
             for points, label, is_back, source, target in routes]
    spots = []
    for spot in labels:
        if spot is None:
            spots.append(None)
        else:
            cx, cy = to_xy(spot[0], spot[1])
            spots.append((cx - spot[2] / 2, cy - spot[3] / 2, spot[2], spot[3]))
    width, height = to_xy(total_a, total_l)
    return {"width": width, "height": height, "boxes": boxes, "edges": edges, "labels": spots}


def _hits(a: tuple[float, float, float, float], b: tuple[float, float, float, float], pad: float = 0) -> bool:
    return (a[0] < b[0] + b[2] + pad and b[0] < a[0] + a[2] + pad
            and a[1] < b[1] + b[3] + pad and b[1] < a[1] + a[3] + pad)


def _crosses(p: tuple[float, float], q: tuple[float, float], box: tuple[float, float, float, float]) -> bool:
    """Whether the segment p to q passes through the inside of a box (its edge may be touched)."""
    x, y, w, h = box[0] + 2, box[1] + 2, box[2] - 4, box[3] - 4
    steps = max(2, int(math.dist(p, q) / 4))
    return any(x < p[0] + (q[0] - p[0]) * t / steps < x + w and y < p[1] + (q[1] - p[1]) * t / steps < y + h
               for t in range(steps + 1))


def flow_problems(layout: dict) -> list[str]:
    """Overlaps in a flow layout: box on box, label on box or label, edge through a box it does not join."""
    issues: list[str] = []
    boxes = {item: box[:4] for item, box in layout["boxes"].items()}
    names = list(boxes)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            if _hits(boxes[a], boxes[b]):
                issues.append(f"boxes {a} and {b} overlap")
    labels = [label for label in layout["labels"] if label]
    for i, label in enumerate(labels):
        for name, box in boxes.items():
            if _hits(label, box):
                issues.append(f"an edge label overlaps box {name}")
        for other in labels[i + 1:]:
            if _hits(label, other):
                issues.append("two edge labels overlap")
    for points, _, back, source, target in layout["edges"]:
        if back:
            continue
        for name, box in boxes.items():
            if name not in (source, target) and any(_crosses(p, q, box) for p, q in zip(points, points[1:])):
                issues.append(f"the arrow from {source} to {target} runs through box {name}")
    return issues


def _flow_svg(spec, max_width: float, down: bool, variant: str, figure_id: str) -> tuple[str, float, list[str]]:
    layout = flow_layout(spec, max_width, down)
    issues = flow_problems(layout)
    marker = f"dg-arrow-{re.sub(r'[^a-zA-Z0-9]', '', figure_id)}-{variant}"
    parts = [f'<defs><marker id="{marker}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" '
             f'orient="auto-start-reverse"><path class="dg-arrow" d="M0 0L10 5L0 10z"/></marker></defs>']
    for points, _, back, _, _ in layout["edges"]:
        d = "M" + " L".join(f"{x:.1f} {y:.1f}" for x, y in points)
        parts.append(f'<path class="dg-edge{" dg-back" if back else ""}" d="{d}" marker-end="url(#{marker})"/>')
    for (points, label, *_), spot in zip(layout["edges"], layout["labels"]):
        if label and spot:
            x, y, w, h = spot
            parts.append(f'<rect class="dg-lbg" x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="4"/>'
                         f'<text class="dg-elabel" x="{x + w / 2:.1f}" y="{y + h / 2 + FONT * 0.35:.1f}" text-anchor="middle">'
                         f'{escape(label)}</text>')
    for x, y, w, h, lines in (layout.get("panels") or {}).values():
        parts.append(f'<rect class="dg-panel" x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="14"/>')
        parts += [f'<text class="dg-node dg-head" x="{x + w / 2:.1f}" y="{y + 6 + FONT * (1 + i * 1.25):.1f}" '
                  f'text-anchor="middle">{escape(line)}</text>' for i, line in enumerate(lines)]
    for x, y, w, h, lines in layout["boxes"].values():
        parts.append(f'<rect class="dg-box" x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="10"/>')
        first = y + h / 2 - (len(lines) - 1) * FONT * 1.25 / 2 + FONT * 0.35
        for i, line in enumerate(lines):
            parts.append(f'<text class="dg-node" x="{x + w / 2:.1f}" y="{first + i * FONT * 1.25:.1f}" '
                         f'text-anchor="middle">{escape(line)}</text>')
    svg = _svg(layout["width"], layout["height"], "".join(parts), variant, spec.title or "Diagram")
    return svg, layout["width"], [f"{variant}: {issue}" for issue in issues]


def _flow(spec, figure_id: str) -> tuple[str, str]:
    wide, wide_width, issues = _flow_svg(spec, WIDE["flow"], spec.direction == "down", "wide", figure_id)
    narrow, _, more = _flow_svg(spec, NARROW["flow"], True, "narrow", figure_id)
    if issues + more:
        raise DiagramError("the diagram could not be laid out without overlaps (" + "; ".join((issues + more)[:3]) + ")")
    title = f'<div class="dg-title">{escape(spec.title)}</div>' if spec.title else ""
    return _swap_rule(figure_id, wide_width) + title + wide + narrow, ""


# ---------------------------------------------------------------- function plots
FUNCTIONS = {"sin", "cos", "tan", "exp", "log", "ln", "sqrt", "abs"}
CONSTANTS = {"pi": math.pi, "e": math.e}
_EXPRESSION_TOKEN = re.compile(r"\s*(?:(\d+(?:\.\d*)?|\.\d+)|([a-zA-Z]+)|(\*\*|[-+*/^()]))")
PRECEDENCE = {"+": 1, "-": 1, "*": 2, "/": 2, "u": 3, "^": 4}


def to_rpn(expression: str, parameters: set[str]) -> list[list]:
    """The expression as a postfix list such as [["v","x"],["n",2],["o","^"]], or DiagramError.

    Only numbers, x, the parameters, pi, e, + - * / ^, brackets and the functions in FUNCTIONS
    are allowed. "2x" and "a sin(x)" mean multiplication. The browser runs the same list (SCRIPT),
    never the expression itself.
    """
    raw: list[tuple[str, object]] = []
    position = 0
    text = expression.strip()
    while position < len(text):
        match = _EXPRESSION_TOKEN.match(text, position)
        if not match or match.end() == position:
            raise DiagramError(f"the expression has a character that is not allowed: {text[position]!r}")
        number, name, operator = match.groups()
        position = match.end()
        if number:
            raw.append(("n", float(number)))
        elif name:
            # A run of letters like "ax" is a product of single letter names, unless it is a function.
            word = name.lower() if name.lower() in FUNCTIONS | set(CONSTANTS) else name
            if word in FUNCTIONS:
                raw.append(("f", word))
            elif word in CONSTANTS:
                raw.append(("n", CONSTANTS[word]))
            else:
                for letter in word:
                    if letter != "x" and letter not in parameters:
                        raise DiagramError(f"the expression uses '{letter}', which is not x or a parameter")
                    raw.append(("v", letter))
        else:
            raw.append(("o", "^" if operator == "**" else operator))
    # Implicit multiplication between a value and what follows it.
    tokens: list[tuple[str, object]] = []
    for token in raw:
        if tokens:
            last = tokens[-1]
            ends_value = last[0] in ("n", "v") or last == ("o", ")")
            starts_value = token[0] in ("n", "v", "f") or token == ("o", "(")
            if ends_value and starts_value:
                tokens.append(("o", "*"))
        tokens.append(token)
    for token, following in zip(tokens, tokens[1:] + [("", "")]):
        if token[0] == "f" and following != ("o", "("):
            raise DiagramError(f"write {token[1]}(...) with brackets")
    output: list[list] = []
    stack: list[tuple[str, object]] = []
    expect_value = True
    for kind, value in tokens:
        if kind in ("n", "v"):
            output.append([kind, value])
            expect_value = False
        elif kind == "f":
            stack.append((kind, value))
        elif value == "(":
            stack.append((kind, value))
            expect_value = True
        elif value == ")":
            while stack and stack[-1] != ("o", "("):
                output.append(list(_op(stack.pop())))
            if not stack:
                raise DiagramError("the expression has an unmatched bracket")
            stack.pop()
            if stack and stack[-1][0] == "f":
                output.append(["f", stack.pop()[1]])
            expect_value = False
        else:
            operator = "u" if expect_value and value in "+-" else value
            if operator == "u" and value == "+":
                continue
            if expect_value and operator != "u":
                raise DiagramError(f"the expression has '{value}' where a value is expected")
            # A sign in front of a value waits for it, so it never takes an operator off the stack.
            while operator != "u" and stack and stack[-1][0] in ("o", "u") and stack[-1][1] != "(":
                top = "u" if stack[-1][0] == "u" else stack[-1][1]
                if PRECEDENCE[top] > PRECEDENCE[operator] or (PRECEDENCE[top] == PRECEDENCE[operator] and operator != "^" and operator != "u"):
                    output.append(list(_op(stack.pop())))
                else:
                    break
            stack.append(("u", "-") if operator == "u" else ("o", operator))
            expect_value = True
    while stack:
        top = stack.pop()
        if top == ("o", "("):
            raise DiagramError("the expression has an unmatched bracket")
        output.append(list(_op(top)))
    depth = 0
    for kind, _ in output:
        depth += {"n": 1, "v": 1, "u": 0, "f": 0}.get(kind, -1)
        if depth < 1:
            raise DiagramError("the expression is not complete")
    if depth != 1:
        raise DiagramError("the expression is not complete")
    return output


def _op(token: tuple[str, object]) -> tuple[str, object]:
    return ("u", "-") if token[0] == "u" else ("o", token[1]) if token[0] == "o" else token


def evaluate_rpn(rpn: list[list], x: float, parameters: dict[str, float]) -> float:
    stack: list[float] = []
    try:
        for kind, value in rpn:
            if kind == "n":
                stack.append(value)
            elif kind == "v":
                stack.append(x if value == "x" else parameters[value])
            elif kind == "u":
                stack.append(-stack.pop())
            elif kind == "f":
                a = stack.pop()
                stack.append({"sin": math.sin, "cos": math.cos, "tan": math.tan, "exp": math.exp,
                              "log": math.log, "ln": math.log, "sqrt": math.sqrt, "abs": abs}[value](a))
            else:
                b, a = stack.pop(), stack.pop()
                stack.append(a + b if value == "+" else a - b if value == "-" else a * b if value == "*"
                             else a / b if value == "/" else a ** b)
        result = stack[0]
        return float(result) if isinstance(result, (int, float)) and math.isfinite(result) else math.nan
    except (ValueError, ZeroDivisionError, OverflowError, TypeError, KeyError):
        return math.nan


SAMPLES = 200


def plot_range(spec, rpn: list[list]) -> tuple[float, float]:
    """The y range: the spec's own, or what the curve covers at the default parameters, ignoring spikes."""
    if spec.y_min is not None and spec.y_max is not None and spec.y_max > spec.y_min:
        return spec.y_min, spec.y_max
    defaults = {p.name: p.default for p in spec.parameters}
    values = sorted(v for v in (evaluate_rpn(rpn, spec.x_min + (spec.x_max - spec.x_min) * i / SAMPLES, defaults)
                                for i in range(SAMPLES + 1)) if math.isfinite(v))
    if len(values) < SAMPLES // 4:
        raise DiagramError("the function has no values to draw in this x range")
    low, high = values[len(values) // 20], values[-1 - len(values) // 20]
    spread = high - low
    # The true ends are kept unless they are spikes, such as near an asymptote.
    if values[0] >= low - spread:
        low = values[0]
    if values[-1] <= high + spread:
        high = values[-1]
    if high - low < 1e-9:
        low, high = low - 1, high + 1
    return low, high


def _plot_svg(spec, rpn, y_range, width: int, height: int, variant: str, figure_id: str) -> str:
    x_ticks = nice_ticks(spec.x_min, spec.x_max, 6 if variant == "wide" else 4)
    x_ticks = [t for t in x_ticks if spec.x_min <= t <= spec.x_max]
    y_ticks = nice_ticks(*y_range, 5 if variant == "wide" else 4)
    y0, y1 = y_ticks[0], y_ticks[-1]
    y_texts, x_texts = tick_texts(y_ticks), tick_texts(x_ticks)
    left = max(text_width(text) for text in y_texts) + 16
    top, right, bottom = 12, 14, FONT * 2.2
    box = [left, top, width - left - right, height - top - bottom]
    px = lambda v: box[0] + (v - spec.x_min) / (spec.x_max - spec.x_min) * box[2]    # noqa: E731
    py = lambda v: box[1] + box[3] - (v - y0) / (y1 - y0) * box[3]                    # noqa: E731
    parts = []
    for tick, text in zip(y_ticks, y_texts):
        parts.append(f'<line class="dg-grid" x1="{box[0]:.1f}" x2="{box[0] + box[2]:.1f}" y1="{py(tick):.1f}" y2="{py(tick):.1f}"/>'
                     f'<text class="dg-tick" x="{box[0] - 8:.1f}" y="{py(tick) + FONT * 0.35:.1f}" text-anchor="end">{text}</text>')
    for tick, text in zip(x_ticks, x_texts):
        parts.append(f'<line class="dg-grid" x1="{px(tick):.1f}" x2="{px(tick):.1f}" y1="{box[1]:.1f}" y2="{box[1] + box[3]:.1f}"/>'
                     f'<text class="dg-tick" x="{px(tick):.1f}" y="{box[1] + box[3] + FONT * 1.35:.1f}" text-anchor="middle">{text}</text>')
    if y0 <= 0 <= y1:
        parts.append(f'<line class="dg-base" x1="{box[0]:.1f}" x2="{box[0] + box[2]:.1f}" y1="{py(0):.1f}" y2="{py(0):.1f}"/>')
    if spec.x_min <= 0 <= spec.x_max:
        parts.append(f'<line class="dg-base" x1="{px(0):.1f}" x2="{px(0):.1f}" y1="{box[1]:.1f}" y2="{box[1] + box[3]:.1f}"/>')
    curve = {"rpn": rpn, "x": [spec.x_min, spec.x_max], "y": [y0, y1], "box": [round(b, 1) for b in box],
             "samples": SAMPLES}
    defaults = {p.name: p.default for p in spec.parameters}
    d, pen = "", False
    for i in range(SAMPLES + 1):
        x = spec.x_min + (spec.x_max - spec.x_min) * i / SAMPLES
        value = evaluate_rpn(rpn, x, defaults)
        if not math.isfinite(value) or not y0 - (y1 - y0) <= value <= y1 + (y1 - y0):
            pen = False
            continue
        d += f"{'L' if pen else 'M'}{px(x):.1f} {py(value):.1f}"
        pen = True
    clip = f"dg-clip-{re.sub(r'[^a-zA-Z0-9]', '', figure_id)}-{variant}"
    parts.append(f'<clipPath id="{clip}"><rect x="{box[0]}" y="{box[1]}" width="{box[2]}" height="{box[3]}"/></clipPath>'
                 f'<g class="dg-c0" clip-path="url(#{clip})"><path class="dg-line" d="{d}" '
                 f"data-plot='{escape(json.dumps(curve), quote=True)}'/></g>")
    return _svg(width, height, "".join(parts), variant, spec.title or spec.expression)


def _function_plot(spec, figure_id: str) -> tuple[str, str]:
    names = {p.name for p in spec.parameters}
    rpn = to_rpn(spec.expression, names)
    if not spec.x_max > spec.x_min:
        raise DiagramError("the x range is empty")
    for p in spec.parameters:
        if not p.min < p.max or not p.min <= p.default <= p.max:
            raise DiagramError(f"parameter {p.name} has a range that does not hold its default")
    y_range = plot_range(spec, rpn)
    wide = _plot_svg(spec, rpn, y_range, *WIDE["plot"], "wide", figure_id)
    narrow = _plot_svg(spec, rpn, y_range, *NARROW["plot"], "narrow", figure_id)
    sliders = ""
    if spec.parameters:
        sliders = '<div class="dg-params">' + "".join(
            f'<label class="dg-param"><span>{escape(p.name)} = <output>{_num(p.default)}</output></span>'
            f'<input type="range" data-param="{escape(p.name)}" min="{p.min}" max="{p.max}" '
            f'step="{(p.max - p.min) / 100:.6g}" value="{p.default}"></label>' for p in spec.parameters) + "</div>"
    title = f'<div class="dg-title">{escape(spec.title)}</div>' if spec.title else ""
    formula = f'<div class="dg-axis-y">y = {escape(spec.expression)}</div>'
    foot = f'<div class="dg-axis-x">{escape(spec.x_label or "x")}</div>'
    return _swap_rule(figure_id, WIDE["plot"][0]) + title + formula + wide + narrow + foot + sliders, ""


# ---------------------------------------------------------------- the figure
# A code panel with more lines (wrapped lines counted) keeps its picture on a slide. 22 overflowed on
# EECE 490 C3 when the slide had text too (slides 35, 44, 90; run 186d8aff9725, row 284).
CODE_SLIDE_LINES = 18
# The code's size follows the room on a slide (row 264): short cells large, long ones down to the
# least readable size. The box is a slide's figure area; a monospace letter is about 0.56 em wide.
CODE_BOX = (1100, 440)
CODE_PX = (14, 26)
CODE_WRAP = 96             # characters in one line of the panel on a slide
_TOKEN_CLASSES = (("Comment", "c"), ("String", "s"), ("Number", "m"), ("Keyword", "k"),
                  ("Name.Builtin", "f"), ("Name.Function", "f"), ("Name.Decorator", "f"))


def _code_lines(code: str, language: str) -> list[str]:
    """The code as HTML lines, coloured by code with the theme's colours (Pygments, row 264)."""
    from pygments.lexers import get_lexer_by_name
    from pygments.token import string_to_tokentype
    from pygments.util import ClassNotFound
    try:
        lexer = get_lexer_by_name(language or "python", stripnl=False, ensurenl=False)
    except ClassNotFound:
        lexer = get_lexer_by_name("text", stripnl=False, ensurenl=False)
    kinds = [(string_to_tokentype(name), short) for name, short in _TOKEN_CLASSES]
    lines, current = [], ""
    for token, value in lexer.get_tokens(code):
        short = next((cls for kind, cls in kinds if token in kind), "")
        for index, part in enumerate(value.split("\n")):
            if index:
                lines.append(current)
                current = ""
            if part:
                current += f'<span class="cb-{short}">{escape(part)}</span>' if short else escape(part)
    lines.append(current)
    while lines and not re.sub(r"<[^>]+>", "", lines[-1]).strip():
        lines.pop()
    return lines


def code_font_px(spec) -> int:
    """The font size that lets the panel's longest line and all its lines fit a slide's figure area."""
    lines = (spec.code.rstrip() + ("\n" + spec.output.rstrip() if spec.output.strip() else "")).splitlines() or [""]
    widest = max(len(line) for line in lines) + 6            # the line numbers and padding
    rows = len(lines) + 2                                      # the language bar and padding
    size = min(CODE_BOX[0] / (0.56 * max(widest, 1)), CODE_BOX[1] / (1.45 * rows))
    return int(max(CODE_PX[0], min(CODE_PX[1], size)))


def _code(spec, figure_id: str) -> tuple[str, str]:
    """A code panel like an editor: the language, numbered lines with syntax colours, then the
    printed output under it, as in a notebook cell. Plain text, so it can be copied and exported."""
    title = f'<div class="dg-title">{escape(spec.title)}</div>' if spec.title else ""
    parts = []
    if spec.code.strip():
        lines = "".join(f'<span class="cb-l">{line or " "}</span>' for line in _code_lines(spec.code, spec.language))
        parts.append(f'<div class="cb-head" data-role="ui">{escape(spec.language.capitalize())}</div>'
                     f'<pre class="cb-code"><code>{lines}</code></pre>')
    if spec.output.strip():
        parts.append(f'<pre class="cb-out">{escape(spec.output.rstrip())}</pre>')
    # The size fits the figure area of a slide, but shrinks with the slide's text when it is fitted (--fit,
    # render.py) and to the width the panel gets beside other panels (cqw of .diagram), never under
    # 14 px (row 284: panels beside text or other panels ran off EECE 490 C3 slides 27, 32, 33 and 92).
    lines = (spec.code.rstrip() + ("\n" + spec.output.rstrip() if spec.output.strip() else "")).splitlines() or [""]
    widest = max(len(line) for line in lines) + 6
    size = (f"max({CODE_PX[0]}px,min(calc({code_font_px(spec)}px * var(--fit,1)),"
            f"calc(100cqw / {0.6 * widest:.1f})))")
    return title + f'<div class="cb" style="font-size:{size}">{"".join(parts)}</div>', ""


RENDERERS = {"line_chart": _chart, "bar_chart": _chart, "equation": _equation, "flow": _flow,
             "function_plot": _function_plot, "code": _code}


def fits_fixed_slide(spec) -> bool:
    """Whether the diagram fits a template slide, which can not scroll, as the page would show it:
    the wide drawing when its text stays readable at the slide's width, else the narrow one (row 96).
    Flows and code grow with their content. Charts, plots and equations have a fixed height."""
    if spec.kind == "code":
        lines = [line for line in (spec.code.rstrip() + "\n" + spec.output.rstrip()).splitlines()]
        return sum(max(1, math.ceil(len(line) / CODE_WRAP)) for line in lines) <= CODE_SLIDE_LINES
    if spec.kind != "flow":
        return True
    wide = flow_layout(spec, WIDE["flow"], spec.direction == "down")
    if math.ceil(wide["width"] * TARGET_FONT_PX / FONT) <= FIXED_SLIDE_WIDTH_PX:
        shown = min(FIXED_SLIDE_WIDTH_PX, wide["width"])
        return wide["height"] * shown / wide["width"] <= FIXED_SLIDE_FIGURE_PX
    return flow_layout(spec, NARROW["flow"], True)["height"] <= FIXED_SLIDE_FIGURE_PX


def render(spec, figure_id: str, original: dict | None = None, show_original: bool = True) -> str:
    """The <figure> for one rebuilt diagram, or DiagramError when it can not be drawn well.

    `original` is the picture from figures.sources(). With `show_original` a button shows it
    under the diagram, so a reader can compare the two.
    """
    body, table = RENDERERS[spec.kind](spec, figure_id)
    tools, extras = [], ""
    if spec.kind == "code" and spec.code.strip():
        tools.append('<button type="button" class="dg-btn" data-copy aria-live="polite" data-role="ui">'
                     "Copy code</button>")
    if table:
        tools.append('<button type="button" class="dg-btn" data-show="dg-data" aria-expanded="false" '
                     'data-role="ui">Show the numbers</button>')
        extras += table
    if show_original and original:
        tools.append('<button type="button" class="dg-btn" data-show="dg-orig" aria-expanded="false" '
                     'data-role="ui">Show original</button>')
        extras += (f'<div class="dg-orig"><img src="{escape(original["src"])}" alt="{escape(original["alt"])}" '
                   f'width="{int(original["width"])}" height="{int(original["height"])}"></div>')
    toolbar = f'<div class="dg-tools">{"".join(tools)}</div>' if tools else ""
    return (f'<figure class="fig diagram" data-figure="{escape(figure_id)}" data-kind="{spec.kind}" '
            f'data-role="figure">{body}{toolbar}{extras}</figure>')


def page_assets(html: str) -> tuple[str, str]:
    """(css, script) to add to a page that shows at least one rebuilt diagram, else empty strings."""
    return (CSS, SCRIPT) if 'class="fig diagram"' in html else ("", "")
