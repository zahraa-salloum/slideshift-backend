# SlideShift template rules

<!-- The instructions of pipeline/template_ai.py. Kept in step with template_check.py: a rule
     here that the check does not test is a wish, not a rule. -->

## What a template is

A SlideShift template is **only a layer of CSS** added after SlideShift's own stylesheet. The HTML never
changes: the same classes, the same layouts, the same text. A template changes how things look, never
what is on the page. Every template must pass the same automatic checks as the built in ones.

There are two kinds:

- **Slide template**: styles a 1280 x 720 slide (the cover, section dividers, 8 text layouts, figures and
  code panels, and 8 diagrams, all listed below). Printed, exported to PDF and PowerPoint.
- **Lesson template**: styles an interactive lecture shown one screen at a time on phones (390 px wide),
  tablets (768) and laptops (1280), with Previous and Next buttons.

## What to give back

For each template:

1. **id**: lowercase, letters, digits, - or _ (for example `ribbon`)
2. **name**: one or two words (for example `Ribbon`)
3. **description**: one sentence a lecturer reads in the template list
4. **css**: the CSS layer only. No HTML, no JavaScript, no explanation inside the CSS.

## Colours: the most important rule

Use **only these CSS variables** for every colour (text, backgrounds, borders, shadows, gradients):

| Variable | What it is |
|---|---|
| `var(--primary)` | the course's main colour |
| `var(--accent)` | the course's second colour |
| `var(--text)` | the text colour |
| `var(--background)` | the page background |
| `var(--primary-soft)` | main colour, about 8% see through (tinted boxes) |
| `var(--accent-soft)` | second colour, about 20% see through |
| `var(--line)` | text colour, about 16% see through (thin lines) |
| `var(--surface)` | main colour, about 4% see through (quiet panels) |
| `var(--primary-line)` | main colour, about 30% see through (borders) |
| `var(--muted)` | text colour, about 72% see through (quieter text) |

Slide and lesson templates have all of them. Any other `var(--...)` is refused unless the template defines
it itself: an unknown variable falls back to another colour and can make text disappear.

- `transparent` is fine. `opacity` is fine.
- **Never** write a colour code (`#fff`, `rgb(...)`, `hsl(...)`) or a colour name (`white`, `black`, `red`...).
  The lecturer's course colours replace the variables, so the template must look good with ANY palette,
  including a dark one (light text on a dark background). Text sits on `--background` or `--primary-soft`
  with `--text`, or on `--primary` with `--background`.
- **Change a background, change its text colour too.** The lecture's hero and the slide cover are built as
  `--primary` with `--background` text. Give `.hero` or `.cover` a light background (`--primary-soft`,
  `--background`, `--surface`) and you must also set `color:var(--text)` on it and on its `h1`, `p` and
  course line, or the title turns white on white.

## Hard rules (a template that breaks one is refused)

1. **No added words.** `content:` may only be `""` (an empty shape), `none`, a counter
   (`counter(step)`, `counter(step, upper-alpha)`), or arrow and quote marks
   (`"\2190"`, `"\2192"`, `"\201C"`). Never a word.
2. **Never hide content.** No `display:none`, `visibility:hidden`, `opacity:0`, `font-size:0`, zero height,
   text the same colour as its background, or `clip`/`overflow:hidden` on anything that holds text.
   (Hiding `.strip` on slides is allowed: it holds no text.)
3. **Nothing from outside.** No `@import`, no `url(...)`, no `@font-face`, no web fonts. Do not set `font-family`.
4. **Text stays readable.** No text smaller than 14 px. Slide text uses `em` sizes (the base is 24 px and
   shrinks to fit), so keep body text at 0.85em or more.
5. **Everything fits.** Slides are exactly 1280 x 720: nothing may reach past the edges, and no text may
   overlap other text or a picture. Lessons must fit 390 px wide phones: no fixed widths over 360 px,
   no sideways scrolling.
6. **Decorations are pseudo elements or backgrounds.** Circles, ribbons, stripes and corners go in `::before`
   or `::after` with `content:""`, or in `background` gradients of the variables. Keep them behind or beside
   the text (use `position:relative;z-index:1` on the text if a shape sits under it).
7. **Do not change the layout logic.** Do not change `display`, `grid-template-*` or `position` of the main
   containers in a way that moves parts out of order or out of the slide. Spacing, borders, radius,
   backgrounds, sizes of headings and markers are yours.
8. **Never use `!important`, `position:fixed` (except the lesson `.nav`), `transform` on text, or animations
   on slides.** Lessons may use short transitions; respect `prefers-reduced-motion`.
9. **Figures get no frame.** No `border`, `outline` or `box-shadow` on `.figs`, `.fig` or their `img`: many
   pictures, charts and code panels have their own, and a second box looks broken. Radius and spacing are fine.

## Slide template: the HTML it styles

Every slide (except the cover):

