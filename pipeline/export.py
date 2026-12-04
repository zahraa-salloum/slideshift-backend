"""Downloads of a template mode run as one file: all its slides as a PDF or as a PowerPoint deck.

Both are made from the pages as they are now, edits included, in slide order, without the slides
deleted by an edit. The PDF is each slide printed by the browser, joined into one file. The PPTX
is editable: every slide is rebuilt from its page as PowerPoint text boxes, lists, tables, shapes
and pictures at the places they have on the page (pptx_export.py). It opens in PowerPoint and in
Google Slides.
"""
from __future__ import annotations

import base64
import re
from pathlib import Path

import pymupdf

from . import pipeline
from .checks import LayoutChecker


def deck_pages(run: dict, repeat: int) -> list[str]:
    """The HTML of each slide of the run that has a page, in slide order, without deleted slides."""
    if run["knobs"]["output_mode"] != "template":
        raise ValueError("Only a template mode run is a deck of slides.")
    pages = [path.read_text(encoding="utf-8") for _, path in _active_slide_files(run, repeat)]
    if not pages:
        raise ValueError("This run has no slides to download.")
    closing = thank_you_page(run, len(pages))
    return pages + ([closing] if closing else [])


def latest_template_entries(run: dict, repeat: int) -> list[dict]:
    """Use the rendered revision of each slide, including runs that recorded repairs as new entries."""
    latest = {}
    for entry in run.get("results", []):
        if entry.get("repeat", 1) != repeat:
            continue
        number = int(entry["slide"])
        if number not in latest or entry.get("has_html") or entry.get("deleted"):
            latest[number] = entry
    return [latest[number] for number in sorted(latest)]


def _active_slide_files(run: dict, repeat: int) -> list[tuple[int, Path]]:
    folder = pipeline._run_dir(run["id"])
    numbers = (entry["slide"] for entry in latest_template_entries(run, repeat)
               if entry.get("has_html") and not entry.get("deleted"))
    return [(number, path) for number in numbers
            if (path := folder / f"s{number}_r{repeat}.html").exists()]


def _source_diagrams(run: dict, repeat: int) -> dict[int, list]:
    """Read the matching original slide for each live editor page."""
    from lxml import etree
    from pptx import Presentation
    from pptx.exc import PackageNotFoundError
    from zipfile import BadZipFile

    from . import config, smartart

    deck_id = run.get("vision_source_deck_id") or run.get("deck_id") or ""
    if not config.ID_PATTERN.fullmatch(deck_id) or (run.get("split") or {}).get("became"):
        return {}
    source = config.DECKS_DIR / deck_id / "source.pptx"
    if not source.is_file():
        return {}
    try:
        deck = Presentation(source)
    except (OSError, ValueError, KeyError, BadZipFile, PackageNotFoundError, etree.XMLSyntaxError):
        return {}
    diagrams = {}
    for index, (number, _) in enumerate(_active_slide_files(run, repeat)):
        if 1 <= number <= len(deck.slides):
            try:
                found = list(smartart.diagrams(deck.slides[number - 1].shapes))
            except (ValueError, etree.XMLSyntaxError):
                continue
            if found:
                diagrams[index] = found
    return diagrams


THANK_YOU = "Thank you"


def thank_you_page(run: dict, count: int) -> str | None:
    """The closing slide of a course that ends its decks with a Thank you (knob thank_you, row 222):
    drawn by code in the cover style of the run's template, colours and logo, after `count` slides.
    None when the course does not ask for one."""
    knobs = run["knobs"]
    if not knobs.get("thank_you"):
        return None
    from .render import render_slide
    from .schemas import SlideSpec, Theme

    spec = SlideSpec(layout="title", title=THANK_YOU)
    return render_slide(spec, Theme(**run["theme"]), count + 1, count + 1, 1.0, knobs["min_font_px"], {},
                        footer=knobs.get("footer_text", ""), template=knobs.get("slide_template", "classic"),
                        template_css=knobs.get("slide_template_css") or None, logo=knobs.get("logo", ""),
                        logo_place=knobs.get("logo_place", "none"), font_name=knobs.get("font", ""),
                        roles=pipeline._academic_pdf_slides(knobs),
                        as_cover=True, cover_logo=knobs.get("cover_logo", ""))


GIF_SRC = re.compile(r"data:image/gif;base64,([A-Za-z0-9+/=]+)")


def still_page(html: str) -> str:
    """A page with every animation (an animated GIF figure) as its whole figure, for a PDF: a printed
    GIF shows whichever frame it is on when the page is printed."""
    from . import animate

    def frozen(match: re.Match) -> str:
        gif = base64.b64decode(match.group(1))
        if not animate.is_animation(gif):
            return match.group(0)
        return "data:image/png;base64," + base64.b64encode(animate.still(gif)).decode("ascii")

    return GIF_SRC.sub(frozen, html)


def deck_pdf(pages: list[str], browser: LayoutChecker) -> bytes:
    joined = pymupdf.open()
    for html in pages:
        data, _ = browser.pdf(still_page(html), slide=True)
        with pymupdf.open(stream=data, filetype="pdf") as one:
            joined.insert_pdf(one)
    return joined.tobytes()


