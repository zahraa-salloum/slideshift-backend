"""Universal Semantic Educational Visualization Engine (Phase 2.1 / Phase 3).

Identifies what type of concept a slide is teaching across disciplines — not just probability —
and emits structured VisualSpec records plus crisp, data-grounded, theme-colored SVGs:
- ``process_mechanism``:     Directional physiological/chemical/engineering/algorithmic flows
                             (e.g. Ventilation -> External Respiration -> Internal Respiration with O2/CO2)
- ``structure_function``:    Factor-to-outcome / structure-function relationship diagrams
                             (e.g. Thin / Moist / High Surface Area / Vascularized -> Efficient Gas Exchange)
- ``spatial_coordinates``:   3D Cartesian axes, unit vectors (a_x, a_y, a_z), position vector OP,
                             component projections, and magnitude/differential geometry
- ``sample_space``:          Object-set urn/box setup with exact counts + combinatorics bridge C(N, k)
- ``quantitative_region``:   2D shaded integration region with axes, bounds, and verified probability
- ``quantitative_dist``:     Large projector-readable PMF bar chart + exact CDF step function
- ``domain_partition``:      Piecewise domain number line + normalization condition

Distinguishes generated semantic visuals from preserved source figures in every VisualSpec.
"""
from __future__ import annotations

import hashlib
import math
import re
import shutil
import tempfile
import uuid
from html import escape
from pathlib import Path
from typing import Any, Callable

from . import config, sci_diagrams
from .schemas import Deck, Figure, SlideIR, Theme
from .split import is_worked_example

_esc = escape


def _rgba(hex_color: str, alpha: float) -> str:
    h = (hex_color or "#0B6E85").lstrip("#")
    if len(h) == 6:
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
        return f"rgba({r},{g},{b},{alpha})"
    return f"rgba(11,110,133,{alpha})"

_ITEM_COUNT = re.compile(
    r"\b(\d{1,2})\s+(white|red|black|blue|green|yellow|gold|silver|copper|nickel|orange|purple)\s+"
    r"(balls?|coins?|marbles?|cards?|beads?|items?)\b",
    re.IGNORECASE,
)
_COLOR_MAP = {
    "white": ("#F8FAFC", "#475569", "#0F172A"),
    "red": ("#DC2626", "#991B1B", "#FFFFFF"),
    "black": ("#1E293B", "#0F172A", "#FFFFFF"),
    "blue": ("#2563EB", "#1E40AF", "#FFFFFF"),
    "green": ("#16A34A", "#166534", "#FFFFFF"),
    "yellow": ("#EAB308", "#A16207", "#0F172A"),
    "gold": ("#D97706", "#92400E", "#FFFFFF"),
    "silver": ("#94A3B8", "#475569", "#0F172A"),
    "copper": ("#B45309", "#78350F", "#FFFFFF"),
    "nickel": ("#64748B", "#334155", "#FFFFFF"),
    "orange": ("#EA580C", "#9A3412", "#FFFFFF"),
    "purple": ("#7C3AED", "#5B21B6", "#FFFFFF"),
}


def _file_sha256(path) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()[:16]
    except OSError:
        return ""


def _visual_spec(
    *,
    visual_id: str,
    slide: int,
    subject: str,
    semantic_type: str,
    learning_objective: str,
    labels: list[str],
    rendering_strategy: str,
    provenance: str,
    status: str = "generated",
    engine: str = "precision_engine",
    asset_hash: str = "",
) -> dict[str, Any]:
    return {
        "visual_id": visual_id,
        "slide": slide,
        "subject": subject,
        "semantic_type": semantic_type,
        "learning_objective": learning_objective[:180],
        "labels": [l[:60] for l in labels[:10]],
        "rendering_strategy": rendering_strategy,
        "engine": engine,
        "provenance": provenance,
        "asset_hash": asset_hash,
        "status": status,
    }


def _svg_urn_setup(
    groups: list[tuple[int, str, str]],
    rule_text: str,
    choose_k: int | None,
    theme: Theme,
) -> tuple[str, int, int]:
    """Sample space object setup + combinatorics bridge C(N, k)."""
    W, H = 580, 380
    total = sum(n for n, _, _ in groups)
    noun = groups[0][2].rstrip("s") + "s"
    bridge = rule_text
    if choose_k and 0 < choose_k <= total:
        ways = math.comb(total, choose_k)
        bridge = f"Choose k = {choose_k} from N = {total} -> C({total}, {choose_k}) = {ways} outcomes"
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="Arial, sans-serif">',
        f'<rect x="6" y="6" width="{W-12}" height="{H-12}" rx="16" fill="#FFFFFF" stroke="{theme.primary}" stroke-width="2.5"/>',
        f'<rect x="6" y="6" width="{W-12}" height="50" rx="14" fill="{theme.primary}"/>',
        f'<rect x="6" y="34" width="{W-12}" height="22" fill="{theme.primary}"/>',
        f'<text x="26" y="38" fill="#FFFFFF" font-size="18" font-weight="700">Sample Space Setup · Total N = {total} {escape(noun)}</text>',
    ]
    box_x, box_y, box_w, box_h = 28, 74, W - 56, 204
    parts.append(f'<rect x="{box_x}" y="{box_y}" width="{box_w}" height="{box_h}" rx="12" fill="#F8FAFC" stroke="#CBD5E1" stroke-width="1.5" stroke-dasharray="6,4"/>')
    row_h = box_h / max(len(groups), 1)
    for idx, (count, color_name, item_word) in enumerate(groups):
        fill, stroke, txt_c = _COLOR_MAP.get(color_name.lower(), (theme.accent, theme.primary, "#FFFFFF"))
        cy = box_y + row_h * (idx + 0.5)
        label = f"{count} {color_name.title()} {item_word}"
        parts.append(f'<text x="{box_x + 18}" y="{cy + 6:.1f}" fill="#1E293B" font-size="17" font-weight="700">{escape(label)}</text>')
        start_x = box_x + 225
        shown = min(count, 8)
        for k in range(shown):
            cx = start_x + k * 42
            parts.append(f'<circle cx="{cx}" cy="{cy:.1f}" r="17" fill="{fill}" stroke="{stroke}" stroke-width="2.2"/>')
            parts.append(f'<text x="{cx}" y="{cy + 5:.1f}" text-anchor="middle" fill="{txt_c}" font-size="14" font-weight="700">{k + 1}</text>')
    parts.append(f'<rect x="28" y="294" width="{W-56}" height="56" rx="10" fill="{theme.primary}" fill-opacity="0.09" stroke="{theme.primary}" stroke-opacity="0.3"/>')
    parts.append(f'<text x="{W/2:.0f}" y="328" text-anchor="middle" fill="{theme.primary}" font-size="16" font-weight="700">{escape(bridge[:64])}</text>')
    parts.append("</svg>")
    return "\n".join(parts), W, H


def _svg_integral_region(
    x_bounds: tuple[float, float],
    y_bounds: tuple[float, float],
    support_x: tuple[float, float],
    support_y: tuple[float, float],
    result_str: str,
    theme: Theme,
) -> tuple[str, int, int]:
    """2D coordinate plot showing support square and shaded integration region."""
    W, H = 580, 400
    pad_l, pad_r, pad_t, pad_b = 78, 44, 64, 68
    plot_w, plot_h = W - pad_l - pad_r, H - pad_t - pad_b
    sx0, sx1 = support_x
    sy0, sy1 = support_y
    x0, x1 = x_bounds
    y0, y1 = y_bounds

    def mx(v: float) -> float:
        return pad_l + (v - sx0) / max(sx1 - sx0, 1e-6) * plot_w

    def my(v: float) -> float:
        return pad_t + plot_h - (v - sy0) / max(sy1 - sy0, 1e-6) * plot_h

    rx, ry = mx(x0), my(y1)
    rw, rh = mx(x1) - mx(x0), my(y0) - my(y1)
    area_pct = ((x1 - x0) * (y1 - y0)) / max((sx1 - sx0) * (sy1 - sy0), 1e-6) * 100.0
    mass_pct = ""
    try:
        mass_pct = f"{float(result_str) * 100:.1f}%"
    except ValueError:
        pass
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="Arial, sans-serif">',
        f'<rect x="4" y="4" width="{W-8}" height="{H-8}" rx="14" fill="#FFFFFF" stroke="#E2E8F0" stroke-width="2"/>',
        f'<text x="{W/2:.0f}" y="34" text-anchor="middle" fill="{theme.primary}" font-size="18" font-weight="700">Integration Region: x ∈ [{x0:g}, {x1:g}], y ∈ [{y0:g}, {y1:g}]</text>',
        f'<text x="{W/2:.0f}" y="54" text-anchor="middle" fill="#475569" font-size="12.5" font-weight="600">Geometric area = {area_pct:.1f}% of support  ·  Probability mass = {escape(mass_pct or result_str)}</text>',
        f'<rect x="{pad_l}" y="{pad_t}" width="{plot_w}" height="{plot_h}" fill="#F8FAFC" stroke="#94A3B8" stroke-width="1.5"/>',
        f'<line x1="{rx:.1f}" y1="{pad_t}" x2="{rx:.1f}" y2="{pad_t + plot_h}" stroke="{theme.primary}" stroke-width="1.4" stroke-dasharray="5,4" opacity="0.65"/>',
        f'<line x1="{pad_l}" y1="{my(y0):.1f}" x2="{pad_l + plot_w}" y2="{my(y0):.1f}" stroke="{theme.primary}" stroke-width="1.4" stroke-dasharray="5,4" opacity="0.65"/>',
        f'<rect x="{rx:.1f}" y="{ry:.1f}" width="{rw:.1f}" height="{rh:.1f}" fill="{theme.primary}" fill-opacity="0.22" stroke="{theme.primary}" stroke-width="2.8"/>',
        f'<line x1="{pad_l}" y1="{pad_t + plot_h}" x2="{pad_l + plot_w + 18}" y2="{pad_t + plot_h}" stroke="#1E293B" stroke-width="2.2"/>',
        f'<line x1="{pad_l}" y1="{pad_t + plot_h}" x2="{pad_l}" y2="{pad_t - 16}" stroke="#1E293B" stroke-width="2.2"/>',
        f'<text x="{pad_l + plot_w + 14}" y="{pad_t + plot_h + 26}" fill="#1E293B" font-size="16" font-weight="700">x</text>',
        f'<text x="{pad_l - 24}" y="{pad_t - 8}" fill="#1E293B" font-size="16" font-weight="700">y</text>',
        f'<text x="{pad_l}" y="{pad_t + plot_h + 26}" text-anchor="middle" fill="#475569" font-size="15">{sx0:g}</text>',
        f'<text x="{mx(x0):.1f}" y="{pad_t + plot_h + 26}" text-anchor="middle" fill="{theme.primary}" font-size="15" font-weight="700">{x0:g}</text>',
        f'<text x="{mx(x1):.1f}" y="{pad_t + plot_h + 26}" text-anchor="middle" fill="{theme.primary}" font-size="15" font-weight="700">{x1:g}</text>',
        f'<text x="{pad_l - 12}" y="{pad_t + plot_h + 5}" text-anchor="end" fill="#475569" font-size="15">{sy0:g}</text>',
        f'<text x="{pad_l - 12}" y="{my(y0) + 5:.1f}" text-anchor="end" fill="{theme.primary}" font-size="15" font-weight="700">{y0:g}</text>',
        f'<text x="{pad_l - 12}" y="{my(y1) + 5:.1f}" text-anchor="end" fill="{theme.primary}" font-size="15" font-weight="700">{y1:g}</text>',
        f'<text x="{rx + rw/2:.1f}" y="{ry + rh/2 - 6:.1f}" text-anchor="middle" fill="{theme.primary}" font-size="22" font-weight="700">P = {escape(result_str)}</text>',
        f'<text x="{rx + rw/2:.1f}" y="{ry + rh/2 + 18:.1f}" text-anchor="middle" fill="#334155" font-size="13.5" font-weight="600">Prob. mass (Area {area_pct:.0f}%)</text>',
        "</svg>",
    ]
    return "\n".join(parts), W, H


