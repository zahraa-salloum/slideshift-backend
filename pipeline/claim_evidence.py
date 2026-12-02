"""External evidence for a video's claims (VIDEO_QUALITY_PLAN phase 4).

Before this, a claim was "verified" when the uploaded document said it. A wrong or outdated book passed. Here each
approved fact or relationship is looked up in scholarly indexes and judged against what the papers actually say:

1. query: a short, de-identified query made from the claim alone (no document name, course, people, numbers or
   whole passages leave the machine, as the brief requires);
2. retrieve: OpenAlex (abstracts), then Crossref, then Europe PMC, with short timeouts. A failure is "unchecked",
   never a pass;
3. judge: one model call per chapter says, per paper, whether its abstract supports, contradicts or is unrelated to
   the claim, and must quote the sentence it relied on;
4. code keeps a verdict only when the quote is really in that abstract. A paper without an abstract can never
   support a claim; it is kept as a related lead.

    evidence = claim_evidence.attach(content, ask)       # content: video_plan.analyze() output, changed in place

Status per claim: pass (a paper supports it, quote checked), fail (a paper contradicts it, quote checked; the
claim goes to the lecturer, it is not deleted), warn (papers found, none clearly about the claim), unchecked
(retrieval failed or the claim was not looked up). Calculations are checked by code, not here.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from typing import Any, Callable, Literal
from xml.etree import ElementTree

import httpx
from pydantic import BaseModel, Field

from . import replies

KINDS = {"fact", "relationship"}
MAX_CLAIMS = 12
MAX_REFS = 3
TIMEOUT = 8.0
AGENT = "SlideShift-claim-check/1.0"

JUDGE = """You check claims from a university lecture against abstracts of published papers.

For every claim and every numbered paper under it, decide:
- "supports": the abstract states the claim or something that directly implies it;
- "contradicts": the abstract states something incompatible with the claim;
- "unrelated": the abstract is about something else, or only mentions the topic.
Quote the one sentence of the abstract you relied on, copied exactly, for supports and contradicts. Be strict:
sharing keywords is not support, and a paper that only uses or names the technique does not support a statement
about it. Use only the abstracts given, not your own knowledge.

Reply with JSON only:
{"claims": [{"id": "c1", "papers": [{"n": 1, "verdict": "supports", "quote": "exact sentence"}]}]}"""


PROMPT_VERSION = hashlib.sha1(JUDGE.encode("utf-8")).hexdigest()[:10]


class PaperVerdict(BaseModel):
    n: int
    verdict: Literal["supports", "contradicts", "unrelated"]
    quote: str = Field(default="", max_length=800)


class ClaimVerdict(BaseModel):
    id: str
    papers: list[PaperVerdict] = Field(default_factory=list)


class Judgement(BaseModel):
    claims: list[ClaimVerdict] = Field(default_factory=list)


# ------------------------------------------------------------------------------------------------------------ query
_DROP = re.compile(r"https?://\S+|\S+@\S+|\[\[\w\]\]|[^\w\s-]|\b\d[\d.,]*\b")
_FILLER = set("the a an of to for in on is are was were be as by with and or this that these those it its which "
              "can may will each their there then thus also called known".split())


# Course codes ("EECE693") and titled people ("Dr Mariette Awad") never leave the machine: the first real run sent
# both to OpenAlex (row R110).
_PRIVATE = re.compile(r"\b[A-Z]{2,5}\s?\d{3,4}[A-Z]?\b|\b(?:Dr|Prof|Professor|Mr|Mrs|Ms|Eng)\b\.?(?:\s+[A-Z][\w'-]*){0,3}")
# A claim about the document, not about the subject: the course, its people, a figure, the exercise set up.
_ABOUT_DOCUMENT = re.compile(r"(?i)\b(course|lecture[sr]?|slides?|figures?|illustrat\w*|diagram|table|chart|timeline|image|picture|"
                             r"credit\w*|taught|instructor|(?:this|the|the following|the given) problem|asks|exercise|question|assume|consider|"
                             r"the given|shown|"
                             r"depicted|presented|overview|this chapter|materials?)\b")


def searchable(statement: str) -> bool:
    """A claim about the subject that papers could state: not a formula, not about the document itself."""
    return "=" not in statement and not _ABOUT_DOCUMENT.search(statement)


def query_for(statement: str, words: int = 10) -> str:
    """The claim's content words only: no links, addresses, course codes, titled names, numbers or punctuation."""
    kept = [w for w in _DROP.sub(" ", _PRIVATE.sub(" ", statement)).split() if w.lower() not in _FILLER and len(w) > 1]
    return " ".join(kept[:words])


