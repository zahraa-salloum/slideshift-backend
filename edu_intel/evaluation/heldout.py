"""Held-out generalization test: run the modular prompts on decks never used to write the prompts or prototypes.

    python -m edu_intel.evaluation.heldout [--mock] [--decks id,id] [--scenes 2]

For each deck: understand -> concepts -> objectives -> storyboard (director plan, checked by code), then for a few
steps: visualize -> narration -> synchronize -> validate -> one improve pass if needed -> quality checks -> render.
Results go to edu_intel/evaluation/heldout/<deck>/ and heldout_results.json. The API key is read from the backend's
.env into the process environment and never printed or written.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent                       # the worktree
BACKEND = Path(os.environ.get("SLIDESHIFT_BACKEND", "D:/Project-Agentic/slideshift-backend"))
sys.path.insert(0, str(ROOT))

from edu_intel.director import plan as director  # noqa: E402
from edu_intel.prompts import library as P  # noqa: E402
from edu_intel.prompts import visual_schema as V  # noqa: E402,F401  (registers the strict visualize schema)
from edu_intel.quality import checks as Q  # noqa: E402
from edu_intel.scene_spec import registry as R  # noqa: E402

# Development decks shaped the prompts and prototypes; held-out decks were never looked at while writing them.
DEVELOPMENT = {"14d71f1bfda3": "Vector Algebra", "d8dd6167bbcc": "Probability", "21a7731ae5a8": "Respiratory System",
               "fe0bb952fa94": "Atoms"}
HELD_OUT = {
    "39d6e94480de": ("BMEN 610 Lecture 3, Origin of Biopotential", range(1, 16)),
    "6c08b47deb80": ("BJT small signal model", range(1, 12)),
    "10ca10ca0001": ("Logarithms quick reference", range(1, 3)),
    "048da2ddf6d1": ("Introduction to Generative AI", range(1, 11)),
    "1b2780f3520e": ("ECG-based classification paper", range(1, 10)),
    "348d62b547ed": ("Diodes and applications (PPTX)", range(1, 13)),
}
MAX_SOURCE_CHARS = 24_000


def load_env() -> None:
    env = BACKEND / ".env"
    if not env.exists():
        return
    for line in env.read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"'))


def source_entries(deck_id: str, numbers: range) -> dict[str, str]:
    deck = json.loads((BACKEND / "data/decks" / deck_id / "deck.json").read_text(encoding="utf-8"))
    out: dict[str, str] = {}
    for slide in deck["slides"]:
        if slide["number"] not in numbers:
            continue
        for el in slide.get("elements", []):
            if el.get("text", "").strip():
                out[el["id"]] = f"[slide {slide['number']}] {el['text'].strip()}"
        for fig in slide.get("figures", []):
            caption = fig.get("vision_caption") or fig.get("vision_name") or ""
            if caption:
                out[fig["id"]] = f"[slide {slide['number']} figure] {caption}"
    text, kept = 0, {}
    for k, v in out.items():
        text += len(v)
        if text > MAX_SOURCE_CHARS:
            break
        kept[k] = v
    return kept


class Asker:
    def __init__(self, mock: bool):
        self.mock = mock
        self.calls: list[dict] = []
        self.raw_dir: Path | None = None
        if not mock:
            from pipeline import config as pconfig, llm  # the worktree's copy of the pipeline
            self.llm = llm
            self.provider = pconfig.get_provider(os.environ.get("SLIDESHIFT_PIPELINE_PROVIDER", "gemini"))
            self.model = os.environ.get("SLIDESHIFT_PIPELINE_MODEL", "")

    def __call__(self, name: str, data: dict, schema_model=None, max_tokens: int = 12000):
        system, model_cls = P.PROMPTS[name]
        schema_model = schema_model if schema_model is not None else model_cls
        if self.mock:
            raise RuntimeError("mock mode has no model; use the unit tests for offline checks")
        from pipeline.video_plan import response_schema
        knobs = {"max_tokens": max_tokens, "temperature": 0.2, "effort": "low"}
        if schema_model is not None:
            knobs.update({"video_response_schema": response_schema(schema_model), "video_schema_name": name})
        started = time.time()
        for attempt in range(3):
            try:
                result = self.llm.call_llm(self.provider, self.model, system, json.dumps(data, ensure_ascii=False), [], knobs)
                break
            except Exception as exc:  # noqa: BLE001 - retried, then recorded
                if attempt == 2:
                    self.calls.append({"prompt": name, "error": str(exc)[:300]})
                    raise
                time.sleep(4 * (attempt + 1))
        if self.raw_dir is not None:
            self.raw_dir.mkdir(parents=True, exist_ok=True)
            (self.raw_dir / f"{len(self.calls):02d}_{name}.txt").write_text(result.text, encoding="utf-8")
        self.calls.append({"prompt": name, "input_tokens": result.input_tokens, "output_tokens": result.output_tokens,
                           "seconds": round(time.time() - started, 1)})
        return decode_reply(name, result.text, schema_model)


def decode_reply(name: str, text: str, schema_model=None) -> dict:
    from pipeline import replies

    root, _ = replies.read_object(text)
    model = schema_model if schema_model is not None else P.PROMPTS[name][1]
    return model.model_validate(root).model_dump() if model is not None else root


def build_plan(title: str, level: str, und: dict, cmap: dict, objs: dict, story: dict, resolve: bool = True) -> director.Plan:
    if resolve:
        director.resolve_references(cmap["concepts"], objs["objectives"], story["steps"], cmap["relations"])
    return director.Plan(
        title=title, subject=und["subject"], level=level,
        claims={c["id"]: c["text"] for c in und["claims"]},
        concepts=[director.Concept(**c) for c in cmap["concepts"]],
        relations=[director.Relation(**r) for r in cmap["relations"] if r["source"] != r["target"]],
        misconceptions=[director.Misconception(**m) for m in cmap["misconceptions"]],
        objectives=[director.Objective(**{k: v for k, v in o.items() if k != "check_question"}) for o in objs["objectives"]],
        steps=[director.Step(**s) for s in story["steps"]],
    )


def unwrap(value, key: str):
    """The object that holds `key`, even when the model nested it (for example {"scene": {...}})."""
    if isinstance(value, dict):
        if key in value:
            return value
        for v in value.values():
            found = unwrap(v, key)
            if found is not None:
                return found
    return None


def assemble(step: dict, und: dict, visual: dict, narration: dict, timeline: dict, title: str, level: str) -> dict:
    claims = [c for c in und["claims"] if c["id"] in set(step["claims"]) | {cl for n in narration["narration"] for cl in n["claims"]}]
    spec = {k: visual[k] for k in ("model", "approximations", "stack") if visual.get(k)}
    spec.update({
        "version": "0.1", "id": f"{step['id']}", "discipline": "other", "level": level,
        "title": visual.get("title") or title, "objective": visual.get("objective") or step["why"],
        "source": {"kind": f"held-out: {title}", "claims": [{"id": c["id"], "text": c["text"]} for c in claims]},
        "elements": visual.get("elements", []),
        "narration": [{"id": n["id"], "text": n["text"], "claims": n["claims"],
                       "levels": {k: n[k] for k in ("beginner", "advanced") if n.get(k)}} for n in narration["narration"]],
        "timeline": [{k: v for k, v in op.items() if v not in ("", None, [])} for op in timeline["timeline"]],
    })
    return spec


def review_revision(original: dict, reply: dict) -> tuple[dict, dict]:
    """Only replace a scene with a renderable repair that retains its source and narration."""
    revised = reply.get("scene")
    if not isinstance(revised, dict):
        return original, {"status": "rejected", "issues": ["The reply contains no scene object."]}
    candidate = deepcopy(revised)
    # The repair adjusts the illustration and timing. Cue text and source provenance are immutable here.
    for field in ("version", "id", "discipline", "level", "title", "objective", "source", "narration"):
        if field in original:
            candidate[field] = deepcopy(original[field])
    if isinstance(candidate.get("elements"), list):
        for element in candidate["elements"]:
            if isinstance(element, dict) and element.get("type") == "container":
                layout = element.get("layout")
                if isinstance(layout, str) and layout in R.LAYOUTS:
                    element["layout"] = {"type": layout}

    errors = [str(issue) for issue in R.validate(candidate) if issue.severity == "error"]
    if not errors:
        errors = [f"{r.name}: {'; '.join(r.reasons)}" for r in Q.score_spec(candidate)
                  if r.name in {"arithmetic", "source_numbers"} and r.status == "fail"]
    if errors:
        return original, {"status": "rejected", "issues": errors}
    return candidate, {"status": "accepted", "changes": reply.get("changes", [])}


def run_deck(ask: Asker, deck_id: str, title: str, numbers: range, scenes: int, out_dir: Path,
             *, replay_steps: dict[str, str] | None = None) -> dict:
    record: dict = {"deck": deck_id, "title": title, "slides": [numbers.start, numbers.stop - 1]}
    entries = source_entries(deck_id, numbers)
    record["entries"] = len(entries)
    und = ask("understand", {"title": title, "entries": entries})
    record["understanding"] = {"sections": len(und["sections"]), "claims": len(und["claims"]),
                               "source_issues": und["source_issues"], "notation": len(und["notation"])}
    approved = {"claims": und["claims"], "notation": und["notation"], "source_issues": und["source_issues"]}
    cmap = ask("concepts", approved)
    objs = ask("objectives", {**approved, "concepts": cmap["concepts"]})
    story = ask("storyboard", {"objectives": objs["objectives"], **cmap, "claims": und["claims"], "level": und["audience"]})
    plan = build_plan(title, und["audience"], und, cmap, objs, story)
    findings = director.check(plan)
    record["plan"] = {"steps": len(plan.steps), "moves": [s.move for s in plan.steps],
                      "representations": [director.choose_representation(s, plan) for s in plan.steps],
                      "errors": [f.__dict__ for f in findings if f.severity == "error"],
                      "warnings": [f.__dict__ for f in findings if f.severity == "warn"]}
    beats = director.to_beats(plan)
    record["beats_compatible"] = all(len(b["scene"]["objective"]) <= 200 and len(b["scene"]["visual_purpose"]) <= 230
                                     and b["scene"]["transition"] in {"cut", "continue", "compare"} for b in beats)
    (out_dir / "plan.json").write_text(json.dumps({"understanding": und, "concepts": cmap, "objectives": objs,
                                                   "storyboard": story, "beats": beats}, ensure_ascii=False, indent=1), encoding="utf-8")
    # Scenes: the first teaching steps with different representation families, so variety is tested.
    chosen, families = [], set()
    for s, beat in zip(plan.steps, beats):
        fam = beat["director"]["representation"]
        if replay_steps is not None:
            if s.id in replay_steps:
                chosen.append((s.model_dump(), replay_steps[s.id]))
            continue
        if s.move in {"hook", "summarize", "check"} or fam in families:
            continue
        chosen.append((s.model_dump(), fam)); families.add(fam)
        if len(chosen) == scenes:
            break
    record["scenes"] = []
    for step, fam in chosen:
        concepts = [c for c in cmap["concepts"] if c["id"] in step["concepts"]]
        claims = [c for c in und["claims"] if c["id"] in step["claims"]]
        ctx = {"step": step, "representation_family": fam, "suggested_primitives": director.FAMILY_PRIMITIVES[fam],
               "concepts": concepts, "claims": claims, "notation": und["notation"], "level": und["audience"]}
        scene: dict = {"step": step["id"], "move": step["move"], "family": fam}
        try:
            raw_visual = ask("visualize", ctx)
            visual = {**V.to_spec(raw_visual), "title": raw_visual["title"], "objective": raw_visual["objective"]}
            narration = ask("narration", {**ctx, "elements": visual.get("elements", [])})
            timeline = ask("synchronize", {"elements": visual.get("elements", []), "narration": narration["narration"]})
            spec = assemble(step, und, visual, narration, timeline, title, und["audience"])
            issues = R.validate(spec)
            scene["first_try"] = R.summary(issues)
            scene["first_issues"] = [str(i) for i in issues if i.severity == "error"][:12]
            if any(i.severity == "error" for i in issues):
                try:
                    fixed = ask("improve", {"scene": spec, "validator_issues": [str(i) for i in issues], "quality_failures": [], "review": []})
                    spec, scene["repair"] = review_revision(spec, fixed)
                except (ValueError, TypeError) as exc:
                    scene["repair"] = {"status": "rejected", "issues": [f"Invalid repair reply: {str(exc)[:160]}"]}
                issues = R.validate(spec)
            scene["final"] = R.summary(issues)
            scene["final_issues"] = [str(i) for i in issues if i.severity == "error"][:12]
            if not scene["final"]["errors"]:
                results = Q.score_spec(spec)
                scene["quality"] = {**Q.overall(results), "results": {r.name: [r.status, round(r.score, 2), r.reasons] for r in results}}
            scene["renderable"] = not scene["final"]["errors"] and all(
                row[0] != "fail" for name, row in (scene.get("quality") or {}).get("results", {}).items()
                if name in {"arithmetic", "source_numbers"})
            (out_dir / f"{step['id']}.json").write_text(json.dumps(spec, ensure_ascii=False, indent=1), encoding="utf-8")
        except Exception as exc:  # noqa: BLE001 - the failure is the result
            scene["error"] = str(exc)[:400]
        record["scenes"].append(scene)
    return record


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mock", action="store_true")
    parser.add_argument("--decks", default="")
    parser.add_argument("--scenes", type=int, default=2)
    args = parser.parse_args()
    load_env()
    ask = Asker(args.mock)
    decks = {k: v for k, v in HELD_OUT.items() if not args.decks or k in args.decks.split(",")}
    results = []
    for deck_id, (title, numbers) in decks.items():
        out_dir = HERE / "heldout" / deck_id
        out_dir.mkdir(parents=True, exist_ok=True)
        start = len(ask.calls)
        ask.raw_dir = out_dir / "raw"
        try:
            rec = run_deck(ask, deck_id, title, numbers, args.scenes, out_dir)
        except Exception as exc:  # noqa: BLE001
            rec = {"deck": deck_id, "title": title, "error": str(exc)[:500]}
        rec["calls"] = ask.calls[start:]
        results.append(rec)
        print(json.dumps({k: rec.get(k) for k in ("title", "error")} | {"plan": (rec.get("plan") or {}).get("moves"),
              "scenes": [(s.get("family"), s.get("first_try"), s.get("final"), (s.get("quality") or {}).get("score"), s.get("error")) for s in rec.get("scenes", [])]},
              ensure_ascii=False), flush=True)
        (HERE / "heldout_results.json").write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
