"""Lesson page renderer: one responsive, self contained HTML page from a LessonPlan.

The model chose the components. Everything visual is decided here, once:
colors come only from the four theme colors (solid, or as a see through tint
of one of them), spacing and type are fixed, and each component is built so
that hidden parts can never be clipped when they open.

Text is tagged with data-role so the checks know where it came from:
"heading" and "ai" are model written, "label" (card titles) may be,
"ui" is ours, anything else must be slide text. While <html> has the class "checking", every hidden part is laid
out in full, which lets the layout check measure all content at each width.
"""
from __future__ import annotations

import re
from html import escape
from typing import Callable

from .board_math import incomplete_equation, inline_html
from .diagram_render import page_assets
from .figures import figure_html, on_fixed_slides
from .fonts import font_css
from .logo import hero_html as hero_logo
from .schemas import Theme
from .templates import NO_FIGURE_FRAME, closed, lesson_css

AI_TAG = '<span class="tag" data-role="ui">AI added</span>'
AI_ROLE = ' data-role="ai"'
EMPTY_SLIDE = '<p class="hint" data-role="ui">No text could be read from this slide.</p>'
NAV = ('<nav class="nav" data-role="ui" aria-label="Slides">'
       '<button id="prev" type="button">Previous</button><span class="count" id="count"></span>'
       '<button id="next" type="button">Next</button></nav><div class="bar" id="bar"></div>')

