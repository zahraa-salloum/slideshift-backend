"""Convert standard MathML (<math>...</math>) into native PowerPoint Office MathML (OMML: <a14:m><m:oMath>).

PowerPoint and LibreOffice Impress render <a14:m><m:oMath> inside DrawingML text paragraphs (<a:p>)
as natively editable mathematical equations using Cambria Math, avoiding blurry rasterized equation images.
"""
from __future__ import annotations

import re
from typing import Any

from lxml import etree

M_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"
A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
A14_NS = "http://schemas.microsoft.com/office/drawing/2010/main"
MC_NS = "http://schemas.openxmlformats.org/markup-compatibility/2006"

NSMAP = {"mc": MC_NS, "a14": A14_NS, "m": M_NS, "a": A_NS}

_NARY_OPS = {"∫", "∬", "∭", "∮", "∑", "∏", "⋃", "⋂"}
_ACCENT_MAP = {"→": "⃗", "¯": "̄", "^": "̂", "~": "̃", "˙": "̇", "¨": "̈"}
_UPRIGHT_FUNCS = {"sin", "cos", "tan", "cot", "sec", "csc", "log", "ln", "exp", "lim", "min", "max", "det", "gcd", "mod"}


def _m(tag: str, **attrs: str) -> etree._Element:
    el = etree.Element(f"{{{M_NS}}}{tag}")
    for k, v in attrs.items():
        el.set(f"{{{M_NS}}}{k}", v)
    return el


def _a(tag: str, **attrs: str) -> etree._Element:
    el = etree.Element(f"{{{A_NS}}}{tag}")
    for k, v in attrs.items():
        el.set(k, v)
    return el


def _local(el: etree._Element) -> str:
    tag = el.tag
    if not isinstance(tag, str):
        return ""
    return tag.rsplit("}", 1)[-1].lower()


def _text_of(el: etree._Element) -> str:
    return "".join(el.itertext()).strip()


def _make_run(text: str, *, font_sz_hundredths: int, color_hex: str | None = None, normal: bool = False) -> etree._Element:
    r = _m("r")
    if normal:
        rpr = _m("rPr")
        rpr.append(_m("nor"))
        r.append(rpr)
    a_rpr = _a("rPr", lang="en-US", sz=str(max(800, min(font_sz_hundredths, 7200))))
    if color_hex:
        sf = _a("solidFill")
        sf.append(_a("srgbClr", val=color_hex))
        a_rpr.append(sf)
    a_rpr.append(_a("latin", typeface="Cambria Math"))
    a_rpr.append(_a("cs", typeface="Cambria Math"))
    r.append(a_rpr)
    t = _m("t")
    if text.startswith(" ") or text.endswith(" "):
        t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    t.text = text
    r.append(t)
    return r


def _convert_children(parent_ml: etree._Element, container: etree._Element, sz: int, color_hex: str | None) -> None:
    for child in parent_ml:
        if not isinstance(child.tag, str):
            continue
        _convert_node(child, container, sz, color_hex)


