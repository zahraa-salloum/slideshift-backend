"""Row 259 (EENG447 Lecture 2): text boxes with equations are stored in mc:AlternateContent, which
the PPTX reader skipped, so 8 of 12 slides lost their body text. Three became title slides in the
middle of the deck, and the equations the model read off the slide pictures failed as added text."""
from lxml import etree
from pptx import Presentation

from pipeline import ingest

M = "http://schemas.openxmlformats.org/officeDocument/2006/math"
WRAPPED = f"""<mc:AlternateContent xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"
  xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"
  xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"
  xmlns:a14="http://schemas.microsoft.com/office/drawing/2010/main" xmlns:m="{M}">
 <mc:Choice Requires="a14"><p:sp>
  <p:nvSpPr><p:cNvPr id="9" name="Text 9"/><p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr>
  <p:spPr><a:xfrm><a:off x="457200" y="1600200"/><a:ext cx="8229600" cy="2000000"/></a:xfrm></p:spPr>
  <p:txBody><a:bodyPr/><a:p><a:r><a:t>If we assume a 5 kHz signal then: </a:t></a:r>
   <a14:m><m:oMath>
    <m:f><m:num><m:r><m:t>&#x1D706;</m:t></m:r></m:num><m:den><m:r><m:t>2</m:t></m:r></m:den></m:f>
    <m:r><m:t>=</m:t></m:r>
    <m:f><m:num><m:r><m:t>3&#xD7;</m:t></m:r><m:sSup><m:e><m:r><m:t>10</m:t></m:r></m:e><m:sup><m:r><m:t>8</m:t></m:r></m:sup></m:sSup></m:num>
     <m:den><m:r><m:t>2&#xD7;5&#xD7;</m:t></m:r><m:sSup><m:e><m:r><m:t>10</m:t></m:r></m:e><m:sup><m:r><m:t>3</m:t></m:r></m:sup></m:sSup></m:den></m:f>
    <m:r><m:t>=30 &#x1D458;&#x1D45A;</m:t></m:r>
   </m:oMath></a14:m></a:p></p:txBody></p:sp></mc:Choice>
 <mc:Fallback><p:pic><p:nvPicPr><p:cNvPr id="9" name="Text 9"/><p:cNvPicPr/><p:nvPr/></p:nvPicPr></p:pic></mc:Fallback>
</mc:AlternateContent>"""


def test_a_text_box_with_an_equation_is_read_with_its_equation(tmp_path):
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[5])          # title only
    slide.shapes.title.text = "Why is modulation needed?"
    slide.shapes._spTree.append(etree.fromstring(WRAPPED))
    path = tmp_path / "deck.pptx"
    deck.save(str(path))
    slides, _ = ingest._pptx_slides(path)
    body = [e.text for e in slides[0].elements if e.kind != "title"]
    assert body == ["If we assume a 5 kHz signal then: λ/2=(3×10⁸)/(2×5×10³)=30 km"]


def test_equations_read_as_one_line():
    sqrt = etree.fromstring(f'<m:oMath xmlns:m="{M}"><m:rad><m:e><m:r><m:t>x</m:t></m:r><m:r><m:t>+1</m:t></m:r>'
                            f'</m:e></m:rad><m:r><m:t>sin&#x2061;</m:t></m:r></m:oMath>')
    assert ingest.omml_text(sqrt) == "√(x+1)sin"