# --------------------------------------------------------------------------------------------------------- retrieve
def _openalex_abstract(index: dict | None) -> str:
    if not index:
        return ""
    spots = sorted((pos, word) for word, places in index.items() for pos in places)
    return " ".join(word for _, word in spots)


def _strip_tags(text: str) -> str:
    return " ".join(re.sub(r"<[^>]+>", " ", text or "").split())


PER_INDEX = 6


def _openalex(query: str, get) -> list[dict]:
    params = {"search": query, "per-page": PER_INDEX, "filter": "has_abstract:true",
              "select": "id,doi,title,publication_year,abstract_inverted_index"}
    # Free key; without one an IP shares a small daily budget (429). The project's .env names it SLIDESHIFT_OPENALEX_KEY.
    key = os.environ.get("SLIDESHIFT_OPENALEX_KEY") or os.environ.get("OPENALEX_API_KEY")
    if key:
        params["api_key"] = key
    data = get("https://api.openalex.org/works", params)
    return [{"source": "OpenAlex", "title": w.get("title") or "", "year": w.get("publication_year"),
             "doi": (w.get("doi") or "").replace("https://doi.org/", ""), "url": w.get("doi") or w.get("id") or "",
             "abstract": _openalex_abstract(w.get("abstract_inverted_index"))}
            for w in data.get("results") or [] if w.get("title")]


def _semantic_scholar(query: str, get) -> list[dict]:
    data = get("https://api.semanticscholar.org/graph/v1/paper/search",
               {"query": query, "limit": PER_INDEX, "fields": "title,year,abstract,externalIds,url"})
    return [{"source": "Semantic Scholar", "title": p.get("title") or "", "year": p.get("year"),
             "doi": (p.get("externalIds") or {}).get("DOI", ""), "url": p.get("url") or "",
             "abstract": p.get("abstract") or ""}
            for p in data.get("data") or [] if p.get("title")]


_ATOM = "{http://www.w3.org/2005/Atom}"


def _arxiv(query: str, get) -> list[dict]:
    words = query.split()[:5]                  # arXiv ANDs every term: a long query finds nothing
    data = get("https://export.arxiv.org/api/query",
               {"search_query": " AND ".join(f"all:{w}" for w in words), "max_results": PER_INDEX})
    root = ElementTree.fromstring(data.get("_text") or "<feed/>")
    out = []
    for entry in root.findall(f"{_ATOM}entry"):
        title = " ".join((entry.findtext(f"{_ATOM}title") or "").split())
        if title:
            out.append({"source": "arXiv", "title": title, "year": int((entry.findtext(f"{_ATOM}published") or "0")[:4] or 0) or None,
                        "doi": "", "url": entry.findtext(f"{_ATOM}id") or "",
                        "abstract": " ".join((entry.findtext(f"{_ATOM}summary") or "").split())})
    return out


def _crossref(query: str, get) -> list[dict]:
    data = get("https://api.crossref.org/works", {"query": query, "rows": PER_INDEX,
                                                   "select": "DOI,title,abstract,issued"})
    out = []
    for item in (data.get("message") or {}).get("items") or []:
        title = (item.get("title") or [""])[0]
        if title:
            year = ((item.get("issued") or {}).get("date-parts") or [[None]])[0][0]
            out.append({"source": "Crossref", "title": title, "year": year, "doi": item.get("DOI", ""),
                        "url": f"https://doi.org/{item['DOI']}" if item.get("DOI") else "",
                        "abstract": _strip_tags(item.get("abstract", ""))})
    return out


