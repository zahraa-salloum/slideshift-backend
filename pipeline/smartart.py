"""Read and clone PowerPoint SmartArt using its native DrawingML parts."""
from __future__ import annotations

import argparse
from collections import defaultdict
from copy import deepcopy
from dataclasses import asdict, dataclass
from functools import lru_cache
import io
import json
from pathlib import Path
import posixpath
from uuid import uuid4
from zipfile import ZipFile

from lxml import etree
from pptx import Presentation
from pptx.opc.oxml import CT_Relationships
from pptx.opc.package import Part
from pptx.opc.packuri import PackURI


A = "http://schemas.openxmlformats.org/drawingml/2006/main"
DGM = "http://schemas.openxmlformats.org/drawingml/2006/diagram"
DGM_EXT = "http://schemas.microsoft.com/office/drawing/2008/diagram"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
OPC = "http://schemas.openxmlformats.org/package/2006/relationships"
DRAWING = "http://schemas.microsoft.com/office/2007/relationships/diagramDrawing"
REL_IDS = f"{{{DGM}}}relIds"
REL_KINDS = {
    "dm": ("diagramData", "dataModel"),
    "lo": ("diagramLayout", "layoutDef"),
    "qs": ("diagramQuickStyle", "styleDef"),
    "cs": ("diagramColors", "colorsDef"),
}


@dataclass(frozen=True)
class Node:
    id: str
    kind: str
    paragraphs: list[str]
    depth: int


@dataclass(frozen=True)
class Connection:
    source: str
    target: str
    kind: str
    order: int


@dataclass(frozen=True)
class Diagram:
    shape_id: int
    name: str
    layout_uri: str
    nodes: list[Node]
    connections: list[Connection]

    @property
    def layout_id(self) -> str:
        return self.layout_uri.rsplit("/", 1)[-1]


def _xml(blob: bytes):
    return etree.fromstring(blob, parser=etree.XMLParser(resolve_entities=False, no_network=True))


def _part(relationships, rid: str | None, reltype: str) -> Part:
    relation = relationships.get(rid) if rid else None
    if relation is None or relation.is_external or relation.reltype != reltype:
        raise ValueError(f"SmartArt needs an internal {reltype.rsplit('/', 1)[-1]} relationship for {rid or 'a missing ID'}.")
    return relation.target_part


def _diagram_parts(shape, ids) -> dict[str, Part]:
    return {slot: _part(shape.part.rels, ids.get(f"{{{R}}}{slot}"), f"{R}/{kind}")
            for slot, (kind, _) in REL_KINDS.items()}


def _paragraph_text(paragraph) -> str:
    pieces = [part.text or "" if part.tag == f"{{{A}}}t" else " "
              for part in paragraph.iter() if part.tag in {f"{{{A}}}t", f"{{{A}}}br"}]
    return "".join(pieces).strip()


def _model(data) -> tuple[list[Node], list[Connection]]:
    points = data.findall(f"{{{DGM}}}ptLst/{{{DGM}}}pt")
    by_id = {p.get("modelId"): p for p in points
             if p.get("modelId") and p.get("type", "node") in {"doc", "node", "asst"}}
    links = []
    for row in data.findall(f"{{{DGM}}}cxnLst/{{{DGM}}}cxn"):
        parent, child = row.get("srcId"), row.get("destId")
        if parent in by_id and child in by_id:
            kind = row.get("type", "parOf")
            order = row.get("srcOrd", "0")
            links.append(Connection(parent, child, kind, int(order) if order.isdecimal() else 0))
    children: dict[str, list[Connection]] = defaultdict(list)
    nested = set()
    for link in links:
        if link.kind == "parOf":
            children[link.source].append(link)
            nested.add(link.target)

    nodes = []
    visited = set()
    roots = [key for key in by_id if key not in nested]
    for key in roots + list(by_id):
        pending = [(key, 0)]
        while pending:
            current, depth = pending.pop()
            if current in visited:
                continue
            visited.add(current)
            point = by_id[current]
            kind = point.get("type", "node")
            if kind != "doc":
                paragraphs = [text for p in point.findall(f"{{{DGM}}}t/{{{A}}}p")
                              if (text := _paragraph_text(p))]
                nodes.append(Node(current, kind, paragraphs, depth))
            ordered = sorted(children[current], key=lambda link: link.order, reverse=True)
            pending.extend((link.target, depth + (kind != "doc")) for link in ordered)
    return nodes, links


