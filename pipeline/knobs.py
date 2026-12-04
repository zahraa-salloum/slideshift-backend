"""Every setting the lab exposes, in one list.

The UI builds its form from KNOBS, and the server validates a run request
against the same list, so a knob is defined exactly once.

type:      number | int | select | bool | text | textarea | multi | json
optional:  the knob has an on/off switch. When off it is NOT sent to the model
           at all, so the provider default applies.
expect:    what to expect from different values, shown under the control.
"""
from __future__ import annotations

import json
from typing import Any

from . import diagrams, lesson, prompts, tools

COMPONENTS = list(prompts.COMPONENT_DOCS.keys())

KNOBS: list[dict[str, Any]] = [
    # ------------------------------------------------------------- sampling
    {
        "key": "temperature", "group": "Sampling", "label": "Temperature",
        "type": "number", "min": 0, "max": 2, "step": 0.05, "default": 0.2,
        "optional": True, "enabled": True,
        "help": "How much randomness the model uses when picking each next word.",
        "expect": [
            ["0", "Most repeatable. Same deck gives nearly the same result each run. Best for faithful conversion."],
            ["0.2 to 0.5", "Small variation in wording and layout choice. Usually still faithful."],
            ["0.7 to 1.0", "Noticeably different results between runs. More creative layouts, more risk of added or changed text."],
            ["above 1.2", "Unstable. Expect broken JSON, invented content and off theme styling."],
        ],
        "note": "Newest Claude models (Opus 5.5, Sonnet 5.5, Haiku 5.5) reject this setting. Switch it off for them and use Effort instead.",
    },
    {
        "key": "top_p", "group": "Sampling", "label": "Top p (nucleus sampling)",
        "type": "number", "min": 0, "max": 1, "step": 0.05, "default": 1.0,
        "optional": True, "enabled": False,
        "help": "The model only picks from the most likely words whose probabilities add up to this value.",
        "expect": [
            ["1.0", "No restriction. Temperature alone controls randomness."],
            ["0.8 to 0.95", "Cuts off unlikely words. Fewer odd word choices, still some variety."],
            ["below 0.5", "Very conservative and repetitive. Similar effect to a low temperature."],
        ],
        "note": "Change temperature or top p, not both, or you can not tell which one caused the difference.",
    },
    {
        "key": "top_k", "group": "Sampling", "label": "Top k",
        "type": "int", "min": 1, "max": 500, "step": 1, "default": 40,
        "optional": True, "enabled": False,
        "help": "The model only picks from the k most likely next words. Not every provider supports it.",
        "expect": [
            ["1", "Always the single most likely word (greedy). Fully deterministic on most models."],
            ["20 to 60", "A typical safe range."],
            ["200 or more", "Almost no restriction."],
        ],
        "note": "OpenAI does not accept top k. Cloudflare, Ollama and older Claude models do.",
    },
    {
        "key": "max_tokens", "group": "Sampling", "label": "Max output tokens",
        "type": "int", "min": 256, "max": 64000, "step": 256, "default": 4096,
        "help": "Hard limit on the length of one model reply. The model does not know about it and is simply cut off.",
        "expect": [
            ["too low", "The reply is cut in the middle. You get broken JSON or half an HTML page, and the slide fails."],
            ["4096", "Enough for one slide in either output mode."],
            ["8000 or more", "Needed when several slides are sent per call, or for raw HTML with a lot of styling."],
        ],
    },
    {
        "key": "seed", "group": "Sampling", "label": "Seed",
        "type": "int", "min": 0, "max": 2147483647, "step": 1, "default": 42,
        "optional": True, "enabled": False,
        "help": "A fixed number that makes the model's random choices repeatable, where the provider supports it.",
        "expect": [
            ["off", "Each run uses fresh randomness."],
            ["same seed", "Same input should give the same output, even at a higher temperature. Good for fair comparisons."],
            ["different seeds", "Use with repeats to measure how much the result varies."],
        ],
        "note": "Claude ignores seeds. The mock model always honours it.",
    },
    {
        "key": "frequency_penalty", "group": "Sampling", "label": "Frequency penalty",
        "type": "number", "min": -2, "max": 2, "step": 0.1, "default": 0.0,
        "optional": True, "enabled": False,
        "help": "Punishes words in proportion to how often they were already used.",
        "expect": [
            ["0", "No effect."],
            ["0.3 to 1.0", "Less repetition. Risky here, because faithful conversion must repeat the slide's own words."],
            ["negative", "Encourages repetition."],
        ],
    },
    {
        "key": "presence_penalty", "group": "Sampling", "label": "Presence penalty",
        "type": "number", "min": -2, "max": 2, "step": 0.1, "default": 0.0,
        "optional": True, "enabled": False,
        "help": "Punishes any word that has appeared at all, which pushes the model toward new topics.",
        "expect": [
            ["0", "No effect."],
            ["positive", "More new content. For this project that usually means more added text, so expect the added text check to fail more."],
        ],
    },
    {
        "key": "effort", "group": "Sampling", "label": "Reasoning effort",
        "type": "select", "default": "medium",
        "options": [["low", "low"], ["medium", "medium"], ["high", "high"]],
        "optional": True, "enabled": False,
        "help": "How much the model thinks before answering. Only reasoning models use it (Claude, and OpenAI style reasoning models).",
        "expect": [
            ["low", "Fastest and cheapest. Fine for simple bullet slides."],
            ["medium", "A balance. Good default for mixed decks."],
            ["high", "Slower and more expensive. Helps on dense slides, tables and diagrams."],
        ],
    },
    {
        "key": "json_mode", "group": "Sampling", "label": "Force JSON reply",
        "type": "bool", "default": False,
        "help": "Asks an OpenAI compatible provider to guarantee the reply is valid JSON. Only used in template mode with one slide per call.",
        "expect": [
            ["off", "The model is only asked for JSON in the prompt. Weaker models sometimes wrap it in extra text."],
            ["on", "Fewer broken replies, but some providers and models reject the option."],
        ],
    },
    {
        "key": "extra_params", "group": "Sampling", "label": "Extra request parameters (JSON)",
        "type": "json", "default": "{}",
        "help": "Anything else you want to send to the provider, merged into the request as is. Example: {\"repetition_penalty\": 1.1}",
        "expect": [
            ["{}", "Nothing extra is sent."],
        ],
    },
    # ---------------------------------------------------------------- input
    {
        "key": "input_mode", "group": "What the model sees", "label": "Slide input",
        "type": "select", "default": "text",
        "options": [["text", "Extracted text only"], ["image", "Slide image only"], ["both", "Text and image"],
                    ["auto", "Auto: the image only where the text is not enough"]],
        "help": "What is sent to the model for each slide.",
        "expect": [
            ["auto", "A fixed rule chooses per slide. Text only, or text with figures: text. No text (a scanned slide): the image. Lines and shapes drawn on the slide (a diagram, or a table drawn with lines): text and image. Most slides cost text price. The summary says which slides got an image."],
            ["text", "Cheapest and works with every model. The model can not see diagrams, layout or pictures."],
            ["image", "The model reads the slide like a person would. Needs a vision model. Risk of misread words and numbers."],
            ["both", "Usually the most accurate. The text keeps wording exact and the image shows structure. Costs the most."],
        ],
    },
    {
        "key": "image_width", "group": "What the model sees", "label": "Image width (pixels)",
        "type": "int", "min": 384, "max": 2000, "step": 64, "default": 1024,
        "help": "Slide images are resized to this width before being sent.",
        "expect": [
            ["512", "Cheap and fast. Small text and equations become unreadable."],
            ["1024", "Good balance for normal slides."],
            ["1600 or more", "Needed for dense slides and small labels. More tokens and slower."],
        ],
    },
    {
        "key": "include_notes", "group": "What the model sees", "label": "Include speaker notes",
        "type": "bool", "default": False,
        "help": "Send the speaker notes of a PPTX slide along with its text.",
        "expect": [
            ["off", "Only what is on the slide is sent."],
            ["on", "The model has more context, and text from the notes then counts as allowed source text. Notes are also a classic place to hide prompt injection."],
        ],
    },
    {
        "key": "deck_context", "group": "What the model sees", "label": "Deck context",
        "type": "select", "default": "none",
        "options": [["none", "None"], ["outline", "Titles of all slides"],
                    ["neighbours", "Full text of nearby slides"],
                    ["full", "Outline + previous and next slides"]],
        "help": "Whether the model is told what the rest of the deck is about. In lesson mode only when the lesson is split into parts (Slides per lesson part), since one lesson call already sees all selected slides.",
        "expect": [
            ["none", "Each slide is converted in isolation. Most predictable."],
            ["outline", "More consistent layout choices across the deck, slightly more input tokens, and a small risk of text leaking in from other slides."],
            ["neighbours", "The model sees the text of the slides around this one (set how many below), so terms and layout stay coherent. More input tokens, and the highest risk of text leaking in. A leak fails the text check."],
        ],
    },
    {
        "key": "context_before", "group": "What the model sees", "label": "Nearby slides before",
        "type": "int", "min": 0, "max": 5, "step": 1, "default": 1,
        "help": "With Deck context set to nearby slides: how many slides before the converted one are sent as context. In lesson mode, how many slides before each lesson part.",
        "expect": [
            ["0", "Nothing before. Use with slides after to test one side only."],
            ["1", "The slide just before. Usually enough to keep the thread."],
            ["3 to 5", "Wider context, many more input tokens, more chances of text leaking in."],
        ],
    },
    {
        "key": "context_after", "group": "What the model sees", "label": "Nearby slides after",
        "type": "int", "min": 0, "max": 5, "step": 1, "default": 1,
        "help": "With Deck context set to nearby slides: how many slides after the converted one are sent as context. In lesson mode, how many slides after each lesson part.",
        "expect": [
            ["0", "Nothing after. The model only knows what came before, like a student reading in order."],
            ["1", "The slide just after. Helps when a topic continues on the next slide."],
            ["3 to 5", "Wider context, many more input tokens, more chances of text leaking in."],
        ],
    },
    {
        "key": "slides_per_call", "group": "What the model sees", "label": "Slides per call",
        "type": "int", "min": 1, "max": 10, "step": 1, "default": 5,
        "help": "How many slides are sent to the model in one request.",
        "expect": [
            ["1", "One slide at a time. Easiest to debug. Most requests."],
            ["3 to 5", "Fewer requests and more consistent style. Raise max output tokens. Weak models start mixing slides up or skipping one. 5 won the ch01 sweep with Gemini 3.5 Flash Lite: 97% of slides passed against 93% for 1, at lower cost."],
            ["10", "Whole small deck in one go. Cheapest per slide, highest risk of a cut off or missing slide."],
        ],
    },
    # --------------------------------------------------------------- output
    {
        "key": "output_mode", "group": "What the model produces", "label": "Output mode",
        "type": "select", "default": "template",
        "options": [["template", "Model fills fixed templates"], ["raw_html", "Model writes raw HTML"],
                    ["lesson", "Lesson page: model plans, code renders"]],
        "help": "The most important design choice in the project.",
        "expect": [
            ["lesson", "The model reads all the selected slides together and decides how each block of content is best shown (cards, tabs, a timeline and so on). Our code builds one responsive page from that plan, so the structure follows the model's judgment while colors and layout stay fixed. See the Lesson page settings below."],
            ["template", "The model only returns a small JSON description. Our code builds the HTML, so colors and positions can not drift. Less visual freedom."],
            ["raw_html", "The model writes the whole page. More freedom, and this is where wrong colors, extra footers and overlaps come from. Use it to measure how bad the problem is."],
        ],
    },
    {
        "key": "enhancement", "group": "What the model produces", "label": "Enhancement level",
        "type": "select", "default": "light",
        "options": [["faithful", "Faithful"], ["light", "Light"], ["diagrams", "Diagrams"],
                    ["pdf_enhance", "PDF enhancement"], ["rich", "Rich"], ["varied", "Varied"]],
        "help": "How far the model may go beyond a plain copy of the slide.",
        "expect": [
            ["faithful", "Closest to the original. Almost no interactivity."],
            ["light", "Step by step reveal for sequences and two columns for comparisons. All text kept."],
            ["rich", "Quizzes and more interactive layouts. A quiz adds new sentences, so the added text check will flag them for lecturer approval."],
            ["varied", "Creative slides: a different layout from slide to slide (cards, key point, steps ...). All text kept."],
            ["diagrams", "Slides as diagrams, like SmartArt: process, cycle, hub, pyramid, timeline, 2 by 2 matrix, each point with an icon (smart.py). Bullets only when nothing else fits. All text kept."],
        ],
    },
    {
        "key": "components", "group": "What the model produces", "label": "Allowed template layouts",
        "type": "multi", "default": COMPONENTS,
        "options": [[c, c] for c in COMPONENTS],
        "help": "Template mode only. The model must pick one of the ticked layouts.",
        "expect": [
            ["few", "More uniform deck. Slides that do not fit get forced into the wrong layout."],
            ["all", "Best fit per slide, less uniform."],
        ],
    },
    {
        "key": "repeats", "group": "What the model produces", "label": "Repeats per slide",
        "type": "int", "min": 1, "max": 5, "step": 1, "default": 1,
        "help": "Generate every slide this many times with the same settings, to measure how stable the result is.",
        "expect": [
            ["1", "Normal run."],
            ["3 to 5", "You get a consistency score per slide. Use it to compare temperatures. Cost multiplies by the same number."],
        ],
    },
    # --------------------------------------------------------------- lesson
    {
        "key": "academic_lesson", "group": "Lesson page", "label": "Source based academic lesson",
        "type": "bool", "default": False,
        "help": "Keep original figures and reveal worked steps using the source wording and equations.",
        "expect": [["on", "An ordered worked example with its original figure and source equations."]],
    },
    {
        "key": "lesson_components", "group": "Lesson page", "label": "Components the model may choose",
        "type": "multi", "default": lesson.DEFAULT_COMPONENTS,
        "options": [[name, name.replace("_", " ")] for name in lesson.COMPONENTS],
        "help": "Lesson mode only. Tick what may appear in the lesson. The model picks, for each block of content, the ticked component that fits it best and gives its reason.",
        "expect": [
            ["few", "A plainer, more uniform page. Content that fits none of them is forced into the closest one."],
            ["all", "The model has the most freedom to match each block to a fitting visual."],
            ["quiz ticked", "A self test is added. Its questions are new text, labelled AI added and listed for approval."],
        ],
    },
    {
        "key": "ai_explanations", "group": "Lesson page", "label": "Allow AI written explanations",
        "type": "bool", "default": False,
        "help": "Lesson mode only. Lets the model write one sentence definitions on the back of flip cards and short notes under a section. They are labelled AI added on the page and listed for lecturer approval.",
        "expect": [
            ["off", "Every sentence of content comes from the slides. Flip cards are only usable when the slide itself gives the definitions."],
            ["on", "Richer study material. New sentences appear that the lecturer did not write, so they must be reviewed."],
        ],
    },
    {
        "key": "lesson_layout", "group": "Lesson page", "label": "Page style",
        "type": "select", "default": "scroll",
        "options": [["scroll", "One scrolling page"], ["slides", "Slides, one screen at a time"]],
        "help": "Lesson mode only. How the finished HTML is read.",
        "expect": [
            ["scroll", "One long page that the reader scrolls, like an article. Good on phones and for reading at home."],
            ["slides", "One screen at a time, like a presentation. The Space bar, the arrow keys, a swipe or the Previous and Next buttons move between screens. The layout check also reports any screen that is too tall to fit."],
        ],
        "note": "In the lab preview, click inside the page first so it receives the keys. Space on a focused button presses that button, so use the arrow keys after clicking a card.",
    },
    {
        "key": "lesson_structure", "group": "Lesson page", "label": "Slide structure",
        "type": "select", "default": "free",
        "options": [["free", "AI may regroup the slides into screens"], ["keep", "Keep the original slides"]],
        "help": "Lesson mode only. Whether the lesson follows the original slide by slide.",
        "expect": [
            ["free", "The model groups content as it sees fit. One slide may become several screens and several slides may become one, so the number of screens can differ from the original. The wording still has to come from the slides, as in keep."],
            ["keep", "The same number of slides as the original, in the same order, each with only its own content. The model still picks the best component inside each slide. Two extra checks enforce it: Original slides kept, and text compared slide by slide."],
        ],
        "note": "With kept slides shown as slides there is no separate title screen, so the count matches the original exactly.",
    },
    {
        "key": "lesson_part_size", "group": "Lesson page", "label": "Slides per lesson part",
        "type": "int", "min": 0, "max": 40, "step": 1, "default": 20,
        "help": "Lesson mode only. Splits a long selection into parts of this many slides. Each part is its own planning call with its own checks and repair, then code joins the parts into one page and checks the whole page again. With Deck context set to nearby slides, each part also sees the slides around it, for context only.",
        "expect": [
            ["0", "All selected slides in one call, as before. Fine for a short selection. A full lecture risks a cut off reply, skipped slides and a very heavy input."],
            ["5 to 10", "Many small calls. Each part is reliable, but the lesson is planned in small pieces and the joins between parts are weaker."],
            ["15 to 20", "The sweet spot for a full lecture. 20 won the ch01 sweep (70 slides, Gemini 3.5 Flash Lite): 0 was cut off and rendered nothing, 10 scored 0.48 and 20 scored 0.67. A selection of 20 slides or fewer is still one call."],
            ["30 or more", "Close to one call, with the same risk of a cut off reply and skipped slides."],
        ],
    },
    {
        "key": "lesson_part_split", "group": "Lesson page", "label": "How lesson parts are cut",
        "type": "select", "default": "count",
        "options": [["count", "A fixed number of slides"], ["topic", "Where the slide title changes"]],
        "help": "Lesson mode, with Slides per lesson part above 0. Where one part ends and the next begins.",
        "expect": [
            ["count", "Every part has the same number of slides, the last one may be shorter. Predictable and easy to compare."],
            ["topic", "Slides that share a title (such as \"Sorting\" and \"Sorting (cont.)\") stay in one part, and a part never goes over the size above. Parts follow the lecture more naturally but their size varies."],
        ],
    },
    {
        "key": "lesson_repair_input", "group": "Lesson page", "label": "What a lesson repair sees",
        "type": "select", "default": "focused",
        "options": [["full", "All slides and the whole plan"], ["focused", "Only the failing sections and their slides"]],
        "help": "Lesson mode only. What is sent to the model when a lesson fails its checks. Either way the model returns only the sections it changes.",
        "expect": [
            ["full", "As before: every source slide and the plan up to 20000 characters. In a long plan a failing section can fall past that cut, and the model is then asked to fix a section it can not see. The run records when that happens."],
            ["focused", "The failing sections in full, only the slides they come from or that the findings name, and one line per other section so the model keeps the structure. Much smaller input on a long lesson. When the findings name no section or slide (a wrong color, for example) the full input is used."],
        ],
    },
    # -------------------------------------------------------------- figures
    {
        "key": "figure_mode", "group": "Figures", "label": "Figures on the page",
        "type": "select", "default": "keep",
        "options": [["keep", "Keep the original pictures"], ["rebuild", "Rebuild as diagrams where possible"]],
        "help": "What happens to the pictures, charts and diagrams cropped from the slides. Template and lesson modes only.",
        "expect": [
            ["keep", "Every figure is shown as the picture from the slide, exactly as before. No extra model calls."],
            ["rebuild", "Each figure is sent on its own to the model, which says what it shows. Charts, equations, flows and function plots are drawn again by code, interactive and in the theme colors. One extra call per figure (cached, so a rerun is free). Any figure that fails a check keeps its picture, and the reason is listed."],
        ],
        "note": "The model must accept images. The figure is the only picture sent, with the slide title.",
    },
    {
        "key": "find_missing_figures", "group": "Figures", "label": "Find missed PDF figures",
        "type": "bool", "default": False,
        "help": "Before planning, inspect selected PDF pages with uncropped drawings. Recover the original "
                "figures in a run copy and try safe background removal for line art.",
        "expect": [["on", "A bounded vision pass for likely missed figures."],
                   ["off", "Use the figures extracted at upload."]],
    },
    {
        "key": "diagram_kinds", "group": "Figures", "label": "Diagram types to rebuild",
        "type": "multi", "default": list(diagrams.KINDS),
        "options": [[kind, diagrams.KIND_NAMES[kind]] for kind in diagrams.KINDS],
        "help": "The kinds of diagram the model may choose. Anything else keeps its picture.",
        "expect": [
            ["all", "The model picks the kind that fits each figure."],
            ["fewer", "Fewer rebuilt figures, and fewer ways to go wrong. Useful to test one kind at a time."],
        ],
    },
    {
        "key": "unverified_diagrams", "group": "Figures", "label": "Diagrams that can not be verified",
        "type": "select", "default": "show",
        "options": [["show", "Show them, with a warning"], ["fallback", "Keep the original picture"]],
        "help": "Labels are checked against the text inside the figure. A figure that is a pure picture has no such text, so what the model read can not be checked.",
        "expect": [
            ["show", "More figures rebuilt. The diagrams check warns for each one, so a person can compare it with the original."],
            ["fallback", "Only diagrams whose labels were verified are shown. On decks made of screenshots, most figures stay pictures."],
        ],
    },
    {
        "key": "show_original", "group": "Figures", "label": "Show original button",
        "type": "bool", "default": True,
        "help": "Adds a button under each rebuilt diagram that shows the original picture.",
        "expect": [
            ["on", "Readers can compare the diagram with the slide. The page is larger, since the picture is inside it."],
            ["off", "Smaller page, but nobody can see what the diagram was rebuilt from."],
        ],
    },
    {
        "key": "picture_mode", "group": "Figures", "label": "Pictures",
        "type": "select", "default": "keep",
        "options": [["keep", "Keep them as they are"], ["replace", "Replace them with AI pictures"]],
        "help": "Photos, drawings and clip art from the slides. Charts and diagrams are set by Figures on the page.",
        "expect": [
            ["keep", "Every picture stays as it is on the slide. No extra calls."],
            ["replace", "Each figure is read once to sort it (photo, drawing or other, cached), then the image model "
                        "makes a new picture of every photo or drawing chosen below. One image call per picture. "
                        "The new pictures are versions of the figure, labelled AI generated on the page."],
        ],
        "note": "Needs an image model (Image provider and Image model below).",
    },
    {
        "key": "picture_kinds", "group": "Figures", "label": "Which pictures to replace",
        "type": "multi", "default": ["photo", "drawing"],
        "options": [["photo", "Photos (people, places and objects)"],
                    ["drawing", "Drawings and illustrations (clip art, icons, hand drawn pictures)"]],
        "help": "With Pictures on replace. Screenshots, logos, tables, charts and diagrams are never replaced.",
        "expect": [["both", "Every photo and drawing gets a new picture."]],
    },
    {
        "key": "picture_style", "group": "Figures", "label": "Picture style",
        "type": "select", "default": "match",
        "options": [["match", "Match my look"], ["flat", "Flat illustration"], ["photo", "Realistic photo"]],
        "help": "How the image model is asked to draw the new pictures.",
        "expect": [
            ["match", "In the theme colors, in the spirit of the original."],
            ["flat", "Simple flat shapes in the theme colors."],
            ["photo", "A realistic photo of the same subject."],
        ],
    },
    {
        "key": "picture_approval", "group": "Figures", "label": "Ask before using each AI picture",
        "type": "bool", "default": True,
        "help": "With Pictures on replace.",
        "expect": [
            ["on", "The new pictures wait in the editor. The page shows the original until the lecturer approves one."],
            ["off", "The new pictures go on the page straight away. The original stays a version to switch back to."],
        ],
    },
    {
        "key": "picture_remove_background", "group": "Figures", "label": "Remove the background of AI pictures",
        "type": "bool", "default": False,
        "help": "Every AI picture (replaced pictures and creative slides) is asked for on a plain white "
                "background, which code then removes. The picture as made is kept: the editor can restore it.",
        "expect": [
            ["on", "Pictures sit on the slide with no box around them. A picture whose background is not flat "
                   "keeps it, and the run notes say so."],
            ["off", "Pictures keep the background the image model drew."],
        ],
    },
    {
        "key": "image_provider", "group": "Figures", "label": "Image provider",
        "type": "text", "default": "mock",
        "help": "The provider (from providers.json) whose image model makes the AI pictures.",
        "expect": [["mock", "Offline: draws a placeholder picture, at no cost."]],
    },
    {
        "key": "image_model", "group": "Figures", "label": "Image model",
        "type": "text", "default": "mock-image",
        "help": "One of the provider's image_models.",
        "expect": [["mock-image", "The offline mock."]],
    },
    # --------------------------------------------------------------- video
    {
        "key": "video", "group": "Video", "label": "Video for each chapter",
        "type": "bool", "default": False,
        "help": "Lesson mode only. The selection is split into chapters (Chapters), each chapter is planned and "
                "checked as a lesson, then the model writes a narration script, code checks it against the book, "
                "speaks it and draws the frames, and each chapter becomes one video (video.py).",
        "expect": [
            ["off", "One lesson page, as before."],
            ["on", "One lesson page and one narrated video for each chapter."],
        ],
    },
    {
        "key": "video_chapters", "group": "Video", "label": "Chapters",
        "type": "text", "default": "",
        "help": "Set by the app from the wizard: the chapters as JSON, [{\"title\", \"first\", \"last\"}] in page numbers. "
                "Empty: found by code from the PDF's bookmarks, chapter titles or blocks of 15 pages (chapters.py).",
        "expect": [["empty", "Chapters found by code."]],
    },
    {
        "key": "video_voice", "group": "Video", "label": "Voice",
        "type": "select", "default": "edge_ava",
        "options": [["edge_ava", "Ava (online, natural)"], ["edge_emma", "Emma (online, natural)"],
                    ["edge", "Ava (older choice Andrew)"], ["edge_brian", "Emma (older choice Brian)"],
                    ["windows", "Windows voice (offline, robotic)"], ["mock", "Silent (for tests)"]],
        "help": "Who reads the narration. The model writes only the script, code makes the voice, frames and file.",
        "expect": [
            ["edge", "A natural voice with an exact timing for every word. Needs the network on the worker and sends the narration text to Microsoft."],
            ["edge_ava", "Ava's US English neural voice. Uses Edge online."],
            ["edge_brian", "Brian's US English neural voice. Uses Edge online."],
            ["windows", "Offline on a Windows worker. Highlights and captions follow the synthesizer's word timings."],
            ["mock", "No sound, evenly timed. For tests."],
        ],
    },
    {
        "key": "video_minutes", "group": "Video", "label": "Longest chapter video (minutes)",
        "type": "int", "min": 1, "max": 20, "step": 1, "default": 6,
        "help": "A script estimated to run longer fails the length check and goes to the repair loop.",
        "expect": [
            ["2 to 3", "A short summary of each chapter."],
            ["6", "The default. One or two sentences per section."],
            ["10 or more", "Long narration, closer to reading the chapter. More cost and more risk of words not in the book."],
        ],
    },
    {
        "key": "video_scene_words", "group": "Video", "label": "Words per beat",
        "type": "int", "min": 10, "max": 120, "step": 5, "default": 45,
        "help": "The most words the voice may say over one section. Sent in the prompt.",
        "expect": [["20", "One short sentence per section."], ["45", "Two or three sentences."]],
    },
    {
        "key": "video_explanations", "group": "Video", "label": "Explanations in the model's own words",
        "type": "bool", "default": True,
        "help": "The voice may add one short explanation per section, such as an everyday example. It is shown on screen as AI added and listed for the lecturer's approval. Everything else the voice says is checked against the book.",
        "expect": [
            ["on", "More helpful narration. The lecturer approves each explanation."],
            ["off", "The voice says only what is in the book."],
        ],
    },
    {
        "key": "video_evidence", "group": "Video", "label": "Check facts in published papers",
        "type": "bool", "default": True,
        "help": "After the source review, each fact and relationship (up to 12 per chapter) is searched in OpenAlex, "
                "Crossref and Europe PMC with a short query made from the claim alone, never the document. One small "
                "call judges each abstract, and code keeps a verdict only when its quote is really in the abstract. "
                "A contradicted claim goes to the lecturer, it is not deleted. Calculations are checked by code.",
        "expect": [["on", "Claims show supporting papers or a contradiction. One more small call and a few seconds of "
                          "search per chapter. Needs internet; without it claims stay unchecked."],
                   ["off", "Claims are checked against the uploaded document only."]],
    },
    {
        "key": "video_spoken_words", "group": "Video", "label": "Words for the voice",
        "type": "bool", "default": True,
        "help": "After the script passes, one small call rewrites each beat as a lecturer says it: v_BE is "
                "\"the base to emitter voltage\", ≠ is \"is different from\". Code keeps a rewrite only when its "
                "numbers and marks are the beat's. The captions and checks keep the book's names.",
        "expect": [["on", "The voice explains symbols in words. One more small model call per chapter."],
                   ["off", "Symbols are said by code only (v_BE becomes \"v BE\")."]],
    },
    {
        "key": "narration_style", "group": "Video", "label": "Narration style",
        "type": "select", "default": "book",
        "options": [["book", "Read the book's words"], ["teacher", "Explain like a teacher"]],
        "help": "book: the voice says the book's own words, guiding words allowed (80% of its words from the book). "
                "teacher: the voice explains each step in its own words, why it is done and how the numbers come, "
                "while every number and every symbol or part name (R1, VB, 2N3904) must be the book's; at least 40% "
                "of its words are still the book's, and each beat in its own words is listed for the lecturer's "
                "approval (checks/narration.py).",
        "expect": [["book", "Faithful but reads like headings on worked examples."],
                   ["teacher", "Sounds like a lecturer; more to approve."]],
    },
    {
        "key": "narration_strictness", "group": "Video", "label": "Narration match strictness",
        "type": "number", "min": 0.5, "max": 1, "step": 0.05, "default": 0.8,
        "help": "Share of the content words of each spoken beat that must be in the book. Guiding words such as \"let us look at\" are always allowed. Numbers must match exactly.",
        "expect": [
            ["1.0", "Only words from the book. Most natural narration fails."],
            ["0.8", "The default. Allows a linking phrase, catches an invented sentence."],
        ],
    },
    {
        "key": "video_animation", "group": "Video", "label": "Who writes the animation",
        "type": "select", "default": "model",
        "options": [["model", "The model writes code for the stage (Papermorph)"], ["code", "Code animates each section"],
                    ["illustrated", "Illustrated explainer"]],
        "help": "The model writes each beat's animation as JavaScript for the stage engine (video_code.py). It is linted, run and measured: theme colors only, text from the book, nothing overlapping. A beat that still fails after one repair plays the animation written by code.",
        "expect": [
            ["model", "Richer animation: flows drawn arrow by arrow, ideas connected, zooms. One more model call per chapter. Weak models fall back to code more often (counted on the chapter)."],
            ["code", "Every section is built step by step on its marks. No extra call."],
            ["illustrated", "Motion graphics, diagrams and an on-screen chapter number. No extra model call."],
        ],
    },
    {
        "key": "video_questions", "group": "Video", "label": "Questions that pause the video",
        "type": "bool", "default": True,
        "help": "The quiz questions of the chapter's lesson appear after their section, and the video waits for an answer. Left out of the MP4.",
        "expect": [["on", "The student answers before going on."], ["off", "The video plays straight through."]],
    },
    {
        "key": "video_comprehension", "group": "Video", "label": "Time to read a completed construction",
        "type": "number", "min": 0, "max": 5, "step": 0.5, "default": 2.5,
        "help": "Minimum seconds after the voice on complex illustrated maths scenes. The ordinary player pause still applies.",
        "expect": [["0", "Use the ordinary pause."], ["2.5", "Give students time to read the completed construction."]],
    },
    {
        "key": "video_fps", "group": "Video", "label": "MP4 frames per second",
        "type": "int", "min": 10, "max": 30, "step": 1, "default": 24,
        "help": "Every frame is drawn by seeking the stage, as Papermorph does. More frames: smoother motion, longer to make.",
        "expect": [["15", "Faster to make, motion a little choppy."], ["24", "The default."], ["30", "Smoothest, about a quarter slower to make."]],
    },
    {
        "key": "video_online_art", "group": "Video", "label": "Look up public illustrations",
        "type": "bool", "default": False,
        "help": "For Illustrated explainer. Search Wikimedia Commons using a fixed set of public topic terms.",
        "expect": [
            ["on", "Embed a verified public domain diagram when available. Draw an illustration when the lookup fails."],
            ["off", "Use a suitable bundled SVG or draw one locally."],
        ],
    },
    {
        "key": "video_visuals", "group": "Video", "label": "How many beats show a picture",
        "type": "select", "default": "balanced",
        "options": [["few", "Few (about 3 in 10 beats)"], ["balanced", "Balanced (about 6 in 10)"],
                    ["many", "Many (about 9 in 10)"]],
        "help": "For Illustrated explainer. The share of beats that show a picture or diagram. Each beat takes the "
                "first that fits: the book's own figure, a diagram drawn by code from the slide, a library "
                "illustration the narration names, then an AI image (if AI images are on) until the share is reached.",
        "expect": [
            ["few", "Mostly text and drawn labels. Fewest AI images."],
            ["balanced", "Most explained ideas get a picture."],
            ["many", "Almost every beat has a picture. Most AI images, so the highest cost."],
        ],
    },
    {
        "key": "video_ai_images", "group": "Video", "label": "AI images",
        "type": "bool", "default": False,
        "help": "For Illustrated explainer. An image model draws a picture for a beat that has no book figure, "
                "diagram or library illustration. Each image is captioned \"AI generated image\" and waits for the "
                "lecturer's approval. The picture has no writing in it, so it can not misspell a label. It sends a "
                "short description of the beat (never the slides) to the image provider, and each image is paid.",
        "expect": [
            ["on", "More pictures, about $0.03 each with Gemini Flash Lite Image. The chapter waits for review."],
            ["off", "Only book figures, drawn diagrams and library illustrations."],
        ],
    },
    {
        "key": "video_director", "group": "Video", "label": "Visual director",
        "type": "bool", "default": True,
        "help": "For Illustrated explainer. One more model call per chapter reads the lesson and the narration and "
                "plans the pictures: it groups sections under one picture, picks the book's figure or describes an "
                "AI image, and says where the camera goes for each beat. Code checks the plan (video_director.py).",
        "expect": [["on", "A picture for each part, with the camera following the voice. About half a cent more per chapter."],
                   ["off", "Pictures chosen by code: book figures, drawings and AI images to fill the share."]],
    },
    {
        "key": "video_storyboard", "group": "Video", "label": "Storyboard scenes",
        "type": "bool", "default": True,
        "help": "For Illustrated explainer, with the visual director on. The director plans each beat as a scene "
                "template (A becomes B, compare, timeline, a picture with its parts named, a picture with the camera) "
                "with icons, book figures or AI images and the book's words; code draws it (storyboard.py). Off: the "
                "director only chooses one picture per part.",
        "expect": [["on", "Scenes that argue the point, like the hand made C3 preview."],
                   ["off", "A picture per part with the camera moving over it."]],
    },
    {
        "key": "video_critic", "group": "Video", "label": "Scene critic",
        "type": "bool", "default": True,
        "help": "For Illustrated explainer with the director. A model that can see looks at a picture of every "
                "scene and scores how clear it is from 1 to 5. Scenes scoring 2 or less are planned again once "
                "with its words (video_critic.py). The scores are in the measurement report.",
        "expect": [["on", "Weak scenes fixed, a quality score per chapter. One more call, about a cent."],
                   ["off", "No score and no second plan."]],
    },
    {
        "key": "video_parallel_chapters", "group": "Video", "label": "Chapters made at once",
        "type": "int", "min": 1, "max": 4, "step": 1, "default": 3,
        "help": "How many chapters (or parts of a long chapter) are made at the same time, each with its own browser. "
                "A later part of a split chapter waits only for the source review of the parts before it.",
        "expect": [["3", "A 3 part chapter in about the time of its longest part (backprop: 14.7 minutes one after "
                         "another)."],
                   ["1", "One after another, as before. Fewest calls at the same moment."]],
    },
    {
        "key": "video_svg_scenes", "group": "Video", "label": "Drawn scenes (model SVG)",
        "type": "bool", "default": False,
        "help": "For Illustrated explainer. Each section is drawn once by a model as an SVG that builds up while the "
                "voice speaks (svg_scene.py). Code keeps only plain shapes and the theme colours, then measures it: "
                "covered, overlapping, cut or small labels, arrows without a head, words not in the lecture. A second "
                "model grades the frame (4.5 of 5 to pass). One redraw, otherwise the section keeps its own scene.",
        "expect": [["on", "Clearer scenes (BMEN test: 5 of 6 sections accepted, about 4.0 by eye against 2.2 to 2.5 "
                           "for the code drawn ones). Two to four calls a section, under a cent each."],
                   ["off", "The scenes the director and code draw, as before."]],
    },
    {
        "key": "video_svg_model", "group": "Video", "label": "Drawn scene model",
        "type": "text", "default": "models/gemini-3.8-flash",
        "help": "The model that draws a scene as SVG. Gemini 3.5 Flash Lite scored 3.1 and 3.3 on a BMEN section that "
                "3.8 Flash drew at 4.67. Empty: the run's model.",
        "expect": [["models/gemini-3.8-flash", "Tested on BMEN 610: 5 of 6 sections accepted."]],
    },
    {
        "key": "video_svg_review_model", "group": "Video", "label": "Drawn scene reviewer",
        "type": "text", "default": "models/gemini-3.6-flash",
        "help": "The model that grades a drawn scene. Keep it different from the drawing model: the gas exchange "
                "demo graded its own drawing 4.37 with a label covered. It is lenient (4.75 with 'no problems' where "
                "code found a line through a label), so code checks decide first.",
        "expect": [["models/gemini-3.6-flash", "A different model from the one that draws."]],
    },
    {
        "key": "video_director_model", "group": "Video", "label": "Visual director model",
        "type": "text", "default": "",
        "help": "The model of the director call, from the same provider. Empty: the run's model. Its plan matters "
                "most, so a stronger model is worth it here: Gemini 3.8 Flash planned the atoms chapter well, "
                "3.5 Flash Lite gave one picture for the whole chapter.",
        "expect": [["empty", "The run's model."], ["models/gemini-3.8-flash", "Better plans, under a cent per chapter."]],
    },
    {
        "key": "video_ai_image_limit", "group": "Video", "label": "AI images per chapter, at most",
        "type": "int", "min": 0, "max": 20, "step": 1, "default": 10,
        "help": "Keeps the cost of a chapter predictable. Book figures, diagrams and library illustrations do not count.",
        "expect": [["3", "About $0.10 per chapter at most."], ["10", "The default, about $0.34 at most."],
                   ["20", "About $0.68 at most."]],
    },
    {
        "key": "video_mp4", "group": "Video", "label": "Also make an MP4",
        "type": "bool", "default": True,
        "help": "The player page is always made. The MP4 needs ffmpeg on the worker.",
        "expect": [["on", "An MP4 and .srt captions per chapter."], ["off", "Only the player page. Faster."]],
    },
    # ------------------------------------------------------- creative slides
    {
        "key": "creative", "group": "Creative slides", "label": "Creative slides",
        "type": "bool", "default": False,
        "help": "Template mode only. One planning call reads the text of every chosen slide and plans new "
                "slides, about one per idea, then each new slide is written and checked from the lines it was "
                "given (creative.py). The deck's slide order and count are not kept.",
        "expect": [
            ["off", "One new slide for every slide of the deck."],
            ["on", "New slides from the deck's text. Lines on no slide are listed in the editor."],
        ],
    },
    {
        "key": "creative_text", "group": "Creative slides", "label": "Text to keep",
        "type": "select", "default": "most",
        "options": [["most", "Keep almost all of it"], ["main", "Keep the main points"]],
        "help": "How much of the deck's text the planning call must place on the new slides.",
        "expect": [
            ["most", "Every line is asked for. Lines left out anyway are listed."],
            ["main", "Details and examples may be left out. They are listed so the lecturer can add them back."],
        ],
    },
    {
        "key": "creative_slides", "group": "Creative slides", "label": "Number of new slides",
        "type": "int", "min": 0, "max": 200, "step": 1, "default": 0,
        "help": "0: the planning call decides, about one slide per idea. Otherwise it plans at least this many, more if the text needs them. The product always sets 80% of the chosen slides (run_settings).",
        "expect": [["0", "About one slide per idea."]],
    },
    {
        "key": "creative_pictures", "group": "Creative slides", "label": "Most AI pictures",
        "type": "int", "min": 0, "max": 100, "step": 1, "default": 8,
        "help": "The most new slides that get an AI picture. The planning call picks the slides that need "
                "one, up to this number, and code never makes more. Each one is an image model call.",
        "expect": [["0", "No AI pictures."], ["8", "Up to 8 image model calls."]],
    },
    {
        "key": "picture_theme", "group": "Creative slides", "label": "Picture theme",
        "type": "select", "default": "match",
        "options": [["match", "Match the subject"], ["photo", "Realistic photo"], ["flat", "Flat illustration"],
                    ["watercolour", "Watercolour"], ["line", "Line art"]],
        "help": "The look of every AI picture of a creative deck.",
        "expect": [["match", "The image model picks a look that suits each subject."]],
    },
    {
        "key": "picture_theme_text", "group": "Creative slides", "label": "Theme in the lecturer's words",
        "type": "text", "default": "",
        "help": "At most 120 characters, cleaned to one line (images.clean_theme_text). Sent only to the image "
                "model, never to the model that writes the slides.",
        "expect": [["empty", "Only the theme above."]],
    },
    {
        "key": "creative_own_pictures", "group": "Creative slides", "label": "Pictures from the slides",
        "type": "select", "default": "keep",
        "options": [["keep", "Keep them with their text"], ["drop", "Leave them out"]],
        "help": "The deck's photos, charts and diagrams. Kept ones go on the new slide with their text and do "
                "not count toward the AI pictures.",
        "expect": [["keep", "Each figure is placed once."], ["drop", "Only text and AI pictures."]],
    },
    # ---------------------------------------------------------------- tools
    {
        "key": "use_tools", "group": "Tools", "label": "Use tools",
        "type": "bool", "default": False,
        "help": "Template and lesson modes. Lets the model call the tools ticked below before it answers, in the first call and in every repair. The tools only read the slides or run our checks. The model still returns the same JSON and code still builds the page. Raw HTML mode never gets tools, since it is the baseline. Works with OpenAI compatible providers (Gemini among them) and the mock model.",
        "expect": [
            ["off", "One request per call, as before. The baseline for the comparison."],
            ["on", "Each call becomes a short conversation: the model asks for a tool, gets the result and asks again. More requests, tokens and time per call. Worth it only if pass rate goes up or repairs go down. Replies are not streamed, so first token time is not measured."],
        ],
    },
    {
        "key": "tools", "group": "Tools", "label": "Tools the model may call",
        "type": "multi", "default": list(tools.NAMES),
        "options": [[name, tools.LABELS[name]] for name in tools.NAMES],
        "help": "With Use tools on. Untick a tool to measure the run without it. An unticked tool is never offered to the model.",
        "expect": [
            ["check_output", "The model checks its own draft with our checks before it answers. Expect fewer repair loops, and more tokens per call."],
            ["find_text", "The model looks up the exact wording on the slides. Expect fewer added text and footer text failures."],
            ["read_figure", "The text inside a figure. With figure mode rebuild, figures are no longer all read up front: only the ones the model asks for are read and drawn again, the others stay pictures. Fewer figure reading calls, and a choice made by the model."],
            ["get_slide", "The text of one slide again. Mostly useful on long selections, where the slide is far back in the prompt."],
        ],
    },
    {
        "key": "max_tool_calls", "group": "Tools", "label": "Max tool calls per model call",
        "type": "int", "min": 1, "max": 20, "step": 1, "default": 6,
        "help": "With Use tools on. How many tool calls one generate or repair call may make. After that the model is told to answer and can call no more.",
        "expect": [
            ["1 to 2", "Cheap. The model can check once and has no second try."],
            ["6", "Room to look up a few phrases and check the draft twice."],
            ["15 or more", "A model that keeps calling tools can make a call slow and costly. The run records every tool call, so you can see if that happens."],
        ],
    },
    # --------------------------------------------------------------- checks
    {
        "key": "auto_fit", "group": "Checks and repair", "label": "Automatic fit (no model call)",
        "type": "bool", "default": True,
        "help": "When content runs outside the slide, our code shrinks the text before asking the model for anything. Template mode, and lesson pages in slides style, where a screen up to 15% too tall is shrunk to fit. Text never goes below the smallest allowed size.",
        "expect": [
            ["on", "Most overflow problems are fixed for free and deterministically."],
            ["off", "Every overflow goes to the repair loop, or stays as a failure."],
        ],
    },
    {
        "key": "split_dense_words", "group": "Template slides", "label": "Split PDF pages with more words than",
        "type": "int", "min": 0, "max": 1000, "step": 10, "default": 0,
        "help": "Template mode, PDF only (a PowerPoint slide always stays one slide), not creative. Off in Slides "
                "mode (one slide per page); the PDF to slides mode sets 150. A PDF page with "
                "more words than this (or more than 14 lines) is too full for one slide, as the pages of a book or "
                "of lecture notes are. One model call per such page plans its slides, each filled to about 120 "
                "words, and code checks that every line is on one of them. Every planned slide, and every other "
                "page, is then measured in the browser: one that does not fit at a readable size is cut in two "
                "by code (split.py). 0: never split.",
        "expect": [
            ["0", "One slide per page, however full: dense pages shrink to tiny text or run off the slide."],
            ["150", "Slide PDFs are not touched; a book page of 300 words becomes about 3 full slides."],
            ["80", "Splits ordinary dense slides too. More slides, larger text."],
        ],
    },
    {
        "key": "auto_nest", "group": "Checks and repair", "label": "Automatic bullet structure (no model call)",
        "type": "bool", "default": True,
        "help": "Template mode only. Our code gives the items the bullet structure read from the original slide: a sub-bullet shown as a main bullet is moved back under its bullet, and a plain line shown with a bullet loses it.",
        "expect": [
            ["on", "Sub-bullets and plain lines are fixed for free and deterministically. The steps line shows when it happened."],
            ["off", "You see how well the model keeps the structure on its own. Mistakes go to the repair loop, or stay as a failure."],
        ],
    },
    {
        "key": "repair_loops", "group": "Checks and repair", "label": "Repair loops",
        "type": "int", "min": 0, "max": 3, "step": 1, "default": 1,
        "help": "How many times the failed checks are sent back to the model for a corrected version.",
        "expect": [
            ["0", "You see the raw first attempt. Best for measuring the model itself."],
            ["1", "Fixes most simple failures. One extra call for each failed slide."],
            ["2 to 3", "Small extra gain. If a slide still fails after two repairs it normally needs a human."],
        ],
    },
    {
        "key": "color_tolerance", "group": "Checks and repair", "label": "Color tolerance",
        "type": "int", "min": 0, "max": 60, "step": 1, "default": 6,
        "help": "How far a color may be from a theme color and still count as the same. Measured per red, green and blue channel on a 0 to 255 scale.",
        "expect": [
            ["0", "Exact match only. Strictest. This is what a brand color really needs."],
            ["6", "Allows tiny rounding differences."],
            ["30 or more", "A visibly different red would pass. Too loose for brand colors."],
        ],
    },
    {
        "key": "allow_neutrals", "group": "Checks and repair", "label": "Allow white, black and grays",
        "type": "bool", "default": False,
        "help": "Whether neutral colors that are not in the theme are accepted.",
        "expect": [
            ["off", "Only the four theme colors are allowed anywhere."],
            ["on", "Pure grays, white and black pass. Useful for raw HTML, where models like gray borders."],
        ],
    },
    {
        "key": "text_match", "group": "Checks and repair", "label": "Text match strictness",
        "type": "number", "min": 0.5, "max": 1, "step": 0.05, "default": 0.85,
        "help": "Share of the words in a piece of output text that must exist in the source slide. Also the share of source words that must survive.",
        "expect": [
            ["1.0", "Every word must come from the source. Small rewording fails."],
            ["0.85", "Allows a joining word or two. Catches real additions such as a new footer."],
            ["0.6", "Loose. Paraphrased or partly invented sentences pass."],
        ],
    },
    {
        "key": "ui_text", "group": "Checks and repair", "label": "Allowed interface words",
        "type": "text", "default": "Next, Back, Show answer, Answer, Reset",
        "help": "Button labels that are allowed even though they are not on the original slide. Separate with commas.",
        "expect": [
            ["short list", "Anything else the model writes on a button is flagged as added text."],
        ],
    },
    {
        "key": "slide_template", "group": "Template slides", "label": "Slide template",
        "type": "text", "default": "classic",
        "help": "Template mode only. The look of every slide (templates.py): a layer of CSS over the same layouts, so the checks are the same for every template. An unknown name gives the classic look.",
        "expect": [
            ["classic", "A thin colour strip and a title with a short rule."],
            ["horizon", "Every title on a full colour band, round markers, striped tables."],
        ],
    },
    {
        "key": "lesson_template", "group": "Lesson page", "label": "Lesson template",
        "type": "text", "default": "classic",
        "help": "Lesson mode only. The look of the page (templates.py): a layer of CSS over the same components, so the checks are the same for every template. An unknown name gives the classic look.",
        "expect": [
            ["classic", "A coloured header, soft cards and a timeline down the page."],
            ["studio", "Big numbered sections, filled headers and steps in a row."],
        ],
    },
    {
        "key": "slide_template_css", "group": "Template slides", "label": "Slide template CSS",
        "type": "text", "default": "",
        "help": "Set by the app, not by hand: the CSS of the slide template at the time the run started, so the run keeps its look if the template changes later. Empty: the CSS of slide_template.",
        "expect": [["empty", "The look of slide_template."]],
    },
    {
        "key": "lesson_template_css", "group": "Lesson page", "label": "Lesson template CSS",
        "type": "text", "default": "",
        "help": "Set by the app, not by hand: the CSS of the lesson template at the time the run started. Empty: the CSS of lesson_template.",
        "expect": [["empty", "The look of lesson_template."]],
    },
    {
        "key": "footer_text", "group": "Template slides", "label": "Footer text",
        "type": "text", "default": "",
        "help": "Template mode only. Written by code on the left of every slide's footer, such as the course and chapter. The slide number stays on the right. Empty: the slide number alone.",
        "expect": [
            ["empty", "Only the slide number, on the right."],
            ["CMPS 200 · Chapter 1", "The course and chapter on the left, the number on the right. The checks allow this text in the footer."],
        ],
    },
    {
        "key": "logo", "group": "Template slides", "label": "Course logo",
        "type": "text", "default": "",
        "help": "Set by the app, not by hand: the course logo as a PNG data URI, kept with the run (logo.py). Drawn by code on template slides (see logo_place) and above the lesson title. Deck pictures that show the same logo are not offered to the model and are optional for the figures check.",
        "expect": [
            ["empty", "No logo. Deck pictures are offered as before."],
            ["a PNG data URI", "The logo is drawn by code, and the deck's own copies of it are left out."],
        ],
    },
    {
        "key": "cover_logo", "group": "Template slides", "label": "Cover logo",
        "type": "text", "default": "",
        "help": "Optional alternate logo PNG data URI used on dark cover slides (e.g. a white university seal on a dark cover while the main logo appears on light content slides).",
        "expect": [
            ["empty", "Uses the main course logo on the cover too."],
            ["a PNG data URI", "Uses this logo on cover slides and the main logo on content slides."],
        ],
    },
    {
        "key": "opening_header", "group": "Template slides", "label": "Opening slide header",
        "type": "text", "default": "",
        "help": "PDF to Slides uses the course code as the header when the app supplies it. Empty uses the subject label.",
        "expect": [["empty", "Use the subject label above the project title."]],
    },
    {
        "key": "font", "group": "Template slides", "label": "Font",
        "type": "select", "default": "",
        "options": [["", "The template's own"], ["Inter", "Inter"], ["Plus Jakarta Sans", "Plus Jakarta Sans"],
                    ["Source Serif 4", "Source Serif 4"], ["Atkinson Hyperlegible", "Atkinson Hyperlegible"],
                    ["Source Sans 3", "Source Sans 3"], ["Lexend", "Lexend"], ["Merriweather", "Merriweather"],
                    ["Nunito", "Nunito"], ["IBM Plex Sans", "IBM Plex Sans"],
                    ["Calibri", "Calibri"], ["Arial", "Arial"], ["Aptos", "Aptos"],
                    ["Times New Roman", "Times New Roman"], ["Cambria", "Cambria"],
                    ["Georgia", "Georgia"], ["Verdana", "Verdana"], ["Tahoma", "Tahoma"],
                    ["Trebuchet MS", "Trebuchet MS"]],
        "help": "Set by the app from the project's look. The font of every slide, lecture page and download, built into the page (fonts.py), so it shows offline too.",
        "expect": [
            ["empty", "The system font, as before."],
            ["a font", "Every text in that font: about 50 KB more per page."],
        ],
    },
    {
        "key": "style_guide", "group": "Template slides", "label": "Lecturer style guide",
        "type": "text", "default": "",
        "help": "Concise writing and formatting style extracted from a lecturer's reference deck.",
        "expect": [["empty", "Default SlideShift phrasing."], ["set", "Matches the lecturer's wording tone and bullet rhythm."]],
    },
    {
        "key": "thank_you", "group": "Template slides", "label": "Thank you at the end",
        "type": "bool", "default": False,
        "help": "Set by the app from the course defaults. A closing \"Thank you\" slide drawn by code after the last slide (template mode: in the cover style, in the download and preview), or a last \"Thank you\" screen of a lecture. No model call, and the checks leave it out.",
        "expect": [
            ["off", "The deck ends with its last slide."],
            ["on", "One more slide or screen: Thank you."],
        ],
    },
    {
        "key": "logo_place", "group": "Template slides", "label": "Logo place",
        "type": "select", "default": "cover_footer",
        "options": [["cover_footer", "Cover and footer"], ["cover_top_right", "Cover and top-right"],
                    ["top_right", "Top-right of every slide"], ["cover", "Cover only"],
                    ["footer", "Footer of every slide"], ["none", "Not on slides"]],
        "help": "Template mode only, with a course logo. Where code draws it: big above the cover title, small at the left of the footer (the footer text moves right of it), or both.",
        "expect": [
            ["cover_footer", "Big on the cover, small in the footer of every other slide."],
            ["cover", "Only on the cover."],
            ["footer", "Small in the footer of every slide, the cover too."],
            ["none", "Not on slides. A lesson still shows it above its title."],
        ],
    },
    {
        "key": "min_font_px", "group": "Checks and repair", "label": "Smallest allowed text (pixels)",
        "type": "int", "min": 8, "max": 28, "step": 1, "default": 14,
        "help": "Text smaller than this on the 1280 by 720 slide is reported as hard to read. It also limits how far automatic fit may shrink text.",
        "expect": [
            ["10", "Lets very dense slides pass. Unreadable when projected."],
            ["14", "A reasonable lower limit."],
            ["18 or more", "Strict. Dense slides will fail and should be split."],
        ],
    },
    {
        "key": "educational_mode", "group": "Prompts", "label": "Educational presentation mode",
        "type": "select", "default": "smart_auto",
        "options": [
            ["smart_auto", "Smart Auto (recommended)"],
            ["faithful_conversion", "Faithful Conversion"],
            ["teach_from_scratch", "Teach From Scratch"],
            ["visual_learning", "Visual Learning"],
            ["problem_solving_workshop", "Problem-Solving Workshop"],
            ["exam_revision", "Exam Revision"],
            ["academic_lecture", "Academic Lecture"],
            ["interactive_learning", "Interactive Learning"],
        ],
        "help": "Pedagogical goal for PDF-to-Slides presentations. Smart Auto picks the best mode from subject and document structure.",
        "expect": [
            ["smart_auto", "Detects worked problem sheets, conceptual lectures, or lab guides automatically."],
            ["problem_solving_workshop", "Structures exercises into setup -> method -> derivation -> highlighted result."],
        ],
    },
    {
        "key": "audience_level", "group": "Prompts", "label": "Target audience",
        "type": "select", "default": "university",
        "options": [
            ["school", "School students"],
            ["university", "University students"],
            ["postgraduate", "Postgraduate researchers"],
            ["professional", "Professional training"],
        ],
        "help": "Adjusts explanation depth and framing without altering source scientific accuracy.",
        "expect": [],
    },
    {
        "key": "detail_level", "group": "Prompts", "label": "Level of detail",
        "type": "select", "default": "balanced",
        "options": [
            ["concise", "Concise summary"],
            ["balanced", "Balanced"],
            ["comprehensive", "Comprehensive"],
        ],
        "help": "Controls pacing density while preserving all required source formulas and definitions.",
        "expect": [],
    },
    # -------------------------------------------------------------- prompts
    {
        "key": "instruction_style", "group": "Prompts", "label": "Instruction style",
        "type": "select", "default": "positive",
        "options": [["negative", "Original (\"do not\" rules)"], ["positive", "Positive (what to do instead)"]],
        "help": "How the built in rules are worded. Lecture C4 says a \"do not X\" rule makes the model focus on X, so the positive style says what to do instead. It changes every system prompt left at its default, the reading notes, the enhancement text and the figure reading prompt. A system prompt you edited below is sent as written.",
        "expect": [
            ["original", "The prompts the runs before 27 October 2026 used. Use it as the baseline."],
            ["positive", "The default. Same rules, said as what to do. Compare format, added text and footer failures with the original on the same decks and seeds."],
        ],
        "note": "The prompt boxes below show the positive text. With the original style the original version is sent in their place while they are unchanged.",
    },
    {
        "key": "system_template", "group": "Prompts", "label": "System prompt (template mode)",
        "type": "textarea", "default": prompts.SYSTEM_TEMPLATE_POSITIVE,
        "help": "The standing instructions when the model fills templates. Placeholders: {components} {enhancement} {theme}",
        "expect": [],
    },
    {
        "key": "system_raw", "group": "Prompts", "label": "System prompt (raw HTML mode)",
        "type": "textarea", "default": prompts.SYSTEM_RAW_POSITIVE,
        "help": "The standing instructions when the model writes HTML itself. Placeholders: {theme} {enhancement}",
        "expect": [],
    },
    {
        "key": "system_lesson", "group": "Prompts", "label": "System prompt (lesson mode)",
        "type": "textarea", "default": lesson.SYSTEM_LESSON_POSITIVE,
        "help": "The standing instructions for the lesson planner. Placeholders: {components} {explanations}",
        "expect": [],
    },
    {
        "key": "user_prompt", "group": "Prompts", "label": "User prompt",
        "type": "textarea", "default": prompts.USER_PROMPT,
        "help": "The message that carries the slides. Placeholders: {outline} {count} {slides}",
        "expect": [],
    },
    {
        "key": "repair_prompt", "group": "Prompts", "label": "Repair prompt",
        "type": "textarea", "default": prompts.REPAIR_PROMPT,
        "help": "Sent when checks fail. Placeholders: {number} {findings} {slides} {previous}",
        "expect": [],
    },
    {
        "key": "generation_config", "group": "Prompts", "label": "Generation configuration (Phase 2.0)",
        "type": "json", "default": {},
        "help": "Centralized GenerationConfig JSON (presentation, visualization, output controls).",
        "expect": [],
    },
]

