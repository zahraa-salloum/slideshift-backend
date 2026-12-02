"""Phase 2.2: Hybrid Advanced Scientific Visualization Engines.

Splits visual synthesis into two specialized, deterministic engines:
1. Precision Visualization Engine:
   - True 3D two-point vector geometry grounded in actual parsed coordinates P1(x1,y1,z1), P2(x2,y2,z2)
   - True 3D Cartesian differential volume/length element (dx, dy, dz, dl, dV)
2. Scientific Illustration Engine:
   - Cross-sectional Alveolar–Capillary Gas Exchange & Diffusion diagram (O2/CO2 gradients + RBCs)
   - 3-Stage Organ-to-Cell Respiratory Transport diagram (Ventilation -> External -> Internal Respiration)
"""
from __future__ import annotations

import math
import re
from html import escape

from .schemas import Theme

_PT_3D = re.compile(
    r"\b([PQAB](?:_?\d)?)\s*\(\s*([-−+]?\d+(?:\.\d+)?)\s*,\s*([-−+]?\d+(?:\.\d+)?)\s*,\s*([-−+]?\d+(?:\.\d+)?)\s*\)"
)


def parse_two_points_3d(text: str) -> tuple[tuple[str, float, float, float], tuple[str, float, float, float]] | None:
    """Extract two distinct 3D points like P1(1, -2, 3) and P2(4, 3, 1) from source text."""
    pts: list[tuple[str, float, float, float]] = []
    seen_names: set[str] = set()
    for m in _PT_3D.finditer(text.replace("−", "-")):
        name = m.group(1).replace("_", "")
        if name in seen_names:
            continue
        seen_names.add(name)
        pts.append((name, float(m.group(2)), float(m.group(3)), float(m.group(4))))
        if len(pts) == 2:
            return pts[0], pts[1]
    return None


def _fmt_num(v: float) -> str:
    return f"{int(v)}" if abs(v - round(v)) < 1e-6 else f"{v:.2g}"


def _fmt_vec_components(dx: float, dy: float, dz: float) -> str:
    terms: list[str] = []
    for val, unit in ((dx, "a_x"), (dy, "a_y"), (dz, "a_z")):
        if abs(val) < 1e-9:
            continue
        sign = "-" if val < 0 else ("+" if terms else "")
        mag = _fmt_num(abs(val))
        coef = "" if mag == "1" else mag
        terms.append(f"{sign} {coef}{unit}".strip() if terms else f"{sign}{coef}{unit}")
    return " ".join(terms) if terms else "0"


