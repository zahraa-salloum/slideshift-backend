"""Decorate a saved interactive video without rebuilding its narration or scenes."""

from pathlib import Path

from . import icons

_ASSETS = Path(__file__).with_name("video_assets")
_STYLE_ID = b'id="ss-video-opening"'
_MOTIF_ICONS = {
    "agent": "robot",
    "book": "book",
    "branch": "git-branch",
    "chart": "chart-bar",
    "code": "code",
    "dial": "gauge",
    "layers": "layers-intersect",
    "target": "target",
}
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

    motif = choose_icon(title)
    artwork = b""
    if motif == "atom":
        artwork = b' data-art="atom"'
    elif title:
        name = _MOTIF_ICONS.get(motif) or icons.pick("", title)
        if image := icons.data_uri(name, "#176578"):
            artwork = f' data-art-src="{image}"'.encode("ascii")
    return body + b"<style " + _STYLE_ID + artwork + _OPENING_CONTENT + closing_tag + tail
