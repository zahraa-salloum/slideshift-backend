"""Example pages of a template, for the Templates pages: what it looks like before there is a deck.

The example content is fixed and the same for every template, so templates are easy to compare. It
is built by the real renderers (render.render_slide, lesson_render.render_lesson), so a preview is
exactly what a lecture in that template looks like, in the colours the lecturer picks.
"""
from __future__ import annotations

import base64
import json

from .lesson import LessonPlan
from .lesson_render import render_lesson
from .render import render_slide
from .schemas import SlideSpec, Theme

TITLE = "How a web page reaches you"
COURSE = "Example course · Lecture 1"

SLIDES: list[tuple[str, str, dict]] = [
    ("title", "Title", {"layout": "title", "title": TITLE, "subtitle": COURSE}),
    # A title slide after the first is drawn as a section divider (row 289). Its own key, as "code" is:
    # it is not one more layout, and the pages are told apart by key.
    ("section", "Section divider", {"layout": "title", "title": "Part 2: Inside the request"}),
    ("bullets", "Bullets", {"layout": "bullets", "title": "What happens when you open a page", "items": [
        "Your browser asks a DNS server for the site's address",
        {"text": "It opens a connection to that address", "sub": ["TCP first, then TLS for HTTPS"]},
        "It sends an HTTP request for the page",
        "The server answers with HTML, styles and pictures"]}),
    ("steps", "Steps", {"layout": "steps", "title": "The request, step by step", "items": [
        "Look up the name", "Connect to the server", "Ask for the page", "Draw the page on screen"]}),
    ("two_column", "Two column", {"layout": "two_column", "title": "TCP or UDP?",
                                  "left": {"heading": "TCP", "items": ["Reliable and ordered", "Used for web pages"]},
                                  "right": {"heading": "UDP", "items": ["Fast, no handshake", "Used for video calls"]}}),
    ("table", "Table", {"layout": "table", "title": "Where the time goes", "text": "One page load, measured",
                        "headers": ["Step", "Time", "Share"],
                        "rows": [["DNS lookup", "20 ms", "10%"], ["Connection", "60 ms", "30%"],
                                 ["Request and answer", "90 ms", "45%"], ["Drawing", "30 ms", "15%"]]}),
    ("callout", "Callout", {"layout": "callout", "title": "Remember",
                            "text": "A protocol is an agreed set of rules for how two machines talk.",
                            "items": ["What messages look like", "In which order they are sent"]}),
    ("cards", "Cards", {"layout": "cards", "title": "Parts of a web request", "items": [
        "DNS", "TCP", {"text": "HTTP", "sub": ["Request and answer"]}, "Rendering"]}),
    ("process", "Process (SmartArt)", {"layout": "process", "title": "How HTTPS over TCP works", "items": [
        {"text": "Resolve DNS", "sub": ["Find the IP"]},
        {"text": "Connect", "sub": ["Open TCP"]},
        {"text": "Secure", "sub": ["Set up TLS"]},
        {"text": "Request", "sub": ["Send GET"]},
        {"text": "Receive", "sub": ["Read HTML"]},
        {"text": "Render", "sub": ["Draw the page"]}]}),
    ("hexagons", "Hexagons (SmartArt)", {"layout": "hexagons", "title": "Core web pillars", "items": [
        {"text": "Addressing", "sub": ["DNS & IP"]},
        {"text": "Transport", "sub": ["TCP / QUIC"]},
        {"text": "Security", "sub": ["TLS encryption"]},
        {"text": "Caching", "sub": ["CDN & browser"]}]}),
    ("blocks", "Block list (SmartArt)", {"layout": "blocks", "title": "Layers of the network stack", "items": [
        {"text": "Application", "sub": ["HTTP, DNS, TLS"]},
        {"text": "Transport", "sub": ["TCP, UDP"]},
        {"text": "Network", "sub": ["IP routing"]},
        {"text": "Link", "sub": ["Wi-Fi & Ethernet"]}]}),
    ("timeline", "Timeline (SmartArt)", {"layout": "timeline", "title": "Page load milestones", "items": [
        {"text": "0 ms", "sub": ["URL entered"]},
        {"text": "20 ms", "sub": ["DNS resolved"]},
        {"text": "80 ms", "sub": ["TLS ready"]},
        {"text": "200 ms", "sub": ["First paint"]}]}),
    ("cycle", "Cycle (SmartArt)", {"layout": "cycle", "title": "How a CDN refreshes its cache", "items": [
        "Cached copy expires", "Fetch a fresh copy", "Store the new copy", "Serve until expiry"]}),
    ("hub", "Hub (SmartArt)", {"layout": "hub", "title": "What makes a page load quickly?", "text": "Fast page load",
                               "items": ["Quick DNS", "Short network path", "Small files"]}),
    ("pyramid", "Pyramid (SmartArt)", {"layout": "pyramid", "title": "The layers under an HTTP request",
                                       "items": ["HTTP", "TLS", "TCP", "IP"]}),
    ("matrix", "Matrix (SmartArt)", {"layout": "matrix", "title": "How size and demand guide loading", "items": [
        {"text": "Large and popular", "sub": ["Compress and cache"]},
        {"text": "Large and rare", "sub": ["Load only when needed"]},
        {"text": "Small and popular", "sub": ["Reuse a cached copy"]},
        {"text": "Small and rare", "sub": ["Fetch on demand"]}]}),
    ("key_point", "Key point", {"layout": "key_point", "title": "Latency",
                                "text": "Most of the time goes to waiting, not sending",
                                "items": ["Each round trip adds delay", "Fewer requests load faster"]}),
    ("figure", "Figure", {"layout": "figure", "title": "Load time by step", "figures": ["ex1"]}),
    # A code screenshot rebuilt as a code panel (rows 264, 271): a figure, keyed "code" in the previews.
    ("code", "Code", {"layout": "figure", "title": "Timing a page load", "figures": ["ex2"]}),
    ("quiz", "Quiz", {"layout": "quiz", "title": "Check yourself", "question": "Which step finds the site's address?",
                      "options": ["DNS lookup", "TCP handshake", "HTTP request"], "answer_index": 0,
                      "explanation": "DNS turns the name into an address."}),
]