def read_shape(shape) -> Diagram | None:
    """Read the native point and connection lists without using the cached drawing text."""
    ids = shape._element.find(f"{{{A}}}graphic/{{{A}}}graphicData/{REL_IDS}")
    if ids is None:
        return None
    parts = _diagram_parts(shape, ids)
    data, layout = (_xml(parts[key].blob) for key in ("dm", "lo"))
    if data.tag != f"{{{DGM}}}dataModel" or layout.tag != f"{{{DGM}}}layoutDef":
        raise ValueError("SmartArt references the wrong data or layout XML element.")
    nodes, connections = _model(data)
    return Diagram(shape.shape_id, shape.name, layout.get("uniqueId", ""), nodes, connections)


def diagrams(shapes):
    """Yield the shape and diagram for each native frame, including frames inside groups."""
    for shape in shapes:
        if hasattr(shape, "shapes"):
            yield from diagrams(shape.shapes)
        else:
            item = read_shape(shape)
            if item is not None:
                yield shape, item


def _clone_part(original: Part, package, copied: dict[Part, Part]) -> Part:
    if original in copied:
        return copied[original]
    folder, filename = posixpath.split(str(original.partname))
    # Allocate new member names before adding relationships to avoid sibling name collisions.
    partname = PackURI(f"{folder}/smartart-{uuid4().hex}-{filename}")
    clone = Part.load(partname, original.content_type, package, original.blob)
    copied[original] = clone
    xml = CT_Relationships.new()
    targets = {}
    for relation in original.rels.values():
        if relation.is_external:
            raise ValueError("SmartArt dependencies must be embedded.")
        dependant = relation.target_part
        if not str(dependant.partname).startswith(("/ppt/diagrams/", "/ppt/media/")):
            raise ValueError(f"Unsupported SmartArt dependency {dependant.partname}.")
        new_part = _clone_part(dependant, package, copied)
        targets[new_part.partname] = new_part
        xml.add_rel(relation.rId, relation.reltype, new_part.partname.relative_ref(partname.baseURI))
    clone.rels.load_from_xml(partname.baseURI, xml, targets)
    return clone


def clone_into(shape, slide, *, bounds=None, labels: list[list[str]] | None = None, font_size: int | None = None):
    """Clone a top-level native frame onto a PowerPoint slide using the destination theme."""
    source = shape._element
    if not _slide_frame(shape):
        raise ValueError("A diagram inside a group needs its group transform. Select a top-level diagram.")
    frame = deepcopy(source)
    ids = frame.find(f"{{{A}}}graphic/{{{A}}}graphicData/{REL_IDS}")
    if ids is None or read_shape(shape) is None:
        raise ValueError("The selected shape does not contain native SmartArt.")
    for node in frame.iter():
        if node is not ids and any(attr.startswith(f"{{{R}}}") for attr in node.attrib):
            raise ValueError("SmartArt frame contains a linked object.")
    originals = _diagram_parts(shape, ids)
    copies: dict[Part, Part] = {}
    target = slide.part
    clones = {key: _clone_part(part, target.package, copies) for key, part in originals.items()}
    layout = _xml(clones["lo"].blob)
    # Some PowerPoint layouts use a:ext here. The layout definition's own extension list expects dgm:ext.
    legacy = layout.findall(f"{{{DGM}}}extLst/{{{A}}}ext")
    if legacy:
        for extension in legacy:
            extension.tag = f"{{{DGM}}}ext"
        clones["lo"]._blob = etree.tostring(layout, encoding="utf-8", xml_declaration=True, standalone=True)
    # PowerPoint has emitted cached drawings linked from the data part or from the slide.
    data = _xml(clones["dm"].blob)
    slide_drawings = []
    for ext in data.iter(f"{{{DGM_EXT}}}dataModelExt"):
        rid = ext.get("relId")
        if not rid:
            continue
        if rid in originals["dm"].rels:
            _part(originals["dm"].rels, rid, DRAWING)
        else:
            drawing = _part(shape.part.rels, rid, DRAWING)
            slide_drawings.append((ext, _clone_part(drawing, target.package, copies)))
    for ext, drawing in slide_drawings:
        ext.set("relId", target.relate_to(drawing, DRAWING))
    clones["dm"]._blob = etree.tostring(data, encoding="utf-8", xml_declaration=True, standalone=True)
    if labels is not None:
        _replace_labels(clones["dm"], labels, font_size)
        for part in copies.values():
            if part.content_type.endswith("diagramDrawing+xml"):
                _replace_labels(part, labels, font_size)
    for slot, (kind, _) in REL_KINDS.items():
        ids.set(f"{{{R}}}{slot}", target.relate_to(clones[slot], f"{R}/{kind}"))
    shape_props = frame.find(".//{*}cNvPr")
    tree = slide.shapes._spTree
    shape_props.set("id", str(tree.max_shape_id + 1))
    tree.insert_element_before(frame, "p:extLst")
    result = slide.shapes[-1]
    if bounds is not None:
        result.left, result.top, result.width, result.height = bounds
    return result