# A picture has no frame, as on template slides: a frame around every picture framed screenshots and
# boxed diagrams twice and boxed charts and icons that need none (row 322).
CSS = """
*{box-sizing:border-box}
/* Each paragraph takes its direction from its first letter, as PowerPoint does: an Arabic line with an
   English term read out of order (FAILURE_TESTS case 12, row 363). An English line is unchanged, and a
   line stays on the left, by its bullet, as in PowerPoint (right aligned it left the bullet alone). */
h1,h2,h3,h4,h5,h6,p,li,td,th,figcaption,blockquote,dt,dd{unicode-bidi:plaintext;text-align:left}
.sec.thanks *{text-align:center}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--background);color:var(--text);
  font-family:system-ui,-apple-system,"Segoe UI",Roboto,Arial,sans-serif;font-size:17px;line-height:1.6;
  overflow-wrap:anywhere}
.wrap{max-width:920px;margin:0 auto;padding:20px 16px 72px}
h1,h2,h3,p,ul,ol,blockquote,figure{margin:0}
ul,ol{padding:0;list-style:none}
button{font:inherit;color:inherit;text-align:left;cursor:pointer}
:focus-visible{outline:3px solid var(--accent);outline-offset:2px}

.hero{background:var(--primary);color:var(--background);border-radius:20px;padding:clamp(28px,6vw,56px) clamp(20px,5vw,44px)}
.hero h1{font-size:clamp(1.7rem,5.2vw,2.7rem);line-height:1.15}
.hero-logo{display:block;width:auto;height:auto;max-width:min(220px,60%);max-height:72px;margin-bottom:18px;position:relative;z-index:1}
.hero .rule{width:88px;height:6px;border-radius:3px;background:var(--accent);margin:18px 0 0}
.hero p{margin-top:16px;font-size:1.08rem}

.sec{margin-top:40px}
.sec>h2{display:flex;align-items:center;gap:12px;font-size:1.35rem;line-height:1.25;color:var(--primary);margin-bottom:14px}
.sec>h2 .n{flex:none;display:inline-grid;place-items:center;width:32px;height:32px;border-radius:9px;
  background:var(--accent);color:var(--text);font-size:1rem}
.lead{margin-bottom:14px}
.card{background:var(--surface);border:1px solid var(--line);border-radius:16px;padding:clamp(16px,3.5vw,24px)}
.two{column-count:2;column-gap:40px}.two>*{break-inside:avoid;margin-top:0}
@media (max-width:600px){.two{column-count:1}}
.card p+p{margin-top:10px}
.hint{font-size:16px;color:var(--muted);margin-top:10px}
.credit{margin-top:10px;text-align:right;color:var(--muted);font-weight:600}
.note{margin-top:14px;padding:12px 14px;border-left:4px solid var(--accent);background:var(--accent-soft);
  border-radius:0 10px 10px 0;font-size:.96rem}
.tag{display:inline-block;font-size:16px;line-height:1.3;padding:1px 9px;border-radius:99px;
  border:1px solid var(--primary-line);color:var(--primary);background:var(--background);margin-left:6px;
  font-weight:600;white-space:nowrap}

.fig{margin-top:16px}
.fig:has(>.ai-image){position:relative;width:fit-content;max-width:100%;margin-left:auto;margin-right:auto}.fig>.ai-image{position:absolute;right:8px;bottom:8px;margin:0;padding:2px 8px;border-radius:999px;background:var(--text);color:var(--background);font-size:12px;font-weight:600;line-height:1.4;opacity:.85}
.fig img{display:block;width:auto;height:auto;max-width:100%;margin:0 auto}
.slides .fig img{max-height:56vh}
.figs{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,260px),1fr));gap:16px;align-items:center}
.slides .figs .fig img{max-height:46vh}
.slides .inner[style*="--fig-max"] .fig img{max-height:var(--fig-max)}
.sec.thanks{text-align:center;padding:48px 0}.sec.thanks h2{display:block;font-size:2.4rem}
.figs>.diagram[data-kind="equation"]{grid-column:1/-1}
.points>li{position:relative;padding-left:26px;margin-top:10px}
.points>li:first-child{margin-top:0}
.points>li::before{content:"";position:absolute;left:4px;top:.62em;width:9px;height:9px;border-radius:2px;background:var(--accent)}
.points ul{margin-top:6px}
.points ul li{position:relative;padding-left:20px;margin-top:4px;color:var(--muted)}
.points ul li::before{content:"";position:absolute;left:2px;top:.72em;width:7px;height:2px;background:var(--primary)}

.reveal{display:block;width:100%;background:var(--background);border:1px solid var(--line);border-radius:12px;
  padding:14px 16px;margin-top:10px;transition:border-color .15s}
.reveal:hover{border-color:var(--primary)}
.reveal .q{display:flex;justify-content:space-between;gap:12px;font-weight:600}
.reveal .q::after{content:"+";flex:none;color:var(--primary);font-weight:700}
.reveal.open .q::after{content:"\\2212"}
.reveal .a{display:grid;grid-template-rows:0fr;transition:grid-template-rows .3s}
.reveal .a>div{overflow:hidden;min-height:0;color:var(--primary)}
.reveal.open .a{grid-template-rows:1fr}
.reveal.open .a>div{padding-top:8px}
.reveal .a:has(math){transition:none}
.reveal.open .a>div:has(math){overflow:visible;padding-bottom:8px;line-height:1.65}
.guided-step .a>.step-content{display:block;overflow:hidden;min-width:0;min-height:0;color:var(--text)}
.guided-step.open .a>.step-content{padding-top:8px}
.reveal .math-eq.block{display:block;max-width:100%;overflow-x:auto;margin:.4em 0;padding:.2em 0}
.guided-step .step-detail{display:block;margin-top:.35em}

.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(220px,100%),1fr));gap:12px}
.chip{background:var(--background);border:1px solid var(--line);border-top:4px solid var(--accent);
  border-radius:12px;padding:14px 16px}
.chip b{display:block;color:var(--primary);margin-bottom:2px}

.flip{display:block;width:100%;padding:0;border:0;background:none;perspective:1000px}
.faces{display:grid;transition:transform .55s;transform-style:preserve-3d;min-height:150px}
.face{grid-area:1/1;backface-visibility:hidden;-webkit-backface-visibility:hidden;border-radius:16px;
  padding:18px;display:flex;flex-direction:column;justify-content:center;align-items:center;text-align:center}
.front{background:var(--background);border:1px solid var(--line);border-bottom:4px solid var(--primary)}
.front b{font-size:1.12rem;color:var(--primary)}
.front .hint{margin-top:6px}
.back{background:var(--primary);color:var(--background);transform:rotateY(180deg)}
.back .tag{margin:10px 0 0}
.flip.on .faces{transform:rotateY(180deg)}

.tabs{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:14px}
.tab{border:1px solid var(--primary-line);background:var(--background);color:var(--primary);
  padding:8px 16px;border-radius:99px;font-weight:600}
.tab.active{background:var(--primary);border-color:var(--primary);color:var(--background)}
.pane{display:none}
.pane.active{display:block}

.timeline{position:relative}
.timeline>li{position:relative;padding:0 0 18px 48px}
.timeline>li:last-child{padding-bottom:0}
.timeline>li::before{content:counter(step);counter-increment:step;position:absolute;left:0;top:0;
  width:32px;height:32px;border-radius:50%;display:grid;place-items:center;
  background:var(--primary);color:var(--background);font-weight:700;font-size:.95rem}
.timeline>li::after{content:"";position:absolute;left:15px;top:36px;bottom:2px;width:2px;background:var(--primary-line)}
.timeline>li:last-child::after{display:none}
.timeline{counter-reset:step}
.timeline b{display:block;color:var(--primary)}

.cols{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(260px,100%),1fr));gap:14px}
.col{background:var(--background);border:1px solid var(--line);border-radius:14px;padding:16px 18px}
.col h3{font-size:1.05rem;color:var(--primary);padding-bottom:8px;margin-bottom:10px;border-bottom:3px solid var(--accent)}

table{border-collapse:collapse;width:100%;font-size:.96rem}
th{background:var(--primary);color:var(--background);text-align:left;padding:10px 12px}
td{padding:10px 12px;border-bottom:1px solid var(--line);vertical-align:top}
@media (max-width:600px){
  thead{display:none}
  tr{display:block;border:1px solid var(--line);border-radius:10px;margin-bottom:10px;padding:6px 12px}
  td{display:block;border:0;padding:5px 0}
  td[data-label]::before{content:attr(data-label);display:block;font-size:14px;font-weight:700;color:var(--primary)}
}

.quote{border-left:6px solid var(--accent);padding:6px 0 6px 20px}
.quote blockquote{font-size:1.2rem;font-style:italic;line-height:1.5}
.quote figcaption{margin-top:10px;color:var(--muted);font-weight:600}
.callout{background:var(--primary-soft);border:1px solid var(--primary-line);border-left:6px solid var(--primary);
  border-radius:12px;padding:18px 20px;font-size:1.12rem;font-weight:600}

.question{margin-top:22px}
.question:first-child{margin-top:0}
.question .ask{font-weight:700;margin-bottom:10px}
.opt{display:block;width:100%;margin-top:8px;padding:12px 14px;border-radius:12px;border:1px solid var(--line);
  background:var(--background)}
.opt:hover:not(:disabled){border-color:var(--primary)}
.opt:disabled{cursor:default}
.opt.right{background:var(--primary-soft);border-color:var(--primary);color:var(--text);font-weight:600}
.opt.right::after{content:"  \\2713"}
.opt.wrong{background:var(--accent-soft);border-color:var(--accent);text-decoration:line-through}
.why{margin-top:8px;color:var(--muted);font-size:.96rem}
.score{margin-top:20px;padding-top:14px;border-top:1px solid var(--line);font-weight:700;color:var(--primary)}

/* Kept slides on a scrolling page: a quiet line marks where each original slide starts. */
.kept .screen+.screen{margin-top:40px;padding-top:4px;border-top:2px dashed var(--line)}

/* Slides page style. Without script every screen is simply stacked, so the page still works. */
.nav,.bar{display:none}
.slides.js body{overflow:hidden}
.slides.js .wrap{max-width:none;padding:0;height:100vh;height:100dvh}
.slides.js .screen{display:none;height:100%;overflow-y:auto;margin:0;border:0;padding:28px 16px 88px}
.slides.js .screen.active{display:block}
.slides.js:not(.ready) .screen:first-child{display:block}
.slides.js .inner{max-width:920px;min-height:100%;margin:0 auto;display:flex;flex-direction:column;justify-content:center}
.slides.js .inner>.sec:first-child{margin-top:0}
.slides.js .nav{display:flex;position:fixed;left:0;right:0;bottom:0;align-items:center;justify-content:center;gap:12px;
  padding:10px 16px;background:var(--background);border-top:1px solid var(--line)}
.nav button{border:1px solid var(--primary-line);background:var(--background);color:var(--primary);
  padding:8px 20px;border-radius:99px;font-weight:600}
.nav button:disabled{opacity:.4;cursor:default}
.nav .count{min-width:72px;text-align:center;color:var(--muted);font-size:15px}
.slides.js .bar{display:block;position:fixed;left:0;top:0;height:4px;width:0;background:var(--accent);transition:width .25s}
.checking.slides.js body{overflow:visible}
.checking.slides.js .wrap{height:auto}
.checking.slides.js .screen{display:block;height:auto;overflow:visible;padding-bottom:28px}
.checking.slides.js .inner{min-height:0;display:block}
.checking.slides.js .nav{position:static}
.checking.slides.js .bar{display:none}
@media print{
  .slides.js body{overflow:visible}
  .slides.js .wrap{height:auto}
  .slides.js .screen{display:block;height:auto;overflow:visible;break-after:page}
  .slides.js .nav,.slides.js .bar{display:none}
  /* On paper nothing can be clicked open, so every hidden part is printed. */
  :root .reveal .a{grid-template-rows:1fr}
  :root .guided-step .a>.step-content{overflow:visible}
  :root .faces{display:block;transform:none}
  :root .face{transform:none;backface-visibility:visible;margin-bottom:6px}
  :root .pane{display:block;margin-bottom:8px}
  :root [hidden]{display:block}
  .fig,.card,.chip,.callout{break-inside:avoid}
  .sec>h2{break-after:avoid}
}

/* Layout check mode: every hidden part is laid out in full so it can be measured. */
.checking .reveal .a{grid-template-rows:1fr}
.checking .reveal .a>div,.checking .guided-step .a>.step-content{overflow:visible}
.checking .faces{display:block;transform:none}
.checking .face{transform:none;backface-visibility:visible;margin-bottom:6px}
.checking .pane{display:block;margin-bottom:8px}
.checking [hidden]{display:block}
@media (prefers-reduced-motion:reduce){.faces,.reveal .a{transition:none}}
"""