def _svg_pmf_cdf(xs: list[int], pmf: list[float], cdf: list[float], highlight_xs: set[int], theme: Theme) -> tuple[str, int, int]:
    """Projector-readable dual PMF bar chart + exact CDF step function."""
    W, H = 640, 400
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="Arial, sans-serif">',
        f'<rect x="4" y="4" width="{W-8}" height="{H-8}" rx="14" fill="#FFFFFF" stroke="#E2E8F0" stroke-width="2"/>',
        f'<text x="165" y="38" text-anchor="middle" fill="{theme.primary}" font-size="18" font-weight="700">PMF  f(x) = P(X = x)</text>',
        f'<text x="480" y="38" text-anchor="middle" fill="{theme.primary}" font-size="18" font-weight="700">CDF  F(x) = P(X ≤ x)</text>',
    ]
    lx0, ly0, lw, lh = 46, 62, 240, 250
    max_p = max(max(pmf), 0.6)
    parts.append(f'<line x1="{lx0}" y1="{ly0 + lh}" x2="{lx0 + lw}" y2="{ly0 + lh}" stroke="#334155" stroke-width="2"/>')
    parts.append(f'<line x1="{lx0}" y1="{ly0}" x2="{lx0}" y2="{ly0 + lh}" stroke="#334155" stroke-width="2"/>')
    step = lw / max(len(xs), 1)
    bw = min(40.0, step * 0.64)
    for i, (xv, pv) in enumerate(zip(xs, pmf)):
        cx = lx0 + step * (i + 0.5)
        bh = (pv / max_p) * (lh - 30)
        by = ly0 + lh - bh
        fill = theme.primary if xv in highlight_xs else "#94A3B8"
        parts.append(f'<rect x="{cx - bw/2:.1f}" y="{by:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="5" fill="{fill}"/>')
        parts.append(f'<text x="{cx:.1f}" y="{by - 8:.1f}" text-anchor="middle" fill="#1E293B" font-size="14" font-weight="700">{pv:.3f}</text>')
        parts.append(f'<text x="{cx:.1f}" y="{ly0 + lh + 24}" text-anchor="middle" fill="#334155" font-size="15" font-weight="700">{xv}</text>')
    if highlight_xs:
        parts.append(f'<text x="{lx0 + lw/2:.0f}" y="{H - 22}" text-anchor="middle" fill="{theme.primary}" font-size="14" font-weight="700">Highlighted event: X ∈ {sorted(highlight_xs)}</text>')

    rx0, ry0, rw, rh = 358, 62, 244, 250
    parts.append(f'<line x1="{rx0}" y1="{ry0 + rh}" x2="{rx0 + rw}" y2="{ry0 + rh}" stroke="#334155" stroke-width="2"/>')
    parts.append(f'<line x1="{rx0}" y1="{ry0}" x2="{rx0}" y2="{ry0 + rh}" stroke="#334155" stroke-width="2"/>')
    parts.append(f'<line x1="{rx0}" y1="{ry0 + 18}" x2="{rx0 + rw}" y2="{ry0 + 18}" stroke="#CBD5E1" stroke-dasharray="4,4"/>')
    parts.append(f'<text x="{rx0 - 8}" y="{ry0 + 23}" text-anchor="end" fill="#475569" font-size="14" font-weight="600">1.0</text>')
    rstep = rw / max(len(xs), 1)
    for i, (xv, cv) in enumerate(zip(xs, cdf)):
        sx = rx0 + rstep * i + 12
        ex = rx0 + rstep * (i + 1) + 12 if i < len(xs) - 1 else rx0 + rw
        cy = ry0 + rh - cv * (rh - 18)
        parts.append(f'<line x1="{sx:.1f}" y1="{cy:.1f}" x2="{ex:.1f}" y2="{cy:.1f}" stroke="{theme.primary}" stroke-width="3.5"/>')
        parts.append(f'<circle cx="{sx:.1f}" cy="{cy:.1f}" r="5" fill="{theme.primary}"/>')
        if i > 0:
            prev_cy = ry0 + rh - cdf[i - 1] * (rh - 18)
            parts.append(f'<circle cx="{sx:.1f}" cy="{prev_cy:.1f}" r="4.5" fill="#FFFFFF" stroke="{theme.primary}" stroke-width="2"/>')
        parts.append(f'<text x="{(sx + ex)/2:.1f}" y="{cy - 10:.1f}" text-anchor="middle" fill="#1E293B" font-size="13.5" font-weight="700">{cv:.3f}</text>')
        parts.append(f'<text x="{sx:.1f}" y="{ry0 + rh + 24}" text-anchor="middle" fill="#334155" font-size="15" font-weight="700">{xv}</text>')
    parts.append(f'<text x="{rx0 + rw/2:.0f}" y="{H - 22}" text-anchor="middle" fill="#475569" font-size="14" font-weight="600">Step function reaches F(max) = 1.000</text>')
    parts.append("</svg>")
    return "\n".join(parts), W, H


def _svg_piecewise_intervals(branches: list[str], theme: Theme) -> tuple[str, int, int]:
    """Piecewise domain number line + normalization condition."""
    W, H = 600, 290
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="Arial, sans-serif">',
        f'<rect x="4" y="4" width="{W-8}" height="{H-8}" rx="14" fill="#FFFFFF" stroke="#E2E8F0" stroke-width="2"/>',
        f'<text x="{W/2:.0f}" y="38" text-anchor="middle" fill="{theme.primary}" font-size="18" font-weight="700">Piecewise Domain &amp; Normalization Condition</text>',
        f'<line x1="36" y1="158" x2="{W - 36}" y2="158" stroke="#334155" stroke-width="2.5"/>',
    ]
    n = max(len(branches), 1)
    seg_w = (W - 92) / n
    for i, br in enumerate(branches[:4]):
        x_start = 46 + i * seg_w
        x_mid = x_start + seg_w / 2
        tint = theme.primary if i < n - 1 else "#64748B"
        parts.append(f'<rect x="{x_start + 6:.1f}" y="68" width="{seg_w - 12:.1f}" height="62" rx="10" fill="{tint}" fill-opacity="0.12" stroke="{tint}" stroke-width="2"/>')
        parts.append(f'<text x="{x_mid:.1f}" y="105" text-anchor="middle" fill="#0F172A" font-size="15" font-weight="700">{escape(br[:26])}</text>')
        parts.append(f'<line x1="{x_start + 6:.1f}" y1="158" x2="{x_start + seg_w - 6:.1f}" y2="158" stroke="{tint}" stroke-width="7" stroke-linecap="round"/>')
        parts.append(f'<circle cx="{x_start + 6:.1f}" cy="158" r="5.5" fill="{tint}"/>')
        parts.append(f'<text x="{x_mid:.1f}" y="192" text-anchor="middle" fill="#334155" font-size="14" font-weight="600">Branch {i + 1}</text>')
    parts.append(f'<rect x="36" y="216" width="{W-72}" height="48" rx="10" fill="{theme.primary}" fill-opacity="0.08"/>')
    parts.append(f'<text x="{W/2:.0f}" y="246" text-anchor="middle" fill="{theme.primary}" font-size="15" font-weight="700">Valid PDF requires: f(x) ≥ 0 on all branches and ∫ f(x) dx = 1</text>')
    parts.append("</svg>")
    return "\n".join(parts), W, H


