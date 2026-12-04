"""A feed-forward network drawn from its source claims (VIDEO_QUALITY_PLAN phase 5).

The backpropagation sheet's video showed generic pictures while the narration walked through a 2-2-1 network. Here
the network itself is rebuilt from the approved claims, never from a model's drawing:

* recognize(): layer sizes from the forward formulas (Z_i^(l+1) = sum of Theta_ij^(l) * a_j^(l)), weights and node
  values from the calculations that follow them (a corrected value replaces a printed one), sigmoid units, the
  error, gradients (which node or weight each derivative is about) and weight updates;
* plan(): what one beat shows: the state known before it, then its events (forward, activate, error, backward,
  update) timed by the narration's words when it says the value;
* validate(): five checks before anything is drawn. structure (every node and weight exists), direction (forward
  goes from a layer to the next, gradients go back), order (a node is computed after its inputs, gradients after
  the error, an update after its gradient), labels (every number shown is an approved number) and values (the
  numbers agree when code recomputes them). A scene that fails is not drawn; the beat keeps its other visual.

The drawing is schematic: positions are code's, values are the source's. Nothing here calls a model.
"""
from __future__ import annotations

import math
import re

NETWORK = "feedforward_net"
VERSION = 1
MAX_NODES = 8
# The network's colours in the video (Razan, 3 December 2026: the video is not held to the slide theme): the goal of a
# step, the backward pass, and one colour per product of a sum. Sent with each scene; the colour check allows them.
COLORS = {"goal": "#16a34a", "back": "#2563eb"}
PAIRS = ["#ea580c", "#7c3aed", "#0891b2", "#db2777"]
LEAD = 0.2            # seconds an event appears before the word that names it
PROMPT = ("The screen draws the network from the source: nodes for each layer and the weights between them. Name the "
          "node or weight you are computing, and say each value when it is found, so the drawing can light it up. "
          "Go forward layer by layer, then back from the error to the weight being updated. "
          "Explain every equation step by step and tie each number to the figure: say which weight multiplies which "
          "input, and keep coming back to the network. For each beat, think about what a student needs on screen to "
          "follow the step and add to its \"scene\": \"givens\", the known values this step uses, each as a short "
          "\"name = value\" from the approved claims (for example \"y = 0.03\", \"α = 0.01\", \"sigmoid\"), and "
          "\"goal\", the one node or weight this step finds, written as the source writes it (for example "
          "\"a_1^(2)\" or \"Θ_22^(1)\"). The screen lists the givens and circles the goal in green.")

_SUBS = str.maketrans("₀₁₂₃₄₅₆₇₈₉⁰¹²³⁴⁵⁶⁷⁸⁹⁽⁾−", "01234567890123456789()-")
_Q = r"(?<![A-Za-z])([ΘθaAzZ])(\d{1,2})\((\d)\)"
_NUMBER = r"-?\d*\.?\d+"


def normal(text: str) -> str:
    """One notation: 'θ₂₂⁽¹⁾', 'Θ_22^(1)' and 'Θ_{22}^{(1)}' all become 'Θ22(1)'; the minus sign is '-'."""
    from .replies import unescape_literal
    t = unescape_literal(text)
    # Symbols spelled out as words (run 8c86f68bca6f wrote 'Theta_22^(1)', 'partial J / partial a_1^(3)', 'alpha').
    for word, symbol in _SPELLED:
        t = re.sub(word, symbol, t)
    t = t.translate(_SUBS).replace("_", "").replace("{", "").replace("}", "")
    t = t.replace("^(", "(").replace("θ", "Θ")
    return re.sub(r"\^(\d)", r"(\1)", t)


_SPELLED = [(r"\b[Tt]heta(?=[_\s]?\{?\d)", "Θ"), (r"\bpartial\b", "∂"), (r"\balpha\b", "α"), (r"\bsigma\b", "σ")]


def _quantities(text: str) -> list[tuple[str, int, int]]:
    """(kind, index, layer) for each Theta, a and z in the text: kind is 'w', 'a' or 'z'."""
    kinds = {"Θ": "w", "a": "a", "A": "a", "z": "z", "Z": "z"}
    return [(kinds[s], int(i), int(layer)) for s, i, layer in re.findall(_Q, normal(text))]


def node(layer: int, index: int) -> str:
    return f"L{layer}N{index}"


def edge(layer: int, source: int, target: int) -> str:
    """The weight from node `source` of layer `layer` to node `target` of layer `layer + 1`."""
    return f"L{layer}:{source}-{target}"


def _num(text: str) -> float | None:
    try:
        return float(text.replace("−", "-"))
    except ValueError:
        return None


def _result(statement: str) -> str:
    # "... = 0.48." ends a sentence: the full stop is not part of the number (run 8c86f68bca6f had no weights).
    return normal(statement).rsplit("=", 1)[-1].strip().rstrip(".;,") if "=" in statement else ""


# ------------------------------------------------------------------------------------------------------- recognize
EARLIER = "earlier:"


