"""Row 258 (EENG447 Lecture 2): PowerPoint could not save the deck as a PDF because of one EMF
picture on slide 10, so the deck had no slide images or figures, and the step showed PowerShell's
raw error. The export now retries on a copy with those pictures as PNG, and says why in plain words."""
import zipfile

from pipeline import ingest


def deck(path, slides: list[str]) -> None:
    """A minimal PPTX: slide i uses the picture named slides[i]."""
    with zipfile.ZipFile(path, "w") as archive:
        ids = "".join(f'<p:sldId id="{256 + i}" r:id="rId{i + 1}"/>' for i in range(len(slides)))
        archive.writestr("ppt/presentation.xml", f"<p:presentation><p:sldIdLst>{ids}</p:sldIdLst></p:presentation>")
        rels = "".join(f'<Relationship Id="rId{i + 1}" Target="slides/slide{i + 1}.xml"/>' for i in range(len(slides)))
        archive.writestr("ppt/_rels/presentation.xml.rels", f"<Relationships>{rels}</Relationships>")
        for i, picture in enumerate(slides, start=1):
            archive.writestr(f"ppt/slides/slide{i}.xml", "<p:sld/>")
            archive.writestr(f"ppt/slides/_rels/slide{i}.xml.rels",
                             f'<Relationships><Relationship Id="rId2" Target="../media/{picture}"/></Relationships>')


def test_the_slides_with_emf_or_wmf_pictures_are_found_in_show_order(tmp_path):
    path = tmp_path / "source.pptx"
    deck(path, ["image1.png", "image2.png", "image13.emf", "chart.WMF"])
    assert ingest.vector_picture_slides(path) == [3, 4]
    assert ingest.vector_picture_slides(tmp_path / "missing.pptx") == []


def test_powerpoints_reason_is_shown_without_powershell_noise():
    raw = ("Presentation.SaveAs : An error occurred while PowerPoint was saving the file.\n"
           "At line:6 char:1\n+ $deck.SaveAs($env:SLIDESHIFT_OUT, 32)\n+ ~~~~~~~~")
    assert ingest._powerpoint_reason(raw) == "An error occurred while PowerPoint was saving the file."
    assert ingest._powerpoint_reason("") == "it gave no reason"