def _convert_node(node: etree._Element, target: etree._Element, sz: int, color_hex: str | None) -> None:
    tag = _local(node)
    if tag in ("math", "mrow", "mstyle", "mpadded", "mphantom", "semantics"):
        _convert_children(node, target, sz, color_hex)
        return
    if tag == "annotation":
        return
    if tag in ("mi", "mn", "mo", "mtext"):
        raw = "".join(node.itertext())
        if not raw:
            return
        # Clean whitespace inside tokens while preserving intentional spaces in mtext.
        txt = raw if tag == "mtext" else raw.strip()
        if not txt:
            return
        is_normal = (tag == "mtext") or (tag == "mi" and (len(txt) > 1 or txt.lower() in _UPRIGHT_FUNCS))
        target.append(_make_run(txt, font_sz_hundredths=sz, color_hex=color_hex, normal=is_normal))
        return
    if tag == "mspace":
        target.append(_make_run(" ", font_sz_hundredths=sz, color_hex=color_hex, normal=True))
        return
    if tag == "mfrac":
        kids = [c for c in node if isinstance(c.tag, str)]
        if len(kids) >= 2:
            f = _m("f")
            num = _m("num")
            den = _m("den")
            _convert_node(kids[0], num, sz, color_hex)
            _convert_node(kids[1], den, sz, color_hex)
            f.append(num)
            f.append(den)
            target.append(f)
            return
    if tag == "msup":
        kids = [c for c in node if isinstance(c.tag, str)]
        if len(kids) >= 2:
            ssup = _m("sSup")
            e, sup = _m("e"), _m("sup")
            _convert_node(kids[0], e, sz, color_hex)
            _convert_node(kids[1], sup, sz, color_hex)
            ssup.extend([e, sup])
            target.append(ssup)
            return
    if tag == "msub":
        kids = [c for c in node if isinstance(c.tag, str)]
        if len(kids) >= 2:
            ssub = _m("sSub")
            e, sub = _m("e"), _m("sub")
            _convert_node(kids[0], e, sz, color_hex)
            _convert_node(kids[1], sub, sz, color_hex)
            ssub.extend([e, sub])
            target.append(ssub)
            return
    if tag in ("msubsup", "munderover"):
        kids = [c for c in node if isinstance(c.tag, str)]
        if len(kids) >= 3:
            base_txt = _text_of(kids[0])
            if base_txt in _NARY_OPS:
                nary = _m("nary")
                npr = _m("naryPr")
                npr.append(_m("chr", val=base_txt))
                npr.append(_m("limLoc", val="undOvr" if tag == "munderover" else "subSup"))
                sub, sup, e = _m("sub"), _m("sup"), _m("e")
                _convert_node(kids[1], sub, sz, color_hex)
                _convert_node(kids[2], sup, sz, color_hex)
                nary.extend([npr, sub, sup, e])
                target.append(nary)
                return
            ss = _m("sSubSup")
            e, sub, sup = _m("e"), _m("sub"), _m("sup")
            _convert_node(kids[0], e, sz, color_hex)
            _convert_node(kids[1], sub, sz, color_hex)
            _convert_node(kids[2], sup, sz, color_hex)
            ss.extend([e, sub, sup])
            target.append(ss)
            return
    if tag == "mover":
        kids = [c for c in node if isinstance(c.tag, str)]
        if len(kids) >= 2:
            over_txt = _text_of(kids[1])
            if over_txt in _ACCENT_MAP:
                acc = _m("acc")
                apr = _m("accPr")
                apr.append(_m("chr", val=_ACCENT_MAP[over_txt]))
                e = _m("e")
                _convert_node(kids[0], e, sz, color_hex)
                acc.extend([apr, e])
                target.append(acc)
                return
            lim = _m("limUpp")
            e, ul = _m("e"), _m("lim")
            _convert_node(kids[0], e, sz, color_hex)
            _convert_node(kids[1], ul, sz, color_hex)
            lim.extend([e, ul])
            target.append(lim)
            return
    if tag == "munder":
        kids = [c for c in node if isinstance(c.tag, str)]
        if len(kids) >= 2:
            lim = _m("limLow")
            e, ll = _m("e"), _m("lim")
            _convert_node(kids[0], e, sz, color_hex)
            _convert_node(kids[1], ll, sz, color_hex)
            lim.extend([e, ll])
            target.append(lim)
            return
    if tag == "msqrt":
        rad = _m("rad")
        rpr = _m("radPr")
        rpr.append(_m("degHide", val="1"))
        deg = _m("deg")
        e = _m("e")
        _convert_children(node, e, sz, color_hex)
        rad.extend([rpr, deg, e])
        target.append(rad)
        return
    if tag == "mroot":
        kids = [c for c in node if isinstance(c.tag, str)]
        if len(kids) >= 2:
            rad = _m("rad")
            deg, e = _m("deg"), _m("e")
            _convert_node(kids[1], deg, sz, color_hex)
            _convert_node(kids[0], e, sz, color_hex)
            rad.extend([deg, e])
            target.append(rad)
            return
    if tag == "mfenced":
        d = _m("d")
        dpr = _m("dPr")
        dpr.append(_m("begChr", val=node.get("open", "(")))
        dpr.append(_m("endChr", val=node.get("close", ")")))
        e = _m("e")
        _convert_children(node, e, sz, color_hex)
        d.extend([dpr, e])
        target.append(d)
        return
    if tag == "mtable":
        mat = _m("m")
        for row in node:
            if _local(row) != "mtr":
                continue
            mr = _m("mr")
            for cell in row:
                if _local(cell) != "mtd":
                    continue
                e = _m("e")
                _convert_children(cell, e, sz, color_hex)
                mr.append(e)
            if len(mr):
                mat.append(mr)
        if len(mat):
            target.append(mat)
            return
    # Fallback: recurse into children or emit plain text.
    kids = [c for c in node if isinstance(c.tag, str)]
    if kids:
        _convert_children(node, target, sz, color_hex)
    else:
        txt = _text_of(node)
        if txt:
            target.append(_make_run(txt, font_sz_hundredths=sz, color_hex=color_hex, normal=True))


