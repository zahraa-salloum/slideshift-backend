"""Templates: the look of the slides (template mode) and of the interactive lecture (lesson mode).

A template is a layer of CSS on top of the renderer's own stylesheet (render.CSS, lesson_render.CSS).
It changes only how things look: the HTML, the layouts and the components stay the same, so every
template passes the same checks as the others. Its colours are only the four theme colours and the
see through tints of them that the renderer defines (--primary-soft, --accent-soft, --line ...), so
the colour check holds for every course palette, and the course's colours always show.

"classic" is the renderer's own look, with no layer. A new template is one entry in SLIDE_TEMPLATES or
LESSON_TEMPLATES; the wizard, the course settings and the Templates pages list them from here, so
admin made templates can be added the same way later. An unknown id falls back to "classic", so a run
or a course saved with a template that no longer exists still builds.

The templates made with the admin template maker and kept in the project are in template_layers/:
one CSS file each (template_layers/<kind>/<id>.css) and catalog.json with their names, descriptions
and saved colours. They are built in like the others.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

DEFAULT = "classic"
ID_PATTERN = re.compile(r"^[a-z][a-z0-9_-]{0,39}$")
# Template names used before the registry: kept courses and drafts still read, as the default.
LEGACY = {"modern", "minimal", "cards", "story"}


@dataclass(frozen=True)
class Template:
    id: str
    kind: str            # "slides" or "lesson"
    name: str
    description: str
    css: str = ""
    custom: bool = False     # made by an admin (stored in the app's database), not built in
    # The palette the admin saved for its card in the template lists (row 232), or none.
    colors: tuple[str, ...] = ()


# --------------------------------------------------------------------------- slide templates

HORIZON_SLIDES = """
.strip{display:none}
.content{padding:0 64px}
.content.below{height:720px}
.content>h1{margin:0 -64px;padding:30px 64px 22px;background:var(--primary);color:var(--background)}
.content>.rule{width:auto;height:8px;margin:0 -64px 30px;background:var(--accent)}
ul li::before{border-radius:50%;width:.55em;height:.55em;top:.42em}
ul.sub li::before{background:transparent;border:2px solid var(--accent)}
ol>li{padding-left:1.9em}
ol>li::before{width:1.35em;height:1.35em;border-radius:50%;background:var(--primary);color:var(--background);
  display:grid;place-items:center;font-size:.72em;top:.12em}
ol.options>li::before{border-radius:8px}
.cols{gap:40px}
.col{background:var(--primary-soft);border-radius:18px;padding:18px 24px 8px}
.col h2{border-top:0;padding:0 0 10px 0;border-bottom:4px solid var(--accent);display:inline-block}
th{background:var(--primary);color:var(--background)}
th:first-child{border-top-left-radius:12px}
th:last-child{border-top-right-radius:12px}
td{border-bottom:0}
tr:nth-child(even) td{background:var(--primary-soft)}
.callout{border-left:0;background:var(--accent-soft);border-radius:18px;padding:20px 28px;
  box-shadow:inset 10px 0 0 var(--accent)}
.answer{border-left:0;background:var(--primary-soft);border-radius:16px;padding:14px 24px}
.cover{position:relative;background:var(--primary);padding:0 120px}
.cover::before{content:"";position:absolute;right:-170px;top:-170px;width:560px;height:560px;border-radius:50%;
  background:var(--accent)}
.cover::after{content:"";position:absolute;right:150px;bottom:-120px;width:260px;height:260px;border-radius:50%;
  border:28px solid var(--accent-soft)}
