"""Regression checks for native SmartArt extraction, clone and OPC validation."""
from io import BytesIO
from zipfile import ZipFile

from lxml import etree
from pptx import Presentation
from pptx.opc.package import Part
from pptx.opc.packuri import PackURI
from pptx.oxml import parse_xml
from pptx.oxml.ns import nsdecls

from pipeline import smartart
from pipeline.ingest import _pptx_slides
from pipeline.pptx_validate import validate_pptx


def _prepare():
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    data = (
        f'<dgm:dataModel xmlns:dgm="{smartart.DGM}" xmlns:a="{smartart.A}">'
        '<dgm:ptLst><dgm:pt modelId="doc" type="doc"/>'
        '<dgm:pt modelId="child"><dgm:t><a:p><a:r><a:t>Detail</a:t></a:r></a:p></dgm:t></dgm:pt>'
        '<dgm:pt modelId="root"><dgm:t><a:p><a:r><a:t>Plan</a:t></a:r></a:p></dgm:t></dgm:pt>'
        '<dgm:pt modelId="display" type="pres"><dgm:t><a:p><a:r><a:t>Plan</a:t></a:r></a:p></dgm:t></dgm:pt>'
        '</dgm:ptLst><dgm:cxnLst><dgm:cxn srcId="root" destId="child"/>'
        '<dgm:cxn srcId="doc" destId="root"/><dgm:cxn type="presOf" srcId="root" destId="display"/>'
        '</dgm:cxnLst></dgm:dataModel>'
    )
    ids = {}
    for key, (kind, root) in smartart.REL_KINDS.items():
        body = data if key == "dm" else f'<dgm:{root} xmlns:dgm="{smartart.DGM}" uniqueId="example/process4"/>'
        if key == "lo":
            body = body.replace('/>', f' xmlns:a="{smartart.A}"><dgm:extLst><a:ext uri="legacy"/></dgm:extLst></dgm:layoutDef>')
        part = Part.load(PackURI(f"/ppt/diagrams/{key}.xml"),
                         f"application/vnd.openxmlformats-officedocument.drawingml.{kind}.xml",
                         slide.part.package, body.encode())
        ids[key] = slide.part.relate_to(part, f"{smartart.R}/{kind}")
    attrs = " ".join(f'r:{slot}="{rid}"' for slot, rid in ids.items())
    frame = parse_xml(
        f'<p:graphicFrame {nsdecls("p", "a", "r")} xmlns:dgm="{smartart.DGM}">'
        '<p:nvGraphicFramePr><p:cNvPr id="2" name="Diagram 1"/><p:cNvGraphicFramePr/><p:nvPr/></p:nvGraphicFramePr>'
        '<p:xfrm><a:off x="0" y="0"/><a:ext cx="900" cy="1000"/></p:xfrm>'
        f'<a:graphic><a:graphicData uri="{smartart.DGM}"><dgm:relIds {attrs}/></a:graphicData></a:graphic>'
        '</p:graphicFrame>'
    )
    slide.shapes._spTree.insert_element_before(frame, "p:extLst")
    return deck, slide


def test_ingestion_reads_smartart_node_order_and_hierarchy(tmp_path):
    deck, _ = _prepare()
    output = tmp_path / "native.pptx"
    deck.save(output)
    slides, _ = _pptx_slides(output)
    assert slides[0].elements[0].text == "Plan\nDetail"
    assert [paragraph.level for paragraph in slides[0].elements[0].paragraphs] == [0, 1]