def _chart(theme: Theme) -> dict:
    """A small bar chart picture in the theme colours, for the figure layout and component."""
    bars = [(20, theme.primary), (60, theme.accent), (90, theme.primary), (30, theme.accent)]
    rects = "".join(f'<rect x="{60 + i * 120}" y="{300 - h * 3}" width="80" height="{h * 3}" rx="8" fill="{c}"/>'
                    for i, (h, c) in enumerate(bars))
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="560" height="340" viewBox="0 0 560 340">'
           f'<rect width="560" height="340" fill="{theme.background}"/>'
           f'<line x1="40" y1="300" x2="540" y2="300" stroke="{theme.text}" stroke-width="3"/>{rects}</svg>')
    data = base64.b64encode(svg.encode()).decode()
    return {"src": f"data:image/svg+xml;base64,{data}", "alt": "A bar chart of load time by step",
            "width": 560, "height": 340}


CODE = {"kind": "code", "language": "python",
        "code": "\n".join([
            "import time",
            "import urllib.request",
            "",
            "# Time one page load",
            "start = time.perf_counter()",
            'urllib.request.urlopen("https://example.com").read()',
            'print(f"Loaded in {time.perf_counter() - start:.2f} s")',
        ]),
        "output": "Loaded in 0.20 s"}


def _code() -> dict:
    """A code panel, as a code screenshot is rebuilt (row 264): its look follows the theme."""
    from .diagram_render import render
    from .diagrams import parse_reply
    spec, _ = parse_reply(json.dumps(CODE), ["code"])
    return {"src": "", "alt": "Python code that times a page load", "width": 1, "height": 1,
            "diagram": render(spec, "ex2", None, False)}


