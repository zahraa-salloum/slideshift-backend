"""Animate a figure as a looping GIF, by code (no model call).

The figure's own picture is shown whole, dims, then its parts come back one by one, each outlined in
the theme's accent colour, and the whole figure is held before the loop starts again. The parts are
found in the picture itself: equal columns, then rows, then separate blocks of drawing (a cycle, a
staircase), else the picture is revealed left to right. Nothing is added but the outline, so the
animation shows no text that is not in the figure and no colour that is not the figure's or the
theme's. Prototype and measurements: slideshift-lab docs/video_reference/prototype_round3 and 4.

The first and the last frame are the whole figure, so a viewer that shows one frame of a GIF (a PDF,
a print, a thumbnail) shows the complete figure, never a dimmed one.
"""
from __future__ import annotations

import io
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageDraw

FPS = 12
MAX_WIDTH = 960            # the GIF is made at most this wide: a figure on a slide is never wider
MAX_BYTES = 6_000_000      # bigger GIFs are made again smaller
GHOST = 0.15               # how much of a part shows before its turn
HOLD_START, DIM, PART_IN, PART_HOLD, HOLD_END = 1.2, 0.4, 0.45, 0.65, 2.0
MAX_PARTS = 8


class AnimateError(ValueError):
    """The picture can not be animated. The message is shown to the lecturer."""


@dataclass
class Animation:
    gif: bytes
    width: int
    height: int
    mode: str              # "columns", "rows", "blocks" or "reveal"
    parts: int
    frames: int
    seconds: float