def mathml_to_omml(
    mathml_str: str,
    *,
    font_pt: float = 18.0,
    color_hex: str | None = None,
    fallback_text: str = "",
) -> etree._Element | None:
    """Convert a MathML string (<math>...</math>) to a schema-valid PowerPoint OOXML
    <mc:AlternateContent><mc:Choice Requires="a14"><a14:m><m:oMathPara><m:oMath>...</m:oMath></m:oMathPara></a14:m></mc:Choice><mc:Fallback>...</mc:Fallback></mc:AlternateContent>."""
    if not mathml_str or "<math" not in mathml_str.lower():
        return None
    cleaned = re.sub(r"&nbsp;", "&#160;", mathml_str)
    try:
        root = etree.fromstring(cleaned.encode("utf-8"))
    except etree.XMLSyntaxError:
        return None
    omath = _m("oMath")
    sz = int(round(font_pt * 100))
    _convert_node(root, omath, sz, color_hex)
    if not len(omath):
        return None

    # Wrap <a14:m> inside <mc:AlternateContent> as required by ECMA-376 / MS-ODRAWXML so
    # Microsoft PowerPoint never triggers a content repair dialog and older/alternate viewers get <mc:Fallback>.
    alt = etree.Element(f"{{{MC_NS}}}AlternateContent", nsmap={"mc": MC_NS})
    choice = etree.SubElement(alt, f"{{{MC_NS}}}Choice", {"Requires": "a14"}, nsmap={"a14": A14_NS})
    a14_m = etree.SubElement(choice, f"{{{A14_NS}}}m", nsmap={"m": M_NS, "a": A_NS})
    omath_para = _m("oMathPara")
    omath_para.append(omath)
    a14_m.append(omath_para)

    fb = etree.SubElement(alt, f"{{{MC_NS}}}Fallback")
    fb_r = etree.SubElement(fb, f"{{{A_NS}}}r")
    fb_rpr = etree.SubElement(fb_r, f"{{{A_NS}}}rPr", lang="en-US", sz=str(max(800, min(sz, 7200))))
    if color_hex:
        sf = etree.SubElement(fb_rpr, f"{{{A_NS}}}solidFill")
        etree.SubElement(sf, f"{{{A_NS}}}srgbClr", val=color_hex)
    etree.SubElement(fb_rpr, f"{{{A_NS}}}latin", typeface="Cambria Math")
    fb_t = etree.SubElement(fb_r, f"{{{A_NS}}}t")
    fb_t.text = (fallback_text or _text_of(root) or " ")
    return alt


def add_omml_textbox(
    slide: Any,
    box: list[float],
    size: tuple[float, float],
    mathml_str: str,
    *,
    font_px: float = 24.0,
    color_hex: str | None = None,
    fallback_text: str = "",
    emu_fn=None,
) -> bool:
    """Insert a schema-valid native PowerPoint OMML equation textbox at `box`. Returns True if inserted."""
    from pptx.util import Emu

    font_pt = max(10.0, font_px * 0.75)
    omml_el = mathml_to_omml(mathml_str, font_pt=font_pt, color_hex=color_hex, fallback_text=fallback_text)
    if omml_el is None:
        return False

    emu = emu_fn or (lambda v: int(round(v * 9525)))
    left = max(box[0], 0.0)
    top = max(box[1], 0.0)
    right = min(box[0] + box[2] + 16.0, size[0])
    bottom = min(box[1] + box[3] + 8.0, size[1])
    w = max(right - left, 24.0)
    h = max(bottom - top, 20.0)

    tb = slide.shapes.add_textbox(Emu(emu(left)), Emu(emu(top)), Emu(emu(w)), Emu(emu(h)))
    tf = tb.text_frame
    tf.word_wrap = False
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = Emu(0)
    p = tf.paragraphs[0]._p
    # Remove any default empty <a:endParaRPr> or append <a14:m> cleanly inside <a:p>.
    end_rpr = p.find(f"{{{A_NS}}}endParaRPr")
    if end_rpr is not None:
        end_rpr.addprevious(omml_el)
    else:
        p.append(omml_el)
    return True