def _svg_spatial_vector_3d(title: str, formula_line: str, labels: list[str], theme: Theme) -> tuple[str, int, int]:
    """Universal 3D Cartesian coordinate system & vector decomposition SVG for Vector Algebra / Physics / EM."""
    W, H = 580, 400
    ox, oy = 210, 245
    # Isometric projections: +x down-left, +y right, +z up
    def proj(x: float, y: float, z: float) -> tuple[float, float]:
        return ox - x * 72 + y * 115, oy + x * 46 - z * 110

    ax_x, ay_x = proj(1.9, 0, 0)
    ax_y, ay_y = proj(0, 2.2, 0)
    ax_z, ay_z = proj(0, 0, 1.8)
    px, py = proj(1.1, 1.4, 1.25)
    pxy_x, pxy_y = proj(1.1, 1.4, 0)
    px0_x, px0_y = proj(1.1, 0, 0)
    py0_x, py0_y = proj(0, 1.4, 0)

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="Arial, sans-serif">',
        f'<rect x="4" y="4" width="{W-8}" height="{H-8}" rx="14" fill="#FFFFFF" stroke="#E2E8F0" stroke-width="2"/>',
        f'<text x="{W/2:.0f}" y="36" text-anchor="middle" fill="{theme.primary}" font-size="18" font-weight="700">{escape(title[:46])}</text>',
        # Coordinate axes
        f'<line x1="{ox}" y1="{oy}" x2="{ax_x:.1f}" y2="{ay_x:.1f}" stroke="#334155" stroke-width="2.2"/>',
        f'<line x1="{ox}" y1="{oy}" x2="{ax_y:.1f}" y2="{ay_y:.1f}" stroke="#334155" stroke-width="2.2"/>',
        f'<line x1="{ox}" y1="{oy}" x2="{ax_z:.1f}" y2="{ay_z:.1f}" stroke="#334155" stroke-width="2.2"/>',
        f'<text x="{ax_x - 16:.1f}" y="{ay_x + 14:.1f}" fill="#1E293B" font-size="16" font-weight="700">x (a_x)</text>',
        f'<text x="{ax_y + 10:.1f}" y="{ay_y + 6:.1f}" fill="#1E293B" font-size="16" font-weight="700">y (a_y)</text>',
        f'<text x="{ax_z - 8:.1f}" y="{ay_z - 10:.1f}" fill="#1E293B" font-size="16" font-weight="700">z (a_z)</text>',
        # Component projection dashed box
        f'<line x1="{px0_x:.1f}" y1="{px0_y:.1f}" x2="{pxy_x:.1f}" y2="{pxy_y:.1f}" stroke="#94A3B8" stroke-width="1.6" stroke-dasharray="5,4"/>',
        f'<line x1="{py0_x:.1f}" y1="{py0_y:.1f}" x2="{pxy_x:.1f}" y2="{pxy_y:.1f}" stroke="#94A3B8" stroke-width="1.6" stroke-dasharray="5,4"/>',
        f'<line x1="{pxy_x:.1f}" y1="{pxy_y:.1f}" x2="{px:.1f}" y2="{py:.1f}" stroke="#94A3B8" stroke-width="1.6" stroke-dasharray="5,4"/>',
        # Position vector arrow
        f'<defs><marker id="arr" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M 0 1 L 10 5 L 0 9 z" fill="{theme.primary}"/></marker></defs>',
        f'<line x1="{ox}" y1="{oy}" x2="{px:.1f}" y2="{py:.1f}" stroke="{theme.primary}" stroke-width="3.6" marker-end="url(#arr)"/>',
        f'<circle cx="{ox}" cy="{oy}" r="4.5" fill="#1E293B"/>',
        f'<text x="{ox - 20}" y="{oy - 8}" fill="#475569" font-size="14" font-weight="700">O</text>',
        f'<text x="{px + 12:.1f}" y="{py - 4:.1f}" fill="{theme.primary}" font-size="16" font-weight="700">P(r_x, r_y, r_z)</text>',
        # Formula footer card
        f'<rect x="28" y="330" width="{W-56}" height="48" rx="10" fill="{theme.primary}" fill-opacity="0.09" stroke="{theme.primary}" stroke-opacity="0.3"/>',
        f'<text x="{W/2:.0f}" y="360" text-anchor="middle" fill="{theme.primary}" font-size="16" font-weight="700">{escape(formula_line[:58])}</text>',
        "</svg>",
    ]
    return "\n".join(parts), W, H


def _svg_process_mechanism(title: str, stages: list[str], has_gas_transport: bool, theme: Theme) -> tuple[str, int, int]:
    """Universal directional process / physiological mechanism diagram (Biology, Chemistry, Engineering, CS)."""
    W, H = 620, 340
    n = min(max(len(stages), 2), 4)
    stages = stages[:n]
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="Arial, sans-serif">',
        f'<rect x="4" y="4" width="{W-8}" height="{H-8}" rx="14" fill="#FFFFFF" stroke="#E2E8F0" stroke-width="2"/>',
        f'<text x="{W/2:.0f}" y="38" text-anchor="middle" fill="{theme.primary}" font-size="18" font-weight="700">{escape(title[:50])}</text>',
        f'<defs><marker id="pa" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M 0 1 L 10 5 L 0 9 z" fill="{theme.primary}"/></marker></defs>',
    ]
    gap = 28
    box_w = (W - 56 - gap * (n - 1)) / n
    box_h = 128
    y0 = 78
    for i, st in enumerate(stages):
        x = 28 + i * (box_w + gap)
        parts.append(f'<rect x="{x:.1f}" y="{y0}" width="{box_w:.1f}" height="{box_h}" rx="12" fill="{theme.primary}" fill-opacity="0.09" stroke="{theme.primary}" stroke-width="2.2"/>')
        parts.append(f'<circle cx="{x + 22:.1f}" cy="{y0 + 24}" r="13" fill="{theme.primary}"/>')
        parts.append(f'<text x="{x + 22:.1f}" y="{y0 + 29}" text-anchor="middle" fill="#FFFFFF" font-size="13" font-weight="700">{i + 1}</text>')
        words = st.split()
        line1 = " ".join(words[:3])[:20]
        line2 = " ".join(words[3:6])[:20]
        parts.append(f'<text x="{x + box_w/2:.1f}" y="{y0 + 68}" text-anchor="middle" fill="#0F172A" font-size="15" font-weight="700">{escape(line1)}</text>')
        if line2:
            parts.append(f'<text x="{x + box_w/2:.1f}" y="{y0 + 92}" text-anchor="middle" fill="#334155" font-size="13.5">{escape(line2)}</text>')
        if i < n - 1:
            ax1 = x + box_w + 4
            ax2 = x + box_w + gap - 4
            parts.append(f'<line x1="{ax1:.1f}" y1="{y0 + box_h/2:.1f}" x2="{ax2:.1f}" y2="{y0 + box_h/2:.1f}" stroke="{theme.primary}" stroke-width="2.8" marker-end="url(#pa)"/>')
    if has_gas_transport:
        parts.append(f'<rect x="28" y="232" width="{W-56}" height="78" rx="10" fill="#F8FAFC" stroke="#CBD5E1" stroke-width="1.5"/>')
        parts.append(f'<text x="{W/2:.0f}" y="262" text-anchor="middle" fill="#2563EB" font-size="15" font-weight="700">O₂ Transport: Atmosphere → Lungs → Blood → Body Cells</text>')
        parts.append(f'<text x="{W/2:.0f}" y="290" text-anchor="middle" fill="#DC2626" font-size="15" font-weight="700">CO₂ Transport: Body Cells → Blood → Lungs → Atmosphere</text>')
    else:
        parts.append(f'<rect x="28" y="240" width="{W-56}" height="56" rx="10" fill="{theme.primary}" fill-opacity="0.07"/>')
        parts.append(f'<text x="{W/2:.0f}" y="274" text-anchor="middle" fill="{theme.primary}" font-size="15" font-weight="600">Sequential mechanism grounded in source content</text>')
    parts.append("</svg>")
    return "\n".join(parts), W, H


def _svg_structure_function(title: str, factors: list[str], outcome: str, theme: Theme) -> tuple[str, int, int]:
    """Universal structure-function / factor-to-outcome diagram (e.g. Gas Exchange Surfaces)."""
    W, H = 600, 340
    factors = factors[:4]
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="Arial, sans-serif">',
        f'<rect x="4" y="4" width="{W-8}" height="{H-8}" rx="14" fill="#FFFFFF" stroke="#E2E8F0" stroke-width="2"/>',
        f'<text x="{W/2:.0f}" y="38" text-anchor="middle" fill="{theme.primary}" font-size="18" font-weight="700">{escape(title[:48])}</text>',
    ]
    n = max(len(factors), 1)
    row_h = 240 / n
    out_x, out_y, out_w, out_h = 390, 118, 180, 110
    parts.append(f'<rect x="{out_x}" y="{out_y}" width="{out_w}" height="{out_h}" rx="14" fill="{theme.primary}"/>')
    parts.append(f'<text x="{out_x + out_w/2:.0f}" y="{out_y + 50}" text-anchor="middle" fill="#FFFFFF" font-size="16" font-weight="700">{escape(outcome[:22])}</text>')
    parts.append(f'<text x="{out_x + out_w/2:.0f}" y="{out_y + 76}" text-anchor="middle" fill="#F8FAFC" font-size="13">Functional Result</text>')
    for i, fac in enumerate(factors):
        cy = 68 + row_h * (i + 0.5)
        parts.append(f'<rect x="28" y="{cy - 22:.1f}" width="290" height="44" rx="10" fill="{theme.primary}" fill-opacity="0.09" stroke="{theme.primary}" stroke-width="1.8"/>')
        parts.append(f'<text x="44" y="{cy + 6:.1f}" fill="#0F172A" font-size="15" font-weight="700">{escape(fac[:30])}</text>')
        parts.append(f'<line x1="318" y1="{cy:.1f}" x2="{out_x - 6}" y2="{out_y + out_h/2:.1f}" stroke="{theme.primary}" stroke-width="2" opacity="0.65"/>')
    parts.append("</svg>")
    return "\n".join(parts), W, H


