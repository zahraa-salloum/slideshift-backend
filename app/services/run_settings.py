"""From the lecturer's wizard choices to the pipeline's settings ("knobs").

The lab exposes about fifty knobs. The product shows a handful of plain choices and fixes
everything else to the values the lab runs showed work best. This module is the single
place where that mapping lives, so a change found in the lab lands here as one edit.
"""

import json
from typing import Any

from app.core.config import Settings
from app.models import Deck, ProjectMode
from app.schemas.course import PictureSettings
from app.schemas.wizard import ProjectCreate
from pipeline import split, templates

# Fixed for every product run. The values are the winners of the lab's settings sweep on
# ch01 with Gemini 3.5 Flash Lite (slideshift-lab data/sweeps/ch01/report.md, 2026-10-29):
# input_mode text, deck_context none, temperature 0.2, slides_per_call 5, repair_loops 1,
# light changes, positive instructions. The one change from it is "auto" input: the sweep's deck
# had text on every slide, where auto sends the same as text. A slide with no text (a scanned
# page, a picture) would otherwise reach the model empty, so auto sends its image instead, and a
# slide with a diagram drawn in shapes gets its image beside the text.
FIXED_KNOBS: dict[str, Any] = {
    "temperature": 0.2,
    # No seed: Gemini refuses the field (HTTP 400 "Unknown name seed", failure matrix row
    # 140), and the lab's sweep never set one.
    "input_mode": "auto",
    # Product rule: speaker notes never reach the model.
    "include_notes": False,
    "deck_context": "none",
    "slides_per_call": 5,
    "repeats": 1,
    "repair_loops": 1,
    "auto_fit": True,
    "auto_nest": True,
    "instruction_style": "positive",
    "use_tools": False,
    # Long lectures are planned in parts, then joined and checked as one page.
    "lesson_part_size": 20,
    "lesson_part_split": "count",
}

# One lecture part plans up to lesson_part_size slides in one reply. The pipeline default of
# 4096 tokens fits one slide; a 20 slide part with a quiz needs more, and at 4096 the reply was
# cut off twice and the part's slides were lost (run 18f44f9f4c28, slides 1 to 20). Gemini
# 3.5 Flash Lite allows 65536, and only the tokens written are paid for.
LESSON_MAX_TOKENS = 16384
# PDF to slides: a PDF page with more words than this becomes several slides (pipeline/split.py).
SPLIT_WORDS = split.DEFAULT_LIMIT

UNVERIFIED = {"keep_original": "fallback", "show_with_warning": "show"}


def theme_from_colors(colors: list[str]) -> dict[str, str]:
    """Wizard order is main, second, text, background; the pipeline names them differently."""
    main, second, text, background = colors
    return {"primary": main, "accent": second, "text": text, "background": background}


def picture_knobs(
    pictures: PictureSettings, settings: Settings, image_model: str
) -> dict[str, Any]:
    return {
        "picture_mode": pictures.mode,
        "picture_kinds": list(pictures.kinds),
        "picture_style": pictures.style,
        "picture_approval": pictures.approval,
        "picture_remove_background": pictures.remove_background,
        "image_provider": settings.image_provider,
        "image_model": image_model,
    }


def footer_text(data: ProjectCreate, course_code: str) -> str:
    """The left of a template slide's footer when the course asks for it: "CMPS 200 · Chapter 1"
    (the course code and the project title). Empty means the slide number alone, on the right."""
    footer = (
        data.slides_ai.footer
        if data.mode.slides_settings
        else data.creative_ai.footer
        if data.mode is ProjectMode.CREATIVE
        else "number"
    )
    if footer != "course" or not course_code:
        return ""
    # A title that already starts with the course code ("BMEN 610 - Lecture 4") is not given it
    # twice.
    if _bare(data.title).startswith(_bare(course_code)):
        return data.title.strip()[:120]
    return f"{course_code} · {data.title}".strip()[:120]


def _bare(text: str) -> str:
    """Letters and digits only, lower case: "BMEN 610" and "bmen-610" are the same code."""
    return "".join(c for c in text.lower() if c.isalnum())


def creative_slide_target(selected: int) -> int:
    """The fewest new slides a creative deck aims for: 80% of the slides chosen (3 to 200), and the
    plan may go over it. The
    lecturer no longer chooses it: the wizard's "How many slides" choice was removed on 17 November
    2026, and the count is always this target."""
    return max(3, min(200, round(selected * 0.8)))


