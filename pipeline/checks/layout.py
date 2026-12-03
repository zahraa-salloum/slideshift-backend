"""Layout check: load the slide in a real browser and measure it.

Finds content outside the 1280 by 720 slide, elements that overlap, clipped
or scrolling boxes, text that is too small and any attempt to load an
external file. It also returns the colors the browser actually applied, so
the color check can verify what is really on screen.

Uses Playwright with a browser that is already installed (Edge or Chrome),
so nothing has to be downloaded. All network access is blocked while a slide
is being checked.
"""
from __future__ import annotations

import base64
import hashlib
import io
import re
from pathlib import Path

from PIL import Image

from .. import config
from ..diagram_render import SLIDE_PRINT

MEASURE_JS = r"""
([W, H, MIN_FONT]) => {
  const out = {overflow: [], overlaps: [], clipped: [], small: [], colors: [], page: null, scrolls: [], tiny: [], figures: []};
  const MEDIA = new Set(['IMG', 'SVG', 'CANVAS', 'VIDEO', 'TABLE', 'IFRAME']);
  const describe = el => {
    let name = el.tagName.toLowerCase();
    if (el.id) name += '#' + el.id;
    const cls = (el.getAttribute('class') || '').trim().split(/\s+/).filter(Boolean).slice(0, 2);
    if (cls.length) name += '.' + cls.join('.');
    const text = (el.textContent || '').trim().replace(/\s+/g, ' ').slice(0, 40);
    if (text) name += ' "' + text + '"';
    /* A lesson page numbers its sections, so a finding can say which section of the plan it is in. */
    const section = el.closest('[data-section]');
    return section ? name + ' in section ' + section.dataset.section : name;
  };
  const hasOwnText = el => Array.from(el.childNodes).some(
    n => n.nodeType === 3 && n.textContent.trim().length > 0);
  const insideSvg = el => el.closest('svg') !== null && el.tagName.toUpperCase() !== 'SVG';

  const doc = document.documentElement;
  const pageW = Math.max(doc.scrollWidth, document.body ? document.body.scrollWidth : 0);
  const pageH = Math.max(doc.scrollHeight, document.body ? document.body.scrollHeight : 0);
  // Only a page that can really scroll counts. With overflow hidden on html or body
  // nothing scrolls, and content outside the slide is caught element by element below.
  const rootStyle = getComputedStyle(doc);
  const bodyStyle = document.body ? getComputedStyle(document.body) : rootStyle;
  const scrolls = axis => {
    const value = rootStyle['overflow' + axis] !== 'visible' ? rootStyle['overflow' + axis] : bodyStyle['overflow' + axis];
    return value !== 'hidden' && value !== 'clip';
  };
  if ((scrolls('X') && pageW > W + 2) || (scrolls('Y') && pageH > H + 2)) out.page = {width: pageW, height: pageH};

  const items = [];
  const all = Array.from(document.body ? document.body.querySelectorAll('*') : []).slice(0, 3000);
  const seenColor = new Set();
  const addColor = (prop, value, el) => {
    if (!value || value === 'none' || value === 'transparent') return;
    const key = prop + '|' + value;
    if (seenColor.has(key) || seenColor.size > 200) return;
    seenColor.add(key);
    out.colors.push({prop: prop, color: value, where: describe(el)});
  };

  if (document.body) {
    const bs = getComputedStyle(document.body);
    addColor('background-color', bs.backgroundColor, document.body);
    addColor('background-color', getComputedStyle(doc).backgroundColor, doc);
  }

  for (const el of all) {
    const tag = el.tagName.toUpperCase();
    if (tag === 'SCRIPT' || tag === 'STYLE' || tag === 'BR') continue;
    const style = getComputedStyle(el);
    if (style.display === 'none') continue;
    // The "AI image" badge sits on its picture on purpose, in small type, as a credit line: it is
    // not slide content, so it is neither an overlap nor small text (failure matrix row 163).
    if (el.closest('.ai-image')) continue;
    const box = el.getBoundingClientRect();
    if (box.width < 1 || box.height < 1) continue;
    const ownText = hasOwnText(el);
    const svgChild = insideSvg(el);

    // colors as rendered
    if (ownText) addColor(svgChild ? 'fill' : 'color', svgChild ? style.fill : style.color, el);
    addColor('background-color', style.backgroundColor, el);
    for (const side of ['Top', 'Right', 'Bottom', 'Left']) {
      if (parseFloat(style['border' + side + 'Width']) > 0 && style['border' + side + 'Style'] !== 'none') {
        addColor('border-color', style['border' + side + 'Color'], el);
      }
    }
    if (svgChild && !ownText) {
      addColor('fill', style.fill, el);
      if (parseFloat(style.strokeWidth) > 0) addColor('stroke', style.stroke, el);
    }

    // The lines joining the boxes of a diagram slide (smart.py: a cycle's ring, a hub's spokes) lie under
    // the boxes, drawn by code; the whole drawing is one box as big as the diagram, so it "overlapped"
    // every point. Its colours are checked above; where its boxes go is tested in Python (no two meet).
    if (tag === 'SVG' && el.classList.contains('connectors')) continue;

    // clipped or scrolling boxes. A box the page made to scroll sideways on purpose (data-scroll="x",
    // a wide equation on a phone) is reported apart, as long as nothing is cut off from top to bottom.
    if (el !== document.body && !svgChild && ['hidden', 'clip', 'auto', 'scroll'].some(
        v => style.overflowX === v || style.overflowY === v)) {
      const tall = el.scrollHeight > el.clientHeight + 2, wide = el.scrollWidth > el.clientWidth + 2;
      if (wide && !tall && el.getAttribute('data-scroll') === 'x') out.scrolls.push(describe(el));
      else if (tall || wide) out.clipped.push(describe(el));
    }
    // Inside such a box only the part on screen counts.
    const scroller = el.parentElement ? el.parentElement.closest('[data-scroll="x"]') : null;
    const view = scroller ? scroller.getBoundingClientRect() : null;

    // content boxes used for the overflow and overlap tests
    let rect = null;
    if (MEDIA.has(tag) && !svgChild) {
      rect = box;
    } else if (ownText) {
      const range = document.createRange();
      range.selectNodeContents(el);
      rect = range.getBoundingClientRect();
      if (rect.width < 1 || rect.height < 1) rect = box;
      // Spaces at the end of a wrapped line of preserved text hang past the box and are not seen: a
      // table printed in a code panel "reached 638 px" on a 390 px phone while the panel, 358 px wide,
      // showed every line (run 4ef6f323b279, row 304). Text that does not overflow its box stays in it.
      else if (/^(pre-wrap|break-spaces)$/.test(style.whiteSpace) && el.scrollWidth <= el.clientWidth + 1) {
        rect = {left: Math.max(rect.left, box.left), right: Math.min(rect.right, box.right), top: rect.top,
                bottom: rect.bottom, width: Math.min(rect.right, box.right) - Math.max(rect.left, box.left),
                height: rect.height};
      }
      // SVG text shrinks with its drawing, so its size on screen is the font size times the drawing's scale.
      const ctm = svgChild && el.getScreenCTM ? el.getScreenCTM() : null;
      // Indices and limits in an equation are smaller by design, so an equation is measured at its own size.
      const math = el.closest('math');
      const size = math ? parseFloat(getComputedStyle(math).fontSize)
                        : parseFloat(style.fontSize) * (ctm ? Math.hypot(ctm.a, ctm.b) : 1);
      if (size && size < MIN_FONT && style.visibility !== 'hidden') {
        out.small.push(describe(el) + ' at ' + size.toFixed(1) + 'px');
      }
    }
    if (!rect) continue;
    if (view) {
      const l = Math.max(rect.left, view.left), r = Math.min(rect.right, view.right);
      if (r - l < 1) continue;
      rect = {left: l, right: r, top: rect.top, bottom: rect.bottom, width: r - l, height: rect.height};
    }
    if (rect.right > W + 2 || rect.bottom > H + 2 || rect.left < -2 || rect.top < -2) {
      out.overflow.push(describe(el) + ' reaches ' + Math.round(rect.right) + ' x ' + Math.round(rect.bottom));
    }
    // Inline text of one paragraph flows one piece after another and can not overlap, but a piece that
    // wraps has a box over both lines: the string of a code line at 390 px "overlapped" its quote (row 271).
    let block = null;
    if (!svgChild && style.display === 'inline') {
      block = el.parentElement;
      while (block && getComputedStyle(block).display === 'inline') block = block.parentElement;
    }
    items.push({el: el, svg: svgChild, l: rect.left, t: rect.top, r: rect.right, b: rect.bottom,
                area: rect.width * rect.height, block: block});
  }

  // A slide's picture squeezed by the text around it (CENG415 ch1 creative slide 17, row 199).
  for (const img of Array.from(document.querySelectorAll('.fig[data-figure] > img'))) {
    const box = img.getBoundingClientRect();
    const figure = img.parentElement.getAttribute('data-figure');
    if (img.getClientRects().length) out.figures.push({id: figure, width: box.width, height: box.height});
    // Squeezed to nothing counts too; a picture hidden on purpose (display none) does not. A picture
    // that is thin or small itself (a banner of text, an icon) is not squeezed while it keeps at least
    // half the width it has, or could have (CENG415 ch3 slide 39, row 201).
    const room = Math.min(img.naturalWidth || img.width || 0, 1000);
    if (img.getClientRects().length && (box.height < 90 || box.width < 120) && box.width < room / 2) {
      out.tiny.push(figure + ' is ' + Math.round(box.width) + ' x '
                    + Math.round(box.height) + ' px');
    }
  }

  // Guard footer and top-right logo chrome against ALL content boxes (figures, cards, SmartArt
  // diagrams, tables, callouts, and bullets) — never allow a card or diagram to collide with the footer.
  const feet = Array.from(document.querySelectorAll('div.foot-course, div.pageno, img.foot-logo, img.head-logo'));
  const hasFooter = feet.some(f => !f.classList.contains('head-logo') && f.getClientRects().length);
  const isCover = !!document.querySelector('.cover');
  const safeBottom = (hasFooter && !isCover) ? H - 38 : H - 4;
  const contentBoxes = Array.from(document.querySelectorAll(
    '.fig, ul.cards > li, .dia, .dia li, .rows > li, .callout, table, .col, .answer, .bridge, .content > ul > li, .content > ol > li, .content > p'
  ));
  for (const boxEl of contentBoxes) {
    if (!boxEl.getClientRects().length) continue;
    const bs = getComputedStyle(boxEl);
    if (bs.display === 'none' || bs.visibility === 'hidden') continue;
    const f = boxEl.getBoundingClientRect();
    if (f.width < 1 || f.height < 1) continue;
    // Enforce clean bottom safe zone above footer on content slides.
    if (hasFooter && !isCover && f.bottom > safeBottom + 2) {
      out.overflow.push(describe(boxEl) + ' intrudes into footer band at y=' + Math.round(f.bottom) + ' (limit ' + safeBottom + ')');
    }
    for (const foot of feet) {
      if (boxEl.contains(foot) || foot.contains(boxEl)) continue;
      const g = foot.getBoundingClientRect();
      if (Math.min(f.right, g.right) - Math.max(f.left, g.left) > 1 && Math.min(f.bottom, g.bottom) - Math.max(f.top, g.top) > 1) {
        out.overlaps.push(describe(boxEl) + '  overlaps  ' + describe(foot));
      }
    }
  }

  // Diagram-specific safety rules: (1) no two SmartArt diagram nodes may overlap each other or a figure;
  // (2) text inside cards and SmartArt diagram boxes must fit without clipping or spilling outside.
  const diaNodes = Array.from(document.querySelectorAll('.dia li, .dia .hub-center')).filter(el => el.getClientRects().length);
  for (let i = 0; i < diaNodes.length; i++) {
    const a = diaNodes[i].getBoundingClientRect();
    for (let j = i + 1; j < diaNodes.length; j++) {
      if (diaNodes[i].contains(diaNodes[j]) || diaNodes[j].contains(diaNodes[i])) continue;
      const b = diaNodes[j].getBoundingClientRect();
      const ow = Math.min(a.right, b.right) - Math.max(a.left, b.left);
      const oh = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
      if (ow > 2 && oh > 2) {
        out.overlaps.push('diagram node ' + describe(diaNodes[i]) + '  overlaps  ' + describe(diaNodes[j]));
      }
    }
    for (const fig of Array.from(document.querySelectorAll('.fig'))) {
      if (!fig.getClientRects().length || diaNodes[i].contains(fig) || fig.contains(diaNodes[i])) continue;
      const fb = fig.getBoundingClientRect();
      const ow = Math.min(a.right, fb.right) - Math.max(a.left, fb.left);
      const oh = Math.min(a.bottom, fb.bottom) - Math.max(a.top, fb.top);
      if (ow > 2 && oh > 2) {
        out.overlaps.push('diagram node ' + describe(diaNodes[i]) + '  overlaps  ' + describe(fig));
      }
    }
  }
  for (const boxEl of Array.from(document.querySelectorAll('ul.cards > li, .dia li, .rows > li, .callout'))) {
    if (!boxEl.getClientRects().length) continue;
    let contentWidth = boxEl.scrollWidth;
    if (boxEl.matches('.dia .process > li')) {
      // The connector is a pseudo-element painted in the gap between steps. Measure real
      // contents horizontally so the connector cannot look like clipped text.
      const bounds = boxEl.getBoundingClientRect();
      const range = document.createRange();
      range.selectNodeContents(boxEl);
      const text = range.getBoundingClientRect();
      contentWidth = boxEl.clientWidth + Math.max(0, bounds.left - text.left, text.right - bounds.right);
    }
    if (boxEl.scrollHeight > boxEl.clientHeight + 3 || contentWidth > boxEl.clientWidth + 3) {
      const desc = describe(boxEl) + ' text overflows box (' + Math.round(contentWidth) + 'x' + Math.round(boxEl.scrollHeight) + ' > ' + Math.round(boxEl.clientWidth) + 'x' + Math.round(boxEl.clientHeight) + ')';
      if (!out.clipped.includes(desc)) out.clipped.push(desc);
    }
  }

  for (let i = 0; i < items.length && out.overlaps.length < 25; i++) {
    for (let j = i + 1; j < items.length; j++) {
      const a = items[i], b = items[j];
      if (a.el.contains(b.el) || b.el.contains(a.el)) continue;
      if (a.block && a.block === b.block) continue;
      // An accent sits on its letter by design: the hat of y-hat "overlapped" the y (EECE 490 C4
      // slides 96, 114 and 119, row 319).
      const accent = a.el.closest('mover, munder, munderover');
      if (accent && accent === b.el.closest('mover, munder, munderover')) continue;
      // Chromium's text ranges can extend past the fraction bar even though the glyphs fit.
      // Keep checking the fraction against its surroundings and items within each operand.
      const fraction = a.el.closest('mfrac');
      if (fraction && fraction === b.el.closest('mfrac')
          && fraction.firstElementChild.contains(a.el) !== fraction.firstElementChild.contains(b.el)) continue;
      const w =Math.min(a.r, b.r) - Math.max(a.l, b.l);
      const h = Math.min(a.b, b.b) - Math.max(a.t, b.t);
      if (w <= 1 || h <= 1) continue;
      const shared = w * h;
      if (shared > 40 && shared > 0.15 * Math.min(a.area, b.area)) {
        out.overlaps.push(describe(a.el) + '  overlaps  ' + describe(b.el));
        if (out.overlaps.length >= 25) break;
      }
    }
  }
  return out;
}
"""


