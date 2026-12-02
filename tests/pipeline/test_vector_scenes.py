import pytest

from pipeline import vector_scenes


def test_coordinates_are_used_only_when_the_whole_point_is_in_the_source():
    text = "Build the position vector from the origin to P(3,4,3)."
    assert vector_scenes.infer(text, "Origin to Point; P(3,4,3)")["point"] == [3, 4, 3]
    assert vector_scenes.infer(text, "Origin to Point; P(3,3,4)") == {}
    assert vector_scenes.infer(text, "Origin to Point; 3, 4 and 3 are unrelated quantities") == {}
    assert vector_scenes.infer("Draw the Space Point at P(-2,1,3).", "Space Point; P(-2,1,3)")["point"] == [-2, 1, 3]


def test_each_cartesian_differential_gets_its_own_geometry():
    source = (
        "Differential Description. 3 mutually perpendicular surfaces intersect at a common point. "
        "Differential volume: dV = dxdydz. Six planes with 3 differential areas: dxdy ; dzdy ; dxdz. "
        "Differential length: from P to P*."
    )
    assert vector_scenes.infer("Three mutually perpendicular surfaces intersect.", source)["scene"] == "planes"
    assert vector_scenes.infer("The differential volume dV is the product.", source)["scene"] == "differential volume"
    assert vector_scenes.infer("The three differential areas are dxdy, dzdy, and dxdz.", source)["scene"] == "differential area"
    assert vector_scenes.infer("Differential length from P to P*.", source)["scene"] == "differential length"
    assert vector_scenes.infer("Differential volume element in spherical coordinates.", source) == {}


def test_component_notation_is_preserved_as_a_signed_vector():
    source = "Unit Vectors. r = 3 a_x + 4 a_y - 3 a_z. P(3,4,-3)"
    plan = vector_scenes.infer("We break down the position vector into unit vectors: 3 ax + 4 ay - 3 az.", source)
    assert plan["scene"] == "components" and plan["point"] == [3, 4, -3]
    assert vector_scenes.infer("We write it in unit vectors: 3 ax - 4 ay - 3 az.", source) == {}


def test_cues_are_ordered_even_when_the_speech_says_axes_out_of_order():
    scene = vector_scenes.infer("Differential volume: dx dy dz.", "Differential volume: dV = dxdydz.")
    timeline = vector_scenes.timing(scene, {"voice": 8, "words": [("dz", .6, .9), ("dx", 1.3, 1.4), ("dy", 4.2, 4.5)]})
    assert timeline == pytest.approx([1.3, 4.2, 5.0, 6.8])


def test_the_stage_draws_a_real_vector_and_three_distinct_differentials():
    from pipeline import illustrated_video, video, video_render
    from pipeline.checks import LayoutChecker
    from pipeline.checks.animation import PROBE_JS
    from pipeline.schemas import Theme

    source = ["Position vector from the origin to P(2,1,3).", "Differential volume: dV = dxdydz.",
              "Differential areas: dxdy, dzdy, dxdz.", "Differential length: go from P to P* using dx, dy and dz."]
    plans = [vector_scenes.infer(line, line) for line in source]
    title = "Vector Algebra"
    theme = Theme()
    clip = {"audio": b"", "extension": "mp3", "voice": 7, "marks": {}, "cues": []}
    frames = {n: illustrated_video.math_scene(title, plan, []) for n, plan in enumerate(plans, 1)}
    assert all("SS_GEOMETRY(" in code for code in frames.values())
    html = video_render.page(title, theme, [clip] * len(plans), {}, frames, {}, [], capture=True, illustrated=True)
    with LayoutChecker() as browser:
        if not browser.available:
            pytest.skip("needs a browser")
        probe = browser.probe_page(html, PROBE_JS, [len(plans)])
    checks = video.stage_check(probe, len(plans), [title, *source, "2 1 3"], .8, theme, "")
    assert checks["status"] == "pass", checks["findings"]
    visible = [{o.get("text") for o in f["objects"]} for f in probe["frames"] if f["end"]]
    assert {"P(2, 1, 3)", "x", "y", "z"} <= visible[0]
    assert {"dx", "dy", "dz"} <= visible[1]
    assert {"dx dy", "dx dz", "dy dz", "x", "y", "z"} <= visible[2]
    assert {"P", "P*", "dx", "dy", "dz"} <= visible[3]


@pytest.mark.parametrize(("say", "scene"), [
    ("The position vector goes from the origin to P(3,4,3).", "position"),
    ("Use the unit vectors. Move 3 units along x, 4 units along y, then 3 units along z to P(3,4,3).",
     "components"),
])
def test_the_illustrated_pipeline_builds_geometry_from_narration_and_the_next_source_page(tmp_path, say, scene):
    import json

    from pipeline import knobs, video
    from pipeline.llm import LLMResult
    from pipeline.schemas import SlideIR, Theme

    slides = [SlideIR(number=3, title="Position vector"),
              SlideIR(number=4, title="Origin to Point", elements=[{"id": "p", "kind": "text", "text": say}])]
    spec = {"title": "Vector Algebra", "sections": [{"heading": "Position vector", "component": "text",
                                                      "text": say, "source_slides": [3]}]}
    def ask(system, user, context):
        data = {"beats": {}} if context["mode"] == "video_math_scenes" else {
            "beats": [{"section": 1, "say": say}]}
        return LLMResult(text=json.dumps(data))
    settings = knobs.validate({"video_animation": "illustrated", "video_voice": "mock", "video_director": False,
                               "video_mp4": False, "video_ai_images": False, "video_online_art": False})
    record = video.make_chapter(tmp_path, spec["title"], spec, slides, Theme(), settings, {}, None, ask)
    assert record["has_player"], record["checks"]
    assert record["measure"][0]["scene"] == f"geometry {scene}"
    assert next(c for c in record["checks"] if c["name"] == "geometry")["status"] == "pass"
    animation = json.loads((tmp_path / "animation.json").read_text(encoding="utf-8"))
    assert "SS_GEOMETRY(" in animation["fallbacks"]["1"]
    if scene == "components":
        timing = next(c for c in record["checks"] if c["name"] == "component_timing")
        assert timing["status"] == "warn"
        assert timing["scenes"][0]["source"] == "estimated word timings"