ZOOM_FROM_PX = 600        # automatic fit zooms screens this wide and wider, never a phone (row 312)


SCRIPT = """
document.querySelectorAll('.reveal').forEach(function(b){b.onclick=function(){
  var open=b.classList.toggle('open'),answer=b.querySelector('.step-content');
  b.setAttribute('aria-expanded',open);
  if(answer)answer.setAttribute('aria-hidden',!open);};});
document.querySelectorAll('.flip').forEach(function(b){b.onclick=function(){
  b.setAttribute('aria-pressed',b.classList.toggle('on'));};});
document.querySelectorAll('.tabset').forEach(function(s){
  var tabs=s.querySelectorAll('.tab'),panes=s.querySelectorAll('.pane');
  tabs.forEach(function(t,i){t.onclick=function(){tabs.forEach(function(x,j){
    x.classList.toggle('active',i===j);x.setAttribute('aria-selected',i===j);
    panes[j].classList.toggle('active',i===j);});};});});
var quizzes={};
document.querySelectorAll('.quiz').forEach(function(q,i){var k=q.dataset.quiz||('q'+i);(quizzes[k]=quizzes[k]||[]).push(q);});
Object.keys(quizzes).forEach(function(k){
  /* A quiz split over several screens keeps one score, shown on every part. */
  var parts=quizzes[k],score=0,questions=[],outs=[];
  parts.forEach(function(q){questions=questions.concat([].slice.call(q.querySelectorAll('.question')));
    var out=q.querySelector('.score span');if(out){outs.push(out);}});
  questions.forEach(function(x){var answer=+x.dataset.answer,options=x.querySelectorAll('.opt');
    options.forEach(function(o,k){o.onclick=function(){
      options.forEach(function(y){y.disabled=true;});options[answer].classList.add('right');
      if(k===answer){score++;}else{o.classList.add('wrong');}
      var why=x.querySelector('.why');if(why){why.hidden=false;}
      outs.forEach(function(out){out.textContent=score+' / '+questions.length;});};});});});
(function(){
  var root=document.documentElement,screens=document.querySelectorAll('.screen');
  if(!root.classList.contains('slides')||!screens.length){return;}
  root.classList.add('js','ready');
  var at=0,prev=document.getElementById('prev'),next=document.getElementById('next'),
      count=document.getElementById('count'),bar=document.getElementById('bar');
  function show(i){
    at=Math.max(0,Math.min(screens.length-1,i));
    screens.forEach(function(s,k){s.classList.toggle('active',k===at);});
    prev.disabled=at===0;next.disabled=at===screens.length-1;
    count.textContent=(at+1)+' / '+screens.length;
    bar.style.width=(100*(at+1)/screens.length)+'%';
    screens[at].scrollTop=0;
  }
  prev.onclick=function(){show(at-1);};
  next.onclick=function(){show(at+1);};
  document.addEventListener('keydown',function(e){
    /* Space on a focused button presses that button, as everywhere on the web. Arrow keys always move. */
    var onControl=e.target&&e.target.closest&&e.target.closest('button,input,select,textarea');
    if(e.key==='ArrowRight'||e.key==='PageDown'||(e.key===' '&&!e.shiftKey&&!onControl)){e.preventDefault();show(at+1);}
    else if(e.key==='ArrowLeft'||e.key==='PageUp'||(e.key===' '&&e.shiftKey&&!onControl)){e.preventDefault();show(at-1);}
    else if(e.key==='Home'){show(0);}
    else if(e.key==='End'){show(screens.length-1);}
  });
  var startX=null;
  document.addEventListener('touchstart',function(e){startX=e.touches[0].clientX;},{passive:true});
  document.addEventListener('touchend',function(e){
    if(startX===null){return;}
    var moved=e.changedTouches[0].clientX-startX;startX=null;
    if(Math.abs(moved)>60){show(at+(moved<0?1:-1));}
  },{passive:true});
  show(0);
})();
"""