def creative_knobs(
    data: ProjectCreate, settings: Settings | None, image_model: str
) -> dict[str, Any]:
    """Creative slides: template slides planned from the deck's text (pipeline/creative.py). The
    deck's figures are kept as pictures; the only new pictures are the AI pictures of the plan."""
    ai = data.creative_ai
    knobs: dict[str, Any] = {
        "output_mode": "template",
        "creative": True,
        # Always every point of the deck: the wizard's "Your text" choice was removed on 17 November
        # 2026. A "main" saved in course defaults before is no longer used.
        "creative_text": "most",
        # Always a target. A count saved in course defaults before is no longer used.
        "creative_slides": creative_slide_target(len(data.slides)),
        "creative_pictures": ai.pictures,
        "picture_theme": ai.theme,
        "picture_theme_text": ai.theme_text,
        "picture_approval": ai.approval,
        "picture_remove_background": ai.remove_background,
        # The slides' own pictures are always left out: keeping them is no longer offered, and a
        # draft or course default saved with them kept leaves them out too.
        "creative_own_pictures": "drop",
        "picture_mode": "keep",
        "figure_mode": "keep",
        # A new, designed deck: layouts vary from slide to slide (row 251).
        "enhancement": "varied",
        "components": [*ai.layouts, "figure"],
        "footer_text": footer_text(data, ""),
        "slide_template": data.look.slides_look,
        "slide_template_css": templates.slide_css(data.look.slides_look),
    }
    if settings is not None:
        knobs |= {
            "image_provider": settings.image_provider,
            "image_model": image_model or settings.image_model,
        }
    return knobs


def build_knobs(
    data: ProjectCreate,
    settings: Settings | None = None,
    image_model: str = "",
    course_code: str = "",
    logo: dict[str, Any] | None = None,
    style_guide: str = "",
) -> dict[str, Any]:
    """`logo` is the course logo's knobs (course_logo.knobs): the logo and its place on slides."""
    # The font of the look, for every mode: it was saved but never sent, so pages kept the system
    # font (rows 156 and 226).
    # PDF to Slides adds institutional branding only when its switch is on (off by default). The
    # switch is shown only there: in Slides and lectures the course logo is the lecturer's own
    # choice of logo and place, and it is always used (row 438).
    gen_cfg = data.generation_config
    course_display = logo or {}
    if data.mode is not ProjectMode.PDF_SLIDES or gen_cfg.output.institutional_branding:
        branding_knobs = course_display
    else:
        # The course's closing slide is separate from institutional branding.
        branding_knobs = (
            {"thank_you": course_display["thank_you"]} if "thank_you" in course_display else {}
        )
    _aud_map = {
        "auto": "university",
        "school": "school",
        "undergraduate": "university",
        "graduate": "postgraduate",
        "general": "professional",
    }
    _det_map = {
        "auto": "balanced",
        "concise": "concise",
        "balanced": "balanced",
        "comprehensive": "comprehensive",
    }
    knobs = (
        dict(FIXED_KNOBS)
        | branding_knobs
        | {
            "font": data.look.font,
            "generation_config": gen_cfg.model_dump(),
            "audience_level": _aud_map.get(gen_cfg.presentation.audience_level, "university"),
            "detail_level": _det_map.get(gen_cfg.presentation.detail_level, "balanced"),
        }
    )
    if data.mode is ProjectMode.CREATIVE:
        return (
            knobs
            | creative_knobs(data, settings, image_model)
            | {"footer_text": footer_text(data, course_code)}
        )
    ai = data.slides_ai if data.mode.slides_settings else data.lesson_ai
    if settings is not None:
        knobs |= picture_knobs(ai.pictures, settings, image_model or settings.image_model)
    if data.mode.slides_settings:
        ai = data.slides_ai
        is_faithful = data.mode is ProjectMode.PDF_SLIDES and ai.change_level == "faithful"
        knobs |= {
            # PDF to slides: a page too full for one slide becomes several (pipeline/split.py).
            "split_dense_words": SPLIT_WORDS if data.mode is ProjectMode.PDF_SLIDES else 0,
            "opening_header": course_code if data.mode is ProjectMode.PDF_SLIDES else "",
            "find_missing_figures": data.mode is ProjectMode.PDF_SLIDES,
            # PDF to slides sees full deck outline + adjacent previous/next slides unless strict
            # faithful mode.
            "deck_context": "full"
            if (data.mode is ProjectMode.PDF_SLIDES and not is_faithful)
            else FIXED_KNOBS["deck_context"],
            "output_mode": "template",
            # Faithful mode keeps exact wording/structure in the lecturer's template; otherwise PDF
            # to slides enhances textbook notes into concise SmartArt presentations and PPTX slides
            # use diagrams mode.
            "enhancement": (
                "faithful"
                if is_faithful
                else ("pdf_enhance" if data.mode is ProjectMode.PDF_SLIDES else "diagrams")
            ),
            # Figures are always allowed: kept pictures need a place on the slide.
            "components": [*ai.layouts, "figure"],
            "figure_mode": ai.figure_mode,
            "footer_text": footer_text(data, course_code),
            "slide_template": data.look.slides_look,
            # Kept with the run: an admin template may change or be withdrawn later.
            "slide_template_css": templates.slide_css(data.look.slides_look),
        }
    else:
        lesson = data.lesson_ai
        knobs |= {
            "output_mode": "lesson",
            "max_tokens": LESSON_MAX_TOKENS,
            # The AI always regroups the slides: keeping one screen per slide is no longer offered,
            # and a draft or course default saved with it regroups too. Runs made before keep
            # theirs.
            "lesson_structure": "free",
            # Always one screen at a time: the scrolling page is no longer offered.
            "lesson_layout": "slides",
            "lesson_components": list(lesson.components),
            # AI written explanations are no longer offered, and one saved on stays off.
            "ai_explanations": False,
            "figure_mode": lesson.figure_mode,
            "diagram_kinds": list(lesson.diagram_kinds),
            "unverified_diagrams": UNVERIFIED[lesson.unverified],
            "show_original": lesson.show_original_button,
            "lesson_template": data.look.lesson_template,
            "lesson_template_css": templates.lesson_css(data.look.lesson_template),
        }
        if data.mode is ProjectMode.VIDEO:
            knobs |= video_knobs(data, settings)
    if style_guide:
        knobs["style_guide"] = style_guide
    return knobs


