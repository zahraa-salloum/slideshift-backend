"""Fetch a small number of reusable Commons diagrams by public topic.

Only the fixed query strings below are sent. The source and thumbnail domains are
fixed, redirects are disabled, and the player receives sanitized raster bytes.
"""
from __future__ import annotations

import base64
import io
import re
from urllib.parse import urlsplit

import httpx
from PIL import Image, ImageChops, ImageStat

API = "https://commons.wikimedia.org/w/api.php"
UPLOAD = "upload.wikimedia.org"
MAX_BYTES = 2_000_000
MAX_CHAPTER_LOOKUPS = 4
LICENSES = {"cc0", "cc0-1.0", "public domain"}
HEADERS = {"User-Agent": "SlideShift-Lab-Illustrations/1.0 (https://github.com/zahraa-salloum/slideshift-backend)"}

TOPICS = (
    ("animal cell", r"\b(animal cell|animal cells|cell organelles)\b", ("animal cell", "animal eukaryotic cell")),
    ("human circulatory system", r"\b(circulatory system|blood circulation|systemic circulation)\b", ("circulatory system", "blood circulation")),
    ("human heart anatomy", r"\b(heart anatomy|cardiac anatomy|heart chambers)\b", ("heart anatomy", "human heart", "heart diagram")),
    ("solar system planets", r"\b(solar system|planetary orbits)\b", ("solar system",)),
    ("water cycle", r"\b(water cycle|hydrologic cycle)\b", ("water cycle", "hydrologic cycle")),
    ("rock cycle", r"\b(rock cycle)\b", ("rock cycle",)),
    ("plate tectonics", r"\b(plate tectonics|tectonic plates)\b", ("plate tectonic", "tectonic plate")),
    ("pythagorean theorem geometry", r"\b(pythagorean theorem|pythagoras theorem)\b", ("pythagor",)),
    ("three set venn diagram", r"\b(venn diagram|set intersection)\b", ("venn", "intersection of 3 circles")),
    ("unit cube volume", r"\b(unit cube|cubic units|cube volume)\b", ("unit cube", "volume of a cube")),
    ("fraction area model", r"\b(fractions?|fractional parts)\b", ("fraction",)),
    ("plant cell diagram", r"\b(plant cell|plant cells)\b", ("plant cell",)),
    ("human respiratory system", r"\b(respiratory system|pulmonary ventilation)\b", ("respiratory system",)),
    ("human digestive system", r"\b(digestive system|gastrointestinal tract)\b", ("digestive system", "gastrointestinal")),
    ("electric circuit diagram", r"\b(electric circuit|electrical circuit)\b", ("electric circuit", "electrical circuit")),
    ("magnetic field diagram", r"\b(magnetic field|magnetic fields)\b", ("magnetic field",)),
    ("binary search tree diagram", r"\b(binary search tree)\b", ("binary search tree",)),
    ("computer network topology diagram", r"\b(network topology|network topologies)\b", ("network topology",)),
)
PINNED = {
    "animal cell": (
        "Animal Cell",
        "https://commons.wikimedia.org/wiki/File:Animal_Cell.svg",
        "https://upload.wikimedia.org/wikipedia/commons/thumb/1/11/Animal_Cell.svg/960px-Animal_Cell.svg.png",
        "CC0",
    ),
    "human circulatory system": (
        "Circulatory System en edited",
        "https://commons.wikimedia.org/wiki/File:Circulatory_System_en_edited.svg",
        "https://upload.wikimedia.org/wikipedia/commons/thumb/5/54/Circulatory_System_en_edited.svg/500px-Circulatory_System_en_edited.svg.png",
        "Public domain",
    ),
}


def topic_for(narration: str) -> str | None:
    return next((public for public, pattern, _ in TOPICS if re.search(pattern, narration, re.I)), None)


def _commons_url(url: str, host: str) -> bool:
    parts = urlsplit(url)
    return (parts.scheme == "https" and parts.netloc == host and parts.path.startswith("/wikipedia/commons/")
            if host == UPLOAD else parts.scheme == "https" and parts.netloc == host
            and parts.path.startswith("/wiki/File:"))


