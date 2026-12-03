"""The editor: review a finished run, delete slides or screens, undo, change one slide through
a prompt (with a preview to accept or reject), and download.

Everything here goes through the copied lab pipeline (pipeline/edits.py, patches.py,
export.py), so the product edits pages exactly the way the lab measured. An edit never
touches HTML by hand: it changes the plan, code builds the page again and every check runs
again. Only a prompt change calls the model, and it is checked and costed like a run.

The pipeline calls block (they render pages in a browser), so they run in a worker thread.
One edit at a time per run: a lock stops two edits racing on the same run files.
"""

import asyncio
import json
import re
import shutil
import threading
import uuid
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path
from typing import Any

import anyio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError, ConflictError, NotFoundError
from app.core.security import create_page_token
from app.models import (
    AiTextApproval,
    Course,
    Deck,
    Project,
    ProjectMode,
    ProjectStatus,
    Run,
    RunStatus,
    UsageEvent,
    UsageKind,
    User,
)
from app.schemas.editor import (
    AcceptCheckIn,
    CheckOut,
    DownloadKind,
    EditIn,
    EditorItem,
    EditorOut,
    FigureAnimateIn,
    FigureBackgroundIn,
    FigureChoiceIn,
    FigureCropIn,
    FigureCutIn,
    FigureLookIn,
    FigureNumbersIn,
    FigurePictureIn,
    LineIn,
    PatchIn,
    PatchOut,
    PictureDraftOut,
    TextField,
    TextFitOut,
    TextIn,
)
from app.services import course_logo, editor_creative, editor_figures, editor_look
from app.services.model_service import ModelService
from app.services.pipeline_runner import lesson_trace, result_state
from app.services.usage_service import UsageService

_LOCKS: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
REPEAT = 1
AI_PICTURES = "ai_pictures"  # pipeline.AI_PICTURES, the run's own waiting pictures warning
CHECK_STATUSES = {"pass", "warn", "fail", "skipped"}


class EditRejectedError(AppError):
    code = "edit_rejected"
    title = "This change can not be made"


# ----------------------------------------------------------------- reading


def _checks(raw: list[dict[str, Any]]) -> list[CheckOut]:
    return [
        CheckOut(
            name=str(c.get("name", "")),
            label=str(c.get("label", c.get("name", ""))),
            status=c.get("status") if c.get("status") in CHECK_STATUSES else "skipped",
            summary=str(c.get("summary", "")),
        )
        for c in raw
    ]


def edits_module() -> Any:
    from pipeline import edits

    return edits


def _apply_accepted(
    items: list[EditorItem], page_checks: list[CheckOut], accepted: set[tuple[str, str]]
) -> list[CheckOut]:
    """Accept anyway (row 261), in slides, creative slides and lectures alike: an accepted check
    keeps
    what it found but no longer fails its slide or screen or holds it for review. A slide that
    failed
    with no failing check (the model gave no usable reply) still fails."""
    for item in items:
        mine = {name for key, name in accepted if key == item.key}
        if not mine:
            continue
        for check in item.checks:
            check.accepted = check.name in mine and check.status in ("fail", "warn")
        open_checks = [c for c in item.checks if not c.accepted]
        had_failing = any(c.status == "fail" for c in item.checks)
        if any(c.status == "fail" for c in open_checks) or (
            item.state == "fail" and not had_failing
        ):
            continue
        item.state = (
            "review"
            if any(c.status == "warn" for c in open_checks) or item.unapproved_ai_text
            else "pass"
        )
    page = {name for key, name in accepted if key == "page"}
    return [
        check.model_copy(
            update={"accepted": check.name in page and check.status in ("fail", "warn")}
        )
        for check in page_checks
    ]


def _waiting_check(waiting: int, total: int, noun: str) -> CheckOut:
    from pipeline.pipeline import waiting_check

    raw = waiting_check(waiting, total, noun)
    return CheckOut(name=raw["name"], label=raw["label"], status="warn", summary=raw["summary"])


def _slot_waiting_check() -> CheckOut:
    from pipeline.pipeline import creative_waiting_check

    raw = creative_waiting_check()
    return CheckOut(name=raw["name"], label=raw["label"], status="warn", summary=raw["summary"])


def _unverified_check(count: int) -> CheckOut:
    one = count == 1
    return CheckOut(
        name="unverified_diagrams",
        label="Diagrams to compare",
        status="warn",
        summary=(
            f"{count} rebuilt {'diagram' if one else 'diagrams'} could not be checked against the "
            f"slide. Compare {'it' if one else 'them'} with the original, then press Looks right."
        ),
    )


def _deck_titles(deck: Deck | None) -> dict[int, str]:
    return {int(s["number"]): str(s.get("title", "")) for s in (deck.slides if deck else [])}


def _was(state: dict[str, Any], where: str, key: str) -> dict[str, str]:
    """The text each field had before the lecturer first changed it."""
    first: dict[str, str] = {}
    for action in state.get("edits") or []:
        if (
            action.get("action") == "text"
            and action.get("repeat") == REPEAT
            and str(action.get(where)) == key
        ):
            for path, old in (action.get("old") or {}).items():
                first.setdefault(path, str(old))
    return first


def _added(state: dict[str, Any], where: str, key: str) -> set[str]:
    """The texts the lecturer added with Add text on this slide or screen, as they are now: a later
    edit
    of an added paragraph follows it. One addition is allowed while it is on the page."""
    added: set[str] = set()
    for action in state.get("edits") or []:
        if (
            action.get("action") != "text"
            or action.get("repeat") != REPEAT
            or str(action.get(where)) != key
        ):
            continue
        fields = action.get("fields") or {}
        for path, old in (action.get("old") or {}).items():
            if str(old) in added and path in fields:
                added.discard(str(old))
                if fields[path]:
                    added.add(" ".join(str(fields[path]).split()))
        for name in ("add", "added", "paragraph"):  # each place Add text has saved it
            if fields.get(name):
                added.add(" ".join(str(fields[name]).split()))
    return added


def _title_texts(state: dict[str, Any]) -> list[TextField]:
    """The title and subtitle of a lecture's title screen as it is now, to edit (row 276)."""
    entry = next((e for e in state.get("results", []) if e.get("repeat", 1) == REPEAT), None)
    spec = (entry or {}).get("spec") or {}
    head = {"title": str(spec.get("title") or ""), "subtitle": str(spec.get("subtitle") or "")}
    return text_fields(head, _was(state, "section", "title"))


def _label(path: str, layout: str, plain: set[int], shown: dict[int, int]) -> str:
    """The field's name, with a plain line among the points called "Text"."""
    from pipeline import text_edits

    parts = path.split(".")
    if len(parts) >= 2 and parts[0] == "items" and parts[1].isdigit() and int(parts[1]) in shown:
        index = int(parts[1])
        if index in plain and parts[2:] == ["text"]:
            return "Text"
        parts[1] = str(shown[index])
    return str(text_edits.label(".".join(parts), layout))


def text_fields(
    spec: dict[str, Any], was: dict[str, str], layout: str = "", added: set[str] | None = None
) -> list[TextField]:
    from pipeline import text_edits

    fields: list[TextField] = []
    # A plain line among the points (an added paragraph, a line with no bullet) is "Text", and the
    # bullets are numbered without it: "Bullet 1" is still the first bullet.
    items: list[Any] = spec["items"] if isinstance(spec.get("items"), list) else []
    plain = {
        i for i, item in enumerate(items) if isinstance(item, dict) and item.get("bullet") is False
    }
    shown = {i: i - sum(1 for p in plain if p < i) for i in range(len(items))}
    for path, value in text_edits.fields(spec):
        # A slide's or screen's text takes the added paragraph as a new line.
        is_added = any(
            " ".join(line.split()) in (added or set()) for line in [value, *value.splitlines()]
        )
        # The added paragraph is the lecturer's own: no "was" (an earlier edit at the same place
        # showed "Edited · was hii" on a new paragraph).
        earlier = (
            None if is_added and " ".join(value.split()) in (added or set()) else was.get(path)
        )
        fields.append(
            TextField(
                path=path,
                label=_label(path, layout, plain, shown),
                value=value,
                was=earlier if earlier not in (None, value) else None,
                added=is_added,
            )
        )
    return fields