def svg_two_point_vector_3d(
    title: str,
    p1: tuple[str, float, float, float],
    p2: tuple[str, float, float, float],
    theme: Theme,
) -> tuple[str, int, int, list[str]]:
    """Precision Engine: True 3D isometric displacement vector from P1(x1,y1,z1) to P2(x2,y2,z2)."""
    W, H = 600, 380
    n1, x1, y1, z1 = p1
    n2, x2, y2, z2 = p2
    dx, dy, dz = x2 - x1, y2 - y1, z2 - z1
    mag_sq = dx * dx + dy * dy + dz * dz
    mag = math.sqrt(mag_sq)
    vec_str = _fmt_vec_components(dx, dy, dz)
    mag_str = _fmt_num(mag) if abs(mag - round(mag)) < 1e-6 else f"√{_fmt_num(mag_sq)} ≈ {mag:.2f}"

    # Isometric 3D -> 2D projection normalized to the max coordinate magnitude
    ox, oy = 250.0, 222.0
    scale = 92.0 / max(1.0, abs(x1), abs(y1), abs(z1), abs(x2), abs(y2), abs(z2))

    def proj(x: float, y: float, z: float) -> tuple[float, float]:
        # x comes forward-left, y goes right, z goes up
        sx = ox + (y * 1.0 - x * 0.62) * scale
        sy = oy + (x * 0.42 - z * 0.95) * scale
        return sx, sy

    px1, py1 = proj(x1, y1, z1)
    px2, py2 = proj(x2, y2, z2)
    # Clamp inside safe viewport
    px1, py1 = max(72.0, min(W - 72.0, px1)), max(68.0, min(286.0, py1))
    px2, py2 = max(72.0, min(W - 72.0, px2)), max(68.0, min(286.0, py2))

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" font-family="Arial, sans-serif">',
        "<defs>"
        f'<marker id="v-arr" markerWidth="10" markerHeight="10" refX="8" refY="3.5" orient="auto">'
        f'<polygon points="0 0, 10 3.5, 0 7" fill="{theme.primary}"/></marker>'
        '<marker id="ax-arr" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto">'
        '<polygon points="0 0, 8 3, 0 6" fill="#475569"/></marker>'
        "</defs>",
        f'<rect width="{W}" height="{H}" rx="14" fill="#FFFFFF" stroke="#E2E8F0" stroke-width="1.5"/>',
        f'<text x="{W//2}" y="28" text-anchor="middle" font-size="15.5" font-weight="700" fill="{theme.primary}">{escape(title[:54])}</text>',
        # 3D Axes
        f'<line x1="{ox:.0f}" y1="{oy:.0f}" x2="{ox:.0f}" y2="56" stroke="#475569" stroke-width="2" marker-end="url(#ax-arr)"/>',
        f'<text x="{ox-40:.0f}" y="62" font-size="12" font-weight="700" fill="#334155">z (a_z)</text>',
        f'<line x1="{ox:.0f}" y1="{oy:.0f}" x2="455" y2="{oy:.0f}" stroke="#475569" stroke-width="2" marker-end="url(#ax-arr)"/>',
        f'<text x="462" y="{oy+4:.0f}" font-size="12" font-weight="700" fill="#334155">y (a_y)</text>',
        f'<line x1="{ox:.0f}" y1="{oy:.0f}" x2="145" y2="290" stroke="#475569" stroke-width="2" marker-end="url(#ax-arr)"/>',
        '<text x="108" y="294" font-size="12" font-weight="700" fill="#334155">x (a_x)</text>',
        f'<circle cx="{ox:.0f}" cy="{oy:.0f}" r="3.5" fill="#0F172A"/>',
        f'<text x="{ox-16:.0f}" y="{oy-6:.0f}" font-size="11.5" font-weight="700" fill="#0F172A">O</text>',
        # Position vectors from O (dashed)
        f'<line x1="{ox:.1f}" y1="{oy:.1f}" x2="{px1:.1f}" y2="{py1:.1f}" stroke="#94A3B8" stroke-width="1.6" stroke-dasharray="5,4"/>',
        f'<line x1="{ox:.1f}" y1="{oy:.1f}" x2="{px2:.1f}" y2="{py2:.1f}" stroke="#94A3B8" stroke-width="1.6" stroke-dasharray="5,4"/>',
        # Directed displacement vector P1 -> P2
        f'<line x1="{px1:.1f}" y1="{py1:.1f}" x2="{px2:.1f}" y2="{py2:.1f}" stroke="{theme.primary}" stroke-width="3.4" marker-end="url(#v-arr)"/>',
        f'<circle cx="{px1:.1f}" cy="{py1:.1f}" r="5.5" fill="{theme.accent}" stroke="#FFFFFF" stroke-width="1.5"/>',
        f'<circle cx="{px2:.1f}" cy="{py2:.1f}" r="5.5" fill="{theme.primary}" stroke="#FFFFFF" stroke-width="1.5"/>',
        f'<text x="{px1+10:.1f}" y="{py1-8:.1f}" font-size="12" font-weight="700" fill="#0F172A">{escape(n1)}({_fmt_num(x1)}, {_fmt_num(y1)}, {_fmt_num(z1)})</text>',
        f'<text x="{px2+10:.1f}" y="{py2-8:.1f}" font-size="12" font-weight="700" fill="{theme.primary}">{escape(n2)}({_fmt_num(x2)}, {_fmt_num(y2)}, {_fmt_num(z2)})</text>',
        # Verified equation summary strip
        f'<rect x="24" y="308" width="{W-48}" height="56" rx="10" fill="{theme.primary}" fill-opacity="0.08" stroke="{theme.primary}" stroke-opacity="0.32"/>',
        f'<text x="{W//2}" y="330" text-anchor="middle" font-size="13" font-weight="700" fill="{theme.primary}">{escape(n1)}{escape(n2)} = {escape(vec_str)}</text>',
        f'<text x="{W//2}" y="352" text-anchor="middle" font-size="12" font-weight="600" fill="#334155">|{escape(n1)}{escape(n2)}| = {escape(mag_str)}   ·   Unit vector u = {escape(n1)}{escape(n2)} / |{escape(n1)}{escape(n2)}|</text>',
        "</svg>",
    ]
    labels = [
        f"{n1}({_fmt_num(x1)},{_fmt_num(y1)},{_fmt_num(z1)})",
        f"{n2}({_fmt_num(x2)},{_fmt_num(y2)},{_fmt_num(z2)})",
        f"{n1}{n2} = {vec_str}",
        f"|{n1}{n2}| = {mag_str}",
    ]
    return "\n".join(parts), W, H, labels