def recognize(review: dict, earlier: dict | None = None) -> dict:
    """The network the approved claims describe, or {} when they do not describe one. `earlier`: the approved claims
    of the earlier parts of a chapter split in parts. The backprop exercise was split in 3 parts and parts 2 and 3,
    the backward pass, had no forward formula: no network, and their maths was shown as cards of raw notation
    (run cf28a551126c, 1 to 3 of 5). Their ids are prefixed, so a beat of this part never cites them."""
    approved = {**{EARLIER + cid: claim for cid, claim in (earlier or {}).items()}, **(review.get("approved") or {})}
    order = list(approved)
    items = _expand(approved)
    forward = {}                   # (layer, i) -> {"claim", "terms": [(j, source layer)]}
    for cid, claim in items:
        text = normal(claim.get("statement", ""))
        lhs, _, rhs = text.partition("=")
        left = _quantities(lhs)
        if claim.get("kind") != "relationship" or len(left) != 1 or left[0][0] != "z" or "∂" in text:
            continue
        _, i, layer = left[0]
        terms = re.findall(r"Θ(\d)(\d)\((\d)\)\s*\*\s*a(\d)\((\d)\)", rhs)
        if terms and all(int(t[0]) == i and int(t[1]) == int(t[3]) and int(t[2]) == int(t[4]) == layer - 1 for t in terms):
            forward[(layer, i)] = {"claim": cid, "terms": [int(t[1]) for t in terms]}
    if len(forward) < 2:
        return {}
    layers = max(layer for layer, _ in forward)
    sizes = [0] * (layers + 1)
    for (layer, i), item in forward.items():
        sizes[layer] = max(sizes[layer], i)
        sizes[layer - 1] = max(sizes[layer - 1], *item["terms"])
    sizes = sizes[1:]
    if layers < 2 or not all(1 <= s <= MAX_NODES for s in sizes):
        return {}
    for layer in range(2, layers + 1):     # every computed node has its formula, or the drawing would guess
        if any((layer, i) not in forward for i in range(1, sizes[layer - 1] + 1)):
            return {}
    # A later layer whose formula was not approved (run d107ecb8c28a held back Z_1^(3)) is sized by the nodes the
    # claims name (a_1^(3), z_1^(3)); its weights are drawn without values, and the drawing says so.
    named: dict[int, int] = {}
    for _, claim in items:
        for kind, index, layer in _quantities(claim.get("statement", "")):
            if kind in "az" and layer > layers:
                named[layer] = max(named.get(layer, 0), index)
    added = []
    for layer in range(layers + 1, layers + 3):
        if layer not in named or not 1 <= named[layer] <= MAX_NODES:
            break
        sizes.append(named[layer])
        added.append(layer)
    layers = len(sizes)

    net = {"system": NETWORK, "version": VERSION, "sizes": sizes, "weights": {}, "values": {}, "printed": {},
           "bias": {}, "activation": {}, "events": {}, "order": order,
           "findings": [{"kind": "structure", "detail": f"Layer {layer} has no approved formula; its {sizes[layer - 1]} "
                                                       "node(s) are the ones the claims name."} for layer in added],
           "source_refs": sorted({ref for c in approved.values() for ref in c.get("sources") or []}),
           "numbers": sorted({n for c in approved.values() for n in _numbers(c)})}

    def exists(kind, index, layer, target=None):
        if kind == "w":
            source, dest = index % 10, index // 10
            return 1 <= layer < layers and 1 <= source <= sizes[layer - 1] and 1 <= dest <= sizes[layer]
        return 1 <= layer <= layers and 1 <= index <= sizes[layer - 1]

    def element(kind, index, layer):
        if kind == "w":
            return {"edge": edge(layer, index % 10, index // 10)}
        return {"node": node(layer, index)}

    def value_of(claim):
        correct = (claim.get("correction") or {}).get("correct")
        return (_num(correct), _result(claim["statement"])) if correct else (_num(_result(claim["statement"])), "")

    pending = None                 # the relationship a following calculation computes
    last_edge = ""                 # the weight the latest gradient reached
    for cid, claim in items:
        text = normal(claim.get("statement", ""))
        lhs, _, rhs = text.partition("=")
        left = _quantities(lhs)
        kind = claim.get("kind")
        if kind == "calculation" and "∂" in lhs and len(text.split("=")) == 2:
            kind = "relationship"          # "(∂a1(3))/(∂z1(3)) = 0.116775", a derivative given by its value (run cf28a551126c)
        if kind == "calculation" and (not pending or pending[0] == "gradient") and re.search(r"\bupdat", text, re.I):
            pending = ("update", "", "")   # "Compute the updated parameter value 0.3 - 0.01(0.049241) = 0.30049"
        if kind == "relationship" and "∂" in text:
            pairs = re.findall(r"∂\s*\(?\s*([A-Za-zΘ]+\d{0,2}(?:\(\d\))?)\s*\)?\s*/\s*\(?\s*∂\s*" + _Q, text)
            path = []
            for top, sym, idx, layer in pairs[:1]:          # the derivative this claim states (its left side)
                k = {"Θ": "w"}.get(sym, sym.lower())
                idx, layer = int(idx), int(layer)
                head = _quantities(top)
                start = (element(*head[0]) if head and exists(*head[0]) else
                         {"node": node(layers, 1)} if top.strip().upper().startswith("J") else None)
                alias = net.get("aliases", {}).get(f"{idx}({layer})") if k == "w" else None
                if start:
                    path.append(start)
                if alias:
                    path.append({"edge": alias})
                    continue
                if k == "a" and head and head[0][0] == "z" and head[0][2] == layer + 1 and exists("a", idx, layer):
                    path.append({"edge": edge(layer, idx, head[0][1])})     # dz_i(l+1)/da_j(l) runs along a weight
                if k == "w" and not exists("w", idx, layer):
                    # "∂z1(3)/∂Θ21(2) = a2(2)": Θ21(2) would enter node 2 of a one node layer. The derivative's
                    # result names the weight it is about: from a2(2) to the output.
                    tail = _quantities(text.rsplit("=", 1)[-1])
                    head = _quantities(top)
                    if tail and tail[0][0] == "a" and head and head[0][0] == "z":
                        found = edge(tail[0][2], tail[0][1], head[0][1])
                        net["findings"].append({"claim": cid, "kind": "notation", "detail":
                                                f"Θ{idx}({layer}) names a weight into node {idx // 10} of layer "
                                                f"{layer + 1}, which has {sizes[layer]} node(s); its derivative "
                                                f"shows it is the weight {found}."})
                        net.setdefault("aliases", {})[f"{idx}({layer})"] = found
                        path.append({"edge": found})
                    continue
                if exists(k, idx, layer):
                    path.append(element(k, idx, layer))
            path = [p for n, p in enumerate(path) if p not in path[:n]]
            if path:
                net["events"][cid] = {"action": "backward", "path": path, "name": _pretty(claim["statement"].split("=")[0])}
                given = text.split("=")
                if len(given) == 2 and re.fullmatch(r"\s*" + _NUMBER + r"\s*", given[1]):
                    net["events"][cid]["value"] = float(given[1])    # '(∂a1(3))/(∂z1(3)) = 0.116775'
                last_edge = next((p["edge"] for p in reversed(path) if "edge" in p), last_edge)
            target = next((q for q in _quantities(lhs) if q[0] == "w"), None)
            pending = ("gradient", target, cid if path else "")
            continue
        if kind == "relationship" and len(left) == 1 and left[0][0] == "w" and re.search(r"α|alpha|-", rhs) \
                and (_quantities(rhs) and _quantities(rhs)[0][0] == "w" or re.match(r"\s*" + _NUMBER + r"\s*-", rhs)):
            _, idx, layer = left[0]
            target = net.get("aliases", {}).get(f"{idx}({layer})") or (edge(layer, idx % 10, idx // 10) if exists("w", idx, layer) else "")
            if not target and last_edge:
                # "Θ13(2) = 0.3 - 0.01 * 0.049241": no such weight in a 2-2-1 network. The gradient just worked out
                # names the weight being updated.
                target = last_edge
                net["findings"].append({"claim": cid, "kind": "notation", "detail":
                                        f"Θ{idx}({layer}) is not a weight of the {'-'.join(map(str, sizes))} network; "
                                        f"the update follows the gradient of weight {last_edge}."})
            pending = ("update", target, f"{idx}({layer})")
            continue
        if kind == "relationship" and len(left) == 1 and re.fullmatch(r"\s*" + _NUMBER + r"\s*", rhs or "x"):
            k, idx, layer = left[0]                        # "Θ12(2) = 0.3", "a2(1) = 0.3"
            if exists(k, idx, layer):
                key = next(iter(element(k, idx, layer).values()))
                if k == "a" and layer > 1:
                    key += "a"                             # a hidden node's activation, not its z
                net["weights" if k == "w" else "values"].setdefault(key, float(rhs))
            continue
        if kind == "relationship" and len(left) == 1 and left[0][0] == "z" and (left[0][2], left[0][1]) in forward:
            _, i, layer = left[0]
            net["events"][cid] = {"action": "forward", "node": node(layer, i),
                                  "edges": [edge(layer - 1, j, i) for j in forward[(layer, i)]["terms"]]}
            pending = ("forward", (layer, i), cid)
            continue
        if kind == "relationship" and len(left) == 1 and left[0][0] == "a" and re.search(r"σ|sigmoid|1\s*\+\s*e", rhs):
            _, i, layer = left[0]
            if exists("a", i, layer):
                net["activation"][node(layer, i)] = "sigmoid"
                net["events"][cid] = {"action": "activate", "node": node(layer, i)}
                pending = ("activate", (layer, i), cid)
            continue
        # "Error = ...", also after a verb: "Compute network error Error = ..." (run 8c86f68bca6f).
        if kind == "relationship" and (re.match(r"\s*(error|j|cost|loss)\b", lhs, re.I)
                                       or re.search(r"\b(error|cost|loss)\s*$", lhs.strip(), re.I)):
            net["events"][cid] = {"action": "error", "node": node(layers, 1)}
            pending = ("error", None, cid)
            continue
        if kind != "calculation" or not pending:
            continue
        value, printed = value_of(claim)
        if value is None:
            continue
        what = pending[0]
        if what == "forward":
            (layer, i), rel = pending[1], pending[2]
            expr = _worked(claim["statement"])
            products = re.findall(_PRODUCT, expr)
            terms = forward[(layer, i)]["terms"]
            if len(products) == len(terms):
                for j, (w, a) in zip(terms, products):
                    net["weights"].setdefault(edge(layer - 1, j, i), float(w))
                    source = node(layer - 1, j) + ("a" if layer - 1 > 1 else "")
                    known = net["values"].setdefault(source, float(a))
                    if abs(known - float(a)) > 1e-3:
                        # The products were matched to the nodes by position; the factors must be those nodes' values.
                        net["mismatch"] = f"{cid}: factor {a} is not the value {known} of {source}"
                rest = re.sub(r"\(\s*" + _NUMBER + r"\s*\*\s*" + _NUMBER + r"\s*\)", " ", expr)
                net["bias"][node(layer, i)] = sum(float(x.replace(" ", "")) for x in re.findall(r"[-+]?\s*\d*\.?\d+", rest))
            net["values"][node(layer, i)] = value
            net["events"][cid] = {**net["events"][rel], "value": value}
        elif what == "activate":
            (layer, i), rel = pending[1], pending[2]
            net["values"][f"{node(layer, i)}a"] = value
            net["events"][cid] = {**net["events"][rel], "value": value}
        elif what == "error":
            net["values"]["error"] = value
            net["events"][cid] = {**net["events"][pending[2]], "value": value}
        elif what in ("update", "gradient"):
            m = re.match(r"\s*(" + _NUMBER + r")\s*-", _worked(claim["statement"])) or (
                re.search(r"(?<![\w.])(" + _NUMBER + r")\s*-\s*\(?\s*" + _NUMBER + r"\s*[*(]", _worked(claim["statement"]))
                if what == "update" else None)
            target = pending[1] if what == "update" else (
                net.get("aliases", {}).get(f"{pending[1][1]}({pending[1][2]})") if pending[1] else "")
            if what == "gradient" and pending[1] and not target and exists("w", pending[1][1], pending[1][2]):
                target = edge(pending[1][2], pending[1][1] % 10, pending[1][1] // 10)
            if m and not target and last_edge and pending[1]:
                # "Θ13(2) = Θ13(2) - α ∂J/∂Θ13(2) = 0.3 - ...": no such weight; the gradient worked out before names it.
                target = last_edge
                net["findings"].append({"claim": cid, "kind": "notation", "detail":
                                        f"Θ{pending[1][1]}({pending[1][2]}) is not a weight of the "
                                        f"{'-'.join(map(str, sizes))} network; the update follows the gradient of "
                                        f"weight {last_edge}."})
            if m:
                # An update starts from its weight's value. Run e0ede4d084e0 withheld the gradient that names the
                # weight, and 'Θ13(2) = 0.3 - ...' was put on L1:2-2, a weight of 0.2. The weight whose value is the
                # starting value is the one updated; when none or several match, nothing is drawn.
                old = float(m.group(1))
                if target and target in net["weights"] and abs(net["weights"][target] - old) > 1e-9:
                    target = ""
                if not target:
                    same = [e for e, w in net["weights"].items() if abs(w - old) <= 1e-9]
                    target = same[0] if len(same) == 1 else ""
                    if target:
                        net["findings"].append({"claim": cid, "kind": "notation", "detail":
                                                f"The update starts from {old:g}, the value of weight {target}, so it "
                                                "is drawn on that weight."})
            if m and target:
                net["events"][cid] = {"action": "update", "edge": target, "old": float(m.group(1)), "value": value}
                # The name the sheet gives this weight, when it is not the name its forward formula gives it
                # (the sheet's 'Θ21(2)' is Θ12(2) of 'Z1(3) = Θ11(2) a1(2) + Θ12(2) a2(2)'): the drawing says both.
                name = pending[2] if what == "update" and len(pending) > 2 else (
                    f"{pending[1][1]}({pending[1][2]})" if what == "gradient" and pending[1] else "")
                m2 = re.match(r"(\d)(\d)\((\d)\)$", name)
                if m2 and edge(int(m2.group(3)), int(m2.group(2)), int(m2.group(1))) != target:
                    net.setdefault("sheet_names", {})[target] = "Θ" + name
                net["updates"] = {**net.get("updates", {}), target: value}
            elif what == "gradient" and len(pending) > 2 and pending[2] in net["events"] and (
                    "∂" in lhs or not _quantities(lhs)):
                # A worked step of the chain rule ('0.865 - 0.03 = 0.835') is shown on its gradient's path with
                # its value, never as a lone number in a box (backprop exercise, Razan, 3 December 2026).
                net["events"][cid] = {**net["events"][pending[2]], "value": value,
                                      "name": _pretty(lhs) if "∂" in lhs else ""}
        if printed and printed != _result(claim["statement"]) or claim.get("correction"):
            net["printed"][cid] = (claim.get("correction") or {}).get("printed", printed)
        pending = None if what in ("forward", "activate", "error", "update") else pending
    for (layer, i), item in forward.items():
        net["events"].setdefault(item["claim"], {"action": "forward", "node": node(layer, i),
                                                 "edges": [edge(layer - 1, j, i) for j in item["terms"]]})
    if net.get("mismatch"):
        return {}                  # the worked numbers do not fit one network: nothing is drawn
    return net


_SUBSCRIPT = str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉")
_SUPERSCRIPT = str.maketrans("0123456789()", "⁰¹²³⁴⁵⁶⁷⁸⁹⁽⁾")


def _pretty(text: str) -> str:
    """A derivative as printed: '(∂J / ∂a_1^(3))' -> '∂J/∂a₁⁽³⁾', '(∂ Z₂⁽²⁾)/(∂ θ₂₂⁽¹⁾)' -> '∂Z₂⁽²⁾/∂θ₂₂⁽¹⁾'."""
    text = str(text)
    if "∂" not in text or "/" not in text:
        return ""
    text = text[max(0, text.index("∂") - 1):]                     # the derivative, not the sentence before it
    text = re.sub(r"\s+", "", text).replace("(∂", "∂").replace("))", ")")
    # The normal form 'a1(3)' of a_1^(3): its index and layer as printed.
    text = re.sub(r"([A-Za-zΘθ])(\d{1,2})\((\d)\)", lambda m: m.group(1) + m.group(2).translate(_SUBSCRIPT)
                  + f"({m.group(3)})".translate(_SUPERSCRIPT), text)
    # Indices first, then stray brackets: '∂J/∂θ₂₂^(1' was shown when the bracket went first (run b81899c6e165).
    text = re.sub(r"_\{?(\d+)\}?", lambda m: m.group(1).translate(_SUBSCRIPT), text)
    text = re.sub(r"\^\{?\((\d+)\)?\}?", lambda m: f"({m.group(1)})".translate(_SUPERSCRIPT), text)
    text = re.sub(r"\)/", "/", text).rstrip(")") if text.count("(") < text.count(")") else text
    return text.replace("Theta", "Θ")[:40]


_PRODUCT = r"\(\s*(" + _NUMBER + r")\s*\*\s*(" + _NUMBER + r")\s*\)"


def _worked(statement: str) -> str:
    """The worked expression of a calculation: '0.2 - (0.01 * 0.00219)' of 'Θ22(1) = 0.2 - (0.01 * 0.00219) = 0.199978'."""
    parts = normal(statement).split("=")
    return parts[-2] if len(parts) >= 2 else parts[0]


_WORDED = re.compile(r"^.*?\b(?:for|of)\s+([A-Za-zΘθ][^\s=]*)\s+(?:is|equals)\s+(.+=.+)$", re.S)
_LEADING = re.compile(r"^(?:[A-Za-z]+\s+)+?(?:is|as|gives)\s+(?=[A-Za-zΘθ][^\s=]*\s*=)")
# 'Evaluating the activation derivative yields (0.505) * (1 - 0.505) = 0.25' -> '(0.505) * (1 - 0.505) = 0.25'
_LEADING_NUMBERS = re.compile(r"^[A-Za-z0-9 ,]+?\b(?:yields|as|is|gives)\s+(?=[-−(]?\s*\d)")
# A derivative in a sentence (run 6ec93f3ddbcf): its own symbol and what it equals.
_DERIVATIVE = re.compile(r"^.*?(\(?∂[^=/]*?/\s*\(?∂\s*\S+?\)?)\s*(?:is equal to|is evaluated as|equals|is|=)\s*(.+)$")


def _unworded(statement: str) -> str:
    """A step written as a sentence, as its equation: 'The numeric calculation for Z_1^(2) is (0.5 * 0.1) + ...
    = 0.48' -> 'Z_1^(2) = (0.5 * 0.1) + ... = 0.48', 'The numeric evaluation is a_2^(2) = 0.505' -> 'a_2^(2) = 0.505'.
    Run 7aec2cdef4b6 worded every forward step so, withheld the formulas, and no part had its network."""
    text = " ".join(str(statement).split()).rstrip(".")
    if re.search(r"\bupdat", text, re.I):
        return text                     # the word marks the update step (recognize), the numbers are found in it
    if m := _DERIVATIVE.match(text):    # '... is evaluated as (∂J / ∂a_1^(3)) = ...', '(∂a)/(∂z) is equal to 0.1'
        return f"{m.group(1)} = {m.group(2)}"
    if m := _WORDED.match(text):
        return f"{m.group(1)} = {m.group(2)}"
    if m := re.match(r"^.*?\b(error|cost|loss)\b.*?\b(?:is|equals)\s+(.+=.+)$", text, re.I):
        return f"Error = {m.group(2)}"  # 'The computed error calculation is (1/2) * ... = 0.4175' (run 86f40f558427)
    text = _LEADING.sub("", text)
    return _LEADING_NUMBERS.sub("", text) if "=" in text else text


def _expand(approved: dict) -> list[tuple[str, dict]]:
    """Each claim, and before a worked calculation ('Z1(2) = (0.5 * 0.1) + (0.1 * 0.3) + 0.4 = 0.48') the relationship
    it works out. Some plans state only the calculations; the products then stand for the weights in order, which
    recognize() accepts only when every factor is the value of its node."""
    items = []
    for cid, claim in approved.items():
        claim = {**claim, "statement": _unworded(claim.get("statement", ""))}
        parts = normal(claim.get("statement", "")).split("=")
        # A worked step ends in its number, whatever its label: run 32984bad8051 called "Z_1^(2) = ... = (0.5 * 0.1)
        # + (0.1 * 0.3) + 0.4 = 0.48" a relationship, and the network had no weights.
        worked = len(parts) >= 3 and re.fullmatch(r"\s*" + _NUMBER + r"\s*[.;,]?\s*", parts[-1]) is not None
        if worked and claim.get("kind") != "calculation":
            claim = {**claim, "kind": "calculation"}
        if claim.get("kind") == "calculation" and len(parts) >= 3:
            lhs, middle = parts[0], parts[1]
            left = _quantities(lhs)
            if len(left) == 1 and left[0][0] == "z" and "∂" not in lhs and not _quantities(middle):
                _, i, layer = left[0]
                count = len(re.findall(_PRODUCT, middle))
                if count:
                    middle = " + ".join(f"Θ{i}{j}({layer - 1}) * a{j}({layer - 1})" for j in range(1, count + 1)) + " + b"
            items.append((cid, {**claim, "kind": "relationship", "statement": f"{lhs}={middle}"}))
        items.append((cid, claim))
    return items


def _numbers(claim: dict) -> list[float]:
    found = [float(x) for x in re.findall(r"(?<![\w.])" + _NUMBER, normal(claim.get("statement", "")))]
    correction = claim.get("correction") or {}
    return found + [n for n in (_num(str(correction.get("correct", ""))),) if n is not None]


# ------------------------------------------------------------------------------------------------------------ plan
def plan(net: dict, beat: dict, clip: dict, review: dict, cue) -> dict:
    """The scene of one beat: the state known before it and its own events, or {} when it is not about the network."""
    ids = [cid for cid in (beat.get("scene") or {}).get("claim_ids") or [] if cid in net["order"]]
    if not ids:
        return {}
    first = min(net["order"].index(cid) for cid in ids)
    before = net["order"][:first]
    events = []
    for cid in sorted(ids, key=net["order"].index):
        event = net["events"].get(cid)
        if not event:
            continue
        value = event.get("value")
        printed = net["printed"].get(cid)
        pattern = re.escape(_short(value)) if value is not None else None
        at = cue(pattern, clip) if pattern else None
        if at is None and value is not None:
            # No exact word timing (an estimated voice): the subtitle that says the value places it, a moment
            # early, so nothing is spoken before it appears (phase 6 gate).
            from .sync_check import spoken_at
            said = spoken_at([(c["at"], c["text"], c["end"]) for c in clip.get("cues") or []], value)
            at = max(0.0, round(said - LEAD, 3)) if said is not None else None
        events.append({**event, "claim": cid, "printed": printed, "at": at})
    structure = any(re.search(r"\b(network|configuration|layer|neuron)\b", review["approved"][cid].get("statement", ""), re.I)
                    for cid in ids)
    chosen = beat.get("scene") or {}
    goal, goal_label = goal_of(net, chosen.get("goal"))
    if not goal and events:                     # the model named none: the step's own node or weight
        last = events[-1]
        goal = last.get("node") or last.get("edge") or ""
        goal_label = pretty_element(goal)
    givens = givens_of(net, review, chosen.get("givens"))
    if not events and not structure and not chosen.get("goal"):
        return {}
    known = _known(net, before)
    equation, symbolic = "", ""
    for cid in sorted(ids, key=net["order"].index):          # the beat's last worked step, corrected when wrong
        claim = review["approved"][cid]
        if claim.get("kind") == "calculation":
            fix = claim.get("correction") or {}
            worked = f"{fix['expression']} = {fix['correct']}" if fix.get("expression") else \
                f"{_worked(claim['statement']).strip()} = {_result(claim['statement'])}"
            # A power of e stays a power: "1 + e(-0.48)" was printed as e times -0.48 (run ea36e814d2e9).
            worked = re.sub(r"\be\s*\(", "e^(", worked)
            if not re.search(r"[A-Za-zΘθσ∂]", worked.replace("e^", "")):
                equation = worked
        elif claim.get("kind") == "relationship" and "=" in claim.get("statement", ""):
            # The formula of a step with no worked numbers (∂J/∂a₁⁽³⁾ = a₁⁽³⁾ − y): board_math typesets the layer
            # indices and derivatives since 3 December 2026. Before, these beats showed no equation at all.
            symbolic = claim["statement"]
    equation = equation or symbolic
    return {"version": VERSION, "system": NETWORK, "sizes": net["sizes"], "step": events[0]["action"] if events else "structure",
            "equation": equation, "goal": goal, "goal_label": goal_label, "givens": givens,
            "bias": dict(net.get("bias") or {}), "colors": {**COLORS, "pairs": list(PAIRS)},
            "weights": {e: v for e, v in net["weights"].items() if e in known["weights"]},
            "values": {n: v for n, v in net["values"].items() if n in known["values"]},
            "updated": {e: v for e, v in known["updated"].items()},
            "sheet_names": dict(net.get("sheet_names") or {}),
            "events": events, "source_refs": net["source_refs"],
            "timing": "static state" if not events else
            ("word timings" if all(e["at"] is not None for e in events) else "estimated staging")}


_SUB_DIGITS = "₀₁₂₃₄₅₆₇₈₉"
_SUP_DIGITS = "⁰¹²³⁴⁵⁶⁷⁸⁹"
MAX_GIVENS = 5


def _sub(n: int | str) -> str:
    return "".join(_SUB_DIGITS[int(d)] for d in str(n))


def _sup(n: int | str) -> str:
    return "⁽" + "".join(_SUP_DIGITS[int(d)] for d in str(n)) + "⁾"


def pretty_element(element: str) -> str:
    """L2N1 -> a₁⁽²⁾, L1:2-2 -> Θ₂₂⁽¹⁾ (into node 2 from node 2), as the sheet writes them."""
    if m := re.fullmatch(r"L(\d+)N(\d+)", element or ""):
        return "a" + _sub(m.group(2)) + _sup(m.group(1))
    if m := re.fullmatch(r"L(\d+):(\d+)-(\d+)", element or ""):
        return "Θ" + _sub(m.group(3)) + _sub(m.group(2)) + _sup(m.group(1))
    return ""


def goal_of(net: dict, text) -> tuple[str, str]:
    """The node or weight the model says a step finds ("Θ_22^(1)", "a_1^(2)"), when the network has it."""
    found = _quantities(normal(str(text or "")))
    if len(found) != 1:
        return "", ""
    kind, index, layer = found[0]
    elements = _elements(net)
    if kind == "w":
        element = (net.get("aliases") or {}).get(f"{index}({layer})") or edge(layer, index % 10, index // 10)
        if element not in elements:
            # The sheet's own name for a weight it numbers the other way round (its Θ21(2) is the line from a₂⁽²⁾
            # to the output): the only other line those two indices can name.
            element = edge(layer, index // 10, index % 10)
        label = "Θ" + _sub(index) + _sup(layer)            # as the sheet writes it
    elif kind in "az":
        element = node(layer, index)
        label = kind + _sub(index) + _sup(layer)
    else:
        return "", ""
    return (element, label) if element in elements else ("", "")


def givens_of(net: dict, review: dict, items) -> list[str]:
    """The known values a step starts from, as the model chose them ("y = 0.03", "α = 0.01"). Each is kept only when
    it is short, plain (no ^, _ or backslash) and every number in it is an approved number."""
    approved = {n for claim in (review.get("approved") or {}).values() for n in _numbers(claim)} | set(net["numbers"])
    kept = []
    for item in items if isinstance(items, list) else []:
        text = " ".join(str(item).split())
        if not (3 <= len(text) <= 30) or re.search(r"[\^_\\{}<>]", text):
            continue
        numbers = [float(n) for n in re.findall(_NUMBER, text.replace("−", "-"))]
        words = re.sub(_NUMBER, "", text)
        if not numbers and not re.search(r"sigmoid|σ", words, re.I):
            continue
        if numbers and not re.search(r"[A-Za-zα-ωΑ-Ω∂]", words):
            continue                    # a bare "0.835": a given is shown with its name (run b81899c6e165)
        if all(any(math.isclose(n, a, rel_tol=1e-9, abs_tol=1e-12) for a in approved) or n in (0, 1, 2) for n in numbers):
            kept.append(text)
    return list(dict.fromkeys(kept))[:MAX_GIVENS]


def _short(value: float) -> str:
    return f"{value:.6f}".rstrip("0").rstrip(".")


def _known(net: dict, claims: list[str]) -> dict:
    """Weights and values a viewer has seen once the given claims were taught (inputs and weights are given)."""
    values, updated = set(), {}
    for cid in claims:
        event = net["events"].get(cid) or {}
        if event.get("value") is None:
            continue
        if event["action"] == "forward":
            values.add(event["node"])
        elif event["action"] == "activate":
            values.add(event["node"] + "a")
        elif event["action"] == "error":
            values.add("error")
        elif event["action"] == "update":
            updated[event["edge"]] = event["value"]
    inputs = {node(1, i) for i in range(1, net["sizes"][0] + 1)}
    return {"weights": set(net["weights"]), "values": values | inputs, "updated": updated}


# -------------------------------------------------------------------------------------------------------- validate
def _layer(element: str) -> float:
    """Node L2N1 is at layer 2; weight L1:2-1 sits between layers 1 and 2 (1.5)."""
    m = re.match(r"L(\d+)(N|:)", element)
    return int(m.group(1)) + (0.5 if m.group(2) == ":" else 0)


def _elements(net: dict) -> set[str]:
    sizes = net["sizes"]
    nodes = {node(l + 1, i) for l, s in enumerate(sizes) for i in range(1, s + 1)}
    edges = {edge(l + 1, j, i) for l in range(len(sizes) - 1) for j in range(1, sizes[l] + 1) for i in range(1, sizes[l + 1] + 1)}
    return nodes | edges


def validate(net: dict, scenes: list[dict]) -> list[list[str]]:
    """Problems per scene, in chapter order. A scene with problems is not drawn."""
    real = _elements(net)
    allowed = net["numbers"]
    seen = set(node(1, i) for i in range(1, net["sizes"][0] + 1))       # given inputs
    error_seen, gradients = False, set()
    # Where each node (and the error) is first computed on screen. Showing it before that scene is out of order. A
    # node no scene computes was skipped by the script (run 5aac0ee26077 never taught hidden node 2): the source's
    # value is then a given, and refusing every later scene left the video with plain text.
    first: dict[str, int] = {}
    for k, scene in enumerate(scenes):
        for event in scene.get("events") or []:
            if event["action"] in ("forward", "activate"):
                first.setdefault(event["node"], k)
            elif event["action"] == "error":
                first.setdefault("error", k)
    out = []
    for k, scene in enumerate(scenes):
        problems = []

        def later(item: str) -> bool:
            return first.get(item, -1) > k
        for key in scene.get("values", {}):
            base = "error" if key == "error" else key[:-1] if key.endswith("a") else key
            if base == "error" and not error_seen or base != "error" and base not in seen:
                if later(base):
                    problems.append(f"order: {key} is shown before it is computed")
                elif base == "error":
                    error_seen = True
                else:
                    seen.add(base)                         # given by the source: no scene computes it
        for event in scene.get("events") or []:
            touched = ([event["node"]] if event.get("node") else []) + (event.get("edges") or []) + \
                      ([event["edge"]] if event.get("edge") else []) + \
                      [next(iter(p.values())) for p in event.get("path") or []]
            # 1 structure
            for item in touched:
                if item not in real:
                    problems.append(f"structure: {item} is not in the {'-'.join(map(str, net['sizes']))} network")
            action = event["action"]
            # 2 direction
            if action == "forward":
                for e in event.get("edges") or []:
                    m = re.match(r"L(\d+):(\d+)-(\d+)", e)
                    if not m or node(int(m.group(1)) + 1, int(m.group(3))) != event["node"]:
                        problems.append(f"direction: weight {e} does not lead into {event['node']}")
            if action == "backward":
                layers = [_layer(next(iter(p.values()))) for p in event.get("path") or []]
                if any(b > a for a, b in zip(layers, layers[1:])):
                    problems.append("direction: a gradient moves forward, from an earlier layer to a later one")
            # 3 order
            if action in ("forward", "activate"):
                layer = _layer(event["node"])
                inputs = [node(int(layer) - 1, j) for j in range(1, net["sizes"][int(layer) - 2] + 1)]
                missing = [i for i in inputs if i not in seen]
                if action == "forward" and any(later(i) for i in missing):
                    problems.append(f"order: {event['node']} is computed before its inputs")
                seen.update(missing)
                if action == "activate" and event["node"] not in seen and later(event["node"]):
                    problems.append(f"order: {event['node']} is activated before it is computed")
                seen.add(event["node"])
            if action == "error":
                output = node(len(net["sizes"]), 1)
                if output not in seen and later(output):
                    problems.append("order: the error is computed before the output")
                seen.add(output)
                error_seen = True
            if action == "backward":
                if not error_seen and later("error"):
                    problems.append("order: a gradient is shown before the error is known")
                gradients |= {next(iter(p.values())) for p in event.get("path") or []}
            if action == "update" and event["edge"] not in gradients and not error_seen:
                problems.append(f"order: weight {event['edge']} is updated before its gradient")
            if action == "update" and event["edge"] in net["weights"] and event.get("old") is not None \
                    and abs(net["weights"][event["edge"]] - event["old"]) > 1e-9:
                problems.append(f"values: weight {event['edge']} is {net['weights'][event['edge']]}, "
                                f"but the update starts from {event['old']}")
            # 4 labels
            for key in ("value", "old"):
                v = event.get(key)
                if v is not None and not any(math.isclose(v, n, rel_tol=1e-4, abs_tol=1e-6) for n in allowed):
                    problems.append(f"labels: {v} is not a number of the approved content")
            # 5 values
            if action == "forward" and event.get("value") is not None:
                recomputed = _recompute(net, event["node"])
                if recomputed is not None and abs(recomputed - event["value"]) > 1.5e-3 * max(1, abs(event["value"])):
                    problems.append(f"values: {event['node']} is shown as {event['value']}, code computes {recomputed:.6g}")
            if action == "activate" and event.get("value") is not None and event["node"] in net["values"]:
                expected = 1 / (1 + math.exp(-net["values"][event["node"]]))
                if abs(expected - event["value"]) > 1.5e-3:
                    problems.append(f"values: σ({net['values'][event['node']]}) is {expected:.4f}, shown {event['value']}")
        out.append(problems)
    return out


def _recompute(net: dict, target: str) -> float | None:
    layer, i = map(int, re.match(r"L(\d+)N(\d+)", target).groups())
    total = net["bias"].get(target)
    if total is None:
        return None
    for j in range(1, net["sizes"][layer - 2] + 1):
        w = net["weights"].get(edge(layer - 1, j, i))
        source = node(layer - 1, j)
        a = net["values"].get(source + "a", net["values"].get(source)) if layer > 2 else net["values"].get(source)
        if w is None or a is None:
            return None
        total += w * a
    return total