# After the template: the right answer of a quiz is in the text colour on a soft tint, with its tick,
# whatever the template does to it. A template that softened the fill kept white text on it, which
# could not be read (row 229).
READABLE_ANSWER = "html body .opt.opt.right.right{background:var(--primary-soft);color:var(--text)}"

def _rgb(hex_color: str) -> tuple[int, int, int]:
    return tuple(int(hex_color[i:i + 2], 16) for i in (1, 3, 5))  # type: ignore[return-value]


def theme_variables(theme: Theme) -> str:
    """The four theme colors plus see through tints of them. No other color exists on the page."""
    p, a, t = _rgb(theme.primary), _rgb(theme.accent), _rgb(theme.text)
    tint = lambda rgb, alpha: f"rgba({rgb[0]},{rgb[1]},{rgb[2]},{alpha})"  # noqa: E731
    values = {
        **{name: value for name, value in theme.colors().items()},
        "surface": tint(p, 0.04), "primary-soft": tint(p, 0.08), "primary-line": tint(p, 0.3),
        "accent-soft": tint(a, 0.16), "line": tint(t, 0.16), "muted": tint(t, 0.72),
    }
    return ";".join(f"--{name}:{value}" for name, value in values.items())


_MARK = re.compile(r"^\s*[-*•▪➢]\s+")     # a bullet mark the model copied: - * and round, square, arrow


def _blocks(text: str) -> list[list[str]]:
    """Text as ["p" or "li", words] blocks.

    Models often copy the line breaks of a PDF, so a sentence arrives cut in pieces. A line with no
    bullet mark that starts with a lower case letter continues the line above. A line that starts
    with a bullet mark is a list point, and the mark is dropped, since it is not slide text.
    """
    blocks: list[list[str]] = []
    for line in text.splitlines():
        if not line.strip():
            continue
        mark = _MARK.match(line)
        words = line[mark.end():].strip() if mark else line.strip()
        if not mark and blocks and words[:1].islower():
            blocks[-1][1] += " " + words
        else:
            blocks.append(["li" if mark else "p", words])
    return blocks


TWO_COLUMN_LINES = 12
TWO_COLUMN_CHARS = 40


def _p(text: str, cls: str = "") -> str:
    """Paragraphs from text, with broken lines joined and marked lines shown as a list."""
    attr = f' class="{cls}"' if cls else ""
    html, points = "", []
    for kind, words in _blocks(text) + [["end", ""]]:
        if kind != "li" and points:
            html += _ul(points)
            points = []
        if kind == "li":
            points.append(words)
        elif kind == "p":
            html += f"<p{attr}>{escape(words)}</p>"
    return html


def _ul(items: list[str]) -> str:
    return "<ul class=\"points\">" + "".join(f"<li>{escape(item)}</li>" for item in items if item.strip()) + "</ul>"