_BLANKS: dict[str, str] = {}   # {hash of a picture: its blank}
_PICTURE_URI = re.compile(r"data:image/(?:png|jpeg|jpg|webp|gif);base64,([A-Za-z0-9+/=]+)")


def light_pictures(html: str) -> str:
    """The page with each embedded picture swapped for a blank one of the same size, to measure it.

    The layout only needs a picture's size, and the browser spent 8.5 of its 8.8 seconds loading a
    lecture of 185 screens on its 128 pictures, 55 MB of them (run f80fdf29bc26, row 356). A picture
    that can not be read is left as it is. The blanks are kept, by a hash of the picture: an edit
    measures its page up to six times, and the API process makes many edits (row 358)."""

    def blank(match: re.Match) -> str:
        data = match.group(1)
        key = hashlib.sha1(data.encode()).hexdigest()
        if key not in _BLANKS:
            try:
                with Image.open(io.BytesIO(base64.b64decode(data))) as picture:
                    width, height = picture.size
            except Exception:  # noqa: BLE001 - measured as it is
                return match.group(0)
            svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}"/>'
            if len(_BLANKS) > 5000:
                _BLANKS.clear()
            _BLANKS[key] = "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()
        return _BLANKS[key]

    return _PICTURE_URI.sub(blank, html)


