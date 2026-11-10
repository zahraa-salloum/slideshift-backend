"""Colour choices for the Look step: ready made palettes and the readability check.

Both come from the pipeline (pipeline/palettes.py), so the wizard and the colour check
that runs on every generated slide use the same rule.
"""

from fastapi import APIRouter

from app.api.deps import CurrentUser
from app.schemas.common import ApiModel, HexColor
from app.schemas.deck import ColorCheck, Palette

router = APIRouter(tags=["looks"])


class ColorsIn(ApiModel):
    colors: list[HexColor]  # main, second, text, background


@router.get("/palettes", response_model=list[Palette])
async def list_palettes(_: CurrentUser) -> list[Palette]:
    from pipeline import palettes

    out: list[Palette] = []
    for entry in palettes.load():
        theme = entry.get("theme") or entry
        colors = [theme.get(k) for k in ("primary", "accent", "text", "background")]
        if all(isinstance(c, str) for c in colors):
            out.append(
                Palette(
                    name=str(entry.get("name", "Palette")), colors=[str(c).lower() for c in colors]
                )
            )
    return out


@router.post("/colors/check", response_model=ColorCheck)
async def check_colors(body: ColorsIn, _: CurrentUser) -> ColorCheck:
    from pipeline import palettes
    from pipeline.schemas import Theme

    if len(body.colors) != 4:
        return ColorCheck(readable=False, problems=["Choose four colours."])
    main, second, text, background = body.colors
    problems = palettes.readability_problems(
        Theme(primary=main, accent=second, text=text, background=background)
    )
    # The pipeline names the colours primary and accent; the wizard says main and second.
    names = {
        "primary": "Main colour",
        "accent": "Second colour",
        "text": "Text",
        "background": "background",
    }
    readable = [
        " ".join(names.get(word, word) for word in problem.split(" ", 3)[:3])
        + " "
        + problem.split(" ", 3)[3]
        if problem.count(" ") >= 3
        else problem
        for problem in problems
    ]
    return ColorCheck(readable=not problems, problems=readable)