def _europepmc(query: str, get) -> list[dict]:
    data = get("https://www.ebi.ac.uk/europepmc/webservices/rest/search",
               {"query": query, "format": "json", "resultType": "core", "pageSize": PER_INDEX})
    return [{"source": "Europe PMC", "title": r.get("title") or "", "year": r.get("pubYear"), "doi": r.get("doi", ""),
             "url": f"https://doi.org/{r['doi']}" if r.get("doi") else f"https://europepmc.org/article/{r.get('source')}/{r.get('id')}",
             "abstract": _strip_tags(r.get("abstractText", ""))}
            for r in (data.get("resultList") or {}).get("result") or [] if r.get("title")]


_last_arxiv = [0.0]


def _http_get(url: str, params: dict) -> dict:
    headers = {"User-Agent": AGENT}
    s2_key = os.environ.get("SLIDESHIFT_S2_KEY") or os.environ.get("S2_API_KEY")   # the .env names keys SLIDESHIFT_*
    if "semanticscholar" in url and s2_key:
        headers["x-api-key"] = s2_key
    if "arxiv.org" in url:                     # arXiv asks for one request every 3 seconds
        time.sleep(max(0.0, 3.0 - (time.monotonic() - _last_arxiv[0])))
        _last_arxiv[0] = time.monotonic()
    response = httpx.get(url, params=params, timeout=TIMEOUT, headers=headers)
    response.raise_for_status()
    if "json" not in response.headers.get("content-type", ""):
        return {"_text": response.text}
    return response.json()


INDEXES = (("OpenAlex", _openalex), ("Semantic Scholar", _semantic_scholar), ("arXiv", _arxiv),
           ("Crossref", _crossref), ("Europe PMC", _europepmc))
MIN_OVERLAP = 0.4


def overlap(paper: dict, query: str) -> float:
    """The share of the query's words (by stem) that the paper's title and abstract contain."""
    wanted = _stems(query)
    return len(wanted & _stems(paper["title"] + " " + paper["abstract"])) / max(len(wanted), 1)


# ------------------------------------------------------------------------------------------------------------ cache
# One cache on the server for every user: lectures repeat the same facts, so the second lecturer's "batch
# normalization allows higher learning rates" costs no search and no model call. Only public material is kept
# (a query of a claim's words, paper metadata and abstracts, a verdict), never a document or a user.
CACHE_PATH: Path | None = None          # tests point this at a temporary file
FULL_DAYS = 30                          # every index answered
PARTIAL_DAYS = 1                        # some index failed (a 429): try again soon, a fuller answer may come


def _cache() -> sqlite3.Connection:
    from . import config
    path = CACHE_PATH or config.DATA_DIR / "evidence_cache.sqlite"
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=10)
    db.execute("CREATE TABLE IF NOT EXISTS cache (kind TEXT, key TEXT, value TEXT, expires REAL, PRIMARY KEY (kind, key))")
    return db


def cache_get(kind: str, key: str):
    try:
        with closing(_cache()) as db:
            row = db.execute("SELECT value FROM cache WHERE kind = ? AND key = ? AND expires > ?",
                             (kind, key, time.time())).fetchone()
        return json.loads(row[0]) if row else None
    except (sqlite3.Error, ValueError):
        return None                     # a broken cache is a miss, never an error


def cache_put(kind: str, key: str, value, days: float) -> None:
    try:
        with closing(_cache()) as db, db:
            db.execute("INSERT OR REPLACE INTO cache VALUES (?, ?, ?, ?)",
                       (kind, key, json.dumps(value, ensure_ascii=False), time.time() + days * 86400))
    except sqlite3.Error:
        pass


def _key(*parts: str) -> str:
    return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()