def template_items(state: dict[str, Any], titles: dict[int, str]) -> list[EditorItem]:
    from pipeline.export import latest_template_entries

    entries = latest_template_entries(state, REPEAT)
    items: list[EditorItem] = []
    shown = 0
    folder = _run_folder(state)
    opening = state.get("opening_slide") or {}
    # A generic cover has no source page; the document's own cover (own_cover) is its page 1.
    opening_number = None if opening.get("own_cover") else opening.get("number")
    for entry in entries:
        deleted = bool(entry.get("deleted"))
        if not deleted:
            shown += 1
        spec = entry.get("spec") or {}
        number = int(entry["slide"])
        items.append(
            EditorItem(
                key=str(number),
                number=shown if not deleted else 0,
                title=str(spec.get("title") or titles.get(number) or f"Slide {number}"),
                kind=str(spec.get("layout", "")),
                source_slides=[] if number == opening_number else [number],
                state=result_state(_without_waiting(entry)),
                deleted=deleted,
                edited=bool(entry.get("edited")),
                figures=len(spec.get("figures") or []),
                checks=_checks(_without_waiting(entry)["checks"]),
                texts=text_fields(
                    spec,
                    _was(state, "slide", str(number)),
                    str(spec.get("layout", "")),
                    _added(state, "slide", str(number)),
                )
                if spec and not deleted
                else [],
                picture=_picture_version(folder, number) if entry.get("has_screenshot") else "",
            )
        )
    return items


def _without_waiting(entry: dict[str, Any]) -> dict[str, Any]:
    """The result without the run's own AI pictures warning. Whether pictures still wait is
    worked out from the edits every time (_out), so an approval clears it at once. The checks are
    as the lecturer sees them (_for_lecturer)."""
    checks = [_for_lecturer(c) for c in entry.get("checks") or [] if c.get("name") != AI_PICTURES]
    return {**entry, "checks": checks}


LOOK_AT = re.compile(r", \d+ to look at$")


def _for_lecturer(check: dict[str, Any]) -> dict[str, Any]:
    """A check without what the lecturer can do nothing about, or sees elsewhere (row 297). The
    run's own results keep everything, for the run statistics.

    Rebuilt diagrams: a diagram that could not be checked is the Diagrams to compare check, with
    its Looks right, and the Figures tab; the same diagram was told three times. Valid output: a
    figure id the model named that is on no slide was already left out by code (slide 25 of run
    859a9ad9dd7f), so the slide is as it should be."""
    findings = check.get("findings") or []
    if check.get("name") == "diagrams":
        kept = [f for f in findings if f.get("kind") != "unverified"]
        summary = LOOK_AT.sub("", str(check.get("summary", "")))
        if kept:
            summary += f", {len(kept)} to look at"
        status = check.get("status") if kept else "pass"
    elif check.get("name") == "format" and check.get("status") == "warn":
        kept = [f for f in findings if f.get("error_type") != "figure_dropped"]
        summary = str(kept[0].get("detail", "")) if kept else "The reply could be read"
        status = "warn" if kept else "pass"
    else:
        return check
    return {**check, "status": status, "summary": summary, "findings": kept}


def _run_folder(state: dict[str, Any]) -> Path | None:
    from pipeline import pipeline

    run_id = state.get("id")
    return Path(pipeline._run_dir(str(run_id))) if run_id else None


def _picture_version(folder: Path | None, slide: int) -> str:
    """When the slide's picture was written: a new value after every edit of the slide."""
    if folder is None:
        return ""
    try:
        return str((folder / f"s{slide}_r{REPEAT}.png").stat().st_mtime_ns)
    except OSError:
        return ""


def slide_picture(pipeline_run_id: str, slide: int) -> Path:
    """A small JPEG of the new slide, remade when the slide's picture changed."""
    from app.services.deck_service import make_small
    from pipeline import pipeline

    folder = Path(pipeline._run_dir(pipeline_run_id))
    source = folder / f"s{slide}_r{REPEAT}.png"
    if not source.is_file():
        raise NotFoundError("No picture of this slide.", code="slide_image_not_found")
    small = folder / "small" / f"s{slide}_r{REPEAT}.jpg"
    if not small.exists() or small.stat().st_mtime_ns < source.stat().st_mtime_ns:
        make_small(source, small)
    return small


def preview_picture(pipeline_run_id: str, slides: bool) -> Path:
    """The project card's picture: the first slide still in the deck that has a picture, or
    the first screen of a lecture."""
    from pipeline import pipeline

    if not slides:
        return screen_picture(pipeline_run_id, 1)
    state = pipeline.get_run(pipeline_run_id) or {}
    numbers = sorted(
        int(e["slide"])
        for e in state.get("results") or []
        if e.get("repeat", 1) == REPEAT and not e.get("deleted") and e.get("has_screenshot")
    )
    if not numbers:
        raise NotFoundError("No picture of this project.", code="slide_image_not_found")
    return slide_picture(pipeline_run_id, numbers[0])


def lesson_screens(html: str) -> tuple[dict[int, list[int]], int]:
    """({section number: the screens it is shown on, from 1}, number of screens) of a lecture page.

    The renderer decides the screens: the title has a screen of its own, a section without a
    heading shares the screen above, and in slides style a long table or quiz takes several
    (lesson_render.render_lesson). So the screen numbers are read from the page itself."""
    from pipeline.lesson_render import screen_sections

    return _by_section(screen_sections(html))


def _by_section(parts: list[list[int]]) -> tuple[dict[int, list[int]], int]:
    screens: dict[int, list[int]] = {}
    for index, numbers in enumerate(parts, start=1):
        for number in numbers:
            screens.setdefault(number, []).append(index)
    return screens, len(parts)


def _page_screens(state: dict[str, Any]) -> tuple[dict[int, list[int]], int]:
    """lesson_screens of the lecture page. An edit saves the page's screens with it, so the page
    (55 MB for EECE 503P C1, a second to open just after it was written) is read only when it was
    written another way (row 358)."""
    entry: dict[str, Any] = next(
        (e for e in state.get("results") or [] if e.get("repeat", 1) == REPEAT), {}
    )
    saved = entry.get("screens") or {}
    folder = _run_folder(state)
    try:
        written = (folder / f"s0_r{REPEAT}.html").stat().st_mtime_ns if folder else None
    except OSError:
        written = None
    if written is not None and saved.get("page") == written:
        return _by_section(saved["sections"])
    return lesson_screens(_lesson_page(state))


def _lesson_page(state: dict[str, Any]) -> str:
    folder = _run_folder(state)
    try:
        return (folder / f"s0_r{REPEAT}.html").read_text(encoding="utf-8") if folder else ""
    except OSError:
        return ""


def _missing_words(
    state: dict[str, Any], page_text: str, numbers: set[int]
) -> dict[int, list[str]]:
    """Words of each slide in `numbers` that are nowhere on the lecture page, as the lecturer wrote
    them. Titles are left out: a slide title is replaced by a heading."""
    from pipeline import config
    from pipeline.checks.lesson_text import STOPWORDS, stem
    from pipeline.checks.text_source import tokens

    if not numbers:
        return {}
    try:
        deck = json.loads(
            (config.DECKS_DIR / str(state.get("deck_id")) / "deck.json").read_text(encoding="utf-8")
        )
    except (OSError, ValueError):
        return {}
    shown = {stem(word) for word in tokens(page_text)}
    missing: dict[int, list[str]] = {}
    for slide in deck.get("slides") or []:
        number = int(slide.get("number", 0))
        if number not in numbers:
            continue
        words = [
            word
            for element in slide.get("elements") or []
            if element.get("kind") != "title"
            for word in tokens(str(element.get("text") or ""))
            if word not in STOPWORDS and not word.isdigit() and stem(word) not in shown
        ]
        missing[number] = list(dict.fromkeys(words))
    return missing


REVIEWED = "reviewed"


def reviewed_hash(key: str, missing: dict[int, list[str]]) -> str:
    """What the lecturer marked as reviewed: this screen with these words of its slides missing.
    Kept with the AI text approvals; if the screen loses other words, it needs a new look."""
    words = ";".join(f"{n}:{','.join(sorted(ws))}" for n, ws in sorted(missing.items()))
    return editor_figures.text_hash(REVIEWED, f"{key}|{words}")


def _reviewed_check(missing: dict[int, list[str]]) -> CheckOut:
    slides = ", ".join(str(n) for n in sorted(missing))
    return CheckOut(
        name="changed_words_reviewed",
        label="Words changed, reviewed by you",
        status="pass",
        summary=(
            f"The model reworded part of slide {slides}. You compared the screen with the "
            "original and marked it as reviewed."
        ),
    )


