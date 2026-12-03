"""Decorate a saved interactive video without rebuilding its narration or scenes."""

from pathlib import Path

_ASSETS = Path(__file__).with_name("video_assets")
_STYLE_ID = b'id="ss-video-opening"'
_OPENING_CONTENT = (
    b">" + (_ASSETS / "opening.css").read_bytes()
    + b"</style><script>" + (_ASSETS / "opening.js").read_bytes() + b"</script>"
)


def enhance_player(html: bytes, title: str = "") -> bytes:
    """Apply the opening to current and previously generated Papermorph chapters."""
    if _STYLE_ID in html or b"const CHAPTER =" not in html:
        return html
    body, closing_tag, tail = html.rpartition(b"</body>")
    if not closing_tag:
        return html
    from .illustrated_video import choose_icon

    artwork = b' data-art="atom"' if title and choose_icon(title) == "atom" else b""
    return body + b"<style " + _STYLE_ID + artwork + _OPENING_CONTENT + closing_tag + tail