def retrieve(query: str, get: Callable[[str, dict], dict] | None = None) -> tuple[list[dict], list[str]]:
    """retrieve_fresh, through the cache. A search where every index failed is never kept."""
    key = _key(_norm(query))
    hit = cache_get("papers", key)
    if hit is not None:
        return hit["papers"], hit["failed"]
    papers, failed = retrieve_fresh(query, get)
    if len(failed) < len(INDEXES):
        cache_put("papers", key, {"papers": papers, "failed": failed}, PARTIAL_DAYS if failed else FULL_DAYS)
    return papers, failed


def retrieve_fresh(query: str, get: Callable[[str, dict], dict] | None = None) -> tuple[list[dict], list[str]]:
    """Candidates from every index that answers, ranked by how much of the claim their abstract covers. A paper
    without an abstract, or about something else (less than 40% of the claim's words), is not kept: the first
    real run judged 2026 clinical papers for a dropout claim. Returns (papers, indexes that failed)."""
    get = get or _http_get
    papers, failed = [], []
    for name, search in INDEXES:
        try:
            found = search(query, get)
        except Exception:             # network, rate limit (429), bad reply: that index is skipped, never a pass
            failed.append(name)
            continue
        titles = {_norm(q["title"]) for q in papers}
        papers += [p for p in found if p["abstract"] and _norm(p["title"]) not in titles]
        if sum(1 for p in papers if overlap(p, query) >= 0.6) >= MAX_REFS:
            break
    ranked = sorted((p for p in papers if overlap(p, query) >= MIN_OVERLAP), key=lambda p: -overlap(p, query))
    return ranked[:MAX_REFS], failed


# ------------------------------------------------------------------------------------------------------------ judge
def _norm(text: str) -> str:
    return " ".join(re.sub(r"[^\w\s]", " ", text.lower()).split())


def quote_found(quote: str, abstract: str) -> bool:
    """The model's quote is really in the abstract (case, spacing and punctuation aside), and is a sentence."""
    q = _norm(quote)
    return len(q.split()) >= 5 and q in _norm(abstract)


def _stems(text: str) -> set[str]:
    return {w[:5] for w in _norm(text).split() if len(w) > 2 and w not in _FILLER}


def about_the_claim(quote: str, statement: str) -> bool:
    """The quote states the claim's content, not only its topic: at least 3 of its words (by stem) are the claim's,
    and they are at least a third of the quote. A spiking network abstract that names batch normalization in
    passing was judged as support for "Batch normalization is a technique used for convolutional networks"."""
    quote_words, shared = _stems(quote), _stems(quote) & _stems(statement)
    return len(shared) >= 3 and len(shared) * 3 >= len(quote_words)


def assess(claim_id: str, papers: list[dict], verdict: ClaimVerdict | None, failed: list[str], statement: str = "") -> dict:
    """The evidence record of one claim. Only quotes found in the abstract count."""
    refs = []
    for n, paper in enumerate(papers, 1):
        pv = next((p for p in (verdict.papers if verdict else []) if p.n == n), None)
        stance = pv.verdict if pv else "unrelated"
        checked = bool(pv and stance != "unrelated" and paper["abstract"] and quote_found(pv.quote, paper["abstract"])
                       and (not statement or about_the_claim(pv.quote, statement)))
        refs.append({k: paper[k] for k in ("source", "title", "year", "doi", "url")} |
                    {"stance": stance if checked else "related", "quote": pv.quote if checked else "",
                     "has_abstract": bool(paper["abstract"]),
                     **({"rejected_quote": pv.quote} if pv and stance != "unrelated" and not checked else {})})
    if any(r["stance"] == "contradicts" for r in refs):
        status, note = "fail", "A published abstract contradicts this claim. The lecturer decides."
    elif any(r["stance"] == "supports" for r in refs):
        status, note = "pass", "A published abstract supports this claim (quote checked by code)."
    elif refs:
        status, note = "warn", "Related papers found, none clearly states this claim."
    else:
        status = "unchecked"
        note = "No paper about this claim was found." + (f" Not answering: {', '.join(failed)}." if failed else "")
    return {"status": status, "note": note, "references": refs, "failed_indexes": failed}