def svg_differential_element_3d(title: str, theme: Theme) -> tuple[str, int, int, list[str]]:
    """Precision Engine: 3D Cartesian differential volume element (dx, dy, dz, dl, dS, dV)."""
    W, H = 580, 360
    # 3D isometric box corners
    x0, y0 = 210, 145
    bw, bh, dx_o, dy_o = 140, 110, -52, 40
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" font-family="Arial, sans-serif">',
        f'<rect width="{W}" height="{H}" rx="14" fill="#FFFFFF" stroke="#E2E8F0" stroke-width="1.5"/>',
        f'<text x="{W//2}" y="28" text-anchor="middle" font-size="15.5" font-weight="700" fill="{theme.primary}">{escape(title[:52])}</text>',
        # Back hidden edges
        f'<line x1="{x0}" y1="{y0+bh}" x2="{x0+bw}" y2="{y0+bh}" stroke="#94A3B8" stroke-width="1.3" stroke-dasharray="4,4"/>',
        f'<line x1="{x0}" y1="{y0}" x2="{x0}" y2="{y0+bh}" stroke="#94A3B8" stroke-width="1.3" stroke-dasharray="4,4"/>',
        f'<line x1="{x0}" y1="{y0+bh}" x2="{x0+dx_o}" y2="{y0+bh+dy_o}" stroke="#94A3B8" stroke-width="1.3" stroke-dasharray="4,4"/>',
        # Top face (dS_z = dx dy)
        f'<polygon points="{x0},{y0} {x0+bw},{y0} {x0+bw+dx_o},{y0+dy_o} {x0+dx_o},{y0+dy_o}" fill="{theme.accent}" fill-opacity="0.22" stroke="{theme.primary}" stroke-width="2"/>',
        # Right face (dS_y = dx dz)
        f'<polygon points="{x0+bw},{y0} {x0+bw},{y0+bh} {x0+bw+dx_o},{y0+bh+dy_o} {x0+bw+dx_o},{y0+dy_o}" fill="{theme.primary}" fill-opacity="0.16" stroke="{theme.primary}" stroke-width="2"/>',
        # Front face (dS_x = dy dz)
        f'<polygon points="{x0+dx_o},{y0+dy_o} {x0+bw+dx_o},{y0+dy_o} {x0+bw+dx_o},{y0+bh+dy_o} {x0+dx_o},{y0+bh+dy_o}" fill="{theme.primary}" fill-opacity="0.08" stroke="{theme.primary}" stroke-width="2.2"/>',
        # Diagonal dl
        f'<line x1="{x0+dx_o}" y1="{y0+bh+dy_o}" x2="{x0+bw}" y2="{y0}" stroke="#B91C1C" stroke-width="2.6" stroke-dasharray="6,3"/>',
        # Dimension labels
        f'<text x="{x0+dx_o-30}" y="{y0+bh//2+dy_o+4}" font-size="13.5" font-weight="700" fill="{theme.primary}">dz</text>',
        f'<text x="{x0+dx_o+bw//2-8}" y="{y0+bh+dy_o+22}" font-size="13.5" font-weight="700" fill="{theme.primary}">dy</text>',
        f'<text x="{x0+bw+dx_o//2+12}" y="{y0+bh+dy_o//2+14}" font-size="13.5" font-weight="700" fill="{theme.primary}">dx</text>',
        f'<text x="{x0+bw//2-10}" y="{y0+bh//2+16}" font-size="13.5" font-weight="700" fill="#B91C1C">dl</text>',
        # Right-side formula card
        '<rect x="382" y="72" width="174" height="202" rx="10" fill="#F8FAFC" stroke="#CBD5E1" stroke-width="1.3"/>',
        f'<text x="396" y="98" font-size="13" font-weight="700" fill="{theme.primary}">Cartesian Elements</text>',
        '<text x="396" y="128" font-size="12" font-weight="700" fill="#0F172A">Differential Length:</text>',
        '<text x="396" y="148" font-size="11.5" fill="#334155">dl = dx a_x + dy a_y + dz a_z</text>',
        '<text x="396" y="182" font-size="12" font-weight="700" fill="#0F172A">Differential Surfaces:</text>',
        '<text x="396" y="202" font-size="11.5" fill="#334155">dS_x = dy dz · dS_y = dx dz</text>',
        '<text x="396" y="220" font-size="11.5" fill="#334155">dS_z = dx dy</text>',
        '<text x="396" y="252" font-size="12" font-weight="700" fill="#0F172A">Differential Volume:</text>',
        f'<text x="396" y="268" font-size="12.5" font-weight="700" fill="{theme.primary}">dV = dx dy dz</text>',
        "</svg>",
    ]
    return "\n".join(parts), W, H, ["dx", "dy", "dz", "dl", "dV = dx dy dz"]