def test_the_geometry_section_does_not_use_an_image_slot_or_shift_beat_numbers():
    from pipeline import video_visuals

    spec = {"sections": [{"heading": "Volume"}, {"heading": "Field example"}]}
    beats = [{"section": 1, "say": "Build the differential volume."},
             {"section": 2, "say": "Compare the field example."}]
    assert video_visuals.anchor_requests(spec, beats, {}, 1, skip_sections={1})[0][1]["beat"] == 2


def test_components_wait_for_spoken_values_even_late_in_the_clip():
    scene = {"scene": "components", "point": [3, -4, 3]}
    words = [
        ("x", .5, .6), ("unit vectors", 1.0, 1.4), ("ax", 2.0, 2.3), ("ay", 3.0, 3.3),
        ("3", 6.94, 7.3), ("a x", 7.3, 7.7),
        ("minus", 7.9, 8.1), ("four", 8.1, 8.3), ("units along the y axis", 8.3, 8.8),
        ("plus", 9.1, 9.2), ("3", 9.2, 9.45), ("az", 9.45, 9.9),
        ("Connect", 10.2, 10.4), ("the origin to the point", 10.4, 11.1),
    ]
    cue = vector_scenes.component_cues(scene, {"voice": 11.3, "words": words})
    assert cue["source"] == "word timings"
    assert cue["components"] == pytest.approx([6.94, 8.1, 9.2])
    assert cue["resultant"] == pytest.approx(10.2)


def test_caption_only_replay_waits_for_the_caption_with_the_numeric_terms():
    scene = {"scene": "components", "point": [3, 4, 3]}
    cue = vector_scenes.component_cues(scene, {
        "voice": 10.368,
        "cues": [
            {"at": 3.21, "end": 6.94, "text": "equals rx ax plus ry ay plus rz az equals"},
            {"at": 6.94, "end": 10.368, "text": "3 ax plus 4 ay plus 3 az"},
        ],
    })
    assert cue["source"] == "caption timing"
    assert cue["components"] == pytest.approx([6.94, 6.94, 6.94])
    assert cue["resultant"] == pytest.approx(10.368)


def test_vector_inference_reads_a_narrated_walk_and_checks_the_whole_point():
    line = "Use the unit vectors. Move 3 units along x, minus 4 units along y, then 3 units along z."
    assert vector_scenes.infer(line, "Position vector to P(3,-4,3)")["point"] == [3, -4, 3]
    assert vector_scenes.infer(line, "Position vector to P(3,4,3)") == {}


@pytest.mark.parametrize("point", [[3, 4, 3], [-2, 4, -3]])
def test_the_component_diagram_reveals_each_term_on_its_cue(point):
    from pipeline import illustrated_video, video, video_render
    from pipeline.checks import LayoutChecker
    from pipeline.checks.animation import PROBE_JS
    from pipeline.schemas import Theme

    plan = {"scene": "components", "point": point,
            "component_cues": {"components": [2, 4, 6], "resultant": 8}}
    clip = {"audio": b"", "extension": "mp3", "voice": 8, "marks": {}, "cues": []}
    title = "Vector components"
    theme = Theme()
    html = video_render.page(title, theme, [clip], {}, {1: illustrated_video.math_scene(title, plan, [])},
                             {}, [], capture=True, illustrated=True)
    with LayoutChecker() as browser:
        if not browser.available:
            pytest.skip("needs a browser")
        probe = browser.probe_page(html, PROBE_JS, [1])
        terms = browser.probe_page(html, '''() => {
          document.getElementById('cover').hidden = true;
          seek(BEATS.findIndex(b => b.id === 'b1'), false);
          return [1.8, 2.4, 4.4, 6.4, 8.4].map(t => {
            evalTo(t);
            return Array.from(document.querySelectorAll('#scene [data-lines] text'))
              .filter(el => Number(getComputedStyle(el).opacity) > .9)
              .map(el => el.textContent.trim()).filter(text => text !== 'Vector components');
          });
        }''', None)
    checks = video.stage_check(probe, 1, [title, ''.join(f"{n} " for n in point)], .8, theme, "")
    assert checks["status"] == "pass", checks["findings"]
    x = f"{point[0]} ax".replace("-", "\u2212")
    y = "+ 4 ay"
    z = "+ 3 az" if point[-1] > 0 else "\u2212 3 az"
    assert probe["ends"] == pytest.approx([8.6])
    assert terms == [[], [x], [x, y], [x, y, z], ["r =", x, y, z]]


def test_differential_reveals_follow_spoken_axes_even_late_in_the_scene():
    scene = {"scene": "differential volume", "axes": ["x","y","z"]}
    cues = [("d", 6.0, 6.1), ("x", 6.1, 6.3), ("dy", 7.1, 7.4), ("d z", 8.1, 8.4)]
    media = {"voice": 9.0, "words": cues}
    assert vector_scenes.spoken_geometry_steps(scene, media) == [6.0, 7.1, 8.1]
    assert vector_scenes.timing(scene, media)[:3] == [6.0, 7.1, 8.1]
    assert vector_scenes.spoken_geometry_steps(scene, dict(media, estimated_timing=True)) == []