TEMPLATE = Path(__file__).with_name("pptx_templates") / "smartart.pptx"

# Layouts are mapped using the IDs in PowerPoint-generated templates.
LAYOUTS = {
    "process": {"process1", "chevron1", "chevron2", "process4"},
    "blocks": {"default"},
    "cycle": {"cycle2", "cycle3"},
    "timeline": {"hProcess11"},
    "matrix": {"matrix3"},
    "hub": {"radial1"},
    "pyramid": {"pyramid1", "pyramid2"},
    "hexagons": {"HexagonCluster"},
}


@lru_cache(maxsize=1)
def template_shapes() -> dict[tuple[str, int], object]:
    deck = Presentation(TEMPLATE)
    templates = {}
    for slide in deck.slides:
        shape = slide.shapes[0]
        layout, count = shape.name.rsplit("-", 1)
        templates[layout, int(count)] = shape
    return templates


def _replace_labels(part, labels: list[list[str]], font_size: int | None) -> None:
    """Replace the same placeholders in the editable model and the preview drawing."""
    root = _xml(part.blob)
    replacements = {f"SSNODE{index}TEXT": lines for index, lines in enumerate(labels, 1)}
    for text in list(root.iter(f"{{{A}}}t")):
        lines = replacements.get(text.text)
        if lines is None:
            continue
        run = text.getparent()
        paragraph = run.getparent()
        if font_size is not None:
            run.find(f"{{{A}}}rPr").set("sz", str(font_size))
        text.text = lines[0]
        for line in lines[1:]:
            extra = deepcopy(paragraph)
            extra.find(f"{{{A}}}r/{{{A}}}t").text = line
            paragraph.addnext(extra)
            paragraph = extra
    part._blob = etree.tostring(root, encoding="utf-8", xml_declaration=True, standalone=True)


def _slide_frame(shape) -> bool:
    parent = shape._element.getparent()
    return parent is not None and parent.tag.endswith("}spTree")


def _template_label_size(template, labels: list[list[str]]) -> int | None:
    """Keep full words and every detail line inside the native shape's text area."""
    import pymupdf

    drawing = next(rel.target_part for rel in template.part.rels.values() if rel.reltype == DRAWING)
    boxes = {}
    for marker in _xml(drawing.blob).iter(f"{{{A}}}t"):
        body = marker.getparent().getparent().getparent()
        body_props = body.find(f"{{{A}}}bodyPr")
        shape_properties = body.getparent().find("{*}spPr")
        extent = shape_properties.find(f"{{{A}}}xfrm/{{{A}}}ext")
        width = (int(extent.get("cx")) - sum(int(body_props.get(side, "0")) for side in ("lIns", "rIns"))) / 12700
        height = (int(extent.get("cy")) - sum(int(body_props.get(side, "0")) for side in ("tIns", "bIns"))) / 12700
        geometry = shape_properties.find(f"{{{A}}}prstGeom")
        preset = geometry.get("prst") if geometry is not None else None
        # Text in a circle or a hexagon sits inside the angled outline.
        width_factor, height_factor = {"ellipse": (0.72, 0.72), "hexagon": (0.77, 0.88)}.get(preset, (1, 1))
        boxes[marker.text] = (width * width_factor, height * height_factor)
    font = pymupdf.Font("helv")

    def fits(lines: list[str], width: float, height: float, size: int) -> bool:
        limit = width / (size * 1.05)
        row_count = 0
        for line in lines:
            row_count += 1
            current = ""
            for word in line.split():
                if font.text_length(word, fontsize=1) > limit:
                    return False
                joined = f"{current} {word}" if current else word
                if font.text_length(joined, fontsize=1) <= limit:
                    current = joined
                else:
                    row_count += 1
                    current = word
        return row_count * size * 1.25 <= height

    for size in range(18, 10, -1):
        if all(fits(lines, *boxes[f"SSNODE{index}TEXT"], size) for index, lines in enumerate(labels, 1)):
            return size * 100
    return None


