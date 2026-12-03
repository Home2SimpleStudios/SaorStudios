"""The saor-shorts skill: its helper script (transcript parsing, caption chunking; no FFmpeg needed), and its
default style, layouts and field names checked against the real commands so the skill cannot drift from them."""

import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

from saor.core.registry import REGISTRY
from saor.core.schema import validate
from conftest import put_asset

SKILL = Path(__file__).resolve().parents[1] / "skills" / "saor-shorts"
SCRIPT = SKILL / "scripts" / "shorts.py"
STYLE = SKILL / "assets" / "caption-style.json"
spec = importlib.util.spec_from_file_location("shorts", SCRIPT)
shorts = importlib.util.module_from_spec(spec)
spec.loader.exec_module(shorts)

RESTREAM = """00:00:02 [Speaker 1]
Hello, everyone.
00:00:03 [Speaker 1]
Welcome to another episode of the show.

00:00:19 [Speaker 2]
Yeah.
00:00:19 [Speaker 2]
It's been it's been quite a busy month.
00:00:24 [Speaker 2]
So got a few gigs over there.
"""

SRT = """1
00:00:01,000 --> 00:00:03,500
Hello there.

2
00:00:04,000 --> 00:00:06,000
Second line
wrapped.
"""

VTT = """WEBVTT

00:01.000 --> 00:02.500
<v Jane>First cue.

00:00:03.000 --> 00:00:05.000 align:start
Jane: Second cue.
"""


def write(tmp_path, name, text):
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def test_parse_time():
    assert shorts.parse_time("75") == 75
    assert shorts.parse_time("1:15") == 75
    assert shorts.parse_time("01:01:15.25") == 3675.25
    assert shorts.parse_time("00:01:15,250") == 75.25


def test_restream_lines_get_ends_and_turns(tmp_path):
    lines = shorts.read_transcript(write(tmp_path, "t.txt", RESTREAM))
    assert [l["speaker"] for l in lines] == ["Speaker 1"] * 2 + ["Speaker 2"] * 3
    assert lines[0]["end"] == 3            # ends where the next line starts
    yeah, busy = lines[2], lines[3]        # two lines share the 00:00:19 stamp
    assert yeah["start"] == 19 and yeah["end"] == busy["start"] < 24
    assert busy["end"] <= 24
    assert lines[2]["turn"] == lines[3]["turn"] != lines[0]["turn"]


def test_srt_and_vtt(tmp_path):
    srt = shorts.read_transcript(write(tmp_path, "t.srt", SRT))
    assert [(l["start"], l["end"], l["text"]) for l in srt] == [(1, 3.5, "Hello there."), (4, 6, "Second line wrapped.")]
    vtt = shorts.read_transcript(write(tmp_path, "t.vtt", VTT))
    assert [l["text"] for l in vtt] == ["First cue.", "Second cue."]
    assert vtt[1]["speaker"] == "Jane"


def test_collapse_repeats():
    assert shorts.collapse_repeats("It's been it's been quite a month") == "It's been quite a month"
    assert shorts.collapse_repeats("your your your agent") == "your agent"
    assert shorts.collapse_repeats("give me a list of give me a list of servers") == "give me a list of servers"
    assert shorts.collapse_repeats("no repeats here") == "no repeats here"


def test_split_phrases_respects_length_and_avoids_joiners():
    text = "Like, I'll show you shortly to say, you know, give me a list of servers or update a fabric."
    chunks = shorts.split_phrases(text, 32)
    assert " ".join(chunks) == text
    assert all(len(c) <= 32 for c in chunks)
    assert not any(c.split()[-1].lower() in shorts.JOINERS for c in chunks[:-1])