.cover h1,.cover .rule,.cover .subtitle{position:relative;z-index:1;max-width:840px}
.cover h1{color:var(--background);font-size:2.6em}
.cover .rule{background:var(--accent);width:120px;height:8px;border-radius:4px}
.cover .subtitle{color:var(--background)}
"""

SLIDE_TEMPLATES: dict[str, Template] = {
    "classic": Template(
        "classic", "slides", "Classic",
        "A thin colour strip, a clear title with a short rule, square markers. Calm and familiar."),
    "horizon": Template(
        "horizon", "slides", "Horizon",
        "Every title on a full colour band, round markers, soft striped tables and a cover with big circles.",
        HORIZON_SLIDES),
}


# --------------------------------------------------------------------------- lesson templates

STUDIO_LESSON = """
.hero{position:relative;border-radius:28px;border-bottom-right-radius:120px}
.hero::after{content:"";position:absolute;right:clamp(16px,4vw,40px);top:clamp(16px,4vw,40px);
  width:clamp(44px,10vw,96px);height:clamp(44px,10vw,96px);border-radius:50%;background:var(--accent)}
.hero h1,.hero p,.hero .rule{position:relative;z-index:1;max-width:calc(100% - clamp(60px,14vw,140px))}
.sec{margin-top:48px}
.sec>h2{font-size:1.5rem;padding-bottom:12px;border-bottom:2px solid var(--line)}
.sec>h2 .n{width:40px;height:40px;border-radius:50%;background:var(--background);border:3px solid var(--accent);
  color:var(--primary);font-size:1.05rem}
.card{border:0;background:var(--primary-soft);border-radius:22px}
.chip{border:0;background:var(--accent-soft);border-radius:18px}
.points>li::before{border-radius:50%;width:10px;height:10px}
.reveal{border-radius:18px;background:var(--primary-soft);border-color:transparent}
.reveal .q::after{display:grid;place-items:center;width:26px;height:26px;border-radius:50%;
  background:var(--primary);color:var(--background);font-size:1rem}
.front{border:0;background:var(--primary-soft);border-radius:20px}
.back{border-radius:20px}
.tabs{gap:4px;border-bottom:2px solid var(--line)}
.tab{border:0;border-bottom:3px solid transparent;border-radius:0;background:transparent;margin-bottom:-2px;
  padding:8px 14px}
.tab.active{background:transparent;border-bottom-color:var(--accent);color:var(--primary)}
@media (min-width:700px){
  .timeline{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:18px}
  .timeline>li{padding:48px 0 0}
  .timeline>li::after{left:40px;right:-14px;top:16px;bottom:auto;width:auto;height:2px}
}
.col{border:0;background:var(--primary-soft);border-radius:18px;padding:0 18px 16px;overflow:hidden}
.col h3{margin:0 -18px 12px;padding:12px 18px;border-bottom:0;background:var(--primary);color:var(--background)}
.cols>.col:nth-child(2) h3{background:var(--accent);color:var(--text)}
th:first-child{border-top-left-radius:12px}
th:last-child{border-top-right-radius:12px}
@media (min-width:601px){tr:nth-child(even) td{background:var(--primary-soft)}}
.quote{border-left:0;padding:0 0 0 56px;position:relative}
.quote::before{content:"\\201C";position:absolute;left:0;top:-14px;font-size:4.2rem;line-height:1;
  color:var(--accent);font-weight:700}
.callout{background:var(--primary);color:var(--background);border:0;border-radius:22px;padding:22px 26px}
.opt{border-radius:999px;padding:12px 20px}
/* Its own way to move: a floating dock at the bottom, round buttons with arrows, the count in the
   middle, and a thick progress line on top. The buttons and their words stay the same. */
.slides.js .nav{left:0;right:0;bottom:16px;width:fit-content;max-width:calc(100% - 24px);margin:0 auto;gap:4px;padding:6px;border:0;
  border-radius:999px;background:var(--primary)}
.nav button{border:0;background:var(--background);color:var(--primary);padding:8px 18px;border-radius:999px;
  font-weight:700;white-space:nowrap}