def _section_checks(trace: Any, position: int) -> list[CheckOut]:
    """The failed checks of one section of a lecture, with what was found in it, so a screen
    says why it failed. A check failed page wide is listed on every screen."""
    by_label: dict[str, list[str]] = {}
    for label, detail in trace.found.get(position, []):
        by_label.setdefault(label, []).append(detail)
    checks = [
        CheckOut(
            name="section_" + label.lower().replace(" ", "_")[:40],
            label=label,
            status="fail",
            summary=" ".join(details[:6])
            + (f" And {len(details) - 6} more." if len(details) > 6 else ""),
        )
        for label, details in by_label.items()
    ]
    checks += [
        CheckOut(
            name="page_wide",
            label=label,
            status="fail",
            summary="This check failed for the whole page, so every screen shows it.",
        )
        for label in trace.page
    ]
    return checks


def _changed_check(missing: dict[int, list[str]], recall: dict[str, float]) -> CheckOut:
    """Why a screen needs review when words of its slides are not on the page."""
    parts = []
    for number, words in missing.items():
        kept = f"{recall.get(str(number), 1.0):.0%} kept"
        shown = ", ".join(f'"{w}"' for w in words[:8]) + (" …" if len(words) > 8 else "")
        parts.append(f"slide {number} ({kept}): {shown}" if words else f"slide {number} ({kept})")
    return CheckOut(
        name="changed_words",
        label="Words changed",
        status="warn",
        summary=(
            "The model reworded part of the slide, so some of its words are not on the page: "
            + "; ".join(parts)
            + ". Compare the screen with the original, and use Edit text to put them back."
        ),
    )


# ------------------------------------------------------------ screen pictures

_SCREENS_LOCK = threading.Lock()  # one browser at a time makes a lecture's pictures
# Shows one screen without the Previous and Next bar, for its picture in the screen list, and
# without the progress bar: its width counts the screens on the page, and a picture may be drawn
# from a page that holds only the screens that changed (row 357).
_SHOW_SCREEN = """i => {
  document.querySelectorAll('.screen').forEach((s, k) => s.classList.toggle('active', k === i));
  for (const bar of document.querySelectorAll('.nav, #bar')) bar.style.display = 'none';
}"""


def _page_version(folder: Path | None) -> str:
    """When the lecture page was last written: a new value after every edit rebuilds it."""
    try:
        return str((folder / f"s0_r{REPEAT}.html").stat().st_mtime_ns) if folder else ""
    except OSError:
        return ""


_SCREEN_START = re.compile(r'<div class="screen"')
_PICTURE_SCALE = 0.5  # a 1280 by 720 screen drawn 640 by 360, the size the list shows
_SCREENS_FILE = "screens.json"  # {screen key: picture file} of the pictures made last


def page_screens(html: str) -> tuple[str, list[str], str] | None:
    """(what comes before the screens, each screen, what comes after them) of a lecture page,
    or None when its screens can not be told apart."""
    starts = [match.start() for match in _SCREEN_START.finditer(html)]
    end = html.find("</main>", starts[-1]) if starts else -1
    if end < 0:
        return None
    return (
        html[: starts[0]],
        [html[a:b] for a, b in zip(starts, [*starts[1:], end], strict=True)],
        html[end:],
    )


def _screen_keys(head: str, screens: list[str], tail: str) -> list[str]:
    """A key for each screen that changes when the screen or the page around it changes."""
    import hashlib

    around = hashlib.sha1((head + tail).encode(), usedforsecurity=False).hexdigest()
    return [
        hashlib.sha1((around + screen).encode(), usedforsecurity=False).hexdigest()
        for screen in screens
    ]