def deck_notes(run: dict, repeat: int) -> list[str]:
    """Build structured instructor speaker notes for each rendered slide in `deck_pages(run, repeat)`."""
    folder = pipeline._run_dir(run["id"])
    active = {number for number, _ in _active_slide_files(run, repeat)}
    entries = [entry for entry in latest_template_entries(run, repeat) if entry["slide"] in active]
    from . import academic_verify

    by_slide_refs: dict[int, dict[str, str]] = {}
    record = academic_verify.load_verification(folder) or {}
    for item in record.get("items", []):
        if type(item.get("slide")) is not int:
            continue
        for ref in item.get("references") or []:
            url = ref.get("url", "")
            if isinstance(url, str) and url.startswith("https://") and ref.get("title"):
                by_slide_refs.setdefault(item["slide"], {})[url] = str(ref["title"])

    ped = run.get("pedagogical_plan") or {}
    ped_by_slide: dict[int, dict] = {}
    for item in (ped.get("slides") or ped.get("sequence") or []):
        if isinstance(item, dict) and isinstance(item.get("slide"), int):
            ped_by_slide[item["slide"]] = item

    ev_by_slide: dict[int, list[dict]] = {}
    ev_data = run.get("edu_visuals") or {}
    for spec in (ev_data.get("specs") or ev_data.get("visual_specs") or []):
        if isinstance(spec, dict) and isinstance(spec.get("slide"), int) and spec.get("status") == "generated":
            ev_by_slide.setdefault(spec["slide"], []).append(spec)

    audit_findings = (run.get("scientific_audit") or {}).get("findings") or []
    subj_prof = run.get("subject_profile") or {}
    subj_label = subj_prof.get("subject_label") or ped.get("subject_label") or (subj_prof.get("subject") or "general").replace("_", " ").title()
    ex_re = re.compile(r"\b(exercise\s+\d+|problem\s+\d+)\b", re.IGNORECASE)
    attached_finding_ids: set[str] = set()

    moved_by_slide: dict[int, list[str]] = {}
    if run.get("knobs", {}).get("_presentation") and run.get("deck_id"):
        # A presentation shows its main points; what the slide leaves out is in its notes, word for word.
        from .checks.text_source import off_page
        try:
            source = {slide.number: slide for slide in pipeline.load_deck(run["deck_id"]).slides}
        except (OSError, ValueError, KeyError):
            source = {}
        for number, path in _active_slide_files(run, repeat):
            if number in source:
                moved_by_slide[number] = off_page(path.read_text(encoding="utf-8"),
                                                  source[number].source_texts(False))

    notes: list[str] = []
    for entry in entries:
        snum = entry["slide"]
        spec = entry.get("spec") or {}
        title = str(spec.get("title") or f"Slide {snum}").strip()
        lines: list[str] = [f"Slide {snum}: {title}"]
        if moved := moved_by_slide.get(snum):
            lines.append("From the original slide")
            lines.extend(moved)
        if related := by_slide_refs.get(snum):
            lines.append("Public references")
            lines.extend(f"{name}\n{url}" for url, name in list(related.items())[:4])

        pinfo = ped_by_slide.get(snum)
        if pinfo:
            role = pinfo.get("pedagogical_role") or pinfo.get("role") or ""
            obj = pinfo.get("learning_objective") or pinfo.get("objective") or ""
            tip = pinfo.get("teaching_tip") or pinfo.get("key_takeaway") or ""
            if role:
                lines.append(f"Teaching Role: {role}")
            if obj:
                lines.append(f"Learning Objective: {obj}")
            if tip:
                lines.append(f"Instructor Tip: {tip}")
        else:
            lines.append(f"Subject: {subj_label} | Layout: {spec.get('layout') or 'bullets'}")

        for vspec in ev_by_slide.get(snum, []):
            vobj = vspec.get("learning_objective") or ""
            vtype = vspec.get("semantic_type") or "visual"
            if vobj:
                lines.append(f"Visual Guide ({vtype}): {vobj}")

        # Attach any slide-relevant source issue / provenance disclosure (strictly exercise-matched & deduplicated).
        slide_blob = " ".join([
            title,
            str(spec.get("text") or ""),
            *(str(it.get("text") if isinstance(it, dict) else it) for it in (spec.get("items") or [])),
        ]).casefold()
        m_slide_ex = ex_re.search(title) or ex_re.search(slide_blob)
        slide_ex = m_slide_ex.group(1).casefold() if m_slide_ex else ""
        for f in audit_findings:
            if f.get("provenance") not in ("source_issue", "unresolved"):
                continue
            fid = str(f.get("issue_id") or f.get("summary") or "")[:60]
            if fid in attached_finding_ids:
                continue
            f_ex = str(f.get("exercise") or "").casefold()
            if slide_ex and f_ex and "exercise" in f_ex and slide_ex != f_ex:
                continue
            tokens = [t for t in (f.get("match_tokens") or []) if t and len(t) >= 3]
            if any(t.casefold() in slide_blob for t in tokens):
                note_txt = f.get("suggested_note") or f.get("summary") or ""
                if note_txt:
                    attached_finding_ids.add(fid)
                    lines.append(f"[{f.get('provenance')}] {note_txt}")

        notes.append("\n".join(lines))

    if thank_you_page(run, len(entries)):
        notes.append("Closing slide — summarize key takeaways and invite questions.")
    return notes