.nav #prev::before{content:"\\2190\\00a0"}
.nav #next::after{content:"\\00a0\\2192"}
.nav .count{color:var(--background);min-width:64px}
.slides.js .bar{height:6px;background:var(--accent)}
"""

LESSON_TEMPLATES: dict[str, Template] = {
    "classic": Template(
        "classic", "lesson", "Classic",
        "A coloured header, soft tinted cards and a timeline down the page. Familiar and calm."),
    "studio": Template(
        "studio", "lesson", "Studio",
        "Big numbered sections, filled headers, steps in a row and a bold callout. Lively and modern.",
        STUDIO_LESSON),
}

LAYERS = Path(__file__).resolve().parent / "template_layers"


def _load_layers() -> None:
    """Add the templates of template_layers/ to the built in ones, in the order of catalog.json."""
    for entry in json.loads((LAYERS / "catalog.json").read_text(encoding="utf-8")):
        kind, template_id = entry["kind"], entry["id"]
        table = SLIDE_TEMPLATES if kind == "slides" else LESSON_TEMPLATES
        if template_id in table or not ID_PATTERN.match(template_id):
            continue
        css = (LAYERS / kind / f"{template_id}.css").read_text(encoding="utf-8")
        table[template_id] = Template(template_id, kind, entry["name"], entry["description"], css,
                                      colors=tuple(entry.get("colors") or ()))


_load_layers()


# Published admin templates, by kind and id. The app fills it from its database (set_custom) when it
# starts and whenever an admin publishes or withdraws one. The worker never needs it: a run keeps
# its template's CSS in its own knobs (slide_template_css, lesson_template_css).
_CUSTOM: dict[str, dict[str, Template]] = {"slides": {}, "lesson": {}}


def set_custom(templates: list[Template]) -> None:
    """Replace the published admin templates. A built in id is never replaced."""
    fresh: dict[str, dict[str, Template]] = {"slides": {}, "lesson": {}}
    for template in templates:
        built_in = SLIDE_TEMPLATES if template.kind == "slides" else LESSON_TEMPLATES
        if template.kind in fresh and template.id not in built_in:
            fresh[template.kind][template.id] = template
    _CUSTOM.update(fresh)


def _table(kind: str) -> dict[str, Template]:
    return {**(SLIDE_TEMPLATES if kind == "slides" else LESSON_TEMPLATES), **_CUSTOM.get(kind, {})}


def _pick(kind: str, template_id: str | None) -> Template:
    table = _table(kind)
    return table.get(template_id or DEFAULT) or table[DEFAULT]


# Figures have no frame, whatever the template says: six slide templates framed the figure area and its
# picture (".fig img,.fig{border:...}"), so a picture with its own frame, a chart or a code panel got a
# box, or two (row 326). It goes after the template's layer, at a higher specificity than a template uses.
NO_FIGURE_FRAME = ("html body .fig,html body .fig img,html body .figs,html body figure.fig>img"
                   "{border:0;outline:0;box-shadow:none}")


def closed(css: str) -> str:
    """The CSS up to its last whole rule. A template's CSS goes into the page before the code and
    diagram styles, so a rule left open swallowed all of them: the Field Notes lesson template ended
    in "top:" and its code screen lost its lines, its colours and its Copy button (row 324)."""
    depth, end, index = 0, 0, 0
    while index < len(css):
        char = css[index]
        if css.startswith("/*", index):
            close = css.find("*/", index + 2)
            if close < 0:
                break
            index = close + 2
            continue
        if char in "\"'":
            close = css.find(char, index + 1)
            if close < 0:
                break
            index = close + 1
            continue
        if char == "{":
            depth += 1
        elif char == "}":
            depth = max(0, depth - 1)
            if depth == 0:
                end = index + 1
        index += 1
    else:
        if depth == 0:
            return css
    return css[:end]


def slide_css(template_id: str | None) -> str:
    """The CSS layer of a slide template; "" for classic and for an id that does not exist."""
    return _pick("slides", template_id).css


def lesson_css(template_id: str | None) -> str:
    """The CSS layer of a lesson template; "" for classic and for an id that does not exist."""
    return _pick("lesson", template_id).css


def catalog(kind: str) -> list[Template]:
    """Every template of a kind ("slides" or "lesson"): the built in ones, the default first, then
    the published admin templates."""
    return list(_table(kind).values())


def known(kind: str, template_id: str) -> bool:
    return template_id in _table(kind)


def is_built_in(kind: str, template_id: str) -> bool:
    return template_id in (SLIDE_TEMPLATES if kind == "slides" else LESSON_TEMPLATES)