def test_clone_remaps_native_frame_and_rejects_missing_slide_reference():
    _, slide = _prepare()
    output = Presentation()
    target = output.slides.add_slide(output.slide_layouts[6])
    target.shapes.add_textbox(0, 0, 100, 100).text_frame.text = "Existing target text"
    smartart.clone_into(slide.shapes[0], target)
    payload = BytesIO()
    output.save(payload)
    validation = validate_pptx(payload.getvalue(), profile="powerpoint")
    assert validation["passed"], validation["errors"]
    assert validation["stats"]["native_smartart"] == 1
    restored = Presentation(payload)
    frame = restored.slides[0].shapes[1]
    art = smartart.read_shape(frame)
    rel_ids = next(frame._element.iter(smartart.REL_IDS))
    layout = etree.fromstring(frame.part.rels[rel_ids.get(f"{{{smartart.R}}}lo")].target_part.blob)
    assert layout.find(f"{{{smartart.DGM}}}extLst/{{{smartart.DGM}}}ext") is not None
    assert art.layout_id == "process4"
    assert art.shape_id != restored.slides[0].shapes[0].shape_id
    assert [node.paragraphs for node in art.nodes] == [["Plan"], ["Detail"]]

    broken = BytesIO()
    with ZipFile(payload) as source, ZipFile(broken, "w") as damaged:
        for name in source.namelist():
            raw = source.read(name)
            if name == "ppt/slides/slide1.xml":
                root = etree.fromstring(raw)
                next(root.iter(smartart.REL_IDS)).set(f"{{{smartart.R}}}cs", "rId999")
                raw = etree.tostring(root)
            damaged.writestr(name, raw)
    result = validate_pptx(broken.getvalue(), profile="powerpoint")
    assert not result["passed"] and not result["rels_ok"]
    assert any(err["kind"] == "smartart_relationship" and "r:cs" in err["detail"] for err in result["errors"])


def test_native_svg_validation_rejects_outside_resources():
    from pipeline.pptx_validate import _native_svg

    namespace = 'xmlns="http://www.w3.org/2000/svg"'
    assert _native_svg(f'<svg {namespace}><style>.a{{fill:red}}</style><path class="a" d="M0 0L10 10"/></svg>'.encode())
    assert not _native_svg(f'<svg {namespace}><image href="https://example.invalid/icon.svg"/></svg>'.encode())
    assert not _native_svg(f'<svg {namespace}><style>@import "external.css";</style></svg>'.encode())


def test_slide_export_preserves_native_source_and_rebuilds_pdf_diagrams(tmp_path, monkeypatch):
    from pipeline import config, export, pipeline
    from pipeline.checks import LayoutChecker
    from pipeline.render import render_slide
    from pipeline.schemas import SlideSpec, Theme

    source_dirs = tmp_path / "decks"
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    deck_id = "ab123456abcd"
    src = source_dirs / deck_id
    src.mkdir(parents=True)
    from pipeline.smartart import template_shapes

    source = Presentation()
    slide = source.slides.add_slide(source.slide_layouts[6])
    exact_shape = template_shapes()["process", 3]
    original = smartart.clone_into(exact_shape, slide, labels=[["Collect"], ["Check"], ["Publish"]])
    original.name = "Original process"
    source.save(src / "source.pptx")
    monkeypatch.setattr(config, "DECKS_DIR", source_dirs)
    monkeypatch.setattr(pipeline, "_run_dir", lambda _: run_dir)

    theme = Theme()
    for number, spec in enumerate((
        SlideSpec(layout="process", title="Review", items=[
            {"text": "Collect"}, {"text": "Check"}, {"text": "Publish"},
        ]),
        SlideSpec(layout="blocks", title="Methods", text="Three routes", items=[
            {"text": "Compare & check", "sub": ["Original < current"]},
            {"text": "Observe"}, {"text": "Measure"},
        ]),
    ), start=1):
        html = render_slide(spec, theme, number, 2, 1.0, 16, {})
        (run_dir / f"s{number}_r1.html").write_text(html, encoding="utf-8")

    with LayoutChecker() as browser:
        if not browser.available:
            import pytest
            pytest.skip(browser.reason)
    run = {"id": "run", "deck_id": deck_id, "theme": theme.colors(),
           "knobs": {"output_mode": "template", "speaker_notes": False},
           "results": [{"slide": 1, "repeat": 1, "has_html": True}]}
    pptx_bytes, _, _ = export.download(run, 1, "pptx", profile="native_powerpoint")
    content = Presentation(BytesIO(pptx_bytes))
    shape, diagram = next(smartart.diagrams(content.slides[0].shapes))
    assert shape.name == "Original process"
    assert [n.paragraphs for n in diagram.nodes] == [["Collect"], ["Check"], ["Publish"]]
    assert validate_pptx(pptx_bytes, profile="native_powerpoint")["passed"]

    pdf_run = {**run, "deck_id": "aaaaaaaaaaaa",
               "results": [{"slide": 2, "repeat": 1, "has_html": True}]}
    pptx_bytes, _, _ = export.download(pdf_run, 1, "pptx", profile="native_powerpoint")
    content = Presentation(BytesIO(pptx_bytes))
    slide = content.slides[0]
    _, diagram = next(smartart.diagrams(slide.shapes))
    assert diagram.layout_id == "default"
    assert [n.paragraphs for n in diagram.nodes] == [
        ["Compare & check", "Original < current"], ["Observe"], ["Measure"],
    ]
    assert any(getattr(shape, "text", "") == "Three routes" for shape in slide.shapes)
    assert validate_pptx(pptx_bytes, profile="native_powerpoint")["stats"]["native_smartart"] == 1

    excluded, _, _ = export.download(pdf_run, 1, "pptx", profile="native_powerpoint", native_diagrams=False)
    portable, _, _ = export.download(pdf_run, 1, "pptx", profile="universal")
    for payload in (excluded, portable):
        assert validate_pptx(payload)["stats"]["native_smartart"] == 0
        all_texts = [getattr(s, "text", "") for s in Presentation(BytesIO(payload)).slides[0].shapes]
        assert "Compare & check" in all_texts