def _ease(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


def _rgb(color: str) -> tuple[int, int, int]:
    color = color.strip().lstrip("#")
    if len(color) == 3:
        color = "".join(c * 2 for c in color)
    try:
        return int(color[0:2], 16), int(color[2:4], 16), int(color[4:6], 16)
    except ValueError:
        return (0, 0, 0)


def _flat(picture: Image.Image, background: tuple[int, int, int]) -> Image.Image:
    base = Image.new("RGB", picture.size, background)
    rgba = picture.convert("RGBA")
    base.paste(rgba, mask=rgba.split()[3])
    return base


def _ink(picture: Image.Image, background: tuple[int, int, int]) -> np.ndarray:
    arr = np.asarray(picture, dtype=np.int16)
    return np.abs(arr - np.array(background, dtype=np.int16)).sum(axis=2) > 45


def _segments(profile: np.ndarray, min_gap: int, min_size: int) -> list[tuple[int, int]]:
    """Runs of ink along one axis, split at empty gaps at least min_gap long."""
    segments, start, empty = [], None, 0
    for i, value in enumerate(list(profile) + [False] * (min_gap + 1)):
        if value:
            if start is None:
                start = i
            empty = 0
        elif start is not None:
            empty += 1
            if empty >= min_gap:
                end = i - empty + 1
                if end - start >= min_size:
                    segments.append((start, end))
                start, empty = None, 0
    return segments


def find_parts(picture: Image.Image, background: tuple[int, int, int]) -> tuple[str, list[tuple[int, int, int, int]]]:
    """The parts of a figure, in reading order, as boxes (left, top, right, bottom) in its pixels."""
    w, h = picture.size
    mask = _ink(picture, background)
    if not mask.any():
        return "reveal", []
    cols = _columns(mask)
    if cols:
        return "columns", [(a, 0, b, h) for a, b in _spread(cols, w)]
    # Steps of a staircase sit close together: rows may be split at small gaps.
    rows = _segments(mask.mean(axis=1) > 0.03, max(4, int(0.008 * h)), int(0.07 * h))
    if 3 <= len(rows) <= MAX_PARTS:
        return "rows", [(0, a, w, b) for a, b in _spread(rows, h)]
    blocks = _blocks(mask)
    if 2 <= len(blocks) <= MAX_PARTS:
        return "blocks", blocks
    wire_blocks = _wire_blocks(mask)
    if 2 <= len(wire_blocks) <= MAX_PARTS:
        return "blocks", wire_blocks
    return "reveal", []


def _even(cols: list[tuple[int, int]]) -> bool:
    widths = [b - a for a, b in cols]
    return 2 <= len(cols) <= MAX_PARTS and max(widths) < 1.8 * min(widths)


def _columns(mask: np.ndarray) -> list[tuple[int, int]]:
    """Columns of similar width. A column counts as empty when almost none of it is ink, so a thin
    line across the figure (a timeline, a frame) does not join them. When a band across the whole
    width (a row of arrows that touch) hides them, the columns of the bands below it count."""
    h, w = mask.shape
    gap, size = max(8, int(0.012 * w)), int(0.07 * w)
    cols = _segments(mask.mean(axis=0) > 0.03, gap, size)
    if _even(cols):
        return cols
    bands = _segments(mask.mean(axis=1) > 0.01, max(6, int(0.02 * h)), int(0.05 * h))
    found = [(b - a, _segments(mask[a:b].mean(axis=0) > 0.03, gap, size)) for a, b in bands]
    found = [(height, c) for height, c in found if _even(c)]
    if not found:
        return []
    counts: dict[int, int] = {}
    for height, c in found:
        counts[len(c)] = counts.get(len(c), 0) + height
    best = max(counts, key=lambda n: counts[n])
    if counts[best] < 0.25 * h:
        return []
    return max((c for _, c in found if len(c) == best), key=lambda c: sum(b - a for a, b in c))


def _spread(segments: list[tuple[int, int]], length: int) -> list[tuple[int, int]]:
    """Each part reaches to the middle of the gap to its neighbours (and to the edges), so the
    text at the edge of a card is inside its part."""
    cuts = [0] + [(segments[i][1] + segments[i + 1][0]) // 2 for i in range(len(segments) - 1)] + [length]
    return [(cuts[i], cuts[i + 1]) for i in range(len(segments))]


def _blocks(mask: np.ndarray) -> list[tuple[int, int, int, int]]:
    """Separate pieces of drawing: ink grown a little so the words of one label join, then joined
    pieces counted. Tiny specks are left out. Sorted in reading order (rows, then left to right)."""
    import cv2

    h, w = mask.shape
    grow = max(3, int(0.02 * max(w, h)))
    kernel = np.ones((grow, grow), np.uint8)
    grown = cv2.dilate(mask.astype(np.uint8), kernel)
    count, _labels, stats, _ = cv2.connectedComponentsWithStats(grown, connectivity=8)
    boxes, covered = [], 0
    ink = int(mask.sum())
    for i in range(1, count):
        x, y, bw, bh, area = stats[i]
        if bw * bh < 0.004 * w * h:
            continue
        if bw * bh > 0.4 * w * h:
            # One piece holding most of the figure (an illustration, a cycle whose arrows join
            # everything): parts would overlap or be specks, so the figure is revealed instead.
            return []
        pad = grow // 2
        boxes.append((max(0, x - pad), max(0, y - pad), min(w, x + bw + pad), min(h, y + bh + pad)))
        covered += int(mask[y:y + bh, x:x + bw].sum())
    if covered < 0.6 * ink:
        return []
    band = max(1, int(0.2 * h))
    return sorted(boxes, key=lambda b: ((b[1] + b[3]) // 2 // band, b[0]))


def _wire_blocks(mask: np.ndarray) -> list[tuple[int, int, int, int]]:
    """In schematics, thin wires join distinct components into one blob. Break 1-3px wires before grouping."""
    import cv2

    opened = cv2.morphologyEx(mask.astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    if not opened.any():
        return []
    return _blocks(opened.astype(bool))


def _palette_frames(frames: list[Image.Image], full: Image.Image, background: tuple[int, int, int],
                    accent: tuple[int, int, int]) -> list[Image.Image]:
    """One palette for every frame, so colours do not flicker. It is made from the whole figure, the
    faint figure and a blend half way, plus the accent: from the whole figure alone, the faint shades
    had no colours of their own and every fade became a jump."""
    w, h = full.size
    ghost = Image.blend(Image.new("RGB", full.size, background), full, GHOST)
    sample = Image.new("RGB", (w, h * 3 + 4), accent)
    for i, part in enumerate((full, ghost, Image.blend(ghost, full, 0.5))):
        sample.paste(part, (0, i * h))
    palette = sample.quantize(colors=255, method=Image.Quantize.MEDIANCUT)
    return [f.quantize(palette=palette, dither=Image.Dither.NONE) for f in frames]


def _frames(full: Image.Image, background: tuple[int, int, int], accent: tuple[int, int, int],
            mode: str, parts: list[tuple[int, int, int, int]]) -> list[Image.Image]:
    w, h = full.size
    paper = Image.new("RGB", full.size, background)
    ghost = Image.blend(paper, full, GHOST)
    line = max(3, round(w / 240))
    frames = [full] * round(HOLD_START * FPS)
    for i in range(round(DIM * FPS)):
        frames.append(Image.blend(full, ghost, _ease((i + 1) / (DIM * FPS))))
    if mode == "reveal":
        steps = round(1.8 * FPS)
        for i in range(steps):
            edge = int(w * _ease((i + 1) / steps))
            frame = ghost.copy()
            frame.paste(full.crop((0, 0, edge, h)), (0, 0))
            frames.append(frame)
    else:
        shown = ghost.copy()
        for box in parts:
            before = shown.copy()
            after = shown.copy()
            after.paste(full.crop(box), box[:2])
            for i in range(round(PART_IN * FPS)):
                frame = Image.blend(before, after, _ease((i + 1) / (PART_IN * FPS)))
                _outline(frame, box, accent, line)
                frames.append(frame)
            shown = after
            held = shown.copy()
            _outline(held, box, accent, line)
            frames += [held] * round(PART_HOLD * FPS)
        if shown.tobytes() != full.tobytes():
            # Drawing outside every part (a line between blocks) comes back with the whole figure.
            for i in range(round(0.4 * FPS)):
                frames.append(Image.blend(shown, full, _ease((i + 1) / (0.4 * FPS))))
    frames += [full] * round(HOLD_END * FPS)
    return frames


def _outline(frame: Image.Image, box: tuple[int, int, int, int], accent: tuple[int, int, int], width: int) -> None:
    w, h = frame.size
    pad = width
    left, top = max(0, box[0] - pad), max(0, box[1] - pad)
    right, bottom = min(w - 1, box[2] + pad), min(h - 1, box[3] + pad)
    if right - left > 2 * width and bottom - top > 2 * width:
        ImageDraw.Draw(frame).rounded_rectangle((left, top, right, bottom), radius=3 * width,
                                                outline=accent, width=width)


def animate(picture_bytes: bytes, accent: str, background: str = "#FFFFFF") -> Animation:
    """The looping GIF of a figure. `accent` and `background` are the theme's colours."""
    try:
        picture = Image.open(io.BytesIO(picture_bytes))
        picture.load()
    except Exception as error:  # noqa: BLE001 - any unreadable file is refused the same way
        raise AnimateError("This picture could not be read, so it can not be animated.") from error
    if picture.width < 40 or picture.height < 40:
        raise AnimateError("This picture is too small to animate.")
    paper, ink_color = _rgb(background), _rgb(accent)
    width = min(MAX_WIDTH, picture.width)
    for _attempt in range(3):
        height = max(1, round(picture.height * width / picture.width))
        full = _flat(picture, paper).resize((width, height), Image.LANCZOS)
        mode, parts = find_parts(full, paper)
        frames = _palette_frames(_frames(full, paper, ink_color, mode, parts), full, paper, ink_color)
        out = io.BytesIO()
        frames[0].save(out, "GIF", save_all=True, append_images=frames[1:], duration=round(1000 / FPS),
                       loop=0, optimize=False, disposal=1)
        data = out.getvalue()
        if len(data) <= MAX_BYTES:
            return Animation(gif=data, width=width, height=height, mode=mode, parts=len(parts),
                             frames=len(frames), seconds=round(len(frames) / FPS, 1))
        width = int(width * 0.75)
    raise AnimateError("The animation of this picture is too big. Crop the picture first.")


def still(gif: bytes) -> bytes:
    """The whole picture as a PNG, for a PDF or a print: the GIF's last frame. A figure's animation ends on the
    whole figure, and an explanation (explain.py) ends complete after building up from an empty frame."""
    image = Image.open(io.BytesIO(gif))
    image.seek(getattr(image, "n_frames", 1) - 1)
    out = io.BytesIO()
    image.convert("RGB").save(out, "PNG")
    return out.getvalue()


def is_animation(data: bytes) -> bool:
    """A GIF with more than one frame."""
    if not data.startswith((b"GIF87a", b"GIF89a")):
        return False
    try:
        image = Image.open(io.BytesIO(data))
        return bool(getattr(image, "n_frames", 1) > 1)
    except Exception:  # noqa: BLE001
        return False