def _shoot_screens(html: str, out: Path) -> None:
    """A small JPEG of every screen of a lecture in slides style, as the student sees it.

    Only screens that changed are drawn again, from a page that holds only them: an edit rebuilds
    the whole page, and drawing all 185 screens of EECE 503P C1 again took 30 to 55 seconds after
    every edit, most of it loading the page's 55 MB of pictures (run f80fdf29bc26, row 357)."""
    out.mkdir(exist_ok=True)
    parts = page_screens(html)
    try:
        made = json.loads((out / _SCREENS_FILE).read_text(encoding="utf-8")) if parts else {}
    except (OSError, ValueError):
        made = {}
    keys = _screen_keys(*parts) if parts else []
    kept = {
        index: made[key]
        for index, key in enumerate(keys)
        if (out / str(made.get(key, "-"))).is_file()
    }
    todo = [index for index in range(len(keys)) if index not in kept]
    # A kept picture whose screen moved (a screen added or removed before it) goes to its new name.
    # It is copied, not moved, as two screens alike share one picture. Only those are touched:
    # copying all 184 pictures took 3 seconds (row 359).
    stay = {index for index, name in kept.items() if name == f"{index + 1}.jpg"}
    moved = {}
    for index, name in kept.items():
        if index not in stay:
            moved[index] = out / f"keep-{index + 1}.jpg"
            shutil.copyfile(out / name, moved[index])
    staying = {f"{index + 1}.jpg" for index in stay}
    for old in out.glob("*.jpg"):
        if old.name not in staying and not old.name.startswith("keep-"):
            old.unlink(missing_ok=True)
    for index, moving in moved.items():
        moving.replace(out / f"{index + 1}.jpg")
    if parts and not todo:
        (out / _SCREENS_FILE).write_text(
            json.dumps({key: f"{index + 1}.jpg" for index, key in enumerate(keys)}),
            encoding="utf-8",
        )
        return
    if not parts:  # screens not told apart: the whole page, as before
        _draw_screens(html, None, out)
        return
    # Many screens (a section number shifts every screen after it) are drawn by several browsers at
    # once, each from a page with its share of the screens (row 359).
    size = max(_SCREENS_PER_BROWSER, -(-len(todo) // _DRAWING_BROWSERS))
    shares = [todo[start : start + size] for start in range(0, len(todo), size)]
    pages = [parts[0] + "".join(parts[1][index] for index in share) + parts[2] for share in shares]
    if len(shares) == 1:
        _draw_screens(pages[0], shares[0], out)
    else:
        with ThreadPoolExecutor(len(shares)) as pool:
            for done in [
                pool.submit(_draw_screens, page, share, out)
                for page, share in zip(pages, shares, strict=True)
            ]:
                done.result()
    (out / _SCREENS_FILE).write_text(
        json.dumps({key: f"{index + 1}.jpg" for index, key in enumerate(keys)}), encoding="utf-8"
    )


_DRAWING_BROWSERS = 3
_SCREENS_PER_BROWSER = 20  # fewer are drawn by one browser: starting another costs about a second


def _draw_screens(html: str, numbers: list[int] | None, out: Path) -> None:
    """Draws the screens of `html` as out/{number + 1}.jpg, the screen at place k of the page as
    `numbers[k]` (all screens in order with None). The browser draws at half scale, 640 by 360,
    straight to a JPEG: a screenshot at full size made smaller took 3 times as long (row 359)."""
    from pipeline import config
    from pipeline.checks import LayoutChecker

    with LayoutChecker() as browser:
        if not browser.available:
            raise NotFoundError("No browser to draw the screens.", code="screen_image_not_found")
        context = browser._browser.new_context(
            viewport={"width": config.SLIDE_WIDTH, "height": config.SLIDE_HEIGHT},
            device_scale_factor=_PICTURE_SCALE,
        )
        context.route("**/*", browser._block)
        page = context.new_page()
        page.set_content(html, wait_until="load", timeout=60000)
        if numbers is None:
            numbers = list(
                range(int(page.evaluate("() => document.querySelectorAll('.screen').length")))
            )
        for at, number in enumerate(numbers):
            page.evaluate(_SHOW_SCREEN, at)
            # Animations finished at once, in place of a pause: the same pictures, a quarter sooner.
            shot = page.screenshot(type="jpeg", quality=75, animations="disabled")
            (out / f"{number + 1}.jpg").write_bytes(shot)
        context.close()


def screen_picture(pipeline_run_id: str, screen: int) -> Path:
    """A small picture of screen `screen` (from 1) of a lecture in slides style.

    The pictures are made the first time one is asked for, all at once, and made again when the
    lecture page changes (an edit rebuilds it). Lectures made before this have them too."""
    from pipeline import pipeline

    folder = Path(pipeline._run_dir(pipeline_run_id))
    source = folder / f"s0_r{REPEAT}.html"
    if not source.is_file():
        raise NotFoundError("No lecture page.", code="screen_image_not_found")
    out = folder / "screens"
    stamp = out / "version.txt"
    with _SCREENS_LOCK:
        version = _page_version(folder)
        if not (stamp.is_file() and stamp.read_text(encoding="utf-8") == version):
            _shoot_screens(source.read_text(encoding="utf-8"), out)
            stamp.write_text(version, encoding="utf-8")
    picture = out / f"{screen}.jpg"
    if not picture.is_file():
        raise NotFoundError("No picture of this screen.", code="screen_image_not_found")
    return picture


def lesson_items(
    state: dict[str, Any], reviewed: set[str] | None = None
) -> tuple[list[EditorItem], list[CheckOut], int]:
    """The screens of a lecture, its page checks and how many screens a student moves through.
    `reviewed` holds the marks of screens the lecturer reviewed (reviewed_hash)."""
    reviewed = reviewed or set()
    entry = next((e for e in state.get("results", []) if e.get("repeat", 1) == REPEAT), None)
    if entry is None:
        return [], [], 0
    entry = _without_waiting(entry)
    checks = entry["checks"]
    page_state = result_state(entry)
    lost: dict[str, Any] = next((c for c in checks if c.get("name") == "lost_text"), {})
    recall: dict[str, float] = lost.get("slide_recall") or {}
    trace = lesson_trace(entry) if page_state == "fail" else None
    sections = (entry.get("spec") or {}).get("sections", [])
    as_slides = state.get("knobs", {}).get("lesson_layout") == "slides"
    shown, screen_count = _page_screens(state) if as_slides else ({}, 0)
    # Lectures in slides style show a picture of each screen in the list (screen_picture).
    picture = _page_version(_run_folder(state)) if as_slides else ""
    changed = {int(n) for n, value in recall.items() if value < 0.999}
    from pipeline import edits

    # The page text joins a card's title and text without a space ("SecurityPreservation"), so
    # the words of every section are added one piece at a time.
    page_text = "\n".join(
        [str(entry.get("text") or ""), *(t for sec in sections for t in edits.section_texts(sec))]
    )
    missing = _missing_words(state, page_text, changed)
    items: list[EditorItem] = []
    for position, section in enumerate(sections, start=1):
        slides = [int(n) for n in section.get("source_slides") or []]
        # The lesson is checked as one page, but each screen fails only for what was found in
        # its own section or slides (lesson_trace): one added sentence once failed all 80 screens
        # (row 209). A failure that names no place still marks every screen. A screen needs
        # review when words of its own slides went missing.
        state_of: Any = "pass"
        if trace is not None and (
            trace.page or position in trace.sections or trace.slides.intersection(slides)
        ):
            state_of = "fail"
        elif any(recall.get(str(n), 1.0) < 0.999 for n in slides):
            state_of = "review"
        screens = shown.get(position) or []
        own_changes = {n: missing.get(n, []) for n in slides if n in changed}
        key = str(section.get("id", f"s{position}"))
        # Run 1643edfd195f: screen 4 needed review with nothing saying why (slide 3 was reworded).
        item_checks = [_changed_check(own_changes, recall)] if own_changes else []
        if trace is not None:
            item_checks = _section_checks(trace, position) + item_checks
        if own_changes and reviewed_hash(key, own_changes) in reviewed:
            # The lecturer compared it and marked it reviewed: the changed words no longer
            # make the screen need review. Its failed checks stay: replaced with the reviewed card
            # too, a screen that still failed showed no reason (run c01dbf2648a9, screen 3, row
            # 274).
            item_checks = [c for c in item_checks if c.name != "changed_words"] + [
                _reviewed_check(own_changes)
            ]
            if state_of == "review":
                state_of = "pass"
        items.append(
            EditorItem(
                key=str(section.get("id", f"s{position}")),
                number=screens[0] if screens else position,
                screens=screens,
                title=str(section.get("heading") or section.get("component", "")).strip()
                or f"Screen {position}",
                kind=str(section.get("component", "")),
                source_slides=slides,
                state=state_of,
                reason=str(section.get("reason", "")),
                edited=bool(entry.get("edited")),
                figures=len(section.get("figures") or []),
                checks=item_checks,
                picture=picture if screens else "",
                texts=text_fields(
                    section,
                    _was(state, "section", str(section.get("id", f"s{position}"))),
                    added=_added(state, "section", str(section.get("id", f"s{position}"))),
                ),
            )
        )
    page_checks = _checks(checks)
    if trace is not None:
        page_checks = _traced_page_checks(page_checks, trace, items)
    return items, page_checks, screen_count or len(items)


def _traced_page_checks(
    page_checks: list[CheckOut], trace: Any, items: list[EditorItem]
) -> list[CheckOut]:
    """The page checks of a lecture, as every screen lists them under its own. A check that failed
    only on some screens is a warning naming them, and those screens list it as failed: a screen
    that passed must not show it failed (row 209). A check that failed page wide stays failed."""
    where: dict[str, set[int]] = {}
    for position, found in trace.found.items():
        for label, _ in found:
            where.setdefault(label, set()).add(position)
    number = {position: item.number for position, item in enumerate(items, start=1)}
    out = []
    for check in page_checks:
        if check.status != "fail" or check.label in trace.page:
            out.append(check)
            continue
        screens = sorted({number.get(p, p) for p in where.get(check.label, set())})
        shown = ", ".join(str(n) for n in screens[:12]) + (" …" if len(screens) > 12 else "")
        out.append(
            check.model_copy(
                update={
                    "status": "warn",
                    "summary": f"Failed only on screen{'s' if len(screens) != 1 else ''} {shown}, "
                    "which list what was found. " + check.summary
                    if screens
                    else check.summary,
                }
            )
        )
    return out


# ------------------------------------------------------------ pipeline calls


def _get_run(pipeline_id: str) -> dict[str, Any]:
    from pipeline import pipeline

    state: dict[str, Any] | None = pipeline.get_run(pipeline_id)
    if state is None:
        raise NotFoundError("The result of this project was not found.", code="result_not_found")
    return state


def _call(fn: Any, *args: Any) -> dict[str, Any]:
    """Run a pipeline edit and turn its errors into readable API errors."""
    from pipeline import edits

    try:
        result: dict[str, Any] = fn(*args)
    except KeyError as exc:
        raise NotFoundError("The result of this project was not found.") from exc
    except edits.ChangedElsewhere as exc:
        raise ConflictError(str(exc), code="changed_elsewhere") from exc  # row 364
    except edits.EditError as exc:
        raise EditRejectedError(str(exc)) from exc
    return result


def _call_any(fn: Any, *args: Any) -> Any:
    return _call(fn, *args)


def _edit(pipeline_id: str, action: dict[str, Any]) -> dict[str, Any]:
    from pipeline import edits

    return _call(edits.add, pipeline_id, action)


def _undo(pipeline_id: str) -> dict[str, Any]:
    from pipeline import edits

    return _call(edits.undo, pipeline_id, REPEAT)


def _patch(pipeline_id: str, request: dict[str, Any]) -> dict[str, Any]:
    from pipeline import patches

    return _call(patches.preview, pipeline_id, request)


def _accept(pipeline_id: str) -> dict[str, Any]:
    from pipeline import patches

    return _call(patches.accept, pipeline_id)


def _reject(pipeline_id: str) -> dict[str, Any]:
    from pipeline import patches

    return _call(patches.reject, pipeline_id)


def run_folder(pipeline_id: str) -> Path:
    from pipeline import pipeline

    return Path(pipeline._run_dir(pipeline_id))


def screen_page(state: dict[str, Any], section_id: str) -> str:
    """One screen of a lecture as its own page, built by the pipeline's renderer."""
    from pipeline import edits, patches

    entry = next(e for e in state["results"] if e.get("repeat", 1) == REPEAT)
    spec = entry.get("spec") or {}
    section = next((s for s in spec.get("sections", []) if s.get("id") == section_id), None)
    if section is None:
        raise NotFoundError("This screen was not found.", code="screen_not_found")
    _, slides, theme, sources = edits._context(state)
    mine = [a for a in state.get("edits") or [] if a.get("repeat") == REPEAT]
    sources, _ = edits.figure_choices(
        sources, mine, state["knobs"]["show_original"], edits.image_loader(state)
    )
    # Its number in the lecture: the sections with a heading up to it (a section with none continues
    # the one above). Alone it was numbered 1 on every screen (row 277).
    sections = spec.get("sections", [])
    upto = sections[: sections.index(section) + 1]
    number = max(1, sum(1 for s in upto if s.get("heading")))
    html: str = patches._mini_page(
        [section], spec.get("title", ""), theme, state["knobs"], slides, sources, number
    )
    return html


def slide_pdf(html: str) -> bytes:
    from pipeline.checks import LayoutChecker

    with LayoutChecker() as browser:
        data, _ = browser.pdf(html, slide=True)
    return bytes(data)


def export_deck(
    state: dict[str, Any],
    kind: str,
    info: dict[str, str] | None = None,
    template_path: Path | None = None,
    profile: str | None = None,
    native_diagrams: bool = False,
) -> tuple[bytes, str, str]:
    from pipeline import export

    try:
        if kind == "pptx_template" or (
            kind == "pptx" and template_path is not None and profile is None
        ):
            data, media, name = export.template_pptx(
                state, REPEAT, info or {}, template=template_path or "aub"
            )
        else:
            data, media, name = export.download(
                state, REPEAT, kind, profile=profile, native_diagrams=native_diagrams
            )
    except ValueError as exc:
        raise EditRejectedError(str(exc)) from exc
    except RuntimeError as exc:
        raise AppError(str(exc), code="export_unavailable") from exc
    return bytes(data), str(media), str(name)


def original_image(storage_id: str, number: int, pipeline_run_id: str | None = None) -> Path:
    """The picture of an original slide, made when the deck was read.

    For a split PDF run (`pdf_slides`), slide `number` (e.g. slide 5 of a 3-page PDF) maps back
    to its source PDF page so every split slide shows its original page instead of 404.
    """
    from pipeline import config, pipeline

    if pipeline_run_id:
        try:
            state = _get_run(pipeline_run_id)
            derived_id = str(state.get("deck_id") or "")
            if derived_id and derived_id != storage_id:
                derived = pipeline.load_deck(derived_id)
                slide = next((s for s in derived.slides if s.number == number), None)
                if slide is not None and slide.image:
                    candidate = Path(str(config.DECKS_DIR)) / derived_id / str(slide.image)
                    if candidate.exists():
                        return candidate
            became = (state.get("split") or {}).get("became") or {}
            for page, outputs in became.items():
                if number in outputs:
                    number = int(page)
                    break
        except (FileNotFoundError, NotFoundError, OSError, ValueError):
            pass
    deck = pipeline.load_deck(storage_id)
    slide = next((s for s in deck.slides if s.number == number), None)
    if slide is None or not slide.image:
        raise NotFoundError("No picture of this slide.", code="slide_image_not_found")
    return Path(str(config.DECKS_DIR)) / storage_id / str(slide.image)


# ------------------------------------------------------------------ service


class EditorService:
    def __init__(self, db: AsyncSession, user: User, settings: Settings) -> None:
        self.db = db
        self.user = user
        self.settings = settings

    async def _project_run(self, project_id: uuid.UUID) -> tuple[Project, Run, str]:
        project = await self.db.get(Project, project_id)
        if project is None or project.owner_id != self.user.id:
            raise NotFoundError("Project not found.", code="project_not_found")
        run = (
            await self.db.execute(
                select(Run)
                .where(Run.project_id == project_id, Run.status == RunStatus.DONE)
                .order_by(Run.created_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if run is None or not run.pipeline_run_id:
            raise NotFoundError(
                "This project has no finished result to review yet.", code="result_not_ready"
            )
        return project, run, run.pipeline_run_id

    async def view(self, project_id: uuid.UUID) -> EditorOut:
        project, _run, pid = await self._project_run(project_id)
        state = await anyio.to_thread.run_sync(_get_run, pid)
        return await self._out(project, state)

    async def _out(self, project: Project, state: dict[str, Any]) -> EditorOut:
        deck = await self.db.get(Deck, project.deck_id) if project.deck_id else None
        if project.mode.makes_slides:
            # Creative slides are new slides: the uploaded deck's titles are not theirs.
            titles = {} if state.get("creative") else _deck_titles(deck)
            items = template_items(state, titles)
            editor_creative.add_sources(state, items)
            page_checks: list[CheckOut] = []
            screen_count = len(items)
        else:
            items, page_checks, screen_count = lesson_items(state, await self._approved(project.id))
        edits = [e for e in state.get("edits") or [] if e.get("repeat") == REPEAT]
        patch = state.get("patch_preview")
        patch_out = None
        if patch:
            patch_out = PatchOut(
                prompt=str(patch.get("prompt", "")),
                target=str(patch.get("section") or patch.get("slide") or ""),
                status="pass" if patch.get("status") == "pass" else "fail",
                checks=_checks([_for_lecturer(c) for c in patch.get("checks") or []]),
                source_slides=[int(n) for n in patch.get("slides") or []],
                has_after=bool(patch.get("has_after")),
            )
        figures, context = await anyio.to_thread.run_sync(editor_figures.figure_state, state)
        suggested_look = (
            await anyio.to_thread.run_sync(editor_look.suggest, state, figures, context["sources"])
            if project.mode.makes_slides
            else None
        )
        approved = await self._approved(project.id)
        texts = editor_figures.ai_texts(state, project.mode is ProjectMode.LESSON, approved)
        by_item: dict[str, int] = {}
        for text in texts:
            if not text.approved and text.item_key is not None:
                by_item[text.item_key] = by_item.get(text.item_key, 0) + 1
        entries = [e for e in state.get("results", []) if e.get("repeat", 1) == REPEAT]
        if project.mode is ProjectMode.LESSON:
            spec = (entries[0].get("spec") or {}) if entries else {}
            owned = {
                str(x.get("id")): list(x.get("figures") or []) for x in spec.get("sections", [])
            }
        else:
            owned = {
                str(e.get("slide")): list((e.get("spec") or {}).get("figures") or [])
                for e in entries
            }
        # A picture place the lecturer added shows on its slide before a picture is chosen (row
        # 248).
        for place in state.get("picture_places") or []:
            key = str(place.get("section") or place["slide"])
            figure_ids = owned.setdefault(key, [])
            if place["figure"] not in figure_ids:
                figure_ids.append(place["figure"])
        waiting = {f.id for f in figures if f.status == "waiting"}
        made = waiting | {f.id for f in figures if f.status == "ai_image"}
        slots = {f.id for f in figures if f.slot}
        unverified = {f.id for f in figures if f.status == "unverified"}
        for item in items:
            item.figure_ids = owned.get(item.key, [])
            item.figures = len(item.figure_ids)
            item.unapproved_ai_text = by_item.get(item.key, 0)
            # Text the model wrote waits for the lecturer: the item needs review until approved.
            if item.unapproved_ai_text and item.state == "pass":
                item.state = "review"
            own_waiting = waiting.intersection(item.figure_ids)
            if own_waiting:
                # AI pictures wait for the lecturer: the slide keeps the original and needs review.
                noun = "screen" if project.mode is ProjectMode.LESSON else "slide"
                total = len(made.intersection(item.figure_ids))
                item.checks.append(
                    _slot_waiting_check()
                    if own_waiting <= slots
                    else _waiting_check(len(own_waiting), total, noun)
                )
                if item.state == "pass":
                    item.state = "review"
            # A diagram whose labels and numbers could not be checked waits until the lecturer
            # compares it and presses Looks right (or edits the numbers), so it is not a pass.
            own_unverified = unverified.intersection(item.figure_ids)
            if own_unverified:
                item.checks.append(_unverified_check(len(own_unverified)))
                if item.state == "pass":
                    item.state = "review"
        if project.mode is ProjectMode.LESSON and waiting:
            page_checks.append(_waiting_check(len(waiting), len(made), "page"))
        page_checks = _apply_accepted(items, page_checks, edits_module().accepted_checks(edits))
        return EditorOut(
            project_id=project.id,
            mode=project.mode,
            run_status="done",
            items=items,
            screen_count=screen_count,
            page_checks=page_checks,
            can_undo=bool(edits),
            edit_count=len(edits),
            patch=patch_out,
            figures=figures,
            ai_texts=texts,
            title_texts=_title_texts(state) if project.mode is ProjectMode.LESSON else [],
            page_token=create_page_token(self.settings, self.user.id, project.id),
            creative=editor_creative.creative_out(state),
            suggested_look=suggested_look,
            # A deck's closing slide, or a lecture's last screen (row 237: the lecture had it too).
            thank_you=bool(state.get("knobs", {}).get("thank_you")),
        )

    async def _approved(self, project_id: uuid.UUID) -> set[str]:
        rows = await self.db.execute(
            select(AiTextApproval.text_hash).where(AiTextApproval.project_id == project_id)
        )
        return set(rows.scalars())

    async def _after_change(self, project: Project, state: dict[str, Any]) -> EditorOut:
        """Keep the project's status and counts in step with the rebuilt pages."""
        out = await self._out(project, state)
        live = [item for item in out.items if not item.deleted]
        project.failed_count = sum(1 for i in live if i.state == "fail")
        project.review_count = sum(1 for i in live if i.state == "review")
        project.slide_count = len(live) if project.mode.makes_slides else project.slide_count
        project.status = (
            ProjectStatus.FAILED
            if project.failed_count
            else ProjectStatus.NEEDS_REVIEW
            if project.review_count
            else ProjectStatus.READY
        )
        await self.db.flush()
        return out

    async def edit(self, project_id: uuid.UUID, body: EditIn) -> EditorOut:
        project, _run, pid = await self._project_run(project_id)
        if body.action == "delete_slide" and (body.slide is None or not project.mode.makes_slides):
            raise EditRejectedError("Name the slide to delete.")
        if body.action in ("delete_section", "delete_question") and (
            body.section is None or project.mode is not ProjectMode.LESSON
        ):
            raise EditRejectedError("Name the screen to delete.")
        if body.action == "delete_question" and not (body.question or "").strip():
            raise EditRejectedError("Name the quiz question to delete.")
        action: dict[str, Any] = {"action": body.action, "repeat": REPEAT}
        action |= (
            {"slide": body.slide} if body.action == "delete_slide" else {"section": body.section}
        )
        if body.action == "delete_question":
            action["question"] = body.question
        async with _LOCKS[pid]:
            state = await anyio.to_thread.run_sync(_edit, pid, action)
        return await self._after_change(project, state)

    async def line(self, project_id: uuid.UUID, body: LineIn) -> EditorOut:
        """Creative slides: add a line that is on no slide to a new slide, or leave it out."""
        project, _run, pid = await self._project_run(project_id)
        if project.mode is not ProjectMode.CREATIVE:
            raise EditRejectedError("Only creative slides have lines on no slide.")
        if body.action == "add_line" and body.slide is None:
            raise EditRejectedError("Name the slide to add the line to.")
        action: dict[str, Any] = {"action": body.action, "repeat": REPEAT, "line": body.line}
        if body.slide is not None:
            action["slide"] = body.slide
        async with _LOCKS[pid]:
            state = await anyio.to_thread.run_sync(_edit, pid, action)
        return await self._after_change(project, state)

    def _text_action(self, project: Project, body: TextIn) -> dict[str, Any]:
        if project.mode.makes_slides and body.slide is None:
            raise EditRejectedError("Name the slide whose text you change.")
        if project.mode is ProjectMode.LESSON and body.section is None:
            raise EditRejectedError("Name the screen whose text you change.")
        where = {"slide": body.slide} if project.mode.makes_slides else {"section": body.section}
        seen = {"was": dict(body.was)} if body.was else {}
        return {"action": "text", "repeat": REPEAT, "fields": dict(body.fields), **where, **seen}

    async def save_text(self, project_id: uuid.UUID, body: TextIn) -> EditorOut:
        """New words from the Edit text panel. Built and checked again, no model call."""
        project, _run, pid = await self._project_run(project_id)
        action = self._text_action(project, body)
        async with _LOCKS[pid]:
            state = await anyio.to_thread.run_sync(_edit, pid, action)
        return await self._after_change(project, state)

    async def text_fits(self, project_id: uuid.UUID, body: TextIn) -> TextFitOut:
        """Would the slide still fit? Built in the browser with the new words, nothing saved."""
        from pipeline import edits

        project, _run, pid = await self._project_run(project_id)
        action = self._text_action(project, body)
        async with _LOCKS[pid]:
            result = await anyio.to_thread.run_sync(_call_any, edits.text_fits, pid, action)
        return TextFitOut(**result)

    async def undo(self, project_id: uuid.UUID) -> EditorOut:
        project, _run, pid = await self._project_run(project_id)
        async with _LOCKS[pid]:
            state = await anyio.to_thread.run_sync(_undo, pid)
        return await self._after_change(project, state)

    async def patch(self, project_id: uuid.UUID, body: PatchIn) -> EditorOut:
        """Ask the model for a change to one slide or screen. Kept as a preview to accept."""
        project, run, pid = await self._project_run(project_id)
        if project.mode.makes_slides and body.slide is None:
            raise EditRejectedError("Name the slide to change.")
        if project.mode is ProjectMode.LESSON and body.section is None:
            raise EditRejectedError("Name the screen to change.")
        await UsageService(self.db, self.settings).ensure_within_limit(self.user)
        request: dict[str, Any] = {"prompt": body.prompt, "repeat": REPEAT}
        request |= {"slide": body.slide} if project.mode.makes_slides else {"section": body.section}
        async with _LOCKS[pid]:
            state = await anyio.to_thread.run_sync(_patch, pid, request)
        self._record_patch_cost(run, state)
        return await self._out(project, state)

    def _record_patch_cost(self, run: Run, state: dict[str, Any]) -> None:
        from pipeline import config, pipeline

        patch = state.get("patch_preview") or {}
        attempts = patch.get("attempts") or []
        tokens_in = sum(int(a.get("input_tokens") or 0) for a in attempts)
        tokens_out = sum(int(a.get("output_tokens") or 0) for a in attempts)
        provider = config.get_provider(state["provider"])
        cost = pipeline.cost_fields(provider, state["model"], tokens_in, tokens_out, 0)["cost"]
        if cost:
            self.db.add(
                UsageEvent(
                    user_id=self.user.id,
                    project_id=run.project_id,
                    kind=UsageKind.PATCH,
                    model=str(state["model"])[:80],
                    input_tokens=tokens_in,
                    output_tokens=tokens_out,
                    cost_usd=Decimal(str(cost)).quantize(Decimal("0.0001")),
                )
            )

    async def accept(self, project_id: uuid.UUID) -> EditorOut:
        project, _run, pid = await self._project_run(project_id)
        async with _LOCKS[pid]:
            state = await anyio.to_thread.run_sync(_accept, pid)
        return await self._after_change(project, state)

    async def reject(self, project_id: uuid.UUID) -> EditorOut:
        project, _run, pid = await self._project_run(project_id)
        async with _LOCKS[pid]:
            state = await anyio.to_thread.run_sync(_reject, pid)
        return await self._out(project, state)

    async def download(
        self,
        project_id: uuid.UUID,
        kind: DownloadKind,
        slide: int | None,
        profile: str | None = None,
    ) -> tuple[bytes, str, str]:
        project, _run, pid = await self._project_run(project_id)
        state = await anyio.to_thread.run_sync(_get_run, pid)
        folder = run_folder(pid)
        safe = "".join(c if c.isalnum() else "_" for c in project.title)[:60] or "slideshift"
        if kind == "html":
            if project.mode is not ProjectMode.LESSON:
                raise EditRejectedError("Slides download as PDF or PowerPoint.")
            html = (folder / f"s0_r{REPEAT}.html").read_bytes()
            return html, "text/html; charset=utf-8", f"{safe}.html"
        if kind == "slide_pdf":
            if not project.mode.makes_slides or slide is None:
                raise EditRejectedError("Name the slide to download.")
            path = folder / f"s{slide}_r{REPEAT}.html"
            if not path.exists():
                raise NotFoundError("This slide has no page.", code="slide_not_found")
            html_text = path.read_text(encoding="utf-8")
            data = await anyio.to_thread.run_sync(slide_pdf, html_text)
            return data, "application/pdf", f"{safe}_slide_{slide}.pdf"
        if not project.mode.makes_slides:
            raise EditRejectedError("An interactive lecture downloads as HTML.")
        info = None
        template_path: Path | None = None
        if kind == "pptx":
            # When the course has an uploaded .pptx master template (from "Match a previous deck")
            # and this project uses that extracted course style, build directly on the course's
            # .pptx master so every master graphic, accent colour (e.g. green), font, and logo is
            # preserved natively.
            course_tpl = (
                course_logo.pptx_template_path(project.course_id) if project.course_id else None
            )
            used_look = str((state.get("knobs") or {}).get("slide_template") or "")
            if course_tpl is not None and used_look.startswith("style-"):
                template_path = course_tpl
        if kind == "pptx_template" or template_path is not None:
            course = await self.db.get(Course, project.course_id)
            info = {
                "title": project.title,
                "course": f"{course.code}: {course.name}" if course else "",
                "term": course.term if course else "",
                "lecturer": self.user.full_name,
                "department": self.user.department,
            }
        data, media, _ = await anyio.to_thread.run_sync(
            export_deck, state, kind, info, template_path, profile, project.mode.slides_settings
        )
        return data, media, f"{safe}.pptx" if kind == "pptx_template" else f"{safe}.{kind}"

    # ------------------------------------------------------------- figures

    async def _figure_edit(self, project_id: uuid.UUID, action: dict[str, Any]) -> EditorOut:
        project, _run, pid = await self._project_run(project_id)
        async with _LOCKS[pid]:
            state = await anyio.to_thread.run_sync(_edit, pid, {**action, "repeat": REPEAT})
        return await self._after_change(project, state)

    async def choose_figure(
        self, project_id: uuid.UUID, figure_id: str, body: FigureChoiceIn
    ) -> EditorOut:
        """Show the original picture, the rebuilt diagram, one of the new pictures, or none."""
        choice = {"original": "original", "diagram": "generated", "image": "image", "none": "none"}[
            body.version
        ]
        if body.version == "diagram":
            _project, _run, pid = await self._project_run(project_id)
            state = await anyio.to_thread.run_sync(_get_run, pid)
            figures, _ = await anyio.to_thread.run_sync(editor_figures.figure_state, state)
            if any(f.id == figure_id and f.too_tall for f in figures):
                raise EditRejectedError(
                    "This diagram is too tall to fit on one screen, so the page shows the "
                    "original picture."
                )
        action: dict[str, Any] = {"action": "figure", "figure": figure_id, "choice": choice}
        if body.version == "image":
            if not body.image:
                raise EditRejectedError("Name the new picture to show.")
            action["image"] = body.image
        return await self._figure_edit(project_id, action)

    async def figure_numbers(
        self, project_id: uuid.UUID, figure_id: str, body: FigureNumbersIn
    ) -> EditorOut:
        """New numbers for a rebuilt chart. The chart is drawn again and marked as edited."""
        return await self._figure_edit(
            project_id, {"action": "figure_data", "figure": figure_id, "values": body.values}
        )

    async def crop_figure(
        self, project_id: uuid.UUID, figure_id: str, body: FigureCropIn
    ) -> EditorOut:
        """Keep a part of the original picture or of a new one. The server cuts its own stored
        picture; the box only says which part. Rebuilt and checked again, no model call."""
        action = {
            "action": "figure_crop",
            "figure": figure_id,
            "version": body.version,
            "box": body.box,
        }
        return await self._figure_edit(project_id, action)

    async def cut_figure(
        self, project_id: uuid.UUID, figure_id: str, body: FigureCutIn
    ) -> EditorOut:
        """Cut the figure again from its original slide (row 347): the box is a part of the slide.
        Kept as a new version and shown on the page. No model call."""
        return await self._figure_edit(
            project_id, {"action": "figure_cut", "figure": figure_id, "box": body.box}
        )

    async def figure_background(
        self, project_id: uuid.UUID, figure_id: str, body: FigureBackgroundIn
    ) -> EditorOut:
        """Remove the flat background of a picture, or put it back. A picture with no flat
        background (a photo) is refused with the reason. Rebuilt and checked, no model call."""
        action = {
            "action": "figure_background",
            "figure": figure_id,
            "version": body.version,
            "remove": body.remove,
        }
        return await self._figure_edit(project_id, action)

    async def redraw_figure(self, project_id: uuid.UUID, figure_id: str) -> EditorOut:
        """Make a comparison version of the figure and record any model cost."""
        project, _run, pid = await self._project_run(project_id)
        await UsageService(self.db, self.settings).ensure_within_limit(self.user)
        async with _LOCKS[pid]:
            state, attempt = await anyio.to_thread.run_sync(
                _call_any, edits_module().redraw_figure, pid, figure_id
            )
        if attempt["input_tokens"] or attempt["output_tokens"]:
            self.db.add(
                UsageEvent(
                    user_id=self.user.id,
                    project_id=project.id,
                    kind=UsageKind.PATCH,
                    model=attempt["model"][:80],
                    input_tokens=attempt["input_tokens"],
                    output_tokens=attempt["output_tokens"],
                    cost_usd=Decimal(str(attempt["cost"] or 0)).quantize(Decimal("0.0001")),
                )
            )
        return await self._out(project, state)

    async def figure_look(
        self, project_id: uuid.UUID, figure_id: str, body: FigureLookIn
    ) -> EditorOut:
        """Small, medium or large, or right, left or below (row 248). Rebuilt, no model call."""
        if body.size is not None:
            action: dict[str, Any] = {
                "action": "figure_size",
                "figure": figure_id,
                "size": body.size,
            }
        else:
            action = {"action": "figure_place", "figure": figure_id, "place": body.place}
        return await self._figure_edit(project_id, action)

    async def explain_slide(
        self, project_id: uuid.UUID, number: int, style: str = "transform"
    ) -> EditorOut:
        """Explain with an animation: the slide as timed builds, like PowerPoint entrance animations
        (its
        figure, then its points and equations one by one, circles on the figure's labels), made by
        code
        (explain_scene.py). The editor offers Keep, Try again and Discard (two undos)."""
        project, _run, pid = await self._project_run(project_id)
        await UsageService(self.db, self.settings).ensure_within_limit(self.user)
        async with _LOCKS[pid]:
            state = await anyio.to_thread.run_sync(
                _edit,
                pid,
                {"action": "slide_explain", "slide": number, "repeat": REPEAT, "style": style},
            )
            made = next(
                (
                    a
                    for a in reversed(state.get("edits") or [])
                    if a.get("action") == "slide_explain"
                ),
                None,
            )
            if made:
                # Shown on the slide at once, so the lecturer sees it where it will be: Keep, Try
                # again or Discard (two undos: showing it, then the plan).
                state = await anyio.to_thread.run_sync(
                    _edit,
                    pid,
                    {"action": "explain_show", "plan": made["plan_id"], "repeat": REPEAT},
                )
        if made and made.get("cost"):
            self.db.add(
                UsageEvent(
                    user_id=self.user.id,
                    project_id=project.id,
                    kind=UsageKind.PATCH,
                    model=str(made.get("model", ""))[:80],
                    input_tokens=int(made.get("input_tokens") or 0),
                    output_tokens=int(made.get("output_tokens") or 0),
                    cost_usd=Decimal(str(made["cost"])).quantize(Decimal("0.0001")),
                )
            )
        return await self._out(project, state)

    async def animate_figure(
        self, project_id: uuid.UUID, figure_id: str, body: FigureAnimateIn
    ) -> EditorOut:
        """A looping GIF of one picture of the figure, made by code (no model, no cost). It is kept
        as
        a version called Animated, not put on the page: the lecturer previews it and uses it or
        not."""
        return await self._figure_edit(
            project_id, {"action": "figure_animate", "figure": figure_id, "version": body.version}
        )

    async def accept_check(self, project_id: uuid.UUID, body: AcceptCheckIn) -> EditorOut:
        """Accept anyway, or take it back (row 261). Nothing is rebuilt; the counts follow."""
        action = {
            "action": "accept_check",
            "item": body.item,
            "check": body.check,
            "accept": body.accept,
        }
        return await self._figure_edit(project_id, action)

    async def check_figure(self, project_id: uuid.UUID, figure_id: str) -> EditorOut:
        """The lecturer compared a diagram that could not be checked with the original: it is
        right."""
        return await self._figure_edit(project_id, {"action": "figure_check", "figure": figure_id})

    async def new_picture(
        self, project_id: uuid.UUID, figure_id: str, body: FigurePictureIn
    ) -> EditorOut:
        """Ask the image model for a new picture. It is kept as a version, not put on the page."""
        project, _run, pid = await self._project_run(project_id)
        await UsageService(self.db, self.settings).ensure_within_limit(self.user)
        prompt = body.prompt.strip()
        if not prompt:  # Try again: the prompt the AI pictures step uses now, else the last one
            from pipeline.pipeline import auto_picture_prompt

            state = await anyio.to_thread.run_sync(_get_run, pid)
            prompt = auto_picture_prompt(state, figure_id) or next(
                (
                    str(a.get("prompt") or "")
                    for a in reversed(state.get("edits") or [])
                    if a.get("action") == "figure_image"
                    and a.get("figure") == figure_id
                    and not a.get("cut")
                ),
                "",
            )
        action = {
            "action": "figure_image",
            "repeat": REPEAT,
            "figure": figure_id,
            "prompt": prompt,
            "section": body.section,
            "provider": self.settings.image_provider,
            "model": await ModelService(self.db, self.settings).image_model(),
        }
        async with _LOCKS[pid]:
            state = await anyio.to_thread.run_sync(_edit, pid, action)
        made = next(
            (a for a in reversed(state.get("edits") or []) if a.get("action") == "figure_image"),
            None,
        )
        if made and made.get("cost"):
            self.db.add(
                UsageEvent(
                    user_id=self.user.id,
                    project_id=project.id,
                    kind=UsageKind.IMAGE,
                    model=str(made.get("model", ""))[:80],
                    cost_usd=Decimal(str(made["cost"])).quantize(Decimal("0.0001")),
                )
            )
        return await self._out(project, state)

    async def picture_draft(self, project_id: uuid.UUID, figure_id: str) -> PictureDraftOut:
        """Write it for me: the text model describes the figure, as a prompt to edit. Nothing is
        made or changed. One small paid call, free when the same figure was described before."""
        from pipeline import picture_draft
        from pipeline.llm import LLMError

        project, _run, pid = await self._project_run(project_id)
        state = await anyio.to_thread.run_sync(_get_run, pid)
        figures, _ = await anyio.to_thread.run_sync(editor_figures.figure_state, state)
        from pipeline.edits import NEW_PLACE

        # A new picture place is not a figure yet: its draft is made from the slide (row 262).
        if not any(
            f.id == figure_id and f.can_new_picture for f in figures
        ) and not NEW_PLACE.match(figure_id):
            raise EditRejectedError("This figure can not get a new picture.")
        await UsageService(self.db, self.settings).ensure_within_limit(self.user)
        try:
            made = await anyio.to_thread.run_sync(picture_draft.draft, pid, figure_id)
        except KeyError as exc:
            raise NotFoundError("This figure was not found.", code="figure_not_found") from exc
        except LLMError as exc:
            raise AppError(
                f"The model could not describe this picture. Write the prompt yourself. ({exc})",
                code="draft_failed",
            ) from exc
        if made.get("cost"):
            self.db.add(
                UsageEvent(
                    user_id=self.user.id,
                    project_id=project.id,
                    kind=UsageKind.IMAGE,
                    model=str(made.get("model", ""))[:80],
                    input_tokens=int(made.get("input_tokens") or 0),
                    output_tokens=int(made.get("output_tokens") or 0),
                    cost_usd=Decimal(str(made["cost"])).quantize(Decimal("0.0001")),
                )
            )
        return PictureDraftOut(
            prompt=made["prompt"], labels=made["labels"], from_slide=made["from_slide"]
        )

    async def figure_file(
        self, project_id: uuid.UUID, figure_id: str, version: str
    ) -> tuple[bytes, str]:
        _project, _run, pid = await self._project_run(project_id)
        state = await anyio.to_thread.run_sync(_get_run, pid)
        result: tuple[bytes, str] = await anyio.to_thread.run_sync(
            editor_figures.figure_file, state, figure_id, version
        )
        return result

    # ------------------------------------------------------------- AI text

    async def mark_reviewed(self, project_id: uuid.UUID, key: str, reviewed: bool) -> EditorOut:
        """The lecturer compared a lecture screen whose slide text was reworded with the original
        and says it is fine (or takes that back). Nothing on the page changes."""
        project, _run, pid = await self._project_run(project_id)
        if project.mode is not ProjectMode.LESSON:
            raise EditRejectedError("Only a screen of a lecture can be marked as reviewed.")
        state = await anyio.to_thread.run_sync(_get_run, pid)
        items, _, _ = await anyio.to_thread.run_sync(lesson_items, state)
        item = next((i for i in items if i.key == key), None)
        if item is None:
            raise NotFoundError("This screen was not found.", code="screen_not_found")
        entry = next(e for e in state["results"] if e.get("repeat", 1) == REPEAT)
        lost: dict[str, Any] = next(
            (c for c in entry.get("checks") or [] if c.get("name") == "lost_text"), {}
        )
        recall = lost.get("slide_recall") or {}
        changed = {n for n in item.source_slides if recall.get(str(n), 1.0) < 0.999}
        if not changed:
            raise EditRejectedError("No words of this screen's slides changed.")
        sections = (entry.get("spec") or {}).get("sections", [])
        from pipeline import edits

        page_text = "\n".join(
            [str(entry.get("text") or ""), *(t for s in sections for t in edits.section_texts(s))]
        )
        missing = await anyio.to_thread.run_sync(_missing_words, state, page_text, changed)
        digest = reviewed_hash(key, {n: missing.get(n, []) for n in sorted(changed)})
        existing = (
            await self.db.execute(
                select(AiTextApproval).where(
                    AiTextApproval.project_id == project.id, AiTextApproval.text_hash == digest
                )
            )
        ).scalar_one_or_none()
        if reviewed and existing is None:
            self.db.add(
                AiTextApproval(
                    project_id=project.id,
                    owner_id=self.user.id,
                    text_hash=digest,
                    kind=REVIEWED,
                    text=f"Screen {item.number}: {item.title}"[:2000],
                )
            )
        elif not reviewed and existing is not None:
            await self.db.delete(existing)
        await self.db.flush()
        return await self._after_change(project, state)

    async def approve_text(self, project_id: uuid.UUID, text_id: str, approve: bool) -> EditorOut:
        """Record (or take back) the lecturer's approval of one piece of AI written text."""
        project, _run, pid = await self._project_run(project_id)
        state = await anyio.to_thread.run_sync(_get_run, pid)
        approved = await self._approved(project.id)
        lesson = project.mode is ProjectMode.LESSON
        text = next(
            (t for t in editor_figures.ai_texts(state, lesson, approved) if t.id == text_id), None
        )
        if text is None:
            raise NotFoundError(
                "This AI text is not on the page any more.", code="ai_text_not_found"
            )
        digest = editor_figures.text_hash(text.kind, text.text)
        existing = (
            await self.db.execute(
                select(AiTextApproval).where(
                    AiTextApproval.project_id == project.id, AiTextApproval.text_hash == digest
                )
            )
        ).scalar_one_or_none()
        if approve and existing is None:
            self.db.add(
                AiTextApproval(
                    project_id=project.id,
                    owner_id=self.user.id,
                    text_hash=digest,
                    kind=text.kind,
                    text=text.text[:2000],
                )
            )
        elif not approve and existing is not None:
            await self.db.delete(existing)
        await self.db.flush()
        return await self._after_change(project, state)


def thank_you_page(state: dict[str, Any]) -> str | None:
    """The closing Thank you slide of a template run, after the slides it has now, or the last
    screen of a lecture on its own, in the lecture's style (row 237)."""
    from pipeline import export

    knobs = state.get("knobs") or {}
    if knobs.get("output_mode") == "lesson":
        if not knobs.get("thank_you"):
            return None
        from pipeline.lesson import LessonPlan
        from pipeline.lesson_render import render_lesson
        from pipeline.schemas import Theme

        lecture: str = render_lesson(
            LessonPlan.model_validate({"title": "", "sections": []}),
            Theme(**state["theme"]),
            lambda _text: True,
            False,
            layout=knobs.get("lesson_layout", "scroll"),
            thanks=True,
            title_screen=False,
            template=knobs.get("lesson_template", "classic"),
            template_css=knobs.get("lesson_template_css") or None,
            font_name=knobs.get("font", ""),
        )
        return lecture

    shown = sum(
        1
        for e in state.get("results", [])
        if e.get("repeat", 1) == REPEAT and e.get("has_html") and not e.get("deleted")
    )
    page: str | None = export.thank_you_page(state, shown)
    return page