def attach(content: dict, ask, get: Callable[[str, dict], dict] | None = None, limit: int = MAX_CLAIMS) -> dict:
    """Look up the approved facts and relationships of one chapter and add claim["evidence"] to each. Returns a
    summary {checked, pass, fail, warn, unchecked, queries, attempts}. Never raises: a failed call is unchecked."""
    from .llm import LLMError, lifecycle

    approved = content.get("approved") or {}
    # Formulas and worked values ("Z = w1 x1 + b") are checked by code and SymPy, and claims about the document
    # ("The course is taught by ...") are not science: neither is searched.
    chosen = [cid for cid, c in approved.items() if c.get("kind", "fact") in KINDS and not c.get("correction")
              and searchable(c.get("statement", ""))][:limit]
    found, queries = {}, []
    for cid in chosen:
        query = query_for(approved[cid].get("statement", ""))
        if len(query.split()) < 3:
            continue
        queries.append({"claim": cid, "query": query})
        found[cid] = (query, *retrieve(query, get))
    judged: dict[str, ClaimVerdict] = {}
    attempts = []
    to_judge = [{"id": cid, "claim": approved[cid]["statement"],
                 "papers": [{"n": n, "title": p["title"], "abstract": p["abstract"][:1800]}
                            for n, p in enumerate(papers, 1) if p["abstract"]]}
                for cid, (_, papers, _) in found.items()]
    to_judge = [item for item in to_judge if item["papers"]]
    # A verdict is kept per claim wording, papers and judging prompt: a new prompt judges again.
    verdict_keys = {item["id"]: _key(PROMPT_VERSION, _norm(item["claim"]), *(p["title"] for p in item["papers"]))
                    for item in to_judge}
    cache_hits = 0
    for item in list(to_judge):
        hit = cache_get("verdict", verdict_keys[item["id"]])
        if hit is not None:
            judged[item["id"]] = ClaimVerdict(id=item["id"], papers=hit)
            to_judge.remove(item)
            cache_hits += 1
    if to_judge:
        try:
            result = ask(JUDGE, json.dumps({"claims": to_judge}, ensure_ascii=False), {"mode": "video_evidence", "effort": "low"})
            attempts.append({"kind": "video_evidence", "input_tokens": result.input_tokens,
                             "output_tokens": result.output_tokens, "latency": result.latency, **lifecycle(result)})
            root, _ = replies.read_object(result.text)
            fresh = {c.id: c for c in Judgement.model_validate(root).claims if c.id in verdict_keys}
            judged.update(fresh)
            for cid, verdict in fresh.items():
                cache_put("verdict", verdict_keys[cid], [p.model_dump() for p in verdict.papers], FULL_DAYS)
        except (LLMError, ValueError, TypeError) as error:
            attempts.append({"kind": "video_evidence", "error": str(error)[:300]})
    tally = {"checked": 0, "pass": 0, "fail": 0, "warn": 0, "unchecked": 0}
    for cid in chosen:
        if cid not in found:
            approved[cid]["evidence"] = {"status": "unchecked", "note": "Too few content words to search.", "references": []}
        else:
            query, papers, failed = found[cid]
            approved[cid]["evidence"] = {**assess(cid, papers, judged.get(cid), failed, approved[cid]["statement"]),
                                         "query": query}
        tally[approved[cid]["evidence"]["status"]] += 1
        tally["checked"] += 1
    content["evidence"] = {**tally, "queries": queries, "verdicts_from_cache": cache_hits}
    content.setdefault("attempts", []).extend(attempts)
    for cid in chosen:
        if approved[cid]["evidence"]["status"] == "fail":
            content.setdefault("findings", []).append({"kind": "evidence", "claim": cid,
                                                       "detail": f"{cid}: {approved[cid]['evidence']['note']}"})
    return content["evidence"]