def test_captions_batch_is_relative_to_from(tmp_path):
    path = write(tmp_path, "t.txt", RESTREAM)
    style = write(tmp_path, "style.json", json.dumps({"x": 540, "y": 1180, "style": {"fontSize": 58}}))
    def batch(*extra):
        out = subprocess.run([sys.executable, str(SCRIPT), "captions", str(path), "--from", "19", "--to", "30",
                              "--upper", "--style", str(style), "--track", "t_caps", *extra],
                             capture_output=True, text=True, check=True).stdout
        return [c["params"] for c in json.loads(out)["commands"]]

    caps = batch()                                         # "Yeah." is filler: dropped
    assert caps[0]["content"].startswith("IT'S BEEN QUITE") and 0 < caps[0]["start"] < 1
    assert caps[0]["trackId"] == "t_caps" and caps[0]["y"] == 1180
    assert "IT'S BEEN IT'S BEEN" not in " ".join(c["content"] for c in caps)
    starts = [c["start"] for c in caps]
    assert starts == sorted(starts)
    kept = batch("--keep-filler")
    assert kept[0]["content"] == "YEAH." and kept[0]["start"] == 0
    assert kept[0]["duration"] >= 0.7                      # a readable minimum


# ------------------------------------------------------------------ the skill against the real commands

def safe_area():
    """The safe area SKILL.md tells agents to keep text and faces in: 'x L-R, y T-B'."""
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    match = re.search(r"\*\*x (\d+)-(\d+), y (\d+)-(\d+)\*\*", text)
    assert match, "SKILL.md must state the safe area as **x L-R, y T-B**"
    return dict(zip(("left", "right", "top", "bottom"), map(int, match.groups())))


def check(name, params):
    spec = REGISTRY.get(name)
    assert spec, f"unknown command {name}"
    assert validate(spec["params"], params) == [], (name, params)


async def vertical(store):
    await store.execute("update_project", {"width": 1080, "height": 1920})


async def test_default_caption_style_stays_inside_the_safe_area(store):
    await vertical(store)
    safe, style = safe_area(), json.loads(STYLE.read_text(encoding="utf-8"))
    longest = "THE BUILD BROKE ON FRIDAY NIGHT,"                  # 32 characters, the caption limit
    r = await store.execute("add_text", {**style, "content": longest, "start": 0, "duration": 2, "id": "cap"})
    box, size = r["box"], style["style"]
    assert box["left"] >= safe["left"] and box["left"] + box["width"] <= safe["right"], box
    assert box["top"] >= safe["top"] and box["top"] + box["height"] <= safe["bottom"], box
    assert box["height"] <= 2 * size["fontSize"] * size["lineHeight"] + 1, "a 32-character caption must fit 2 lines"


async def test_style_file_and_caption_batch_match_the_command_schemas(store, tmp_path):
    style = json.loads(STYLE.read_text(encoding="utf-8"))
    check("add_text", {**style, "content": "X", "start": 0, "duration": 1})
    transcript = tmp_path / "t.txt"
    transcript.write_text(RESTREAM, encoding="utf-8")
    out = subprocess.run([sys.executable, str(SCRIPT), "captions", str(transcript), "--from", "2", "--to", "30",
                          "--upper", "--style", str(STYLE), "--track", "t_caps"],
                         capture_output=True, text=True, check=True).stdout
    batch = json.loads(out)
    check("batch", batch)
    for item in batch["commands"]:
        check(item["name"], item["params"])
    await vertical(store)
    await store.execute("add_track", {"id": "t_caps"})
    r = await store.execute("batch", batch)                     # it runs as printed
    assert len(r["results"]) == len(batch["commands"])


