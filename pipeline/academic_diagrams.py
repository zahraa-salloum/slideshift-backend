"""Static diagrams for evidence-backed scientific mechanisms in PDF to Slides."""
from __future__ import annotations

import math
import re
from html import escape

from .schemas import SlideIR, Theme

WIDTH, HEIGHT = 760, 440


def _svg(body: str) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}" '
            f'viewBox="0 0 {WIDTH} {HEIGHT}" font-family="Arial,sans-serif">{body}</svg>')


def _text(x: float, y: float, label: str, color: str, size: int = 24, *, align: str = "middle") -> str:
    return f'<text x="{x}" y="{y}" text-anchor="{align}" fill="{color}" font-size="{size}">{escape(label)}</text>'


def _circle(x: float, y: float, radius: float, fill: str, stroke: str = "none", width: int = 2) -> str:
    return f'<circle cx="{x:.2f}" cy="{y:.2f}" r="{radius}" fill="{fill}" stroke="{stroke}" stroke-width="{width}"/>'


def _path(data: str, color: str, width: int = 3, *, arrow: bool = False) -> str:
    marker = ' marker-end="url(#tip)"' if arrow else ''
    return f'<path d="{data}" fill="none" stroke="{color}" stroke-width="{width}"{marker}/>'


def _tip(color: str) -> str:
    return (f'<defs><marker id="tip" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" '
            f'orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="{color}"/></marker></defs>')


def _nucleons(x: float, y: float, protons: int, neutrons: int, theme: Theme, radius: int = 18) -> str:
    count = protons + neutrons
    if count < 1:
        return ""
    rings = ((0.0, 0.0), *[(1.65 * math.cos(i * math.tau / 6), 1.65 * math.sin(i * math.tau / 6)) for i in range(6)])
    if count == 2:
        rings = ((-.73, 0.), (.73, 0.))
    elif count == 3:
        rings = ((-.73, .55), (.73, .55), (0., -.8))
    result = []
    for index, (dx, dy) in enumerate(rings[:count]):
        px, py = x + radius * dx, y + radius * dy
        is_proton = index < protons
        result.append(_circle(px, py, radius, theme.primary if is_proton else "#687B8A", theme.background))
        result.append(_text(px, py + radius * .35, "+" if is_proton else "0", "#FFFFFF", radius + 3))
    return "".join(result)


def atom(theme: Theme) -> str:
    body = ('<defs><radialGradient id="cloud">'
            f'<stop offset="0" stop-color="{theme.accent}" stop-opacity=".31"/>'
            f'<stop offset="1" stop-color="{theme.accent}" stop-opacity="0"/>'
            '</radialGradient></defs>')
    body += _circle(345, 212, 186, "url(#cloud)") + _nucleons(345, 210, 3, 4, theme, 21)
    body += _path("M382 187 L509 114 H687", theme.primary)
    body += _text(676, 98, "Nucleus", theme.primary, 29, align="end")
    body += _path("M255 265 L209 332 H77", theme.accent)
    body += _text(76, 368, "Electron cloud", theme.accent, 29, align="start")
    body += _text(694, 419, "Simplified model, not to scale", theme.text, 24, align="end")
    return _svg(body)


def isotopes(theme: Theme, *, third: bool = False) -> str:
    specimens = [("Protium", 0), ("Deuterium", 1)] + ([("Tritium", 2)] if third else [])
    positions = (171, 380, 589) if third else (205, 555)
    body = ""
    for x, (label, neutrons) in zip(positions, specimens):
        body += _circle(x, 184, 77, theme.background, theme.accent)
        body += _nucleons(x, 183, 1, neutrons, theme, 25)
        body += _circle(x, 107, 10, theme.accent, theme.background)
        body += _text(x, 302, label, theme.primary, 27)
        body += _text(x, 339, "1 proton", theme.text, 21)
        body += _text(x, 372, f"{neutrons} neutron" + ("" if neutrons == 1 else "s"), theme.text, 21)
    return _svg(body + _text(380, 424, "One electron each in the neutral atoms", theme.accent, 22))


def ions(theme: Theme) -> str:
    body = _tip(theme.accent)
    for x, label, symbol in ((145, "Electron removed", "+"), (380, "Neutral atom", "0"), (615, "Electron added", "−")):
        body += _circle(x, 205, 66, theme.background, theme.accent)
        body += _circle(x, 205, 42, theme.primary if symbol == "+" else theme.accent)
        body += _text(x, 224, symbol, theme.background, 53)
        body += _text(x, 323, label, theme.text, 23)
    body += _path("M306 205 H225", theme.accent, arrow=True)
    body += _path("M455 205 H537", theme.accent, arrow=True)
    return _svg(body + _text(380, 398, "The nucleus keeps the same number of protons", theme.primary, 24))


def scattering(theme: Theme) -> str:
    body = _tip(theme.accent)
    body += f'<rect x="55" y="166" width="116" height="134" rx="9" fill="{theme.primary}"/>'
    body += _text(115, 146, "α source", theme.primary, 23)
    body += '<rect x="381" y="109" width="16" height="248" fill="#C4A252"/>'
    body += _text(388, 392, "Gold foil", theme.text, 24)
    body += _path("M644 78 Q753 231 644 383", theme.text, 5)
    body += _text(650, 53, "Detection screen", theme.text, 22)
    for y in (203, 233, 264):
        body += _path(f"M171 {y} H695", theme.accent, 2, arrow=True)
    body += _path("M171 275 L388 275 Q486 280 655 332", theme.accent, arrow=True)
    body += _path("M171 193 H376 Q407 187 397 174 Q380 130 236 78", theme.accent, arrow=True)
    body += _text(273, 58, "Rare backscatter", theme.accent, 20)
    body += _text(521, 185, "Most pass through", theme.accent, 20)
    body += _text(548, 367, "Some deflect", theme.accent, 20)
    return _svg(body)


def choose(slide: SlideIR, theme: Theme) -> tuple[str, str, str, list[str]] | None:
    """Choose a drawing only when the selected source explains the depicted relationship."""
    text = " ".join(slide.source_texts(False)).casefold()
    title = slide.title.casefold()
    if all(term in text for term in ("gold foil", "particle")) and re.search(r"deflect|scattering|bounced back", text):
        return "particle_scattering", "Particle paths through gold foil", scattering(theme), ["α source", "Gold foil", "Detection screen"]
    if "isotope" in title and "hydrogen" in text and "neutron" in text:
        return "isotope_comparison", "Hydrogen nuclei compared", isotopes(theme), ["Protium", "Deuterium", "neutrons"]
    if all(re.search(pattern, text) for pattern in (r"electron", r"remov", r"attach|added", r"positive ion", r"negative ion")):
        return "charge_balance", "Charge changes when electrons move", ions(theme), ["Electron removed", "Neutral atom", "Electron added"]
    if all(term in text for term in ("nucleus", "proton", "electron", "neutron")) and re.search(r"structure|subatomic", title):
        return "atomic_structure", "Nucleus and electron cloud", atom(theme), ["Nucleus", "Electron cloud"]
    return None