class LayoutChecker:
    """Opens one browser for a whole run. Use as a context manager."""

    def __init__(self) -> None:
        self.available = False
        self.reason = ""
        self.browser_name = ""
        self._playwright = None
        self._browser = None
        self._page = None
        self._sharp = None
        self.blocked: list[str] = []

    def __enter__(self) -> "LayoutChecker":
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            self.reason = "Playwright is not installed"
            return self
        try:
            self._playwright = sync_playwright().start()
        except Exception as error:  # noqa: BLE001
            self.reason = f"Playwright could not start: {error}"
            return self
        errors = []
        for channel in ("msedge", "chrome", None):
            try:
                if channel:
                    self._browser = self._playwright.chromium.launch(channel=channel, headless=True)
                else:
                    self._browser = self._playwright.chromium.launch(headless=True)
                self.browser_name = channel or "chromium"
                break
            except Exception as error:  # noqa: BLE001
                errors.append(f"{channel or 'chromium'}: {str(error).splitlines()[0]}")
        if not self._browser:
            self.reason = "No browser could be started (" + "; ".join(errors) + ")"
            self._playwright.stop()
            self._playwright = None
            return self
        context = self._browser.new_context(
            viewport={"width": config.SLIDE_WIDTH, "height": config.SLIDE_HEIGHT},
            java_script_enabled=True,
        )
        context.route("**/*", self._block)
        self._context = context
        self._page = context.new_page()
        self.available = True
        return self

    def _fresh_page(self):
        """A new tab for one chapter page. Papermorph's engine declares top-level names (const $, BEATS...),
        and loading a second page into the same tab keeps the first one's, so the engine would fail."""
        return self._context.new_page()

    def _block(self, route) -> None:
        url = route.request.url
        if url.startswith(("data:", "about:", "blob:")):
            route.continue_()
            return
        self.blocked.append(url[:200])
        route.abort()

    def __exit__(self, *exc) -> None:
        try:
            if self._browser:
                self._browser.close()
            if self._playwright:
                self._playwright.stop()
        except Exception:  # noqa: BLE001
            pass

    def measure(self, html: str, min_font_px: int, width: int | None = None, free_height: bool = False,
                mark: str = "", probe: str = "", shoot: bool = True) -> tuple[dict | None, bytes | None, list[str]]:
        """Return (measurements, screenshot png, blocked urls).

        The defaults measure a fixed 1280 by 720 slide. A lesson page passes its own
        `width`, `free_height=True` (the page may be as tall as it likes, only sideways
        overflow counts) and `mark`, a class set on <html> before measuring so the page
        can lay out its hidden parts. `probe` is a JavaScript function run on the page as
        a reader sees it, before `mark` is set. Its result is returned as data["probe"]. With
        `shoot` False no screenshot is taken (None is returned for it).
        """
        if not self.available:
            return None, None, []
        self.blocked = []
        width = width or config.SLIDE_WIDTH
        self._page.set_viewport_size({"width": width, "height": config.SLIDE_HEIGHT})
        self._page.set_content(html, wait_until="load", timeout=15000)
        self._page.wait_for_timeout(120)
        shot = self._page.screenshot(type="png", full_page=free_height) if shoot else None
        probed = self._page.evaluate(probe) if probe else None
        if mark:
            self._page.evaluate("name => document.documentElement.classList.add(name)", mark)
        height = 10_000_000 if free_height else config.SLIDE_HEIGHT
        data = self._page.evaluate(MEASURE_JS, [width, height, min_font_px])
        data["probe"] = probed
        return data, shot, list(dict.fromkeys(self.blocked))


    def slide_parts(self, html: str, script: str) -> tuple[dict, dict[int, tuple[bytes, tuple]]]:
        """Run `script` on a 1280 by 720 slide, then picture the parts it marked.

        For the editable PowerPoint download. The script returns what is on the slide and marks
        each part that is kept as a picture (a drawn diagram, a chart) as an item
        {"kind": "shot", "n": n, "box": [left, top, width, height]}. Returns (data, {n: (png, (left, top, width, height))}),
        each box cut to the slide. The pictures are taken at
        twice the page's resolution, so they stay sharp on a large screen. Buttons are hidden
        first: a slide in PowerPoint can not run them. Raises RuntimeError with no browser.
        """
        if not self.available:
            raise RuntimeError(self.reason or "No browser is available to read the slide")
        if self._sharp is None:
            context = self._browser.new_context(
                viewport={"width": config.SLIDE_WIDTH, "height": config.SLIDE_HEIGHT},
                device_scale_factor=2, java_script_enabled=True,
            )
            context.route("**/*", self._block)
            self._sharp = context.new_page()
        page = self._sharp
        page.set_content(html, wait_until="load", timeout=15000)
        page.add_style_tag(content="button,input,select{visibility:hidden!important}")
        page.wait_for_timeout(120)
        data = page.evaluate(script)
        shots: dict[int, tuple[bytes, tuple]] = {}
        for item in data.get("items", []):
            if item.get("kind") != "shot":
                continue
            number, box = int(item["n"]), item["box"]
            left, top = max(box[0], 0), max(box[1], 0)
            width = min(box[0] + box[2], config.SLIDE_WIDTH) - left
            height = min(box[1] + box[3], config.SLIDE_HEIGHT) - top
            if width >= 1 and height >= 1:
                shots[number] = (page.screenshot(
                    type="png", clip={"x": left, "y": top, "width": width, "height": height}),
                    (left, top, width, height))
        return data, shots

    def pdf(self, html: str, slide: bool) -> tuple[bytes, dict]:
        """The page printed to PDF as the browser prints it, and what was on it.

        A template slide prints on one 1280 by 720 page, its charts as they look on screen
        (SLIDE_PRINT, added here too for slides saved before it). A lesson prints on A4 pages, using its
        print styles: every screen and hidden part shown, buttons and sliders hidden, and each
        chart with its table of numbers. Returns (pdf bytes, {"figures": ids shown, "hidden": ids
        placed but not shown in print}). Raises RuntimeError when no browser is available.
        """
        if not self.available:
            raise RuntimeError(self.reason or "No browser is available to print the page")
        self._page.set_viewport_size({"width": config.SLIDE_WIDTH, "height": config.SLIDE_HEIGHT})
        self._page.set_content(html, wait_until="load", timeout=15000)
        if slide:
            # Slides saved before SLIDE_PRINT was part of every slide print the same way.
            self._page.add_style_tag(content=SLIDE_PRINT)
        self._page.emulate_media(media="print")
        try:
            seen = self._page.evaluate(PRINT_PROBE)
            if slide:
                data = self._page.pdf(width=f"{config.SLIDE_WIDTH}px", height=f"{config.SLIDE_HEIGHT}px",
                                      print_background=True, page_ranges="1")
            else:
                data = self._page.pdf(format="A4", print_background=True,
                                      margin={"top": "12mm", "bottom": "12mm", "left": "12mm", "right": "12mm"})
        finally:
            self._page.emulate_media(media="screen")
        return data, seen

    @staticmethod
    def _load_chapter(page, html: str | Path) -> None:
        if isinstance(html, Path):
            url = html.resolve().as_uri()
            page.route(url, lambda route: route.continue_())
            page.goto(url, wait_until="domcontentloaded", timeout=30000)
        else:
            page.set_content(html, wait_until="load", timeout=30000)

    def probe_page(self, html: str | Path, script: str, argument: object) -> object:
        """Load `html` at 1280 by 720 and return what the fixed `script` (our code) finds on it."""
        if not self.available:
            raise RuntimeError(self.reason or "No browser is available to check the page")
        page = self._fresh_page()
        try:
            page.set_viewport_size({"width": 1600, "height": 960})
            self._load_chapter(page, html)
            return page.evaluate(script, argument)
        finally:
            page.close()

    # Papermorph's engine (video_assets/papermorph): rebuild beat b, then draw the frame at time t.
    SEEK_JS = "([b, t]) => { if (window.__beat !== b) { seek(b, false); window.__beat = b; } P.t = t; evalTo(t); }"

    def film(self, html: str | Path, frames, on_frame) -> None:
        """Draw the chapter page's stage (1600 by 900) at each (beat, time) of `frames` with the engine's
        seek() and evalTo(), and hand each picture (JPEG) to `on_frame`, for the MP4 of a chapter (video.py).
        The times of one beat go forward, so the beat is built once and its tweens run on."""
        if not self.available:
            raise RuntimeError(self.reason or "No browser is available to film the video")
        page = self._fresh_page()
        try:
            page.set_viewport_size({"width": 1600, "height": 960})
            self._load_chapter(page, html)
            page.evaluate("() => { window.__beat = -1; const c = document.getElementById('cover'); if (c) c.hidden = true; }")
            # The capture page puts the stage unscaled at the top left (video_render.page, capture=True).
            # A screenshot of the element waited for it to stand still, and the engine's own CSS animations
            # made that time out while filming a real chapter: a fixed area, CSS animations off, no waiting.
            stage = {"x": 0, "y": 0, "width": 1600, "height": 900}
            for beat, at in frames:
                page.evaluate(self.SEEK_JS, [beat, at])
                on_frame(page.screenshot(type="jpeg", quality=90, clip=stage, animations="disabled"))
        finally:
            page.close()

    def shoot(self, html: str, script: str, argument: object) -> tuple[bytes, object]:
        """The page at 1280 by 720 after the fixed `script` (code, never model output) ran on it with
        `argument`: (PNG of the screen, what the script returned). Used for the frames of a chapter
        video (video.py), which checks the returned data for blank frames. Raises RuntimeError with no browser."""
        if not self.available:
            raise RuntimeError(self.reason or "No browser is available to draw the frames")
        self._page.set_viewport_size({"width": config.SLIDE_WIDTH, "height": config.SLIDE_HEIGHT})
        self._page.set_content(html, wait_until="load", timeout=15000)
        seen = self._page.evaluate(script, argument)
        self._page.wait_for_timeout(60)
        return self._page.screenshot(type="png"), seen