def test_fields_the_skill_tells_agents_to_send_exist():
    """SKILL.md and layouts.md name these fields; each must be accepted where the skill uses it."""
    patch = REGISTRY.get("update_clip")["params"]["properties"]["patch"]
    assert validate(patch, {"crop": {"left": 0.5, "right": 0, "top": 0.2, "bottom": 0.1907},
                            "transitionOut": {"type": "fade", "duration": 0.4}, "muted": True,
                            "audioFadeIn": 0.05, "audioFadeOut": 0.05, "volume": 0.12}) == []
    check("add_text", {"content": "NAME  ·  ROLE", "start": 0, "duration": 6, "x": 540, "y": 490,
                       "style": {"fontFamily": "Inter", "fontSize": 27, "fontWeight": 600, "color": "#ffffff",
                                 "align": "center", "lineHeight": 1.2, "boxWidth": 840,
                                 "background": {"color": "#000000b8", "padding": 13, "radius": 10},
                                 "stroke": {"color": "#000000", "width": 9},
                                 "shadow": {"color": "#000000b0", "offsetX": 0, "offsetY": 6, "blur": 14}}})
    check("set_transition", {"clipId": "chip", "which": "out", "type": "fade", "duration": 0.4})
    check("update_project", {"width": 1080, "height": 1920, "backgroundColor": "#0b0f17"})
    for doc in ("SKILL.md", "references/layouts.md", "references/restream.md"):
        text = (SKILL / doc).read_text(encoding="utf-8")
        for field in re.findall(r"`(audioFade(?:In|Out)|transition(?:In|Out)|boxWidth|lineHeight|backgroundColor|"
                                r"trimStart|outputPath)`", text):
            assert field in json.dumps({n: REGISTRY.get(n)["params"] for n in
                                        ("add_clip", "add_text", "update_clip", "update_project", "export_video")}), field


async def test_layout_a_numbers_give_the_boxes_layouts_md_promises(store):
    """layouts.md A: two halves of a 1920x1080 side-by-side feed stacked in a 1080x1920 frame."""
    await vertical(store)
    put_asset(store, width=1920, height=1080, duration=600.0)
    top = await store.execute("add_clip", {"assetId": "asset_1", "id": "guest", "start": 0, "duration": 5, "props": {
        "scale": 2, "crop": {"left": 0.5, "right": 0, "top": 0.2, "bottom": 0.1907}, "x": 0, "y": 804.5}})
    bottom = await store.execute("add_clip", {"assetId": "asset_1", "id": "host", "start": 0, "duration": 5, "props": {
        "scale": 2, "crop": {"left": 0, "right": 0.5, "top": 0.2, "bottom": 0.1907}, "x": 1080, "y": 1544.5}})
    assert top["box"] == {"left": 0, "top": 440, "width": 1080, "height": 740.3}
    assert bottom["box"] == {"left": 0, "top": 1180, "width": 1080, "height": 740.3}


def test_captions_drop_filler_and_flag_weak_starts(tmp_path):
    transcript = tmp_path / "t.txt"
    transcript.write_text("""00:00:10 [Speaker 2]
And then the release went out.
00:00:13 [Speaker 2]
Right?
00:00:14 [Speaker 2]
So the thing that...
00:00:16 [Speaker 2]
The rollback took four minutes.
""", encoding="utf-8")
    run = subprocess.run([sys.executable, str(SCRIPT), "captions", str(transcript), "--from", "10", "--to", "20"],
                         capture_output=True, text=True, check=True)
    texts = [c["text"] for c in json.loads(run.stdout)]
    assert "Right?" not in texts and texts[-1] == "The rollback took four minutes."
    assert "first caption starts 'And then" in run.stderr      # not the start of a sentence that stands alone
    assert "'So the thing that...' trails off" in run.stderr
    assert shorts.is_filler("Mhmm. You know?") and not shorts.is_filler("Yes.")


def test_captions_never_overlap_after_rounding(tmp_path):
    rows = []
    for k in range(60):                    # many lines sharing stamps: lengths that do not divide evenly
        rows += [f"00:00:{10 + k // 3:02d} [Speaker 1]", " ".join(["word"] * (3 + k % 7)) + "."]
    transcript = tmp_path / "t.txt"
    transcript.write_text("\n".join(rows) + "\n", encoding="utf-8")
    out = subprocess.run([sys.executable, str(SCRIPT), "captions", str(transcript), "--from", "10.0137",
                          "--to", "31", "--style", str(STYLE), "--track", "t_caps"],
                         capture_output=True, text=True, check=True).stdout
    params = [c["params"] for c in json.loads(out)["commands"]]
    for a, b in zip(params, params[1:]):
        assert a["start"] + a["duration"] <= b["start"] + 1e-6, (a, b)