def _worked_text(text: str) -> str:
    if incomplete_equation(text):
        return '<span data-role="ui">Equation needs review. See the original page.</span>'
    rendered = inline_html(text).replace('class="math-eq block"', 'class="math-eq block" data-scroll="x"')
    if "<math" not in rendered:
        return rendered
    return f'<span data-source-expression="{escape(text, quote=True)}">{rendered}</span>'


def _guided_steps(section, lead: str) -> str:
    buttons = []
    for index, item in enumerate(section.items, start=1):
        title = (f'<span data-role="label">{escape(item.title)}</span>' if item.title
                 else f'<span data-role="ui">Step {index}</span>')
        supporting = "".join(f'<span class="step-detail">{_worked_text(line)}</span>'
                             for line in [item.detail, *item.sub] if line.strip())
        buttons.append(
            '<button class="reveal guided-step" type="button" aria-expanded="false">'
            f'<span class="q">{title}</span><span class="a"><span class="step-content" aria-hidden="true">'
            f'{_worked_text(item.text)}{supporting}</span></span></button>'
        )
    return f'<div class="card">{lead}{"".join(buttons)}</div>'


def _section_body(section, covers: Callable[[str], bool], allow_ai: bool, quiz: tuple[int, int] | None = None,
                  academic: bool = False) -> str:
    """`quiz` is (quiz number, questions in the whole quiz) for a part of a quiz split over screens."""
    kind = section.component
    if kind == "figure":
        # The figures are added by _section_html. Text here is usually the chart's caption from the slide.
        return _p(section.text, "lead") if section.text.strip() else ""
    # A lead in line above a list, cards or a table. The model writes it for key points and steps too,
    # where it was dropped and counted as lost (run 5b131f7b42c7).
    lead = (_p(section.text, "lead") if section.text and kind in
            ("reveal", "cards", "tabs", "compare", "key_points", "steps", "flip_cards", "table") else "")

    if kind == "text":
        # Many short lines (the 25 shifts of a Caesar cipher, ch02 slide 16) in two columns, as on a
        # template slide (row 269): in one, screen 18 of run c01dbf2648a9 was 1188 px tall (row 273).
        lines = [line for line in section.text.splitlines() if line.strip()]
        two = (len(lines) >= TWO_COLUMN_LINES and all(len(line) <= TWO_COLUMN_CHARS for line in lines))
        if two:
            return f'<div class="card"><div class="two">{_p(section.text)}</div></div>'
        return f'<div class="card">{_p(section.text)}</div>'

    if kind == "key_points":
        rows = []
        for item in section.items:
            sub = ("<ul>" + "".join(f"<li>{escape(entry)}</li>" for entry in item.sub) + "</ul>") if item.sub else ""
            rows.append(f"<li>{escape(item.text)}{sub}</li>")
        return f'<div class="card">{lead}<ul class="points">{"".join(rows)}</ul></div>'

    if kind == "reveal":
        line = _worked_text if academic else escape
        buttons = "".join(
            f'<button class="reveal" type="button" aria-expanded="false"><div class="q"><span>{line(item.text)}</span></div>'
            f'<div class="a"><div>{line(item.detail)}</div></div></button>' for item in section.items)
        return (f'<div class="card">{lead}{buttons}'
                '<p class="hint" data-role="ui">Select a line to show the rest.</p></div>')

    if kind == "cards":
        chips = "".join(f'<div class="chip"><b data-role="label">{escape(item.title)}</b>{escape(item.text)}</div>'
                        for item in section.items)
        return f'{lead}<div class="grid">{chips}</div>'

    if kind == "flip_cards":
        cards = []
        for item in section.items:
            ai = allow_ai and not covers(item.text)
            back = (f'<div class="face back"{AI_ROLE if ai else ""}>'
                    f'<span>{escape(item.text)}</span>{AI_TAG if ai else ""}</div>')
            cards.append('<button class="flip" type="button" aria-pressed="false"><div class="faces">'
                         f'<div class="face front"><b data-role="label">{escape(item.title)}</b>'
                         '<span class="hint" data-role="ui">select to flip</span></div>'
                         f'{back}</div></button>')
        return f'{lead}<div class="grid">{"".join(cards)}</div>'

    if kind == "tabs":
        tabs = "".join(
            f'<button class="tab{" active" if index == 0 else ""}" type="button" role="tab" '
            f'aria-selected="{"true" if index == 0 else "false"}" data-role="heading">{escape(group.label)}</button>'
            for index, group in enumerate(section.groups))
        panes = "".join(f'<div class="pane{" active" if index == 0 else ""}" role="tabpanel">{_ul(group.items)}</div>'
                        for index, group in enumerate(section.groups))
        return f'<div class="card tabset">{lead}<div class="tabs" role="tablist">{tabs}</div>{panes}</div>'

    if kind == "steps":
        if academic:
            return _guided_steps(section, lead)
        rows = "".join(
            "<li>" + (f'<b data-role="label">{escape(item.title)}</b>' if item.title else "") + escape(item.text) + "</li>"
            for item in section.items)
        return f'<div class="card">{lead}<ol class="timeline">{rows}</ol></div>'

    if kind == "compare":
        columns = "".join(
            f'<div class="col">' + (f'<h3 data-role="heading">{escape(group.label)}</h3>' if group.label else "")
            + _ul(group.items) + "</div>" for group in section.groups)
        return f'{lead}<div class="cols">{columns}</div>'

    if kind == "table":
        head = ""
        if section.headers:
            head = "<thead><tr>" + "".join(f'<th data-role="heading">{escape(cell)}</th>' for cell in section.headers) + "</tr></thead>"
        body = ""
        for row in section.rows:
            cells = ""
            for index, cell in enumerate(row):
                label = section.headers[index] if index < len(section.headers) else ""
                attr = f' data-label="{escape(label, quote=True)}"' if label else ""
                cells += f"<td{attr}>{escape(cell)}</td>"
            body += f"<tr>{cells}</tr>"
        return f'<div class="card">{lead}<table>{head}<tbody>{body}</tbody></table></div>'

    if kind == "quote":
        caption = f"<figcaption>{escape(section.attribution)}</figcaption>" if section.attribution else ""
        return f'<figure class="quote"><blockquote>{_p(section.text)}</blockquote>{caption}</figure>'

    if kind == "callout":
        return f'<div class="callout">{_p(section.text)}</div>'

    # quiz: every word of it is written by the model
    blocks = []
    for question in section.questions:
        options = "".join(f'<button class="opt" type="button">{escape(option)}</button>'
                          for option in question.options)
        why = f'<p class="why" hidden>{escape(question.explanation)}</p>' if question.explanation else ""
        blocks.append(f'<div class="question" data-answer="{question.answer_index}">'
                      f'<p class="ask">{escape(question.question)}</p>{options}{why}</div>')
    group, total = quiz or (0, len(section.questions))
    attribute = f' data-quiz="{group}"' if quiz else ""
    return (f'<div class="card quiz" data-role="ai"{attribute}>{"".join(blocks)}'
            f'<p class="score" data-role="ui">Score: <span>0 / {total}</span></p></div>')