```html
<body>
  <div class="strip"></div>                          <!-- 14 px colour strip at the top -->
  <div class="content">                              <!-- padding 40px 64px 0 -->
    <h1>Slide title</h1><div class="rule"></div>     <!-- title and the short rule under it -->
    ... the layout's content ...
  </div>
  <div class="foot-course">CMPS 200 · Chapter 1</div> <!-- bottom left, optional -->
  <div class="pageno">3 / 17</div>                    <!-- bottom right -->
</body>
```

The layouts (what goes inside `.content` after the title):

| Layout | HTML |
|---|---|
| Title (cover) | `<div class="cover"><h1>..</h1><div class="rule"></div><div class="subtitle">..</div></div>` (no .strip, no .content; footer and number get class `cover-pageno` too) |
| Section divider | `<div class="cover section"><h1>..</h1><div class="rule"></div></div>` (a title slide after the first; no .strip, no .content). SlideShift draws it as a plain page with a `--primary` bar on the left, not as a second cover: it wins over your `.cover`, and its `::before` and `::after` are off. Style dividers with `.cover.section` only |
| Bullets | `<ul><li>point<ul class="sub"><li>sub point</li></ul></li><li class="plain">no marker</li></ul>` |
| Steps | `<ol><li>step</li>...</ol>` (numbers come from `ol>li::before` with `counter(step)`) |
| Two column | `<div class="cols"><div class="col"><h2>heading</h2><ul>..</ul></div><div class="col">..</div></div>` |
| Table | `<p class="caption">..</p><table><tr><th>..</th></tr><tr><td>..</td></tr></table>` (`table.dense` when long) |
| Callout | `<div class="callout">key statement</div><ul>..</ul>` |
| Cards | `<ul class="cards"><li><span class="head">point</span><ul class="sub"><li>sub point</li></ul></li>..</ul>` (a grid of 2 columns, `ul.cards.three` for 3; each `li` is a box with no marker) |
| Key point | `<ul class="key"><li>the main point<div class="rule"></div><ul class="sub"><li>sub point</li></ul></li></ul>` (the main point is large, no marker) |
| Figure | `<p class="caption">..</p>` then `<div class="figs"><figure class="fig"><img></figure></div>` (`.content.below`) |
| Code | A figure: `<div class="figs"><figure class="fig diagram" data-kind="code"><div class="cb"><div class="cb-head">Python</div><pre class="cb-code"><code><span class="cb-l">one line</span>..</code></pre><pre class="cb-out">output</pre></div><div class="dg-tools"><button class="dg-btn">Copy code</button></div></figure></div>` (`.content.below`). The panel draws itself: leave `.cb` and everything in it alone |
| Quiz | `<div class="question">..</div><ol class="options"><li>..</li></ol><div class="answer"><div class="label">Answer</div><div>..</div><div class="explanation">..</div></div>` |

### The 8 diagrams

Each diagram sits in `<div class="dia">` after the title. Every point is a `<span class="pt">` (bold), with
an optional `<ul class="subs"><li>..</li></ul>` under it and sometimes an icon `<svg class="icon">` before it.

| Diagram | HTML inside `.dia` |
|---|---|
| Process | `<ol class="process"><li><span class="pt">..</span><ul class="subs">..</ul></li>..</ol>` (2 to 6 boxes in a row, numbered by `ol.process>li::before`, an arrow in `::after` between them) |
| Hexagons | `<ul class="hexagons"><li><span class="pt">..</span><ul class="subs">..</ul></li>..</ul>` (3 to 6 hexagons cut by `clip-path`) |
| Block list | `<ul class="blocks">` (or `ul.blocks.two-col`) `<li><span class="pt">..</span><ul class="subs">..</ul></li>..</ul>` (3 to 6 blocks, every second one `--accent`, every third `--primary-soft`) |
| Timeline | `<ol class="timeline"><li><div class="slot">` (or `.slot.down` under the line) `<span class="pt">..</span><ul class="subs">..</ul></div><span class="dot"></span></li>..</ol>` (the line is `.timeline::before`, `.dot.alt` every second point) |
| Cycle | `<div class="dia cycle"><svg class="lines connectors">..</svg><ul class="points"><li class="box">` (or `li.box.alt`) `<span class="pt">..</span></li>..</ul></div>` (boxes placed around an ellipse) |
| Hub | `<div class="dia hub"><svg class="lines connectors">..</svg><div class="core">centre</div><ul class="points"><li class="box">..</li>..</ul></div>` (boxes placed around the centre) |
| Pyramid | `<ol class="pyramid"><li class="lvl">` (or `li.lvl.alt`) `<span class="pt">..</span></li>..</ol>` (2 to 5 levels, each wider than the one above) |
| Matrix | `<ul class="matrix"><li class="q"><svg class="icon"></svg><span class="pt">..</span><ul class="subs">..</ul></li>..</ul>` (4 quarters, a 2 x 2 grid) |

SlideShift draws the diagrams itself, after your layer, in the course colours. The sizes and places of
the boxes are worked out for each slide and written on them (`style="left:..;top:..;width:.."` on
`.box`, `.core` and `.lvl`), and the lines in `svg.lines` are drawn to meet them. So:

- **Do not change** `position`, `left`, `top`, `width`, `height`, `transform`, `display`, `flex`, `grid-*`,
  `clip-path`, `padding` or `font-size` of `.dia`, `.dia .box`, `.dia .core`, `.pyramid>.lvl`, `.timeline`
  and its parts, `ol.process>li`, `.hexagons>li`, `.blocks>li` or `.matrix>.q`, and do not touch
  `svg.lines`. A box that moves no longer meets its line, and a box that grows covers its neighbour.
- **Keep your list rules off the diagrams.** Your markers on `ul li::before` and numbers on `ol>li::before`
  must not reach them: diagram points have no marker, and `ol.process>li::before` is the step number.
  Write list rules for `.content>ul` and `.content>ol`, or add `:not(.dia *)`, rather than for every `li`.
- **You may** set `border-radius` and `box-shadow` on the boxes (`.dia .box`, `.dia .core`,
  `ol.process>li`, `.blocks>li`, `.matrix>.q`, `.pyramid>.lvl`), and the weight of `.dia .pt`. Colours
  stay the variables; text on a `--primary` or `--accent` box keeps the colour SlideShift gives it.

Any layout may also put figures beside the text: `<div class="withfig"><div>..text..</div><div class="side"><figure class="fig">..</figure></div></div>`.
`.withfig.left` puts the figures on the left (code alternates right and left from slide to slide), and wide
figures go under the text in `.content.below`. A picture the lecturer made smaller has
`figure.fig[data-size="medium"]` or `[data-size="small"]`; keep those sizes working.

Markers today: `ul li::before` is a small square (0.5em, `--accent`), `ul.sub li::before` a hollow square,
`ol>li::before` the number. `li` has `padding-left:1.4em`.

## Lesson template: the HTML it styles

```html
<main class="wrap">
  <div class="screen"><div class="inner">                       <!-- one screen; only one shows at a time -->
    <header class="hero"><h1>Lecture title</h1><div class="rule"></div><p>subtitle</p></header>
  </div></div>
  <div class="screen"><div class="inner">
    <section class="sec"><h2><span class="n">1</span>Section heading</h2> ...component... </section>
  </div></div>
</main>
<nav class="nav"><button id="prev">Previous</button><span class="count">3 / 14</span><button id="next">Next</button></nav>
<div class="bar"></div>                                           <!-- progress line at the top -->
```

The 13 components (inside `.sec`, after the `h2`; `.lead` is an optional first line, `.card` a plain box):

| Component | Main classes |
|---|---|
| Text | `.card` with `<p>` |
| Key points | `ul.points > li` (marker is `li::before`), sub points `ul` inside |
| Reveal | `button.reveal` > `.q` (question, `+` sign from `::after`) and `.a > div` (answer) |
| Cards | `.grid > .chip` with `<b>` title |
| Flip cards | `button.flip > .faces > .face.front` and `.face.back` |
| Tabs | `.tabs > button.tab` (`.tab.active`), `.pane` (`.pane.active`) |
| Steps | `ol.timeline > li` (number circle `::before`, connecting line `::after`), `<b>` title |
| Compare | `.cols > .col` with `h3` |
| Table | `table`, `th`, `td` (stacked as cards under 600 px) |
| Quote | `figure.quote > blockquote` and `figcaption` |
| Callout | `.callout` |
| Figure | `figure.fig > img` |
| Quiz | `.question > .ask`, `button.opt` (`.opt.right`, `.opt.wrong`), `.why`, `.score` |

Screens only show one at a time when the page has the classes `slides js`: style the navigation with
`.slides.js .nav`, `.nav button`, `.nav #prev`, `.nav #next`, `.nav .count`, `.slides.js .bar`. The bar
must stay at the bottom of the screen or float there, and never cover content (screens keep 88 px free at
the bottom). Buttons keep their words (Previous, Next).

## Good ideas that stay inside the rules

- Title on a coloured band, under an underline, beside a vertical bar, in a pill, on a diagonal ribbon (gradient).
- Markers: squares, circles, hollow rings, dashes, diamonds (`transform:rotate(45deg)` on the `::before` shape only).
- Numbers in filled or outlined circles, rounded squares, or large faded numerals.
- Tables: filled header with rounded corners, zebra rows with `--primary-soft`, or only thin `--line` rules.
- Callouts: tinted card, left bar (`border-left` or `box-shadow:inset 10px 0 0 var(--accent)`), solid `--primary` block.
- Cover: big shapes in `::before` / `::after`, split backgrounds with gradients of the variables.
- Navigation: bottom bar, floating pill dock, round arrow buttons, a thick or thin progress line.

## How SlideShift tests a template before it is accepted

The full example (every slide layout, or all 13 components) is rendered in three palettes, one of them dark,
at 1280 x 720 for slides and at 390, 768 and 1280 wide for lessons. It must have: no off palette colour,
no overflow past the slide, no overlapping text, no clipped boxes, no text under 14 px, every word of the
example still on the page, and every word readable on the colour behind it (a contrast of at least 3).
