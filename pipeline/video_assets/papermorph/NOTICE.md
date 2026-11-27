# Papermorph engine in SlideShift

`engine.js` and `engine.css` are the animation engine and player of
[Papermorph](https://github.com/DozenTwelve/Papermorph) (`engine/`), MIT License
(`LICENSE`, copyright 2026 TedKaczynski). `engine.md` and `questions.md` are its
reference pages, given to the model that writes each chapter's animation.

SlideShift's changes, each marked "SlideShift change" in the file:

* `engine.js`: a beat's voice may be inside the page (`TIMINGS[id].src`, a data
  URI), so a chapter is one sandboxed HTML file with nothing loaded from outside.
* `engine.js`: the six hues of `COL` (`nat` to `real`) are read from the page's
  CSS like the board colours, so `video_render.py` sets every colour to a theme
  colour.
* `engine.js`: the button back to a book's contents is hidden (a chapter is one
  page in the app).
* `engine.css`: `volume.css` and `book.css` are not imported; the page writes
  the book settings itself.

Not used: `math.js`, MathJax, music and sound effects (`sfx`, `music`), and the
picture book helpers. The lint in `pipeline/checks/animation.py` refuses them.

To update: copy the new `engine/engine.js` and `engine/engine.css` from
Papermorph and apply the same changes (the script that made this copy checks
that each original line is found exactly once).