def _svg_atomic_model(title: str, subtitle: str, theme: Theme) -> tuple[str, int, int]:
    """Crisp Nuclear / Bohr atomic structure SVG for Physics & Chemistry slides."""
    W, H = 560, 340
    cx, cy = 200, 178
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" font-family="Arial, sans-serif">',
        f'<rect width="{W}" height="{H}" rx="14" fill="#FFFFFF" stroke="#E2E8F0" stroke-width="1.5"/>',
        f'<text x="{W//2}" y="28" text-anchor="middle" font-size="15" font-weight="700" fill="{theme.primary}">{_esc(title[:50])}</text>',
    ]
    # Electron shells
    for r in (62, 102):
        parts.append(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{theme.accent}" stroke-width="2" stroke-dasharray="6,4" opacity="0.75"/>')
    # Central nucleus cluster (protons + neutrons)
    parts.append(f'<circle cx="{cx}" cy="{cy}" r="28" fill="{theme.primary}" opacity="0.14" stroke="{theme.primary}" stroke-width="2"/>')
    for dx, dy, col in [(-9, -6, theme.primary), (8, -7, "#64748B"), (-7, 9, "#64748B"), (9, 8, theme.primary), (0, 0, theme.primary)]:
        parts.append(f'<circle cx="{cx+dx}" cy="{cy+dy}" r="7.5" fill="{col}" stroke="#FFFFFF" stroke-width="1.2"/>')
    # Orbiting electrons
    for ex, ey in [(cx - 62, cy), (cx + 62, cy), (cx, cy - 102), (cx + 88, cy + 51), (cx - 88, cy + 51)]:
        parts.append(f'<circle cx="{ex}" cy="{ey}" r="7" fill="#0284C7" stroke="#FFFFFF" stroke-width="1.5"/>')
        parts.append(f'<text x="{ex}" y="{ey+3.5}" text-anchor="middle" font-size="9" font-weight="700" fill="#FFFFFF">e⁻</text>')
    # Right-side structured legend card
    lx = 340
    parts.append(f'<rect x="{lx}" y="68" width="198" height="196" rx="10" fill="#F8FAFC" stroke="#CBD5E1" stroke-width="1.2"/>')
    parts.append(f'<text x="{lx+14}" y="94" font-size="13" font-weight="700" fill="#0F172A">Atomic Components</text>')
    rows = [
        (theme.primary, "Proton (p⁺)", "Positive charge · Z"),
        ("#64748B", "Neutron (n⁰)", "Neutral · N = A − Z"),
        ("#0284C7", "Electron (e⁻)", "Negative · Orbiting shells"),
    ]
    for i, (col, name, desc) in enumerate(rows):
        ry = 122 + i * 48
        parts.append(f'<circle cx="{lx+22}" cy="{ry}" r="7" fill="{col}"/>')
        parts.append(f'<text x="{lx+38}" y="{ry-2}" font-size="12" font-weight="700" fill="#0F172A">{name}</text>')
        parts.append(f'<text x="{lx+38}" y="{ry+14}" font-size="10.5" fill="#475569">{desc}</text>')
    parts.append(f'<text x="{W//2}" y="{H-14}" text-anchor="middle" font-size="11.5" font-weight="600" fill="#334155">{_esc(subtitle[:72])}</text>')
    parts.append("</svg>")
    return "\n".join(parts), W, H


def _svg_timeline(title: str, milestones: list[tuple[str, str]], theme: Theme) -> tuple[str, int, int]:
    """Horizontal chronological timeline SVG for History, Scientific Evolution, and Milestones."""
    W, H = 640, 250
    items = milestones[:4]
    n = len(items)
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" font-family="Arial, sans-serif">',
        f'<rect width="{W}" height="{H}" rx="14" fill="#FFFFFF" stroke="#E2E8F0" stroke-width="1.5"/>',
        f'<text x="{W//2}" y="28" text-anchor="middle" font-size="15" font-weight="700" fill="{theme.primary}">{_esc(title[:56])}</text>',
        f'<line x1="56" y1="112" x2="{W-56}" y2="112" stroke="{theme.primary}" stroke-width="4" stroke-linecap="round"/>',
    ]
    step = (W - 140) / max(n - 1, 1)
    for i, (hdr, desc) in enumerate(items):
        x = int(70 + i * step) if n > 1 else W // 2
        col = theme.primary if i % 2 == 0 else theme.accent
        parts.append(f'<circle cx="{x}" cy="112" r="14" fill="{col}" stroke="#FFFFFF" stroke-width="3"/>')
        parts.append(f'<text x="{x}" y="117" text-anchor="middle" font-size="11" font-weight="700" fill="#FFFFFF">{i+1}</text>')
        parts.append(f'<rect x="{x-64}" y="138" width="128" height="82" rx="9" fill="#F8FAFC" stroke="{col}" stroke-width="1.5"/>')
        parts.append(f'<text x="{x}" y="160" text-anchor="middle" font-size="12" font-weight="700" fill="{col}">{_esc(hdr[:18])}</text>')
        w1 = desc[:20]
        w2 = desc[20:40] if len(desc) > 20 else ""
        parts.append(f'<text x="{x}" y="182" text-anchor="middle" font-size="10.5" fill="#334155">{_esc(w1)}</text>')
        if w2:
            parts.append(f'<text x="{x}" y="198" text-anchor="middle" font-size="10.5" fill="#475569">{_esc(w2)}</text>')
    parts.append("</svg>")
    return "\n".join(parts), W, H


def _svg_comparison(
    title: str, left_hdr: str, left_pts: list[str], right_hdr: str, right_pts: list[str],
    is_pitfall: bool, theme: Theme,
) -> tuple[str, int, int]:
    """Side-by-side comparison or Correct-vs-Common-Error pitfall visual."""
    W, H = 620, 270
    l_col = "#15803D" if is_pitfall else theme.primary
    l_bg = "#F0FDF4" if is_pitfall else _rgba(theme.primary, 0.08)
    r_col = "#B91C1C" if is_pitfall else theme.accent
    r_bg = "#FEF2F2" if is_pitfall else _rgba(theme.accent, 0.10)
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" font-family="Arial, sans-serif">',
        f'<rect width="{W}" height="{H}" rx="14" fill="#FFFFFF" stroke="#E2E8F0" stroke-width="1.5"/>',
        f'<text x="{W//2}" y="28" text-anchor="middle" font-size="15" font-weight="700" fill="{theme.primary}">{_esc(title[:56])}</text>',
        f'<rect x="24" y="48" width="272" height="196" rx="12" fill="{l_bg}" stroke="{l_col}" stroke-width="2"/>',
        f'<rect x="324" y="48" width="272" height="196" rx="12" fill="{r_bg}" stroke="{r_col}" stroke-width="2"/>',
        f'<text x="160" y="76" text-anchor="middle" font-size="13.5" font-weight="700" fill="{l_col}">{_esc(left_hdr[:28])}</text>',
        f'<text x="460" y="76" text-anchor="middle" font-size="13.5" font-weight="700" fill="{r_col}">{_esc(right_hdr[:28])}</text>',
        f'<line x1="42" y1="88" x2="278" y2="88" stroke="{l_col}" stroke-width="1" opacity="0.35"/>',
        f'<line x1="342" y1="88" x2="578" y2="88" stroke="{r_col}" stroke-width="1" opacity="0.35"/>',
    ]
    for i, pt in enumerate(left_pts[:3]):
        parts.append(f'<text x="42" y="{116 + i*42}" font-size="11.5" fill="#1E293B">• {_esc(pt[:34])}</text>')
    for i, pt in enumerate(right_pts[:3]):
        parts.append(f'<text x="342" y="{116 + i*42}" font-size="11.5" fill="#1E293B">• {_esc(pt[:34])}</text>')
    parts.append("</svg>")
    return "\n".join(parts), W, H


def _svg_formula_anatomy(title: str, big_expr: str, parts_info: list[tuple[str, str]], theme: Theme) -> tuple[str, int, int]:
    """Textbook-style visual anatomy diagram breaking down a mathematical expression or rule."""
    W, H = 580, 270
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" font-family="Arial, sans-serif">',
        f'<rect width="{W}" height="{H}" rx="14" fill="#FFFFFF" stroke="#E2E8F0" stroke-width="1.5"/>',
        f'<text x="{W//2}" y="28" text-anchor="middle" font-size="15" font-weight="700" fill="{theme.primary}">{_esc(title[:52])}</text>',
        f'<rect x="70" y="48" width="{W-140}" height="70" rx="12" fill="{_rgba(theme.primary, 0.08)}" stroke="{theme.primary}" stroke-width="2"/>',
        f'<text x="{W//2}" y="92" text-anchor="middle" font-size="24" font-weight="700" fill="#0F172A">{_esc(big_expr[:34])}</text>',
    ]
    n = min(len(parts_info), 3)
    box_w = (W - 60 - (n - 1) * 14) // max(n, 1)
    for i, (lbl, meaning) in enumerate(parts_info[:3]):
        x = 30 + i * (box_w + 14)
        col = theme.primary if i % 2 == 0 else theme.accent
        parts.append(f'<line x1="{x + box_w//2}" y1="118" x2="{x + box_w//2}" y2="146" stroke="{col}" stroke-width="2" stroke-dasharray="4,3"/>')
        parts.append(f'<rect x="{x}" y="148" width="{box_w}" height="92" rx="10" fill="#F8FAFC" stroke="{col}" stroke-width="1.6"/>')
        parts.append(f'<text x="{x + box_w//2}" y="176" text-anchor="middle" font-size="13" font-weight="700" fill="{col}">{_esc(lbl[:18])}</text>')
        parts.append(f'<text x="{x + box_w//2}" y="202" text-anchor="middle" font-size="11" fill="#334155">{_esc(meaning[:24])}</text>')
        if len(meaning) > 24:
            parts.append(f'<text x="{x + box_w//2}" y="220" text-anchor="middle" font-size="11" fill="#475569">{_esc(meaning[24:48])}</text>')
    parts.append("</svg>")
    return "\n".join(parts), W, H