PRINT_PROBE = r"""
() => {
  const shown = [], hidden = [];
  for (const el of document.querySelectorAll('[data-figure]')) {
    const box = el.getBoundingClientRect();
    (box.width > 1 && box.height > 1 ? shown : hidden).push(el.getAttribute('data-figure'));
  }
  return {figures: shown, hidden: hidden};
}
"""


def check_layout(data: dict | None, blocked: list[str], reason: str = "") -> dict:
    """Turn raw measurements into a check result."""
    if data is None:
        return {
            "name": "layout", "label": "Layout fits and nothing overlaps", "status": "skipped",
            "summary": reason or "Browser check not available", "findings": [],
        }
    findings: list[dict] = []
    if data.get("page"):
        page = data["page"]
        findings.append({"kind": "overflow",
                         "detail": f"The page is {page['width']} x {page['height']} pixels and scrolls. "
                                   f"A slide must fit in {config.SLIDE_WIDTH} x {config.SLIDE_HEIGHT}."})
    findings += [{"kind": "overflow", "detail": f"Outside the slide: {item}"} for item in data["overflow"][:10]]
    findings += [{"kind": "overlap", "detail": item} for item in data["overlaps"][:10]]
    findings += [{"kind": "clipped", "detail": f"Content is cut off or scrolls inside {item}"}
                 for item in (data["clipped"] + data.get("scrolls", []))[:10]]
    findings += [{"kind": "small_text", "detail": f"Text too small: {item}"} for item in data["small"][:10]]
    findings += [{"kind": "small_figure", "detail": f"A picture has almost no room: {item}"}
                 for item in data.get("tiny", [])[:10]]
    findings += [{"kind": "external", "detail": f"Tried to load an external file: {url}"} for url in blocked[:10]]

    counts: dict[str, int] = {}
    for finding in findings:
        counts[finding["kind"]] = counts.get(finding["kind"], 0) + 1
    summary = ", ".join(f"{count} {kind.replace('_', ' ')}" for kind, count in counts.items())
    return {
        "name": "layout", "label": "Layout fits and nothing overlaps",
        "status": "fail" if findings else "pass",
        "summary": summary or "Everything fits inside the slide with no overlaps",
        "findings": findings,
    }


_FOOTER = ("div.foot-course", "div.pageno", "img.foot-logo")


def diagram_trouble(check: dict) -> bool:
    """Whether a rebuilt diagram does not fit its place: it covers other text, or its labels shrank below
    the smallest font. EENG798S C2 slide 90 had a flow below two columns that covered the line above it
    (run e73dd14f7b4e, row 350). The diagram's own picture shrinks to fit instead."""
    return any(finding["kind"] in ("overlap", "small_text") and ".dg-" in finding["detail"]
               for finding in check.get("findings", []))


def has_overflow(check: dict) -> bool:
    """Whether the content is too big for the slide, so auto fit should shrink it. Text that runs into
    the footer is reported as an overlap with it, not as overflow, so auto fit stopped at 90% and the
    dense slides 21 and 26 of CENG415 ch1 kept their last lines over the course footer (row 172)."""
    # A squeezed picture gets its room back when the text around it shrinks (row 199).
    return any(finding["kind"] in ("overflow", "clipped", "small_figure")
               or (finding["kind"] == "overlap" and any(part in finding["detail"] for part in _FOOTER))
               for finding in check.get("findings", []))
