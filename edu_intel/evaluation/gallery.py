"""Make a local gallery of the scene-level validated held-out replay."""
from __future__ import annotations

import argparse
from html import escape
import json
from pathlib import Path

from edu_intel.evaluation.heldout import HERE


def create_gallery(out: Path) -> dict:
    from playwright.sync_api import sync_playwright

    results = json.loads((out / "results.json").read_text(encoding="utf-8"))
    runtime = (HERE.parent / "prototypes/runtime/compose.js").read_text(encoding="utf-8")
    frames = out / "frames"
    frames.mkdir(exist_ok=True)
    report = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        errors: list[str] = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        for deck in results:
            for row in deck["scenes"]:
                if not row["renderable"]:
                    continue
                path = out / deck["deck"] / f"{row['step']}.json"
                spec = json.loads(path.read_text(encoding="utf-8"))
                key = f"{deck['deck']}-{row['step']}"
                player = frames / f"{key}.html"
                # Embedded JSON can contain deck text. Escape the script terminator before insertion.
                data = json.dumps(spec, ensure_ascii=True).replace("<", r"\u003c")
                player.write_text(
                    '<!doctype html><html lang="en"><meta charset="utf-8">'
                    '<meta http-equiv="Content-Security-Policy" content="default-src '
                    "'none'; script-src 'unsafe-inline' 'unsafe-eval'; style-src 'unsafe-inline'; "
                    "base-uri 'none'; connect-src 'none'\">"
                    f'<title>{escape(spec["title"])}</title>'
                    '<style>body{margin:0;background:#0d151c;color:white;font:16px system-ui}'
                    'svg{display:block}.bar{display:flex;gap:12px;padding:12px}.scrub{flex:1}</style>'
                    f'<main id="host"></main><script>{runtime}</script><script>'
                    f"SlideShiftCompose.mount(document.getElementById('host'),{data},{{theme:'paper'}});"
                    '</script></html>',
                    encoding="utf-8",
                )
                errors.clear()
                page.goto(player.as_uri(), wait_until="load")
                if errors:
                    raise RuntimeError(f"{key}: {errors}")
                details = page.evaluate("""() => {
                    const comp = window.__composition;
                    if (!comp) return null;
                    comp.render(comp.total * .8);
                    return {seconds: comp.total, text: document.querySelectorAll('svg text').length};
                }""")
                if errors or not details or details["seconds"] <= 0 or not details["text"]:
                    raise RuntimeError(f"{key} did not draw a representative frame: {errors}")
                page.locator("svg").screenshot(path=frames / f"{key}.png")
                report.append({"key": key, "deck": deck["title"], "title": spec["title"], **details})
        browser.close()
    (out / "rendered.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    cards = [
        f'<article><a href="frames/{escape(row["key"])}.html">'
        f'<img loading="lazy" src="frames/{escape(row["key"])}.png" alt="">'
        f'<h2>{escape(row["title"])}</h2></a><p>{escape(row["deck"])}</p></article>'
        for row in report
    ]
    (out / "gallery.html").write_text(
        '<!doctype html><html lang="en"><meta charset="utf-8"><title>SlideShift held-out replay</title>'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<style>body{font:16px system-ui;background:#f3f6fa;color:#152839;margin:32px}'
        'main{display:grid;grid-template-columns:repeat(auto-fit,minmax(290px,1fr));gap:18px}'
        'article{background:white;border:1px solid #dce6ef;border-radius:10px;overflow:hidden}'
        'img{width:100%;aspect-ratio:16/9;object-fit:cover}h2,p{padding:0 14px}h2{font-size:1.15rem}'
        'a{color:#124877}h1{margin-bottom:0.4em}</style>'
        '<h1>SlideShift held-out replay</h1><p>Saved model replies. Select a scene to play or scrub its '
        'animation using the prototype timing estimate.</p><main>'
        + "".join(cards) + "</main></html>",
        encoding="utf-8",
    )
    return {"captured_frames": len(report)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("replay_output", type=Path)
    print(create_gallery(parser.parse_args().replay_output.resolve()))


if __name__ == "__main__":
    main()