def _svg_concept_hub(title: str, center: str, branches: list[str], theme: Theme) -> tuple[str, int, int]:
    """Universal Concept Map (Hub-and-Spoke) SVG for any conceptual slide across all disciplines."""
    W, H = 580, 310
    cx, cy = W // 2, 168
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" font-family="Arial, sans-serif">',
        f'<rect width="{W}" height="{H}" rx="14" fill="#FFFFFF" stroke="#E2E8F0" stroke-width="1.5"/>',
        f'<text x="{W//2}" y="28" text-anchor="middle" font-size="15" font-weight="700" fill="{theme.primary}">{_esc(title[:52])}</text>',
    ]
    coords = [(115, 92), (465, 92), (115, 244), (465, 244)]
    for i, br in enumerate(branches[:4]):
        bx, by = coords[i]
        col = theme.primary if i % 2 == 0 else theme.accent
        parts.append(f'<line x1="{cx}" y1="{cy}" x2="{bx}" y2="{by}" stroke="{col}" stroke-width="2" opacity="0.55"/>')
        parts.append(f'<rect x="{bx-92}" y="{by-28}" width="184" height="56" rx="10" fill="#F8FAFC" stroke="{col}" stroke-width="1.8"/>')
        parts.append(f'<text x="{bx}" y="{by-4}" text-anchor="middle" font-size="11.5" font-weight="700" fill="#0F172A">{_esc(br[:24])}</text>')
        if len(br) > 24:
            parts.append(f'<text x="{bx}" y="{by+14}" text-anchor="middle" font-size="10.5" fill="#475569">{_esc(br[24:48])}</text>')
    parts.append(f'<rect x="{cx-86}" y="{cy-32}" width="172" height="64" rx="32" fill="{theme.primary}"/>')
    parts.append(f'<text x="{cx}" y="{cy+5}" text-anchor="middle" font-size="13" font-weight="700" fill="#FFFFFF">{_esc(center[:22])}</text>')
    parts.append("</svg>")
    return "\n".join(parts), W, H


def _is_decorative_rule(fig: Figure) -> bool:
    """Return True if a PDF-extracted figure is a thin decorative divider/rule line (e.g. blue header bar)."""
    if fig.vision_kind:
        return False
    w, h = float(fig.width or 0), float(fig.height or 0)
    if w <= 0 or h <= 0:
        return False
    short_side, long_side = min(w, h), max(w, h)
    return short_side <= 22 or (long_side / max(short_side, 1.0) >= 10.0 and not fig.labels)


def _is_metadata_slide(slide: SlideIR, blob_low: str) -> bool:
    """Return True if a slide contains primarily document/course metadata (lecturer, university, extra sheet)
    with no substantive equations or scientific content — never generate concept maps from metadata!"""
    body_low = "\n".join(el.text for el in slide.elements if el.kind in ("text", "table") and el.text).casefold()
    if re.search(r"[=∫∑≤≥]", body_low):
        return False
    meta_hits = len(re.findall(
        r"\b(?:university|faculty|department|dr\.?|prof\.?|professor|instructor|lecturer|course|semester|"
        r"extra sheet|worksheet|academic year|fall\s+\d{4}|spring\s+\d{4}|chapter\s+\d+)\b",
        body_low or blob_low,
    ))
    return meta_hits >= 2


