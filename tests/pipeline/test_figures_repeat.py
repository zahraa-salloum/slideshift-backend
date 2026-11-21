"""Row 263 (EENG447 Lecture 3): the title font is a textured picture on every slide, stored in the PDF
under two ids. Counted by id, the copy on fewer slides was not "repeated", so pieces of titles were cut
out as figures ("UES - EFF" on creative slide 11, "DSB-SC CO" on Lecture 2 slides 6 and 7)."""
import io

import pymupdf
from PIL import Image

from pipeline import figures


def picture() -> bytes:
    buffer = io.BytesIO()
    image = Image.new("RGB", (352, 208), (240, 240, 240))
    for x in range(0, 352, 8):
        for y in range(0, 208, 8):
            image.putpixel((x, y), (20, 20, 20))
    image.paste((40, 40, 40), (40, 60, 300, 150))
    image.save(buffer, "PNG")
    return buffer.getvalue()


def test_the_same_picture_under_two_ids_counts_as_repeated():
    doc = pymupdf.open()
    for _ in range(5):
        doc.new_page(width=960, height=540)
    first = doc[0].insert_image(pymupdf.Rect(90, 20, 400, 200), stream=picture())
    copy = doc.get_new_xref()
    doc.update_object(copy, doc.xref_object(first))
    doc.update_stream(copy, doc.xref_stream_raw(first), new=True, compress=False)
    doc[1].insert_image(pymupdf.Rect(90, 20, 400, 200), xref=first)
    for number in (2, 3):
        doc[number].insert_image(pymupdf.Rect(90, 20, 400, 200), xref=copy)
    assert len({xref for page in doc for xref, *_ in page.get_images(full=True)}) == 2
    # Four of five pages show it: a title texture, never a figure, whichever id each page uses.
    assert [len(found) for found in figures.find_areas(doc)] == [0, 0, 0, 0, 0]