def deck_pptx(
    pages: list[str],
    browser: LayoutChecker,
    notes: list[str] | None = None,
    editable_equations: bool = False,
    profile: str = "universal",
    *,
    native_diagrams: bool = True,
    source_diagrams: dict[int, list] | None = None,
    theme: dict[str, str] | None = None,
) -> bytes:
    """An editable PowerPoint deck: every slide rebuilt from its page (pptx_export.py)."""
    from . import pptx_export

    return pptx_export.build(
        pages, browser, notes=notes, editable_equations=editable_equations, profile=profile,
        native_diagrams=native_diagrams, source_diagrams=source_diagrams, theme=theme,
    )


def download(run: dict, repeat: int, kind: str, profile: str | None = None,
             *, native_diagrams: bool = True) -> tuple[bytes, str, str]:
    """(file, media type, file name) for a deck download. Raises ValueError or RuntimeError."""
    pages = deck_pages(run, repeat)
    eff_out = ((run.get("generation_config") or {}).get("effective_config") or {}).get("output") or {}
    knobs = run.get("knobs") or {}
    use_notes = bool(eff_out.get("speaker_notes", knobs.get("speaker_notes", True)))
    eff_profile = profile or str(eff_out.get("export_profile") or "universal")
    use_omml = eff_profile == "native_powerpoint"
    with LayoutChecker() as browser:
        if kind == "pdf":
            return deck_pdf(pages, browser), "application/pdf", f"slides_{run['id']}.pdf"
        notes = deck_notes(run, repeat) if use_notes else None
        sources = _source_diagrams(run, repeat) if use_omml and native_diagrams else None
        data = deck_pptx(pages, browser, notes=notes, editable_equations=use_omml, profile=eff_profile,
                         native_diagrams=native_diagrams, source_diagrams=sources, theme=run.get("theme"))
        return data, "application/vnd.openxmlformats-officedocument.presentationml.presentation", f"slides_{run['id']}.pptx"


def _same(a: str, b: str) -> bool:
    return " ".join(a.split()).casefold() == " ".join(b.split()).casefold()


def university_specs(entries: list[dict], slides: list) -> list[dict]:
    """The specs for the university template. A slide whose spec has no title (a model that put every
    line in the bullets) gets its first line as the title, since a slide's first line is its title, and
    a first slide that is a cover (a title and a few words) becomes the template's cover. Nothing is
    dropped but the cover's pictures: those are the old university logos, and the template has its own."""
    from . import figures

    by_number = {slide.number: slide for slide in slides}
    first = min(by_number) if by_number else None
    out: list[dict] = []
    for entry in entries:
        spec = {**entry["spec"], "figures": list(entry["spec"].get("figures") or [])}
        lines = [item["text"] for item in spec.get("items") or [] if item.get("text")]
        slide = by_number.get(entry["slide"])
        if not spec.get("title") and spec["layout"] in ("bullets", "callout") and lines:
            if entry["slide"] == first and slide is not None and figures.is_cover(slide):
                out.append({"layout": "title", "title": lines[0], "subtitle": "  |  ".join(lines[1:])})
                continue
            spec["title"] = lines[0]
            spec["items"] = [item for item in spec["items"] if item.get("text")][1:]
            if not spec["items"] and spec["figures"]:
                spec["layout"] = "figure"
        elif spec.get("title"):       # the title is not also the first bullet
            spec["items"] = [item for index, item in enumerate(spec.get("items") or [])
                             if not (index == 0 and _same(item.get("text", ""), spec["title"]))]
        out.append(spec)
    return out


def template_pptx(run: dict, repeat: int, info: dict, template: str | object = "aub") -> tuple[bytes, str, str]:
    """The slides in a course's or university's PowerPoint template (pptx_template.py).

    Built from each slide's spec, not its page: the template's master layouts, theme colours (including
    secondary green/gold accents), fonts, and logos decide how it looks."""
    from . import edits, pptx_template
    from . import pipeline as pipe

    entries = sorted((entry for entry in run["results"] if entry["repeat"] == repeat and entry.get("spec")
                      and not entry.get("deleted")), key=lambda entry: entry["slide"])
    if not entries:
        raise ValueError("This run has no slides to download.")
    _, slides, _, sources = edits._context(run)
    sources, _ = edits.figure_choices(sources, [a for a in run.get("edits") or [] if a.get("repeat") == repeat],
                                      run["knobs"]["show_original"], edits.image_loader(run))
    data = pptx_template.build(university_specs(entries, slides), info, sources, template)
    return (data, "application/vnd.openxmlformats-officedocument.presentationml.presentation",
            f"slides_{run['id']}.pptx")