async def test_caption_band_in_layouts_md_matches_the_style_and_clears_faces(store):
    """layouts.md A promises a caption band on the seam and face limits outside it; the default style must keep it."""
    text = (SKILL / "references" / "layouts.md").read_text(encoding="utf-8")
    two = re.search(r"\*\*y (\d+)-(\d+)\*\* for two lines, or y (\d+)-(\d+) for one", text)
    chin = re.search(r"\*\*chin ends above y (\d+)\*\*", text)
    head = re.search(r"\*\*head starts below y (\d+)\*\*", text)
    eyes = re.search(r"y (\d+)-(\d+) in the upper panel and y (\d+)-(\d+) in the lower one", text)
    assert two and chin and head and eyes, "layouts.md A must state the caption band, chin/head limits and eye lines"
    band2, band1 = tuple(map(int, two.groups()[:2])), tuple(map(int, two.groups()[2:]))
    await vertical(store)
    style = json.loads(STYLE.read_text(encoding="utf-8"))
    assert style["y"] == 1180                                     # captions sit on layout A's seam
    for content, (top, bottom) in (("THE BUILD BROKE ON FRIDAY NIGHT,", band2), ("THE BUILD BROKE", band1)):
        box = (await store.execute("add_text", {**style, "content": content, "start": 0, "duration": 1}))["box"]
        assert top - 1 <= box["top"] and box["top"] + box["height"] <= bottom + 1, (content, box)
    assert int(chin.group(1)) <= band2[0] and int(head.group(1)) >= band2[1]
    up_lo, up_hi, low_lo, low_hi = map(int, eyes.groups())
    assert 440 < up_lo <= up_hi < int(chin.group(1))              # upper eyes inside the upper panel, above the band
    assert int(head.group(1)) < low_lo <= low_hi <= safe_area()["bottom"]   # lower eyes below the band, in the safe area


def test_get_audio_levels_as_the_skill_describes_it():
    """The skill tells agents to call get_audio_levels with these parameters and to read it this way."""
    from saor.render import levels
    spec = REGISTRY.get("get_audio_levels")
    assert spec, "the skill names get_audio_levels, which must be a real command"
    props = spec["params"]["properties"]
    for name in ("start", "end", "window", "trackIds", "clipIds"):
        assert name in props, name
    # Every JSON call in the skill's files is valid against the real schema.
    calls = []
    for path in [SKILL / "SKILL.md", *sorted((SKILL / "references").glob("*.md"))]:
        for block in re.findall(r"```json\n(.*?)```", path.read_text(encoding="utf-8"), re.S):
            value = json.loads(block)
            if value.get("name") == "get_audio_levels":
                calls.append(value["arguments"])
                check("get_audio_levels", value["arguments"])
    assert calls, "references/sound.md shows get_audio_levels calls"
    # The facts sound.md states about the result.
    sound = (SKILL / "references" / "sound.md").read_text(encoding="utf-8")
    assert levels.COLUMNS == ["time", "peak", "rms"] and "`[time, peak, rms]`" in sound
    assert levels.FLOOR_DB == -100 and "-100 = silence" in sound
    assert levels.MAX_ROWS == 200 and "At most 200 rows" in sound
    assert levels.DEFAULT_WINDOW == 0.5 and "default 0.5" in sound
    assert levels.MIN_RANGE == 0.01 and "smallest 0.01" in sound
    # SKILL.md names it where cuts are made (3), in the sound section (6) and in the checks (7).
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    sections = {n: text.split(f"\n## {n}. ")[1].split("\n## ")[0] for n in (3, 6, 7)}
    for number, section in sections.items():
        assert "`get_audio_levels`" in section, f"section {number}"
    # The cut check (section 3) and the level-jump check (section 6) say what sound.md says.
    for phrase in ("`window` 0.02", "0.2 s or more", "20 dB or more", "first 0.5 s", "last 0.5 s"):
        assert phrase in sections[3], phrase
    assert "0.2 s or more" in sound and "20 dB or more" in sound and "First 0.5 s" in sound and "Last 0.5 s" in sound
    assert "12 dB" in sections[6] and "12 dB" in sound and "3 s" in sections[6] and "3 s each side" in sound
