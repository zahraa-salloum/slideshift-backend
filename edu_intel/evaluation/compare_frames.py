"""Before and after images: the end of a beat of an old SlideShift video, next to the new prototype of the same idea.

    python -m edu_intel.evaluation.compare_frames
"""
import io
import json
import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright

RUNS = Path("D:/Project-Agentic/slideshift-backend/data/runs")
HERE = Path(__file__).parent
SHOTS = HERE.parent / "prototypes" / "shots"
PAIRS = [  # run, keyword in the old narration, new prototype screenshot, caption
    ("6208d258b316", r"Unit Vectors|r = rx", "vector_construction", "Vector Algebra: position vector and components"),
    ("d1cb809b6390", r"0\.773", "probability_distribution", "Probability: the cumulative distribution"),
    ("8f51efa8650d", r"Rutherford|gold", "rutherford_scattering", "Atoms: Rutherford scattering"),
    ("62d97e147f54", r"diffusion|External Respiration", "gas_exchange", "Respiratory system: gas exchange"),
]


def old_frame(run: str, pattern: str) -> tuple[Image.Image, str]:
    folder = RUNS / run / "chapters" / "ch01"
    script = json.loads((folder / "script.json").read_text(encoding="utf-8"))
    index = next(i for i, b in enumerate(script) if re.search(pattern, b.get("say", ""), re.I))
    html = (folder / "video.html").read_text(encoding="utf-8")
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=True)
        page = browser.new_page(viewport={"width": 1600, "height": 960})
        page.set_content(html, wait_until="load")
        page.evaluate("() => { const c = document.getElementById('cover'); if (c) c.hidden = true; }")
        page.evaluate("(i) => { seek(i, false); }", index)
        end = page.evaluate("() => P.end")
        page.evaluate("(t) => { P.t = t; evalTo(t); }", end * 0.95)
        png = page.screenshot(clip={"x": 0, "y": 0, "width": 1600, "height": 900}, animations="disabled")
        browser.close()
    return Image.open(io.BytesIO(png)).convert("RGB"), script[index]["say"]


def main() -> None:
    font = ImageFont.truetype("segoeui.ttf", 26)
    small = ImageFont.truetype("segoeui.ttf", 19)
    for run, pattern, new, caption in PAIRS:
        before, said = old_frame(run, pattern)
        after = Image.open(next(SHOTS.glob(f"{new}_*.png"))).convert("RGB")
        w, h = 800, 450
        sheet = Image.new("RGB", (2 * w + 30, h + 130), "white")
        sheet.paste(before.resize((w, h)), (10, 80)); sheet.paste(after.resize((w, h)), (w + 20, 80))
        d = ImageDraw.Draw(sheet)
        d.text((10, 10), caption, fill="black", font=font)
        d.text((10, 48), f"Before: run {run}, current pipeline", fill="#333", font=small)
        d.text((w + 20, 48), "After: composition prototype (same concept)", fill="#333", font=small)
        d.text((10, h + 90), ("Old narration: " + said)[:150], fill="#555", font=small)
        out = HERE / "before_after" / f"{run}.png"
        sheet.save(out)
        print(out)


if __name__ == "__main__":
    main()