def _section_html(section, number: int, covers: Callable[[str], bool], allow_ai: bool,
                  figures: dict[str, dict] | None = None, title_from_slide: bool = False,
                  quiz: tuple[int, int] | None = None, academic: bool = False) -> str:
    """`title_from_slide` marks a heading that is the slide's own title, put there by code. It has
    no role, so the text checks treat it as slide text."""
    tag = AI_TAG if section.component == "quiz" else ""
    role = "" if title_from_slide else ' data-role="heading"'
    heading = (f'<h2><span class="n" data-role="ui">{number}</span>'
               f'<span{role}>{escape(section.heading)}</span>{tag}</h2>') if section.heading else ""
    note = ""
    if section.note.strip():
        ai = allow_ai and not covers(section.note)
        note = (f'<p class="note"{AI_ROLE if ai else ""}>'
                f'{escape(section.note)}{AI_TAG if ai else ""}</p>')
    credit = ""
    if section.attribution.strip() and section.component != "quote":
        credit = f'<p class="credit">{escape(section.attribution)}</p>'
    pictures = figure_html(section.figures, figures or {})
    if pictures.count("<figure") > 1:              # stacked they would be too tall, so side by side
        pictures = f'<div class="figs">{pictures}</div>'
    number_attribute = f' data-section="{section._number}"' if getattr(section, "_number", 0) else ""
    body = _section_body(section, covers, allow_ai, quiz, academic)
    content = pictures + body if academic and section.component in ("reveal", "steps") else body + pictures
    return (f'<section class="sec" data-component="{section.component}"{number_attribute}>{heading}'
            f'{content}{credit}{note}</section>')


def number_sections(plan) -> None:
    """Gives every section its place in the plan, from 1. A copy made for the page (a split table,
    a kept slide's title) keeps the number of the section it came from."""
    for position, section in enumerate(plan.sections, start=1):
        section._number = position


def group_by_slide(sections: list, slide_numbers: list[int]) -> dict[int, list]:
    """The sections of each original slide, in slide order.

    A section belongs to the first of its source slides that was selected. One that names
    no selected slide stays with the section before it, so nothing is dropped from the page.
    """
    groups: dict[int, list] = {number: [] for number in slide_numbers}
    current = slide_numbers[0] if slide_numbers else None
    for section in sections:
        own = next((number for number in section.source_slides if number in groups), None)
        if own is not None:
            current = own
        if current is not None:
            groups[current].append(section)
    return groups


def arrange_kept(sections: list, title: str) -> list[tuple[object, bool]]:
    """One kept slide's sections as they are shown: (section, heading is the slide title).

    A figure section with no heading goes after the slide's other sections, so the title and
    text come first. When the first section still has no heading, it gets the slide's own title,
    so no screen starts without one. Both are done by code, whatever order the model chose.
    """
    bare = [index for index, section in enumerate(sections) if section.component == "figure" and not section.heading]
    ordered = [section for index, section in enumerate(sections) if index not in bare] + [sections[i] for i in bare]
    if ordered and not ordered[0].heading and title:
        return [(ordered[0].model_copy(update={"heading": title}), True)] + [(section, False) for section in ordered[1:]]
    return [(section, False) for section in ordered]


def render_fragments(plan, covers: Callable[[str], bool], allow_ai: bool,
                     slide_numbers: list[int], slide_titles: dict[int, str] | None = None,
                     academic: bool = False) -> dict[int, str]:
    """The HTML of each original slide's sections on its own, for checking a slide against itself."""
    titles = slide_titles or {}
    number_sections(plan)
    return {number: "".join(_section_html(section, 0, covers, allow_ai, title_from_slide=from_slide, academic=academic)
                            for section, from_slide in arrange_kept(sections, titles.get(number, "")))
            for number, sections in group_by_slide(plan.sections, slide_numbers).items()}