def svg_alveolar_gas_exchange(title: str, theme: Theme) -> tuple[str, int, int, list[str]]:
    """Scientific Illustration Engine: Cross-sectional Alveolus, Moist Respiratory Membrane & Pulmonary Capillary."""
    W, H = 620, 350
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" font-family="Arial, sans-serif">',
        "<defs>"
        '<marker id="o2-arr" markerWidth="9" markerHeight="9" refX="7" refY="3" orient="auto">'
        '<polygon points="0 0, 9 3, 0 6" fill="#0284C7"/></marker>'
        '<marker id="co2-arr" markerWidth="9" markerHeight="9" refX="7" refY="3" orient="auto">'
        '<polygon points="0 0, 9 3, 0 6" fill="#DC2626"/></marker>'
        "</defs>",
        f'<rect width="{W}" height="{H}" rx="14" fill="#FFFFFF" stroke="#E2E8F0" stroke-width="1.5"/>',
        f'<text x="{W//2}" y="28" text-anchor="middle" font-size="15.5" font-weight="700" fill="{theme.primary}">{escape(title[:54])}</text>',
        # Left: Alveolar Air Sac (rounded organic cavity with moist lining)
        '<circle cx="178" cy="176" r="108" fill="#EFF6FF" stroke="#38BDF8" stroke-width="4"/>',
        '<circle cx="178" cy="176" r="98" fill="none" stroke="#0284C7" stroke-width="1.5" stroke-dasharray="5,4"/>',
        '<text x="165" y="114" text-anchor="middle" font-size="14" font-weight="700" fill="#0369A1">Alveolar Air Space</text>',
        '<text x="165" y="134" text-anchor="middle" font-size="11.5" fill="#0369A1">High O₂ · Low CO₂</text>',
        '<text x="155" y="258" text-anchor="middle" font-size="11" font-weight="600" fill="#0284C7">Moist Thin Epithelium</text>',
        # Center: Thin Respiratory Membrane bar
        '<rect x="284" y="64" width="16" height="224" rx="6" fill="#FEF3C7" stroke="#D97706" stroke-width="1.5"/>',
        '<text x="292" y="308" text-anchor="middle" font-size="11" font-weight="700" fill="#B45309">Thin Moist Membrane (~0.5 μm)</text>',
        # Right: Pulmonary Capillary vessel with Red Blood Cells
        '<rect x="304" y="68" width="128" height="216" rx="28" fill="#FEE2E2" stroke="#DC2626" stroke-width="3"/>',
        '<text x="368" y="96" text-anchor="middle" font-size="13" font-weight="700" fill="#991B1B">Pulmonary</text>',
        '<text x="368" y="113" text-anchor="middle" font-size="13" font-weight="700" fill="#991B1B">Capillary</text>',
        # Red Blood Cells (biconcave ellipses)
        '<ellipse cx="368" cy="156" rx="28" ry="15" fill="#DC2626" stroke="#991B1B" stroke-width="1.5"/>',
        '<ellipse cx="368" cy="156" rx="14" ry="6" fill="#EF4444"/>',
        '<text x="368" y="160" text-anchor="middle" font-size="9.5" font-weight="700" fill="#FFFFFF">RBC (Hb)</text>',
        '<ellipse cx="368" cy="228" rx="28" ry="15" fill="#B91C1C" stroke="#7F1D1D" stroke-width="1.5"/>',
        '<ellipse cx="368" cy="228" rx="14" ry="6" fill="#DC2626"/>',
        '<text x="368" y="232" text-anchor="middle" font-size="9.5" font-weight="700" fill="#FFFFFF">RBC</text>',
        # Curved Diffusion Arrows: O2 (Alveolus -> Capillary) & CO2 (Capillary -> Alveolus)
        '<path d="M 218 156 C 258 140, 300 140, 336 154" fill="none" stroke="#0284C7" stroke-width="3.2" marker-end="url(#o2-arr)"/>',
        '<rect x="228" y="118" width="84" height="22" rx="6" fill="#E0F2FE" stroke="#0284C7"/>',
        '<text x="270" y="133" text-anchor="middle" font-size="11.5" font-weight="700" fill="#0369A1">O₂ diffuses →</text>',
        '<path d="M 336 226 C 300 242, 258 242, 218 226" fill="none" stroke="#DC2626" stroke-width="3.2" marker-end="url(#co2-arr)"/>',
        '<rect x="222" y="242" width="94" height="22" rx="6" fill="#FEE2E2" stroke="#DC2626"/>',
        '<text x="269" y="257" text-anchor="middle" font-size="11.5" font-weight="700" fill="#B91C1C">← CO₂ diffuses</text>',
        # Right-side Key Adaptations Callout
        '<rect x="448" y="72" width="152" height="208" rx="10" fill="#F8FAFC" stroke="#CBD5E1" stroke-width="1.3"/>',
        f'<text x="460" y="96" font-size="12.5" font-weight="700" fill="{theme.primary}">Why It Works</text>',
        '<text x="460" y="124" font-size="11" font-weight="700" fill="#0F172A">1. Thin Barrier</text>',
        '<text x="460" y="140" font-size="10.5" fill="#475569">Short diffusion path</text>',
        '<text x="460" y="168" font-size="11" font-weight="700" fill="#0F172A">2. Moist Surface</text>',
        '<text x="460" y="184" font-size="10.5" fill="#475569">Dissolves O₂ &amp; CO₂</text>',
        '<text x="460" y="212" font-size="11" font-weight="700" fill="#0F172A">3. Large Area</text>',
        '<text x="460" y="228" font-size="10.5" fill="#475569">Millions of alveoli</text>',
        '<text x="460" y="256" font-size="11" font-weight="700" fill="#0F172A">4. Vascularized</text>',
        '<text x="460" y="272" font-size="10.5" fill="#475569">Steep Hb gradient</text>',
        "</svg>",
    ]
    return "\n".join(parts), W, H, ["Alveolar Air Space", "Thin Moist Membrane", "Pulmonary Capillary (RBC)", "O2 -> Capillary", "CO2 -> Alveolus"]


