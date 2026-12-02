"""Phase 2.3 tests: 3-Profile Universal Export Engine, Schema-Valid mc:AlternateContent OMML,
Automated OOXML Compatibility Validator, Decorative Icon Blocker, and Vector Math Normalization."""
from __future__ import annotations

import io
import zipfile

from pipeline import board_math, icons, omml, pptx_export, pptx_validate, render
from pipeline.checks.layout import LayoutChecker
from pipeline.schemas import SlideSpec, Theme


def test_omml_wraps_a14_m_inside_mc_alternate_content():
    """ECMA-376 / MS-ODRAWXML requires <a14:m> to be wrapped inside <mc:AlternateContent><mc:Choice Requires='a14'>."""
    ml = board_math.mathml("P(X=1, Y=1) = C_4^1 C_2^1 C_3^1 / C_9^3")
    assert ml is not None
    el = omml.mathml_to_omml(ml, font_pt=18.0, color_hex="0F172A", fallback_text="P(X=1,Y=1)")
    assert el is not None
    assert el.tag.endswith("AlternateContent")
    from lxml import etree
    xml = etree.tostring(el, encoding="unicode")
    assert "AlternateContent" in xml
    assert 'Requires="a14"' in xml
    assert "oMathPara" in xml
    assert "oMath" in xml
    assert "Fallback" in xml


def test_three_export_profiles_and_ooxml_validator():
    """Verify Universal (0 OMML, editable text/tables), Native PowerPoint (schema-valid wrapped OMML),
    and Perfect Fidelity (high-DPI slide images) all pass strict OOXML validation."""
    theme = Theme(primary="#0b6e85", accent="#4f9eaf", background="#ffffff", text="#000000")
    spec = SlideSpec(
        layout="table",
        title="Joint Probability Table",
        text="Verify P(X=1, Y=1) = 24 / 84 = 2 / 7",
        headers=["X \\ Y", "0", "1"],
        rows=[["0", "3/84", "12/84"], ["1", "12/84", "24/84"]],
    )
    html = render.render_slide(spec, theme, 1, 1)
    with LayoutChecker() as browser:
        if not browser.available:
            return
        u_bytes = pptx_export.build([html], browser, notes=["Universal slide note"], profile="universal")
        n_bytes = pptx_export.build([html], browser, notes=["Native slide note"], profile="native_powerpoint")
        f_bytes = pptx_export.build([html], browser, notes=["Fidelity slide note"], profile="perfect_fidelity")

    u_rep = pptx_validate.validate_pptx(u_bytes, profile="universal")
    assert u_rep["passed"] is True, u_rep["errors"]
    assert u_rep["stats"]["omml_equations"] == 0
    assert u_rep["stats"]["native_tables"] >= 1
    assert u_rep["stats"]["editable_text_shapes"] >= 1
    assert u_rep["stats"]["speaker_notes_slides"] == 1

    n_rep = pptx_validate.validate_pptx(n_bytes, profile="native_powerpoint")
    assert n_rep["passed"] is True, n_rep["errors"]
    assert n_rep["stats"]["omml_equations"] >= 1
    assert n_rep["stats"]["native_tables"] >= 1
    assert n_rep["stats"]["speaker_notes_slides"] == 1
    with zipfile.ZipFile(io.BytesIO(n_bytes)) as zf:
        s1_xml = zf.read("ppt/slides/slide1.xml").decode("utf-8")
        assert "AlternateContent" in s1_xml

    f_rep = pptx_validate.validate_pptx(f_bytes, profile="perfect_fidelity")
    assert f_rep["passed"] is True, f_rep["errors"]
    assert f_rep["stats"]["pictures"] == 1
    assert f_rep["stats"]["speaker_notes_slides"] == 1


def test_unrelated_commercial_decorative_icons_blocked():
    """Academic terms like 'gas exchange', 'delivery to cells', 'planes', and 'volume' must NEVER match
    unrelated icons like gas-station, truck-delivery, plane, or audio volume."""
    assert not icons.pick("", "Gas exchange between air and blood").startswith("gas-station")
    assert not icons.pick("", "Delivery to cells via hemoglobin").startswith("truck")
    assert icons.pick("", "Six planes with 3 differential areas") != "plane"
    assert not icons.pick("", "Differential volume dV = dxdydz").startswith("volume")


def test_vector_ocr_artifacts_normalize_cleanly():
    tex1 = board_math.to_latex("veca = vecPQ / |vecPQ|")
    assert r"\vec{a}" in tex1
    assert r"\vec{PQ}" in tex1
    tex2 = board_math.to_latex("^hA = -z a_y + y a_z")
    assert r"\vec{A}" in tex2