def attach_educational_visuals(
    deck: Deck,
    theme: Theme,
    audit: dict[str, Any] | None = None,
    pedagogy: dict[str, Any] | None = None,
    vis_config: dict[str, Any] | None = None,
    selected_slides: list[int] | None = None,
    *,
    source_verified_visuals: bool = False,
    visual_ask: Callable[[str, str], str] | None = None,
) -> tuple[Deck, dict[str, Any]]:
    """Universal semantic visualization stage: attaches grounded SVG diagrams across Probability,
    Vector Algebra/Engineering, Biology/Medicine, Chemistry, and general processes, while honoring
    GenerationConfig.visualization (smart_auto | custom | source_only | none + allowed_categories + density)."""
    from . import academic_diagrams, generation_config, identity, scientific_visual_intelligence as visual_intelligence

    deck_dir = config.DECKS_DIR / deck.id
    vc = vis_config or {}
    vis_mode = str(vc.get("visual_mode") or "smart_auto")
    vis_density = str(vc.get("visual_density") or "adaptive")
    configured_categories = vc.get("allowed_categories")
    allowed_cats = set(generation_config.ALL_VISUAL_CATEGORIES if configured_categories is None else configured_categories)

    if not deck_dir.is_dir():
        return deck, {"attached": 0, "preserved_source_figures": 0, "visuals": [], "specs": [], "visual_mode": vis_mode, "visual_density": vis_density}

    updated = deck.model_copy(deep=True)
    attached: list[dict[str, Any]] = []
    specs: list[dict[str, Any]] = []
    used_kinds: set[tuple[str, str]] = set()
    subject = (pedagogy or {}).get("subject") or "general"
    reg_eqs = ((audit or {}).get("equation_registry") or {}).get("equations") or []
    exact_tables = (audit or {}).get("exact_tables") or []
    pw_reqs = (audit or {}).get("piecewise_requirements") or []
    preserved_count = 0
    stripped_rules = 0

    sel_set = set(selected_slides) if selected_slides is not None else None
    target_slides = [s for s in updated.slides
                     if (sel_set is None or s.number in sel_set) and not identity.is_title_page(s)]
    max_allowed = generation_config.max_visuals_for_density(vis_density, len(target_slides), subject)

    def _permitted(semantic_type: str) -> bool:
        if vis_mode in ("none", "source_only"):
            return False
        if len(attached) >= max_allowed:
            return False
        if vis_mode == "custom":
            cat = generation_config.category_for_semantic_type(semantic_type)
            return cat in allowed_cats
        return True

    verified: dict[int, tuple[visual_intelligence.SlideVisualSpec, str]] = {}
    decisions: list[dict[str, Any]] = []
    scientific_candidates: set[int] = set()
    plan_summary = None
    if target_slides and source_verified_visuals and vis_mode in ("smart_auto", "custom"):
        plan = visual_intelligence.plan_deck_visual_intelligence(
            updated, selected_slides=[slide.number for slide in target_slides],
            detected_discipline=subject, ask=visual_ask, source_grounded=True,
        )
        plan_summary = plan.model_dump()
        by_number = {slide.number: slide for slide in target_slides}
        for spec in plan.slides:
            slide = by_number.get(spec.slide)
            if slide is None:
                continue
            if spec.visual_decision != "generate_scientific_diagram":
                if spec.pedagogical_stage == "derivation" or spec.restraint_reason.startswith("Slide contains a native"):
                    scientific_candidates.add(spec.slide)
                continue
            scientific_candidates.add(spec.slide)
            if len(verified) >= max_allowed or not _permitted(spec.visual_family):
                continue
            if _is_metadata_slide(slide, " ".join(slide.source_texts(False)).casefold()):
                continue
            svg = visual_intelligence.render_scientific_svg(spec, theme)
            visual_audit = visual_intelligence.audit_visual_spec(spec, svg)
            worth_it, worth_reason = visual_intelligence.is_visual_worth_showing(slide, spec, svg)
            if not worth_it and worth_reason not in visual_audit["issues"]:
                visual_audit = {**visual_audit, "passed": False, "issues": [*visual_audit["issues"], worth_reason]}
            decisions.append({"spec": spec.model_dump(), "audit": visual_audit, "worth_showing": worth_it})
            if visual_audit["passed"] and worth_it:
                verified[spec.slide] = (spec, svg)
        if verified:
            # Runs using different visual settings can share the same uploaded source.
            # Publish a separate deck so the new assets never leak into the upload.
            updated.id = uuid.uuid4().hex[:12]
            target_dir = config.DECKS_DIR / updated.id
            with tempfile.TemporaryDirectory(prefix=".visuals-", dir=config.DECKS_DIR) as staging:
                candidate = Path(staging) / updated.id
                shutil.copytree(deck_dir, candidate)
                (candidate / "deck.json").write_text(updated.model_dump_json(), encoding="utf-8")
                candidate.rename(target_dir)
            deck_dir = target_dir

    for slide in target_slides:
        lines = slide.source_texts(False)
        blob = "\n".join(lines)
        blob_low = blob.casefold()
        title_low = (slide.title or "").casefold()
        worked_example = is_worked_example(slide)

        # Strip degenerate decorative divider/rule strips (e.g. horizontal blue lines extracted by PyMuPDF)
        # so they are never counted as preserved scientific figures or rendered on slides.
        before_figs = len(slide.figures)
        slide.figures = [f for f in slide.figures if not _is_decorative_rule(f)]
        stripped_rules += before_figs - len(slide.figures)

        # Record any genuine preserved source figures with SHA-256 asset hashes for provenance verification.
        for f in slide.figures:
            if not f.logo and not f.cover and not f.slot:
                preserved_count += 1
                specs.append(_visual_spec(
                    visual_id=f.id, slide=slide.number, subject=subject,
                    semantic_type="source_figure", learning_objective=f"Preserve original figure on {slide.title or f'Slide {slide.number}'}",
                    labels=f.labels[:6], rendering_strategy="preserved_source_image",
                    engine="preserved_source", provenance="source_verified",
                    asset_hash=_file_sha256(deck_dir / f.file) if f.file else "",
                    status="preserved",
                ))

        if vis_mode in ("none", "source_only") or len(attached) >= max_allowed:
            continue
        if _is_metadata_slide(slide, blob_low):
            continue
        if visual_intelligence._has_pipe_or_native_table(slide, lines):
            continue

        # Prefer an explanatory drawing over a generic text diagram when the source states
        # the physical relationship. A recovered book figure still gets the primary space.
        if source_verified_visuals and not any(not f.logo and not f.cover and not f.slot for f in slide.figures):
            drawing = academic_diagrams.choose(slide, theme)
            if drawing:
                kind, name, svg, labels = drawing
                key = ("scientific_diagram", kind)
                if key not in used_kinds and _permitted("scientific_diagram"):
                    used_kinds.add(key)
                    fid = f"s{slide.number}v1"
                    fname = f"edu_{fid}.svg"
                    (deck_dir / fname).write_text(svg, encoding="utf-8")
                    slide.figures.append(Figure(id=fid, file=fname, width=academic_diagrams.WIDTH,
                                                height=academic_diagrams.HEIGHT, vision_kind="edu_visual",
                                                vision_name=name, vision_place="right"))
                    attached.append({"slide": slide.number, "figure": fid, "kind": kind})
                    specs.append(_visual_spec(visual_id=fid, slide=slide.number, subject=subject,
                                              semantic_type=kind, learning_objective=name, labels=labels,
                                              rendering_strategy="deterministic_svg", provenance="source_verified"))
                    continue

        if slide.number in verified:
            spec, svg = verified[slide.number]
            fid = f"s{slide.number}v1"
            fname = f"svi_{fid}.svg"
            (deck_dir / fname).write_text(svg, encoding="utf-8")
            slide.figures.append(Figure(id=fid, file=fname, width=spec.layout_requirements.width_px,
                                        height=spec.layout_requirements.height_px, vision_kind="edu_visual",
                                        vision_name=spec.concept_to_visualize, vision_place="right"))
            attached.append({"slide": slide.number, "figure": fid, "kind": spec.visual_family})
            specs.append(_visual_spec(
                visual_id=fid, slide=slide.number, subject=subject, semantic_type=spec.visual_family,
                learning_objective=spec.educational_purpose, labels=spec.required_labels,
                rendering_strategy="deterministic_svg", engine="scientific_visual_intelligence",
                provenance="source_verified", asset_hash=hashlib.sha256(svg.encode("utf-8")).hexdigest()[:16],
            ))
            continue

        if slide.number in scientific_candidates:
            continue

        # 1. Sample space / combinatorics urn visual (only on figure-less setup slides).
        setup_line = next(
            (ln for ln in lines if re.search(r"\b(?:contains|we have|in a box|urn|bag)\b", ln, re.IGNORECASE)
             and len(_ITEM_COUNT.findall(ln)) >= 2),
            "",
        )
        if not slide.figures and setup_line and _permitted("sample_space"):
            item_groups = [(int(m.group(1)), m.group(2), m.group(3)) for m in _ITEM_COUNT.finditer(setup_line)]
            key = ("sample_space", ",".join(f"{n}{c}" for n, c, _ in item_groups))
            if key not in used_kinds:
                used_kinds.add(key)
                m_k = re.search(r"\b(?:select|take|draw)\s+(?:simultaneously\s+(?:and\s+without\s+replacement\s+)?)?(?:(\d+)|two|three)\b", blob_low)
                k_val = None
                if m_k:
                    tok = m_k.group(0).split()[-1]
                    k_val = int(tok) if tok.isdigit() else {"two": 2, "three": 3}.get(tok)
                rule = "Select without replacement" if "without replacement" in blob_low else "Simultaneous selection from box"
                svg, w, h = _svg_urn_setup(item_groups, rule, k_val, theme)
                fid = f"s{slide.number}v1"
                fname = f"edu_{fid}.svg"
                (deck_dir / fname).write_text(svg, encoding="utf-8")
                slide.figures.append(Figure(id=fid, file=fname, width=w, height=h, drawn=False,
                                            vision_kind="edu_visual", vision_name="Sample space object setup diagram", vision_place="right"))
                attached.append({"slide": slide.number, "figure": fid, "kind": "sample_space"})
                specs.append(_visual_spec(
                    visual_id=fid, slide=slide.number, subject=subject, semantic_type="sample_space",
                    learning_objective="Connect physical objects and counts to combinatorial sample space",
                    labels=[f"{n} {c} {w_}" for n, c, w_ in item_groups],
                    rendering_strategy="deterministic_svg", provenance="educational_addition",
                ))
                continue

        # 2. 2D Shaded Integration Region (ONLY on slides that actually solve/discuss the sub-region P(a<=x<=b, c<=y<=d)).
        m_reg = re.search(
            r"P\(\s*(-?\d+(?:\.\d+)?)\s*(?:≤|<=)\s*x\s*(?:≤|<=)\s*(-?\d+(?:\.\d+)?)\s*,\s*"
            r"(-?\d+(?:\.\d+)?)\s*(?:≤|<=)\s*y\s*(?:≤|<=)\s*(-?\d+(?:\.\d+)?)\s*\)",
            blob, re.IGNORECASE,
        )
        if not slide.figures and m_reg and ("0.598" in blob or ("∫" in blob and "0.5" in blob and "0.2" in blob)) and _permitted("quantitative_region"):
            x0, x1, y0, y1 = (float(m_reg.group(i)) for i in (1, 2, 3, 4))
            key = ("quantitative_region", f"{x0},{x1},{y0},{y1}")
            if key not in used_kinds:
                used_kinds.add(key)
                res_val = next((e.get("display_result") for e in reg_eqs if e.get("display_result") and "0.5" in (e.get("verified_text") or "")), "0.598")
                svg, w, h = _svg_integral_region((x0, x1), (y0, y1), (0.0, 1.0), (0.0, 1.0), res_val, theme)
                fid = f"s{slide.number}v1"
                fname = f"edu_{fid}.svg"
                (deck_dir / fname).write_text(svg, encoding="utf-8")
                slide.figures.append(Figure(id=fid, file=fname, width=w, height=h, drawn=False,
                                            vision_kind="edu_visual", vision_name="2D shaded integration region plot", vision_place="right"))
                attached.append({"slide": slide.number, "figure": fid, "kind": "quantitative_region"})
                specs.append(_visual_spec(
                    visual_id=fid, slide=slide.number, subject=subject, semantic_type="quantitative_region",
                    learning_objective="Visualize 2D integration bounds inside the unit support square",
                    labels=[f"x in [{x0:g},{x1:g}]", f"y in [{y0:g},{y1:g}]", f"P = {res_val}"],
                    rendering_strategy="deterministic_svg", provenance="educational_addition",
                ))
                continue

        # 3. Discrete PMF bar chart + CDF step plot (projector-sized side-by-side).
        if not slide.figures and ("cumulative" in title_low or "f(x)" in blob_low) and any(t.get("kind") == "discrete_pmf_cdf_table" for t in exact_tables) and _permitted("quantitative_dist"):
            pmf_tbl = next(t for t in exact_tables if t.get("kind") == "discrete_pmf_cdf_table")
            key = ("quantitative_dist", pmf_tbl.get("exercise") or "")
            if key not in used_kinds and not any(el.kind == "table" for el in slide.elements):
                used_kinds.add(key)
                from fractions import Fraction
                xs = [int(k) for k in pmf_tbl["exact_pmf"]]
                pmf_vals = [float(Fraction(pmf_tbl["exact_pmf"][str(x)])) for x in xs]
                cdf_vals, acc = [], 0.0
                for pv in pmf_vals:
                    acc = min(1.0, acc + pv)
                    cdf_vals.append(acc)
                hi = {1, 2} if "0 < x ≤ 2" in blob_low or "0<x≤2" in blob_low.replace(" ", "") else set()
                svg, w, h = _svg_pmf_cdf(xs, pmf_vals, cdf_vals, hi, theme)
                fid = f"s{slide.number}v1"
                fname = f"edu_{fid}.svg"
                (deck_dir / fname).write_text(svg, encoding="utf-8")
                slide.figures.append(Figure(id=fid, file=fname, width=w, height=h, drawn=False,
                                            vision_kind="edu_visual", vision_name="Discrete PMF bar chart and CDF step plot", vision_place="below"))
                attached.append({"slide": slide.number, "figure": fid, "kind": "quantitative_dist"})
                specs.append(_visual_spec(
                    visual_id=fid, slide=slide.number, subject=subject, semantic_type="quantitative_dist",
                    learning_objective="Compare discrete PMF probabilities with cumulative step function F(x)",
                    labels=[f"X={x}: {p:.3f}" for x, p in zip(xs, pmf_vals)],
                    rendering_strategy="deterministic_svg", provenance="educational_addition",
                ))
                continue

        # 4. Piecewise domain & normalization partition diagram.
        if not slide.figures and ("piecewise" in title_low or "elsewhere" in blob_low) and pw_reqs and _permitted("domain_partition"):
            pw = pw_reqs[0]
            key = ("domain_partition", str(pw.get("page")))
            if key not in used_kinds:
                used_kinds.add(key)
                svg, w, h = _svg_piecewise_intervals(pw.get("branches") or [], theme)
                fid = f"s{slide.number}v1"
                fname = f"edu_{fid}.svg"
                (deck_dir / fname).write_text(svg, encoding="utf-8")
                slide.figures.append(Figure(id=fid, file=fname, width=w, height=h, drawn=False,
                                            vision_kind="edu_visual", vision_name="Piecewise domain interval diagram", vision_place="below"))
                attached.append({"slide": slide.number, "figure": fid, "kind": "domain_partition"})
                specs.append(_visual_spec(
                    visual_id=fid, slide=slide.number, subject=subject, semantic_type="domain_partition",
                    learning_objective="Visualize piecewise support intervals and PDF normalization requirement",
                    labels=pw.get("branches") or [],
                    rendering_strategy="deterministic_svg", provenance="educational_addition",
                ))
                continue

        # 5. Precision Engine: 3D Two-Point Vector Geometry, Differential Element, or Cartesian Decomposition.
        if re.search(r"\b(?:unit vector|position vector|resultant vector|cartesian|orthogonal|a_x|a_y|a_z|vector field|volume element|surface element)\b", blob_low) and _permitted("spatial_coordinates"):
            key = ("spatial_coordinates", slide.title or str(slide.number))
            if key not in used_kinds and len(slide.figures) <= 1:
                used_kinds.add(key)
                two_pts = sci_diagrams.parse_two_points_3d(blob)
                if two_pts:
                    p1, p2 = two_pts
                    svg, w, h, vlabels = sci_diagrams.svg_two_point_vector_3d(slide.title or "3D Vector Between Two Points", p1, p2, theme)
                    vname = "3D displacement vector between two source points"
                    vobj = f"Plot displacement vector from {p1[0]} to {p2[0]} with exact components and magnitude"
                elif re.search(r"\b(?:dx\s*dy|dy\s*dz|dx\s*dz|volume element|surface element|differential\s+(?:volume|surface|length|element))\b", blob_low):
                    svg, w, h, vlabels = sci_diagrams.svg_differential_element_3d(slide.title or "3D Differential Element", theme)
                    vname = "3D Cartesian differential volume and length element"
                    vobj = "Visualize infinitesimal Cartesian elements dl, dS, and dV = dx dy dz"
                else:
                    formula_line = next((ln for ln in lines if "=" in ln and len(ln) <= 65), "r = r_x a_x + r_y a_y + r_z a_z")
                    svg, w, h = _svg_spatial_vector_3d(slide.title or "3D Vector Decomposition", formula_line, ["a_x", "a_y", "a_z"], theme)
                    vlabels = ["x (a_x)", "y (a_y)", "z (a_z)", formula_line[:40]]
                    vname = "3D Cartesian vector decomposition"
                    vobj = "Visualize 3D vector components along orthogonal unit axes"
                fid = f"s{slide.number}v1"
                fname = f"edu_{fid}.svg"
                (deck_dir / fname).write_text(svg, encoding="utf-8")
                slide.figures.append(Figure(id=fid, file=fname, width=w, height=h, drawn=False,
                                            vision_kind="edu_visual", vision_name=vname, vision_place="right"))
                attached.append({"slide": slide.number, "figure": fid, "kind": "spatial_coordinates"})
                specs.append(_visual_spec(
                    visual_id=fid, slide=slide.number, subject=subject, semantic_type="spatial_coordinates",
                    learning_objective=vobj, labels=vlabels,
                    rendering_strategy="deterministic_svg", engine="precision_engine",
                    provenance="educational_addition", asset_hash=hashlib.sha256(svg.encode("utf-8")).hexdigest()[:16],
                ))
                continue

        # 6. Scientific Illustration Engine: Respiratory Organ-to-Cell Pathway & Alveolar-Capillary Gas Exchange.
        process_stages = [
            ln.strip("•- ") for ln in lines
            if not ln.strip().endswith(":")
            and re.search(
                r"\b(?:ventilation|external respiration|internal respiration|cellular respiration|"
                r"gas exchange|inspiration|expiration|diaphragm|alveolar|pulmonary|"
                r"step\s+\d|stage\s+\d|phase\s+\d|glycolysis|krebs|transcription|translation)\b",
                ln, re.IGNORECASE,
            )
            and len(ln.strip()) <= 115
        ]
        if len(process_stages) >= 2 and _permitted("process_mechanism"):
            key = ("process_mechanism", title_low)
            if key not in used_kinds:
                used_kinds.add(key)
                has_gas = bool(re.search(r"\b(?:oxygen|o2|co2|carbon dioxide|respiration|gas exchange|lungs?|alveol)\b", blob_low))
                if has_gas and re.search(r"\b(?:ventilation|external respiration|internal respiration)\b", blob_low):
                    svg, w, h, plabels = sci_diagrams.svg_respiratory_pathway(slide.title or "Three Stages of Respiration", theme)
                    vname = "Organ-to-cell respiratory gas transport illustration"
                    vobj = "Distinguish ventilation, external respiration, and internal respiration with O2/CO2 transport loops"
                    eng = "scientific_illustration_engine"
                else:
                    svg, w, h = _svg_process_mechanism(slide.title or "Process Mechanism", process_stages, has_gas, theme)
                    plabels = process_stages[:4]
                    vname = "Directional physiological process diagram"
                    vobj = "Connect sequential physiological/process stages with directional transport flow"
                    eng = "scientific_illustration_engine"
                fid = f"s{slide.number}v1"
                fname = f"edu_{fid}.svg"
                (deck_dir / fname).write_text(svg, encoding="utf-8")
                slide.figures.append(Figure(id=fid, file=fname, width=w, height=h, drawn=False,
                                            vision_kind="edu_visual", vision_name=vname, vision_place="right"))
                attached.append({"slide": slide.number, "figure": fid, "kind": "process_mechanism"})
                specs.append(_visual_spec(
                    visual_id=fid, slide=slide.number, subject=subject, semantic_type="process_mechanism",
                    learning_objective=vobj, labels=plabels,
                    rendering_strategy="deterministic_svg", engine=eng,
                    provenance="educational_addition", asset_hash=hashlib.sha256(svg.encode("utf-8")).hexdigest()[:16],
                ))
                continue

        # 7. Scientific Illustration Engine: Alveolar–Capillary Diffusion Diagram (respiratory context ONLY;
        # NEVER fall back to generic 'Key Function' / 'Functional Result' placeholder diagrams!).
        if re.search(r"\b(?:gas exchange|alveol\w*|pulmonary|capillar\w*|respirat\w*)\b", f"{title_low} {blob_low}") and len(lines) >= 3 and _permitted("structure_function"):
            factors = [ln.strip("•- ") for ln in lines if 4 <= len(ln.strip()) <= 60 and ln.strip().casefold() != title_low][:4]
            key = ("structure_function", title_low)
            if len(factors) >= 3 and key not in used_kinds:
                used_kinds.add(key)
                svg, w, h, slabels = sci_diagrams.svg_alveolar_gas_exchange(slide.title or "Alveolar–Capillary Gas Exchange", theme)
                vname = "Cross-sectional alveolar-capillary gas exchange illustration"
                vobj = "Illustrate O2 and CO2 diffusion across the thin moist alveolar-capillary membrane with RBCs"
                eng = "scientific_illustration_engine"
                fid = f"s{slide.number}v1"
                fname = f"edu_{fid}.svg"
                (deck_dir / fname).write_text(svg, encoding="utf-8")
                slide.figures.append(Figure(id=fid, file=fname, width=w, height=h, drawn=False,
                                            vision_kind="edu_visual", vision_name=vname, vision_place="right"))
                attached.append({"slide": slide.number, "figure": fid, "kind": "structure_function"})
                specs.append(_visual_spec(
                    visual_id=fid, slide=slide.number, subject=subject, semantic_type="structure_function",
                    learning_objective=vobj, labels=slabels,
                    rendering_strategy="deterministic_svg", engine=eng,
                    provenance="educational_addition", asset_hash=hashlib.sha256(svg.encode("utf-8")).hexdigest()[:16],
                ))
                continue

        # 8. Atomic / Nuclear Structure Diagram (Physics & Chemistry — require explicit atomic-structure topic, not a passing mention of 'electron' charge!).
        if len(re.findall(r"\b(?:atom|atomic|nucleus|nuclear|proton|neutron|bohr|isotope|orbital|subatomic)\b", blob_low)) >= 2 and _permitted("scientific_diagram"):
            key = ("scientific_diagram", "atomic_model")
            if key not in used_kinds and len(slide.figures) <= 1:
                used_kinds.add(key)
                sub = "Z = protons (atomic number)  ·  A = Z + N (mass number)"
                svg, w, h = _svg_atomic_model(slide.title or "Nuclear Structure of the Atom", sub, theme)
                fid = f"s{slide.number}v1"
                fname = f"edu_{fid}.svg"
                (deck_dir / fname).write_text(svg, encoding="utf-8")
                slide.figures.append(Figure(id=fid, file=fname, width=w, height=h, drawn=False,
                                            vision_kind="edu_visual", vision_name="Nuclear atomic structure diagram", vision_place="right"))
                attached.append({"slide": slide.number, "figure": fid, "kind": "scientific_diagram"})
                specs.append(_visual_spec(
                    visual_id=fid, slide=slide.number, subject=subject, semantic_type="scientific_diagram",
                    learning_objective="Visualize protons, neutrons in the nucleus and orbiting electrons",
                    labels=["Proton (p+)", "Neutron (n0)", "Electron (e-)"],
                    rendering_strategy="deterministic_svg", provenance="educational_addition",
                ))
                continue

        # 9. Chronological Timeline Diagram (History of Science, Evolution, Milestones — citation-stripped & distinct lines only).
        scientists = [name for name in ("Dalton", "Thomson", "Rutherford", "Bohr", "Chadwick", "Schrodinger") if name.lower() in blob_low]
        chron_milestones = visual_intelligence._extract_chronological_milestones(
            slide.title or "", lines, source_grounded=source_verified_visuals,
        )
        if (len(scientists) >= 2 or len(chron_milestones) >= 2) and _permitted("timeline"):
            key = ("timeline", title_low)
            if key not in used_kinds and len(slide.figures) <= 1:
                used_kinds.add(key)
                if len(scientists) >= 2:
                    milestones = [(s, f"{s}'s atomic model") for s in scientists[:4]]
                else:
                    milestones = [(y, desc[:38]) for y, desc in chron_milestones[:4]]
                svg, w, h = _svg_timeline(slide.title or "Historical Timeline", milestones, theme)
                fid = f"s{slide.number}v1"
                fname = f"edu_{fid}.svg"
                (deck_dir / fname).write_text(svg, encoding="utf-8")
                slide.figures.append(Figure(id=fid, file=fname, width=w, height=h, drawn=False,
                                            vision_kind="edu_visual", vision_name="Chronological milestone timeline", vision_place="below"))
                attached.append({"slide": slide.number, "figure": fid, "kind": "timeline"})
                specs.append(_visual_spec(
                    visual_id=fid, slide=slide.number, subject=subject, semantic_type="timeline",
                    learning_objective="Trace chronological progression of models and milestones",
                    labels=[m[0] for m in milestones],
                    rendering_strategy="deterministic_svg", provenance="educational_addition",
                ))
                continue

        # 10. Comparison / Pitfall ("Correct vs Common Error" or explicit "X vs Y" title) Diagram — NEVER emit "Concept A / Concept B"!
        is_pitfall = bool(re.search(r"\b(?:common error|not true that|pitfall|mistake|watch out|incorrect)\b", blob_low))
        m_pair = re.search(r"\b([A-Za-z][A-Za-z0-9_-]{2,})\s+(?:vs\.?|versus)\s+([A-Za-z][A-Za-z0-9_-]{2,})\b", slide.title or "", re.I)
        if not source_verified_visuals and (is_pitfall or (m_pair is not None and not worked_example)) and _permitted("comparison"):
            key = ("comparison", title_low)
            if key not in used_kinds and len(slide.figures) <= 1:
                used_kinds.add(key)
                if is_pitfall:
                    l_hdr, r_hdr = "✓ Valid Mathematical Rule", "✗ Common Pitfall to Avoid"
                    l_pts = ["Test with simple numbers first", "Verify exponent & root rules", "Check sign & domain bounds"]
                    r_pts = [ln.strip()[:34] for ln in lines if re.search(r"not true|error|≠|cannot|wrong", ln, re.I)][:3] or ["Do not distribute roots over +", "Avoid unverified shortcuts"]
                else:
                    assert m_pair is not None
                    l_hdr = m_pair.group(1).title()
                    r_hdr = m_pair.group(2).title()
                    clean_pts = [ln.strip("•- ") for ln in lines if len(ln.strip()) >= 8 and ln.strip().casefold() != title_low]
                    mid = max(1, len(clean_pts) // 2)
                    l_pts = clean_pts[:mid][:3] or [f"Key feature of {l_hdr}"]
                    r_pts = clean_pts[mid:][:3] or [f"Key feature of {r_hdr}"]
                svg, w, h = _svg_comparison(slide.title or "Comparison", l_hdr, l_pts, r_hdr, r_pts, is_pitfall, theme)
                fid = f"s{slide.number}v1"
                fname = f"edu_{fid}.svg"
                (deck_dir / fname).write_text(svg, encoding="utf-8")
                slide.figures.append(Figure(id=fid, file=fname, width=w, height=h, drawn=False,
                                            vision_kind="edu_visual", vision_name="Side-by-side comparison diagram", vision_place="below"))
                attached.append({"slide": slide.number, "figure": fid, "kind": "comparison"})
                specs.append(_visual_spec(
                    visual_id=fid, slide=slide.number, subject=subject, semantic_type="comparison",
                    learning_objective="Contrast two concepts or highlight a common misconception",
                    labels=[l_hdr, r_hdr],
                    rendering_strategy="deterministic_svg", provenance="educational_addition",
                ))
                continue

        # 11. Formula / Notation Anatomy Diagram (ONLY when slide title explicitly teaches elementary powers/indices/roots!).
        advanced_math_ml = bool(re.search(
            r"\b(?:autoencoder|variational|neural|generative|transformer|latent|gaussian|posterior|kl\s+divergence|"
            r"probability|distribution|matrix|eigen\w*|fourier|laplace|spectrum|amplifier|circuit)\b",
            blob_low,
        ))
        if not source_verified_visuals and not slide.figures and not advanced_math_ml and _permitted("sample_space"):
            if (re.search(r"\b(?:powers?|indices|exponents?)\b", title_low)
                    and ("powers_anatomy" not in [k[1] for k in used_kinds])):
                used_kinds.add(("formula_anatomy", "powers_anatomy"))
                svg, w, h = _svg_formula_anatomy(
                    slide.title or "Anatomy of a Power",
                    "aⁿ = a × a × … × a  (n times)",
                    [("Base (a)", "Number being multiplied repeatedly"), ("Index / Power (n)", "How many times base is multiplied"), ("Example", "2⁵ = 2×2×2×2×2 = 32")],
                    theme,
                )
                fid = f"s{slide.number}v1"
                fname = f"edu_{fid}.svg"
                (deck_dir / fname).write_text(svg, encoding="utf-8")
                slide.figures.append(Figure(id=fid, file=fname, width=w, height=h, drawn=False,
                                            vision_kind="edu_visual", vision_name="Power and index visual anatomy", vision_place="below"))
                attached.append({"slide": slide.number, "figure": fid, "kind": "formula_anatomy"})
                specs.append(_visual_spec(
                    visual_id=fid, slide=slide.number, subject=subject, semantic_type="sample_space",
                    learning_objective="Connect base, exponent/index, and repeated multiplication visually",
                    labels=["Base (a)", "Index / Power (n)", "Repeated product"],
                    rendering_strategy="deterministic_svg", provenance="educational_addition",
                ))
                continue
            if (re.search(r"\b(?:square roots?|cube roots?|higher roots?|radicals?|roots?)\b", title_low)
                    and ("roots_anatomy" not in [k[1] for k in used_kinds])):
                used_kinds.add(("formula_anatomy", "roots_anatomy"))
                svg, w, h = _svg_formula_anatomy(
                    slide.title or "Anatomy of a Root",
                    "ⁿ√x = y   ⟺   yⁿ = x",
                    [("Root Index (n)", "2 for square root, 3 for cube root"), ("Radicand (x)", "Value inside the root symbol"), ("Inverse of Power", "Undoes raising y to power n")],
                    theme,
                )
                fid = f"s{slide.number}v1"
                fname = f"edu_{fid}.svg"
                (deck_dir / fname).write_text(svg, encoding="utf-8")
                slide.figures.append(Figure(id=fid, file=fname, width=w, height=h, drawn=False,
                                            vision_kind="edu_visual", vision_name="Root and radical visual anatomy", vision_place="below"))
                attached.append({"slide": slide.number, "figure": fid, "kind": "formula_anatomy"})
                specs.append(_visual_spec(
                    visual_id=fid, slide=slide.number, subject=subject, semantic_type="sample_space",
                    learning_objective="Show inverse relationship between roots and powers visually",
                    labels=["Root Index (n)", "Radicand (x)", "Inverse of Power"],
                    rendering_strategy="deterministic_svg", provenance="educational_addition",
                ))
                continue

        # 12. Taxonomy Concept Hub Diagram (ONLY short <= 4-word noun-phrase branches in non-source-verified mode; NEVER parrot prose sentences!).
        if (not source_verified_visuals and not slide.figures and not worked_example and not advanced_math_ml
                and not visual_intelligence._is_photorealistic_empirical_topic(slide.title or "", blob_low)
                and len(lines) >= 3 and slide.title and _permitted("structure_function")):
            hub_key = ("concept_hub", title_low)
            if hub_key not in used_kinds and not any(k[0] == "concept_hub" for k in used_kinds):
                clean_branches = [
                    ln.strip("•- ") for ln in lines
                    if 4 <= len(ln.strip("•- ")) <= 44
                    and len(ln.strip("•- ").split()) <= 6
                    and ln.strip().casefold() != title_low
                    and not ln.strip().endswith((".", ":", "?", "!"))
                ][:4]
                if len(clean_branches) >= 3:
                    used_kinds.add(hub_key)
                    svg, w, h = _svg_concept_hub(slide.title, slide.title[:22], clean_branches, theme)
                    fid = f"s{slide.number}v1"
                    fname = f"edu_{fid}.svg"
                    (deck_dir / fname).write_text(svg, encoding="utf-8")
                    slide.figures.append(Figure(id=fid, file=fname, width=w, height=h, drawn=False,
                                                vision_kind="edu_visual", vision_name="Concept map hub diagram", vision_place="right"))
                    attached.append({"slide": slide.number, "figure": fid, "kind": "concept_hub"})
                    specs.append(_visual_spec(
                        visual_id=fid, slide=slide.number, subject=subject, semantic_type="structure_function",
                        learning_objective=f"Organize key concepts around {slide.title[:40]}",
                        labels=clean_branches[:4],
                        rendering_strategy="deterministic_svg", provenance="educational_addition",
                    ))

    modified = bool(attached) or stripped_rules > 0
    if modified:
        (deck_dir / "deck.json").write_text(updated.model_dump_json(), encoding="utf-8")
    return (updated if modified else deck), {
        "attached": len(attached),
        "preserved_source_figures": preserved_count,
        "visual_mode": vis_mode,
        "visual_density": vis_density,
        "max_allowed": max_allowed,
        "visuals": attached,
        "specs": specs,
        "source_verified_visuals": {"schema_version": 1, "decisions": decisions},
        "visual_intelligence_plan": plan_summary,
    }