def _download(client: httpx.Client, url: str) -> bytes | None:
    if not _commons_url(url, UPLOAD):
        return None
    with client.stream("GET", url) as reply:
        reply.raise_for_status()
        if reply.headers.get("content-type", "").split(";")[0] not in ("image/png", "image/jpeg", "image/webp"):
            return None
        data = bytearray()
        for block in reply.iter_bytes(chunk_size=65536):
            if len(data) + len(block) > MAX_BYTES:
                return None
            data.extend(block)
    return bytes(data)


def checked_image(raw: bytes | None) -> str | None:
    """Check real pixel dimensions and visibility, then re-encode without supplied metadata."""
    if not raw:
        return None
    try:
        with Image.open(io.BytesIO(raw)) as image:
            width, height = image.size
            if (image.format not in ("PNG", "JPEG", "WEBP") or min(width, height) < 260
                    or max(width, height) < 480 or width * height > 3_000_000 or max(width,height) / min(width,height) > 3.5):
                return None
            rgba = image.convert("RGBA")
        white = Image.new("RGBA", rgba.size, "white")
        rgb = Image.alpha_composite(white, rgba).convert("RGB")
        sample = rgb.copy()
        sample.thumbnail((160, 160))
        pixels = ImageChops.difference(sample, Image.new("RGB", sample.size, "white"))
        stat = ImageStat.Stat(pixels)
        if max(stat.mean) < 6 or max(stat.stddev) < 10:
            return None
        rgb.thumbnail((1000, 800))
        out = io.BytesIO()
        rgb.save(out, format="PNG")
        return "data:image/png;base64," + base64.b64encode(out.getvalue()).decode("ascii")
    except (OSError, ValueError, Image.DecompressionBombError):
        return None


def _candidates(client: httpx.Client, topic: str, aliases: tuple[str, ...]) -> list[tuple[str, str, str, str]]:
    response = client.get(API, params={
        "action": "query", "generator": "search", "gsrsearch": f'"{topic}" filetype:drawing',
        "gsrnamespace": 6, "gsrlimit": 4, "prop": "imageinfo",
        "iiprop": "url|mime|extmetadata", "iiurlwidth": 800,
        "iiextmetadatafilter": "LicenseShortName|Restrictions", "format": "json", "formatversion": 2,
    })
    response.raise_for_status()
    pages = response.json().get("query", {}).get("pages", [])
    found = []
    for page in sorted(pages, key=lambda p: p.get("index", 100)):
        title = page.get("title", "").removeprefix("File:").removesuffix(".svg")
        normalized = re.sub(r"[-_]", " ", title.lower())
        images = page.get("imageinfo") or []
        if not images or not any(alias in normalized for alias in aliases):
            continue
        info = images[0]
        metadata = info.get("extmetadata") or {}
        license_name = metadata.get("LicenseShortName", {}).get("value", "")
        if (license_name.lower() not in LICENSES or metadata.get("Restrictions", {}).get("value")
                or info.get("mime") != "image/svg+xml"):
            continue
        reference, thumbnail = info.get("descriptionurl", ""), info.get("thumburl", "")
        if _commons_url(reference, "commons.wikimedia.org") and _commons_url(thumbnail, UPLOAD):
            found.append((title, reference, thumbnail, license_name))
    return found[:2]


def lookup(topic: str) -> dict | None:
    aliases = next((labels for public, _, labels in TOPICS if public == topic), None)
    if not aliases:
        return None
    with httpx.Client(timeout=3.5, headers=HEADERS, follow_redirects=False, trust_env=False) as client:
        def load(candidate):
            title, source, thumbnail, license_name = candidate
            try:
                uri = checked_image(_download(client, thumbnail))
            except (httpx.HTTPError, ValueError):
                return None
            return {"title": title, "source": source, "license": license_name, "uri": uri} if uri else None

        if topic in PINNED and (art := load(PINNED[topic])):
            return art
        try:
            for candidate in _candidates(client, topic, aliases):
                if art := load(candidate):
                    return art
        except (httpx.HTTPError, ValueError, TypeError, AttributeError):
            pass
    return None