TABLE_ROWS_PER_SCREEN = 8      # a longer table does not fit one 720 px screen in slides style


def split_quiz(section) -> list:
    """A quiz as one part per question, for slides style. The parts keep one score (see SCRIPT)."""
    if section.component != "quiz" or len(section.questions) <= 1:
        return [section]
    return [section.model_copy(update={"questions": [question]}) for question in section.questions]


def split_table(section) -> list:
    """A long table as parts of TABLE_ROWS_PER_SCREEN rows. Each part keeps the heading and the
    header row, so every screen reads on its own. Nothing is dropped or repeated."""
    rows = section.rows
    if section.component != "table" or len(rows) <= TABLE_ROWS_PER_SCREEN:
        return [section]
    size = -(-len(rows) // -(-len(rows) // TABLE_ROWS_PER_SCREEN))   # parts of even size
    # The caption (lead line) goes on the first part only, so it is not repeated.
    return [section.model_copy(update={"rows": rows[start:start + size], **({"text": ""} if start else {})})
            for start in range(0, len(rows), size)]


def joinable(sections: list, index: int) -> bool:
    """Whether figure section `index` may share the screen of the section before it in slides style:
    it has no heading, or it shows a figure of the same slide as that section."""
    section = sections[index]
    if section.component != "figure" or index == 0:
        return False
    before = sections[index - 1]
    return not section.heading or bool(set(section.source_slides) & set(before.source_slides))


_SCREEN = re.compile(r'<div class="screen"')
_SECTION_NUMBER = re.compile(r'<section class="sec"[^>]*?\sdata-section="(\d+)"')


def screen_sections(html: str) -> list[list[int]]:
    """The section numbers on each screen of a lecture page, in order."""
    return [list(dict.fromkeys(int(n) for n in _SECTION_NUMBER.findall(part))) for part in _SCREEN.split(html)[1:]]


def render_lesson(plan, theme: Theme, covers: Callable[[str], bool], allow_ai: bool,
                  layout: str = "scroll", keep_slides: list[int] | None = None,
                  figures: dict[str, dict] | None = None, slide_titles: dict[int, str] | None = None,
                  fit: dict[int, float] | None = None, alone: set[int] | None = None,
                  figure_caps: dict[int, int] | None = None, apart: set[int] | None = None,
                  thanks: bool = False,
                  title_screen: bool = True, template: str = "classic",
                  template_css: str | None = None, logo: str = "", font_name: str = "",
                  first_number: int = 1, academic: bool = False) -> str:
    """Build the page. `first_number` is the number of the first section with a heading: a preview of
    one screen shows the number it has in the lecture, not 1 (row 277). `covers(text)` says whether a text comes from the slides.

    layout       "scroll" is one long page. "slides" shows one screen at a time, moved with
                 the Space bar, the arrow keys, a swipe or the buttons.
    keep_slides  the selected slide numbers when the original slides must be kept: one screen
                 for each, in order. Without it the model's own grouping decides, and every
                 section that has a heading starts a new screen.
    figures      the pictures of the slides by id (figures.sources()), placed where the plan lists them.
    slide_titles the title of each slide, used when the original slides are kept (see arrange_kept).
    fit          {screen index: zoom} for screens that are a little too tall (lesson.evaluate measures them).
    alone        in slides style, the joinable figure sections (see joinable) that get a screen of their
                 own. None puts every figure on its own screen. lesson.evaluate first joins them all,
                 then moves the ones that made their screen too tall. A joined figure is marked
                 data-joined with its section index, so the browser can tell where it went.
                 A section with no heading is treated the same way, and on a screen of its own it
                 shows the heading and number of the section it continues.
    template     the lesson template (knob lesson_template, templates.py): a layer of CSS over this
                 stylesheet, so the components and the checks stay the same.
    template_css that layer itself, when the run kept it (knob lesson_template_css).
    logo         the course logo as a PNG data URI (knob logo), drawn above the lecture title.
    title_screen False leaves out the lecture title: a preview of some sections in the editor shows
                 only their own screens, as the student sees them (run 1643edfd195f, a table on 2 screens).
    """
    if academic:
        figures = {figure_id: {key: value for key, value in asset.items() if key != "diagram"}
                   for figure_id, asset in (figures or {}).items() if "src" in asset and not asset.get("ai_image")}
    if layout == "slides":                          # a screen can not scroll, see on_fixed_slides
        figures = on_fixed_slides(figures)
    hero = ('<header class="hero">' + hero_logo(logo) +
            f'<h1 data-role="heading">{escape(plan.title or "Lesson")}</h1><div class="rule"></div>'
            + (f'<p data-role="heading">{escape(plan.subtitle)}</p>' if plan.subtitle else "") + "</header>")
    number_sections(plan)
    count = first_number - 1

    def numbered(section, title_from_slide: bool = False, quiz: tuple[int, int] | None = None) -> str:
        nonlocal count
        count += 1 if section.heading else 0        # a section with no heading continues the one above
        return _section_html(section, count, covers, allow_ai, figures, title_from_slide, quiz, academic)

    screens: list[tuple[str, str]] = []             # (attributes, inner html)
    if keep_slides:
        if layout != "slides":                      # as slides, the screens must match the original count
            screens.append(("", hero))
        for slide_number, sections in group_by_slide(plan.sections, keep_slides).items():
            arranged = arrange_kept(sections, (slide_titles or {}).get(slide_number, ""))
            body = "".join(numbered(section, from_slide) for section, from_slide in arranged) or EMPTY_SLIDE
            screens.append((f' data-slide="{slide_number}"', body))
    else:
        screens.append(("", hero))
        last_heading = ""
        for index, section in enumerate(plan.sections):
            # A section with a heading starts a new screen, one without continues the screen above.
            # In slides style a figure is big: it shares the screen above only when it belongs with it
            # and the browser found that it fits (alone), and never shares the title screen.
            joined = carried = False
            if layout == "slides" and section.component == "figure":
                joined = (alone is not None and index not in alone and joinable(plan.sections, index)
                          and len(screens) > 1 and screens[-1][1] != "")
                new_screen = not joined and screens[-1][1] != ""
            elif layout == "slides" and not section.heading and alone is not None and len(screens) > 1:
                # A section that continues the one above moves to a screen of its own when the browser
                # found their screen too tall, under the same heading and number (run d3273079eec2).
                carried = index in alone and screens[-1][1] != ""
                joined = not carried
                new_screen = carried
            else:
                new_screen = bool(section.heading)
            last_heading = section.heading or last_heading
            if new_screen:
                screens.append(("", ""))
            if carried:
                section = section.model_copy(update={"heading": last_heading})
            parts = split_quiz(section) if section.component == "quiz" else split_table(section)
            if layout != "slides":
                parts = [section]
            elif apart and index in apart and section.figures and section.component != "figure":
                # Its screen was too tall even with the pictures shrunk and the text zoomed: the
                # figures go to the next screen, under the same heading and number (row 216).
                parts = [section.model_copy(update={"figures": []}),
                         section.model_copy(update={"component": "figure", "items": [], "groups": [],
                                                    "headers": [], "rows": [], "questions": [], "text": "",
                                                    "note": "", "attribution": ""})]
            quiz = (len(screens), len(section.questions)) if len(parts) > 1 and section.component == "quiz" else None
            attributes, body = screens[-1]
            first = (_section_html(parts[0], count, covers, allow_ai, figures, quiz=quiz, academic=academic) if carried
                     else numbered(parts[0], quiz=quiz))
            if joined:
                first = first.replace('<section class="sec"', f'<section class="sec" data-joined="{index}"', 1)
            screens[-1] = (attributes, body + first)
            for part in parts[1:]:                  # the rest of a long table or quiz, same number, one screen each
                screens.append(("", _section_html(part, count, covers, allow_ai, figures, quiz=quiz, academic=academic)))

    if not title_screen and screens and screens[0][1].startswith(hero):
        rest = screens[0][1][len(hero):]           # a section with no heading may share the title screen
        screens = ([(screens[0][0], rest)] if rest else []) + screens[1:]
    if thanks:
        # The course ends its lectures with a Thank you (knob thank_you, row 222): written by code,
        # so the text checks leave it out (data-role="ui").
        screens.append((' data-thanks=""', '<section class="sec thanks"><h2 data-role="ui">Thank you</h2></section>'))
    fit, caps = fit or {}, figure_caps or {}

    def style(index: int) -> str:
        rules = ([f"--zoom:{fit[index]}"] if index in fit else []) + (
            [f"--fig-max:{caps[index]}px"] if index in caps else [])
        return f' style="{";".join(rules)}"' if rules else ""

    # Slides style shows its first screen from the start (CSS), as a script in <head> turns the style on
    # before the page has loaded: the script at the end runs after every picture is in, and until then
    # the whole lecture showed as one long page (row 307).
    slides = layout == "slides"
    body = "".join(f'<div class="screen"{attributes}><div class="inner"{style(index)}>{inner}</div></div>'
                   for index, (attributes, inner) in enumerate(screens))
    early = "<script>document.documentElement.classList.add('js')</script>" if slides and screens else ""
    # Automatic fit zooms a screen to fit the desktop screen. A phone scrolls a screen anyway, and there the
    # zoom made text too small and kept a diagram's wide drawing past the width it switches at (EECE 490
    # C1 screen 32: 12.7 px labels on a 390 px phone, run 0f31279ce10c, row 312).
    zoom_css = f"@media (min-width:{ZOOM_FROM_PX}px){{.inner{{zoom:var(--zoom,1)}}}}" if fit else ""
    diagram_css, diagram_script = page_assets(body)
    classes = " ".join(name for name, on in (("slides", layout == "slides"), ("kept", bool(keep_slides))) if on)
    class_attribute = f' class="{classes}"' if classes else ""
    return (
        "<!DOCTYPE html>\n"
        f'<html lang="en"{class_attribute}><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{escape(plan.title or 'Lesson')}</title>"
        f"<style>:root{{{theme_variables(theme)}}}{CSS}{closed(template_css if template_css is not None else lesson_css(template))}{NO_FIGURE_FRAME}{diagram_css}"
        f"{READABLE_ANSWER}{font_css(font_name)}{zoom_css}</style>{early}</head>"
        f'<body><main class="wrap">{body}</main>{NAV if layout == "slides" else ""}'
        f"<script>{SCRIPT}{diagram_script}</script></body></html>"
    )
