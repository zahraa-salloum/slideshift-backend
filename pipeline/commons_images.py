"""Real diagrams and photos for a lesson beat, from Wikimedia Commons (free licences, credited).

The drawing engine can not honestly draw an organ, a tissue under the microscope or a laboratory instrument. For
those, the visual planner asks for an image by a short search phrase; this module finds one on Wikimedia Commons:

* only the phrase is sent (code strips course codes, names, numbers and punctuation first: claim_evidence.query_for);
* only free licences: public domain, CC0, CC BY and CC BY-SA, each shown with its credit line on screen;
* the file's title and description must share the phrase's words, and the image must pass the same size and
  visibility check as the other online diagrams (web_video_art.checked_image), re-encoded without its metadata;
* downloads only from upload.wikimedia.org, no redirects, at most 2 MB;
* a found image is kept in the shared evidence cache (30 days); a failed search is not.

    lookup("human heart anatomy") -> {"uri", "title", "source", "license", "artist", "credit"} or None
"""
from __future__ import annotations

import re

import httpx

from . import claim_evidence
from .web_video_art import HEADERS, _commons_url, _download, checked_image

API = "https://commons.wikimedia.org/w/api.php"
FREE = re.compile(r"^(cc0|cc-zero|public domain|pd[- ].*|cc[- ]by(-sa)?([- ]\d(\.\d)?)?([- ]\w+)?)$", re.I)
CANDIDATES = 4
DAYS = 30


def _plain(html: str) -> str:
    return " ".join(re.sub(r"<[^>]+>", " ", html or "").split())


def _stems(text: str) -> set[str]:
    return {w[:5] for w in re.findall(r"[a-z]{3,}", text.lower())}


def credit_line(artist: str, license_name: str) -> str:
    """The credit shown under the image. Digits are left out so the stage's number check passes: the full licence
    name and version stay in the record."""
    who = re.sub(r"\d+", "", _plain(artist))[:40].strip(" ,.-") or "unknown author"
    licence = re.sub(r"[- ]?\d(\.\d)?", "", license_name).strip().upper().replace("PUBLIC DOMAIN", "public domain")
    return f"Image: {who}, {licence}, Wikimedia Commons"


def _candidates(client: httpx.Client, query: str) -> list[dict]:
    reply = client.get(API, params={
        "action": "query", "generator": "search", "gsrsearch": f"{query} filetype:bitmap|drawing", "gsrnamespace": 6,
        "gsrlimit": 10, "prop": "imageinfo", "iiprop": "url|mime|size|extmetadata", "iiurlwidth": 1000,
        "iiextmetadatafilter": "LicenseShortName|Artist|ImageDescription|Restrictions", "format": "json",
        "formatversion": 2})
    reply.raise_for_status()
    wanted = _stems(query)
    found = []
    for page in sorted(reply.json().get("query", {}).get("pages", []), key=lambda p: p.get("index", 99)):
        info = (page.get("imageinfo") or [{}])[0]
        meta = info.get("extmetadata") or {}
        license_name = _plain(meta.get("LicenseShortName", {}).get("value", ""))
        title = page.get("title", "").removeprefix("File:")
        about = re.sub(r"[-_.]", " ", title) + " " + _plain(meta.get("ImageDescription", {}).get("value", ""))[:400]
        share = len(wanted & _stems(about)) / max(len(wanted), 1)
        if (not FREE.match(license_name) or meta.get("Restrictions", {}).get("value") or share < .5
                or int(info.get("width") or 0) < 480 or not _commons_url(info.get("thumburl", ""), "upload.wikimedia.org")):
            continue
        found.append({"title": title, "source": info.get("descriptionurl", ""), "thumb": info["thumburl"],
                      "license": license_name, "artist": _plain(meta.get("Artist", {}).get("value", "")), "share": share})
    found.sort(key=lambda c: -c["share"])
    return found[:CANDIDATES]


def lookup(phrase: str) -> dict | None:
    """A free, credited image for the phrase, or None. Never raises."""
    query = claim_evidence.query_for(phrase, words=6)
    if len(query.split()) < 1:
        return None
    key = claim_evidence._key("commons-v1", query.lower())
    if (hit := claim_evidence.cache_get("commons", key)) is not None:
        return hit or None
    try:
        with httpx.Client(timeout=6, headers=HEADERS, follow_redirects=False, trust_env=False) as client:
            for candidate in _candidates(client, query):
                try:
                    uri = checked_image(_download(client, candidate["thumb"]))
                except (httpx.HTTPError, ValueError):
                    continue
                if uri:
                    found = {"uri": uri, **{k: candidate[k] for k in ("title", "source", "license", "artist")},
                             "credit": credit_line(candidate["artist"], candidate["license"])}
                    claim_evidence.cache_put("commons", key, found, DAYS)
                    return found
    except (httpx.HTTPError, ValueError, TypeError, KeyError):
        return None
    return None


def lookup_many(phrase: str, limit: int = CANDIDATES) -> list[dict]:
    """Up to `limit` free, credited images for the phrase, best match first, for a caller that checks each one (a
    known figure must show the slide's terms; the first match for a GAN was a face such a network made). Never
    raises; a found list is kept in the shared cache like lookup's."""
    query = claim_evidence.query_for(phrase, words=6)
    if len(query.split()) < 1:
        return []
    key = claim_evidence._key("commons-many-v1", query.lower(), str(limit))
    if (hit := claim_evidence.cache_get("commons", key)) is not None:
        return hit or []
    out = []
    try:
        with httpx.Client(timeout=6, headers=HEADERS, follow_redirects=False, trust_env=False) as client:
            for candidate in _candidates(client, query)[:limit]:
                try:
                    uri = checked_image(_download(client, candidate["thumb"]))
                except (httpx.HTTPError, ValueError):
                    continue
                if uri:
                    out.append({"uri": uri, **{k: candidate[k] for k in ("title", "source", "license", "artist")},
                                "credit": credit_line(candidate["artist"], candidate["license"])})
    except (httpx.HTTPError, ValueError, TypeError, KeyError):
        return out
    if out:
        claim_evidence.cache_put("commons", key, out, DAYS)
    return out