def example_slides(template: str, theme: Theme, css: str | None = None, font_name: str = "",
                   branding: dict[str, str] | None = None) -> list[dict]:
    """Every slide layout with the example content: [{"layout", "label", "html"}]. `css` is a
    template layer to try (an admin's draft) in place of the template's own."""
    figures = {"ex1": _chart(theme), "ex2": _code()}
    total = len(SLIDES)
    return [{"layout": layout, "label": label,
             "html": render_slide(SlideSpec.model_validate(spec), theme, number, total, figures=figures,
                                  footer=COURSE, template=template, template_css=css, font_name=font_name,
                                  **(branding or {}))}
            for number, (layout, label, spec) in enumerate(SLIDES, start=1)]


LESSON = {
    "title": TITLE,
    "subtitle": COURSE,
    "sections": [
        {"component": "text", "heading": "A short explanation",
         "text": "Every time you open a page, your computer and a server far away follow a few agreed rules.\n"
                 "Those rules are called protocols, and they work in layers."},
        {"component": "key_points", "heading": "Key points", "items": [
            "A name like example.com is turned into an address",
            {"text": "A connection is opened to that address", "sub": ["TCP keeps the order", "TLS keeps it private"]},
            "The page is asked for and sent back"]},
        {"component": "reveal", "heading": "Why does it work?", "items": [
            {"text": "Why do two machines that never met understand each other?",
             "detail": "They follow the same protocols, written down as open standards."}]},
        {"component": "cards", "heading": "Three things to know", "items": [
            {"title": "DNS", "text": "Finds the address for a name."},
            {"title": "TCP", "text": "Delivers data in order."},
            {"title": "HTTP", "text": "Asks for and sends pages."}]},
        {"component": "flip_cards", "heading": "Key terms", "items": [
            {"title": "Protocol", "text": "Agreed rules for how machines talk."},
            {"title": "Packet", "text": "A small piece of data sent on its own."},
            {"title": "Latency", "text": "How long a message takes to arrive."}]},
        {"component": "tabs", "heading": "Two views", "groups": [
            {"label": "Your browser", "items": ["Sends the request", "Draws the answer"]},
            {"label": "The server", "items": ["Reads the request", "Sends the page back"]}]},
        {"component": "steps", "heading": "Four steps", "items": [
            {"title": "Look up", "text": "Find the address"}, {"title": "Connect", "text": "Open a connection"},
            {"title": "Ask", "text": "Send the request"}, {"title": "Show", "text": "Draw the page"}]},
        {"component": "compare", "heading": "Two approaches", "groups": [
            {"label": "TCP", "items": ["Reliable", "Ordered"]},
            {"label": "UDP", "items": ["Fast", "No handshake"]}]},
        {"component": "table", "heading": "In numbers", "headers": ["Step", "Time", "Share"],
         "rows": [["DNS lookup", "20 ms", "10%"], ["Connection", "60 ms", "30%"],
                  ["Request and answer", "90 ms", "45%"], ["Drawing", "30 ms", "15%"]]},
        {"component": "quote", "heading": "A thought",
         "text": "Be conservative in what you send, be liberal in what you accept.",
         "attribution": "The robustness principle"},
        {"component": "callout", "heading": "Remember",
         "text": "A protocol is an agreed set of rules for how two machines talk."},
        {"component": "figure", "heading": "Load time by step", "figures": ["ex1"]},
        {"component": "figure", "heading": "Timing a page load", "figures": ["ex2"]},
        {"component": "quiz", "heading": "Check your understanding", "questions": [
            {"question": "Which step finds the site's address?", "options": ["DNS lookup", "TCP", "HTTP"],
             "answer_index": 0, "explanation": "DNS turns the name into an address."}]},
    ],
}


def example_lesson(template: str, theme: Theme, layout: str = "slides", css: str | None = None,
                   font_name: str = "") -> str:
    """An example lecture with every component, one screen at a time as students see it. `css` is
    a template layer to try in place of the template's own."""
    plan = LessonPlan.model_validate(LESSON)
    return render_lesson(plan, theme, lambda text: True, False, layout=layout, figures={"ex1": _chart(theme), "ex2": _code()},
                         template=template, template_css=css, font_name=font_name)