def _center_source(shape, bounds: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    left, top, width, height = bounds
    scale = min(width / max(shape.width, 1), height / max(shape.height, 1))
    w, h = int(shape.width * scale), int(shape.height * scale)
    return left + (width - w) // 2, top + (height - h) // 2, w, h


def add_for_export(slide, layout: str, labels: list[list[str]], bounds: tuple[int, int, int, int], sources=()) -> bool:
    """Reuse an exact source match or build the supported layout using the approved slide text."""
    same_layouts = LAYOUTS.get(layout, set())
    depths = ([0] + [1] * (len(labels) - 1)) if layout == "hub" else [0] * len(labels)
    for shape, existing in sources:
        if (existing.layout_id in same_layouts and _slide_frame(shape)
                and all(node.kind == "node" for node in existing.nodes)
                and [node.depth for node in existing.nodes] == depths
                and [node.paragraphs for node in existing.nodes] == labels):
            try:
                clone_into(shape, slide, bounds=_center_source(shape, bounds))
                return True
            except (ValueError, etree.XMLSyntaxError):
                # A broken or linked source frame can still be rebuilt from the approved text.
                continue
    template = template_shapes().get((layout, len(labels)))
    if template is None:
        return False
    font_size = _template_label_size(template, labels)
    if font_size is None:
        return False
    clone_into(template, slide, bounds=bounds, labels=labels, font_size=font_size)
    return True


def reference_errors(zf: ZipFile, name: str, root) -> list[str]:
    """Check every slide-local dgm:relIds against actual internal OPC parts."""
    frames = list(root.iter(REL_IDS))
    if not frames:
        return []
    directory, basename = posixpath.split(name)
    relpath = f"{directory}/_rels/{basename}.rels"
    try:
        rels = _xml(zf.read(relpath))
    except (KeyError, etree.XMLSyntaxError):
        return [f"SmartArt requires a readable {relpath}."]
    by_id = defaultdict(list)
    for relation in rels.findall(f"{{{OPC}}}Relationship"):
        by_id[relation.get("Id")].append(relation)
    errors = []
    for index, frame in enumerate(frames, 1):
        for slot, (kind, tag) in REL_KINDS.items():
            rid = frame.get(f"{{{R}}}{slot}")
            candidates = by_id.get(rid, [])
            detail = f"SmartArt {index}, r:{slot} ({rid or 'missing'}): expected an internal {kind} relationship."
            if len(candidates) != 1:
                errors.append(detail)
                continue
            relation = candidates[0]
            if relation.get("Type") != f"{R}/{kind}" or relation.get("TargetMode", "Internal") != "Internal":
                errors.append(detail)
                continue
            target = relation.get("Target", "")
            target = posixpath.normpath(target.lstrip("/") if target.startswith("/") else posixpath.join(directory, target))
            try:
                part = _xml(zf.read(target))
            except (KeyError, etree.XMLSyntaxError):
                errors.append(f"{detail} The target {target} is missing or unreadable.")
                continue
            if part.tag != f"{{{DGM}}}{tag}":
                errors.append(f"{detail} The target {target} contains a different XML part.")
    return errors


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pptx", type=Path)
    parser.add_argument("--slide", type=int, help="Select a source slide by its displayed number.")
    parser.add_argument("--diagram", type=int, default=1, help="Select a diagram by its order on the source slide.")
    parser.add_argument("--copy", type=Path, help="Clone the selected diagram into a new editable PPTX file.")
    args = parser.parse_args()
    source = Presentation(str(args.pptx))
    if args.slide is not None and not 1 <= args.slide <= len(source.slides):
        parser.error("--slide must be a valid slide number.")
    if args.copy:
        if args.slide is None or args.diagram < 1:
            parser.error("--copy requires --slide and a positive --diagram.")
        if args.copy.exists():
            parser.error("--copy requires a new output path.")
        selected = list(diagrams(source.slides[args.slide - 1].shapes))
        if args.diagram > len(selected):
            parser.error("The selected slide does not contain that SmartArt diagram.")
        output = Presentation()
        output.slide_width, output.slide_height = source.slide_width, source.slide_height
        clone_into(selected[args.diagram - 1][0], output.slides.add_slide(output.slide_layouts[6]))
        buffer = io.BytesIO()
        output.save(buffer)
        from .pptx_validate import validate_pptx

        result = validate_pptx(buffer.getvalue(), profile="native_powerpoint")
        if not result["passed"]:
            parser.error(json.dumps(result["errors"], ensure_ascii=False))
        with args.copy.open("xb") as handle:
            handle.write(buffer.getbuffer())
    extracted = [{"slide": number, **asdict(art), "layout_id": art.layout_id}
                 for number, slide in enumerate(source.slides, 1)
                 if args.slide is None or args.slide == number
                 for _, art in diagrams(slide.shapes)]
    print(json.dumps(extracted, indent=2))


if __name__ == "__main__":
    main()