KNOB_INDEX = {knob["key"]: knob for knob in KNOBS}


def defaults() -> dict[str, Any]:
    values: dict[str, Any] = {}
    for knob in KNOBS:
        if knob.get("optional") and not knob.get("enabled", False):
            values[knob["key"]] = None
        else:
            values[knob["key"]] = knob["default"]
    return values


def validate(raw: dict[str, Any] | None) -> dict[str, Any]:
    """Coerce and bound incoming knob values. Unknown keys are dropped.

    A value of None on an optional knob means "do not send it".
    Raises ValueError with a readable message on bad input.
    """
    raw = raw or {}
    values = defaults()
    for key, value in raw.items():
        knob = KNOB_INDEX.get(key)
        if knob is None:
            continue
        if value is None:
            if knob.get("optional"):
                values[key] = None
            continue
        kind = knob["type"]
        try:
            if kind in ("number", "int"):
                number = float(value)
                number = max(knob["min"], min(knob["max"], number))
                values[key] = int(round(number)) if kind == "int" else number
            elif kind == "bool":
                values[key] = bool(value)
            elif kind == "select":
                allowed = [option[0] for option in knob["options"]]
                if value not in allowed:
                    raise ValueError(f"must be one of {allowed}")
                values[key] = value
            elif kind == "multi":
                allowed = [option[0] for option in knob["options"]]
                chosen = [item for item in value if item in allowed]
                if not chosen:
                    raise ValueError("pick at least one")
                values[key] = chosen
            elif kind == "json":
                if isinstance(value, dict):
                    values[key] = value
                else:
                    text = str(value).strip() or "{}"
                    parsed = json.loads(text)
                    if not isinstance(parsed, dict):
                        raise ValueError("must be a JSON object such as {}")
                    values[key] = parsed
            else:
                values[key] = str(value)
        except (TypeError, ValueError) as error:
            raise ValueError(f"Setting '{knob['label']}': {error}") from error
    values["academic_lesson"] = (
        values["academic_lesson"] and values["output_mode"] == "lesson" and not values["video"]
    )
    if values["academic_lesson"]:
        values.update(figure_mode="keep", picture_mode="keep", ai_explanations=False)
    return values