def video_knobs(data: ProjectCreate, settings: Settings | None) -> dict[str, Any]:
    """Video mode uses the worker voice unless the lecturer selects online narration."""
    ai = data.video_ai
    components = list(data.lesson_ai.components)
    if ai.questions and "quiz" not in components:
        components.append(
            "quiz"
        )  # the questions that pause the video come from each chapter's quiz
    return {
        "video": True,
        "find_missing_figures": True,
        # The voice explains like a teacher, numbers and names from the book, each beat approved
        # (R71).
        "narration_style": "teacher",
        "lesson_components": components,
        # Never the Windows voice: "worker" (an older project's choice) is Ava, the most natural
        # one. A test setup keeps its silent mock voice.
        "video_voice": ai.voice
        if ai.voice != "worker"
        else "mock"
        if settings is not None and settings.video_voice == "mock"
        else "edge_ava",
        "video_minutes": ai.minutes,
        "video_explanations": ai.explanations,
        "video_questions": ai.questions,
        "video_animation": ai.animation,
        "video_comprehension": ai.comprehension_seconds,
        "video_online_art": ai.animation == "illustrated" and ai.online_art,
        "video_visuals": ai.visuals,
        "video_ai_images": ai.ai_images,
        "video_ai_image_limit": ai.ai_image_limit,
        "video_spoken_words": ai.spoken_words,
        "video_evidence": ai.evidence,
        "video_director": True,
        "video_director_model": settings.video_director_model if settings is not None else "",
        "video_mp4": ai.mp4 if ai.mp4 is not None else ai.animation != "illustrated",
        # Empty: the chapters are found by code at the start of the run (pipeline/chapters.py).
        "video_chapters": json.dumps([c.model_dump() for c in ai.chapters]) if ai.chapters else "",
    }


def build_request(
    data: ProjectCreate,
    deck: Deck,
    settings: Settings,
    model: str,
    image_model: str = "",
    course_code: str = "",
    logo: dict[str, Any] | None = None,
    style_guide: str = "",
) -> dict[str, Any]:
    """The pipeline RunRequest, stored with the run so the worker needs nothing else."""
    knobs = build_knobs(data, settings, image_model, course_code, logo, style_guide=style_guide)
    if style_guide:
        knobs["style_guide"] = style_guide
    return {
        "deck_id": deck.storage_id,
        "slides": list(data.slides),
        "provider": settings.pipeline_provider,
        "model": model,
        "theme": theme_from_colors(list(data.look.colors)),
        "knobs": knobs,
        "label": data.title[:80],
    }