def svg_respiratory_pathway(title: str, theme: Theme) -> tuple[str, int, int, list[str]]:
    """Scientific Illustration Engine: Organ-to-Cell 3-Stage Respiration (Ventilation -> External -> Internal)."""
    W, H = 640, 320
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" font-family="Arial, sans-serif">',
        "<defs>"
        '<marker id="rp-o2" markerWidth="9" markerHeight="9" refX="7" refY="3" orient="auto">'
        '<polygon points="0 0, 9 3, 0 6" fill="#0284C7"/></marker>'
        '<marker id="rp-co2" markerWidth="9" markerHeight="9" refX="7" refY="3" orient="auto">'
        '<polygon points="0 0, 9 3, 0 6" fill="#DC2626"/></marker>'
        "</defs>",
        f'<rect width="{W}" height="{H}" rx="14" fill="#FFFFFF" stroke="#E2E8F0" stroke-width="1.5"/>',
        f'<text x="{W//2}" y="28" text-anchor="middle" font-size="15.5" font-weight="700" fill="{theme.primary}">{escape(title[:54])}</text>',
        # Stage 1: Lungs (Ventilation)
        '<rect x="26" y="54" width="174" height="178" rx="14" fill="#F0F9FF" stroke="#0284C7" stroke-width="2"/>',
        '<text x="113" y="78" text-anchor="middle" font-size="13" font-weight="700" fill="#0369A1">1. Ventilation</text>',
        # Stylized pair of lungs
        '<path d="M108 98 C82 98, 70 132, 74 166 C78 178, 104 176, 108 164 Z" fill="#BAE6FD" stroke="#0284C7" stroke-width="1.8"/>',
        '<path d="M118 98 C144 98, 156 132, 152 166 C148 178, 122 176, 118 164 Z" fill="#BAE6FD" stroke="#0284C7" stroke-width="1.8"/>',
        '<line x1="113" y1="88" x2="113" y2="118" stroke="#0369A1" stroke-width="3"/>',
        '<text x="113" y="200" text-anchor="middle" font-size="11" fill="#1E293B">Air in &amp; out of lungs</text>',
        '<text x="113" y="218" text-anchor="middle" font-size="10.5" fill="#475569">(Atmosphere ↔ Alveoli)</text>',
        # Stage 2: External Respiration (Alveoli <-> Blood)
        '<rect x="233" y="54" width="174" height="178" rx="14" fill="#FEF2F2" stroke="#DC2626" stroke-width="2"/>',
        '<text x="320" y="78" text-anchor="middle" font-size="13" font-weight="700" fill="#991B1B">2. External Respiration</text>',
        '<circle cx="290" cy="136" r="24" fill="#E0F2FE" stroke="#0284C7" stroke-width="1.8"/>',
        '<text x="290" y="140" text-anchor="middle" font-size="10" font-weight="700" fill="#0369A1">Alveoli</text>',
        '<circle cx="352" cy="136" r="24" fill="#FECACA" stroke="#DC2626" stroke-width="1.8"/>',
        '<text x="352" y="140" text-anchor="middle" font-size="10" font-weight="700" fill="#991B1B">Blood</text>',
        '<text x="320" y="198" text-anchor="middle" font-size="11" fill="#1E293B">Pulmonary gas exchange</text>',
        '<text x="320" y="216" text-anchor="middle" font-size="10.5" fill="#475569">(O₂ loads onto Hb; CO₂ exits)</text>',
        # Stage 3: Internal Respiration (Blood <-> Tissue Cells)
        f'<rect x="440" y="54" width="174" height="178" rx="14" fill="#F8FAFC" stroke="{theme.primary}" stroke-width="2"/>',
        f'<text x="527" y="78" text-anchor="middle" font-size="13" font-weight="700" fill="{theme.primary}">3. Internal Respiration</text>',
        '<rect x="478" y="108" width="98" height="54" rx="12" fill="#EDE9FE" stroke="#6D28D9" stroke-width="1.8"/>',
        '<circle cx="527" cy="135" r="10" fill="#7C3AED"/>',
        '<text x="527" y="156" text-anchor="middle" font-size="9.5" font-weight="700" fill="#5B21B6">Systemic Cells</text>',
        '<text x="527" y="198" text-anchor="middle" font-size="11" fill="#1E293B">Tissue gas exchange</text>',
        '<text x="527" y="216" text-anchor="middle" font-size="10.5" fill="#475569">(O₂ into cells; CO₂ to blood)</text>',
        # Connecting O2 (top) & CO2 (bottom) transport loops
        '<line x1="202" y1="120" x2="230" y2="120" stroke="#0284C7" stroke-width="3" marker-end="url(#rp-o2)"/>',
        '<line x1="409" y1="120" x2="437" y2="120" stroke="#0284C7" stroke-width="3" marker-end="url(#rp-o2)"/>',
        '<line x1="437" y1="158" x2="409" y2="158" stroke="#DC2626" stroke-width="3" marker-end="url(#rp-co2)"/>',
        '<line x1="230" y1="158" x2="202" y2="158" stroke="#DC2626" stroke-width="3" marker-end="url(#rp-co2)"/>',
        # Bottom Transport Legend Strip
        '<rect x="26" y="248" width="588" height="52" rx="10" fill="#F8FAFC" stroke="#CBD5E1" stroke-width="1.2"/>',
        '<text x="320" y="270" text-anchor="middle" font-size="12" font-weight="700" fill="#0369A1">O₂ Transport: Atmosphere → Lungs → Pulmonary Blood → Systemic Tissue Cells</text>',
        '<text x="320" y="290" text-anchor="middle" font-size="12" font-weight="700" fill="#B91C1C">CO₂ Transport: Systemic Tissue Cells → Venous Blood → Alveoli → Atmosphere</text>',
        "</svg>",
    ]
    return "\n".join(parts), W, H, ["1. Ventilation (Lungs)", "2. External Respiration (Alveoli-Blood)", "3. Internal Respiration (Blood-Cells)", "O2/CO2 Transport"]