def test_native_diagram_ignores_source_after_label_edit():
    templates = smartart.template_shapes()
    original = Presentation()
    slide = original.slides.add_slide(original.slide_layouts[6])
    frame = smartart.clone_into(templates["process", 2], slide, labels=[["Plan"], ["Old name"]])
    frame.name = "From source"
    output = Presentation()
    result = output.slides.add_slide(output.slide_layouts[6])
    assert smartart.add_for_export(result, "process", [["Plan"], ["New name"]], (0, 0, 6000000, 1800000),
                                   sources=list(smartart.diagrams(slide.shapes)))
    assert result.shapes[0].name == "process-2"
    assert smartart.read_shape(result.shapes[0]).nodes[1].paragraphs == ["New name"]


def test_cycle_labels_fit_without_splitting_words():
    template = smartart.template_shapes()["cycle", 4]
    labels = [["Evaporation"], ["Condensation"], ["Precipitation"], ["Collection"]]
    assert smartart._template_label_size(template, labels) == 1800
    assert smartart._template_label_size(template, [["x" * 90], *labels[1:]]) is None


def test_native_layouts_preserve_extra_nodes_and_hub_parent_from_rendered_pages():
    import pytest
    from pipeline.checks import LayoutChecker
    from pipeline.pptx_export import build
    from pipeline.render import render_slide
    from pipeline.schemas import SlideSpec, Theme

    examples = (
        ("hub", "Renewable energy", ["Sun", "Wind", "Water"]),
        ("pyramid", "", ["Decisions", "Analysis", "Evidence"]),
        ("hexagons", "", ["Observe", "Compare", "Validate", "Explain"]),
        ("process", "", ["Gather", "Order", "Read", "Review", "Fix", "Publish"]),
    )
    theme = Theme()
    pages = [
        render_slide(
            SlideSpec(layout=layout, title="Practice", text=center, items=[{"text": word} for word in labels]),
            theme, index, len(examples), 1.0, 16, {},
        )
        for index, (layout, center, labels) in enumerate(examples, 1)
    ]
    with LayoutChecker() as browser:
        if not browser.available:
            pytest.skip(browser.reason)
        contents = build(pages, browser, profile="native_powerpoint", theme=theme.colors())
    report = validate_pptx(contents, profile="native_powerpoint")
    assert report["passed"], report["errors"]
    assert report["stats"]["native_smartart"] == len(examples)
    for slide, (layout, center, labels) in zip(Presentation(BytesIO(contents)).slides, examples):
        _, diagram = next(smartart.diagrams(slide.shapes))
        all_labels = ([center] if center else []) + labels
        assert diagram.layout_id in smartart.LAYOUTS[layout]
        assert [node.paragraphs for node in diagram.nodes] == [[word] for word in all_labels]
        if center:
            assert [node.depth for node in diagram.nodes] == [0, 1, 1, 1]
            assert {edge.target for edge in diagram.connections if edge.source == diagram.nodes[0].id
                    and edge.kind == "parOf"} == {node.id for node in diagram.nodes[1:]}
