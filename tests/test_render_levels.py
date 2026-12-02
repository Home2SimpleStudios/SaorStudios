"""get_audio_levels: peak and RMS per window of the export's own mix, measured on tones of known level."""

import json
import math
import subprocess

import mcp_types as types
import pytest

import saor.render.commands as render_commands
from saor.core import timing
from saor.render.levels import MAX_ROWS, audio_levels, choose_window
from conftest import expect_error
from test_mcp import app, connected  # noqa: F401  (the app fixture and the MCP client)
from test_render_support import FFMPEG, add_asset, add_clip, add_track, media, needs_ffmpeg, new_project, shape_clip  # noqa: F401

pytestmark = needs_ffmpeg
PEAK = 20 * math.log10(0.5)                  # the 1 kHz test tones have amplitude 0.5: -6.02 dBFS
RMS = 20 * math.log10(0.5 / math.sqrt(2))    # -9.03 dBFS
TOL = 0.1                                    # dB; levels are reported to one decimal


def db(ratio):
    return 20 * math.log10(ratio)


def tone(project, media, track=None, name="stereo", **fields):
    """A clip of the 4 s 1 kHz tone (amplitude 0.5) on `track` (a new one by default)."""
    asset = next((a for a in project["assets"] if a["path"] == str(media[name])), None) or \
        add_asset(project, media[name], "audio", duration=4.0, has_video=False, has_audio=True)
    return add_clip(project, track if track is not None else add_track(project), "audio", asset, **fields)


def rows(result):
    return {row[0]: (row[1], row[2]) for row in result["levels"]}


def assert_rows(result, times, peak, rms, tol=TOL):
    got = rows(result)
    for t in times:
        assert got[t][0] == pytest.approx(peak, abs=tol) and got[t][1] == pytest.approx(rms, abs=tol), (t, got[t])


async def levels(store, project, **params):
    store.project = project
    return await store.execute("get_audio_levels", params)


# ------------------------------------------------------------------ levels

async def test_known_level_of_a_stereo_and_a_mono_tone(store, media):
    for name in ("stereo", "mono"):                       # mono is duplicated to both channels at full level
        project = new_project()
        tone(project, media, name=name, duration=3.0)
        result = await levels(store, project)
        assert (result["start"], result["end"], result["window"], result["columns"]) == (0, 3.0, 0.5,
                                                                                          ["time", "peak", "rms"])
        assert [row[0] for row in result["levels"]] == [0.0, 0.5, 1.0, 1.5, 2.0, 2.5]
        assert_rows(result, [0.0, 0.5, 1.0, 1.5, 2.0, 2.5], PEAK, RMS, tol=0.15)
        assert "warnings" not in result


async def test_a_volume_step_reads_20_log10_of_the_ratio(store, media):
    """The cold-start task: music at 0.6, then the same source at 0.15 from 2 s (back to back)."""
    project = new_project()
    track = add_track(project)
    tone(project, media, track, duration=2.0, volume=0.6)
    tone(project, media, track, start=2.0, trimStart=2.0, duration=2.0, volume=0.15)
    result = await levels(store, project)
    assert_rows(result, [0.0, 0.5, 1.0, 1.5], PEAK + db(0.6), RMS + db(0.6))
    assert_rows(result, [2.0, 2.5, 3.0, 3.5], PEAK + db(0.15), RMS + db(0.15))
    loud, low = rows(result)[1.5][1], rows(result)[2.0][1]
    assert loud - low == pytest.approx(12.0, abs=TOL)       # 20*log10(0.6/0.15)


@pytest.mark.parametrize("fades", [{"audioFadeIn": 1.0}, {"audioFadeOut": 1.5}])
async def test_fades_follow_the_audio_gain_window_by_window(store, media, fades):
    project = new_project()
    clip = tone(project, media, duration=3.0, **fades)
    result = await levels(store, project, window=0.1)
    assert len(result["levels"]) == 30
    for t, peak, rms in result["levels"]:
        gains = [timing.audio_gain(clip, t + (i + 0.5) / 1000 * 0.1) for i in range(1000)]
        want = RMS + 10 * math.log10(sum(g * g for g in gains) / len(gains))
        assert rms == pytest.approx(want, abs=0.3 if want > -30 else 0.6), (t, rms, want)
    ramp = [r[2] for r in result["levels"]]
    ramp = ramp[:10] if "audioFadeIn" in fades else ramp[15:]
    steps = [b - a for a, b in zip(ramp, ramp[1:])]
    assert all(s > 0 for s in steps) if "audioFadeIn" in fades else all(s < 0 for s in steps)


async def test_a_silent_stretch_reads_minus_100_and_small_windows_find_its_edges(store, media):
    """A cut at 1.0 s and the next clip at 1.1 s, read in 0.02 s windows from 0.9 s (timeline times)."""
    project = new_project()
    track = add_track(project)
    tone(project, media, track, duration=1.0)
    tone(project, media, track, start=1.1, trimStart=1.1, duration=0.9)
    result = await levels(store, project, start=0.9, end=1.3, window=0.02)
    times = [round(0.9 + 0.02 * i, 3) for i in range(20)]
    assert [row[0] for row in result["levels"]] == times
    assert_rows(result, times[:5], PEAK, RMS)                     # 0.90 .. 0.98: the tone
    assert_rows(result, times[5:10], -100, -100, tol=0)           # 1.00 .. 1.08: nothing
    assert_rows(result, times[10:], PEAK, RMS)                    # 1.10 .. 1.28: the tone again
    coarse = await levels(store, project, window=0.5)
    assert_rows(coarse, [0.0, 0.5, 1.5], PEAK, RMS)
    assert rows(coarse)[1.0][1] == pytest.approx(RMS + 10 * math.log10(0.4 / 0.5), abs=TOL)   # 0.1 s of 0.5 silent


async def test_muted_and_hidden(store, media):
    project = new_project()
    a, b = tone(project, media, duration=2.0), tone(project, media, duration=2.0)
    assert_rows(await levels(store, project), [0.0, 1.5], PEAK + db(2), RMS + db(2))   # two tones add up
    project["tracks"][1]["muted"] = True
    assert_rows(await levels(store, project), [0.0, 1.5], PEAK, RMS)
    result = await levels(store, project, trackIds=[project["tracks"][1]["id"]], clipIds=[a["id"]])
    assert_rows(result, [0.0], PEAK, RMS)
    assert result["warnings"] == [f"track '{project['tracks'][1]['id']}' is silent here: it is muted"]
    project["tracks"][1]["muted"], b["muted"] = False, True
    result = await levels(store, project, clipIds=[b["id"]])
    assert_rows(result, [0.0, 1.5], -100, -100, tol=0)
    assert result["warnings"] == [f"clip '{b['id']}' is silent here: it is muted"]
    project["tracks"][0]["hidden"] = True                        # hidden is about the picture: it still sounds
    assert_rows(await levels(store, project), [0.0, 1.5], PEAK, RMS)


async def test_track_and_clip_filters_select_their_union(store, media):
    project = new_project()
    music = tone(project, media, duration=2.0, volume=0.5)
    speech = tone(project, media, duration=2.0)
    shape = shape_clip(project, add_track(project), 10, 10, duration=2.0)
    music_track = project["tracks"][0]["id"]
    assert_rows(await levels(store, project), [0.0], PEAK + db(1.5), RMS + db(1.5))
    assert_rows(await levels(store, project, trackIds=[music_track]), [0.0], PEAK + db(0.5), RMS + db(0.5))
    assert_rows(await levels(store, project, clipIds=[speech["id"]]), [0.0], PEAK, RMS)
    both = await levels(store, project, trackIds=[music_track], clipIds=[speech["id"], music["id"]])
    assert_rows(both, [0.0], PEAK + db(1.5), RMS + db(1.5))
    silent = await levels(store, project, clipIds=[shape["id"]], start=0.5)
    assert silent["warnings"] == [f"clip '{shape['id']}' is silent here: it is a shape clip"]


async def test_row_times_are_timeline_seconds_and_a_range_can_start_mid_fade(store, media):
    project = new_project()
    clip = tone(project, media, duration=3.0, audioFadeIn=2.0)
    result = await levels(store, project, start=1.3, end=2.9)
    assert (result["start"], result["end"]) == (1.3, 2.9)
    assert [row[0] for row in result["levels"]] == [1.3, 1.8, 2.3, 2.8]      # the last window is 0.1 s long
    gains = [timing.audio_gain(clip, 1.3 + i / 1000 * 0.5) for i in range(1000)]
    want = RMS + 10 * math.log10(sum(g * g for g in gains) / len(gains))
    assert rows(result)[1.3][1] == pytest.approx(want, abs=0.2)              # the ramp continues where it is
    assert_rows(result, [2.3, 2.8], PEAK, RMS)


async def test_a_range_past_the_end_is_cut_with_a_warning(store, media):
    project = new_project()
    tone(project, media, duration=2.0)
    result = await levels(store, project, start=1.0, end=9.0)
    assert result["end"] == 2.0 and [row[0] for row in result["levels"]] == [1.0, 1.5]
    assert result["warnings"] == ["end 9s is past the end of the timeline (2s long); measured to 2s"]


def test_window_choice():
    assert choose_window(20, None) == (0.5, False)
    assert choose_window(300, None) == (2.0, False)          # default 0.5 would give 600 rows
    assert choose_window(3600, None) == (20.0, False)
    assert choose_window(3, 0.01) == (0.02, True)
    assert choose_window(250, 1.4) == (2.0, True)            # 1.4 is whole seconds above 1 s: 1 s gives 250 rows
    assert choose_window(10, 2.4) == (2.0, False)
    assert choose_window(5, 0.03) == (0.03, False)           # 167 rows
    assert choose_window(10, 0.03) == (0.05, True)           # 334 rows -> the next 1-2-5 step


async def test_long_ranges_are_capped_at_200_rows_and_long_windows_combine_1_s_blocks(store, media):
    project = new_project()
    shape_clip(project, add_track(project), 10, 10, duration=300.0)      # a 300 s timeline, sound only at 0-3 s
    tone(project, media, duration=3.0)
    result = await levels(store, project)
    assert result["window"] == 2.0 and len(result["levels"]) == 150 and "warnings" not in result
    assert_rows(result, [0.0], PEAK, RMS)
    assert_rows(result, [2.0], PEAK, RMS + 10 * math.log10(0.5))         # 2-4 s: one second of tone, one of silence
    assert_rows(result, [4.0, 298.0], -100, -100, tol=0)
    asked = await levels(store, project, end=12, window=3)
    assert [row[0] for row in asked["levels"]] == [0.0, 3.0, 6.0, 9.0]
    assert_rows(asked, [0.0], PEAK, RMS)
    tiny = await levels(store, project, end=4, window=0.01)
    assert tiny["window"] == 0.02 and len(tiny["levels"]) == MAX_ROWS
    assert tiny["warnings"] == ["window 0.01s would give 400 rows; widened to 0.02s (at most 200 rows)"]


async def test_peaks_above_full_scale_warn_of_clipping(store, media):
    project = new_project()
    tone(project, media, duration=2.0, volume=2.0)
    tone(project, media, duration=2.0, volume=2.0)
    result = await levels(store, project)
    assert_rows(result, [0.0], PEAK + db(4), RMS + db(4))                 # amplitude 2.0: +6 dBFS
    assert result["warnings"] == ["peak above 0 dBFS in 4 window(s), loudest +6.0 dBFS at 0s: "
                                  "the export clips there; lower a volume"]


# ------------------------------------------------------------------ what is measured

async def test_the_original_media_is_measured_not_the_preview_proxy(store, services, media, tmp_path):
    """The preview plays a proxy when the browser cannot play a file; the levels, like the export,
    come from graph.media_file, which only ever opens the asset's own path."""
    project = new_project()
    clip = tone(project, media, duration=2.0)
    asset = project["assets"][0]
    asset["codecs"] = {"video": None, "audio": "wmav2"}                  # needs a proxy for the browser
    proxy = services.media.proxy_path(project["id"], asset)
    proxy.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([FFMPEG, "-v", "error", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", "4",
                    "-c:a", "aac", str(proxy)], check=True)                # a silent "proxy"
    assert services.media.playable_path(project, clip["assetId"]) == proxy
    assert_rows(await levels(store, project), [0.0, 1.5], PEAK, RMS)


async def test_batch_reads_the_level_its_own_edit_set(store, media):
    project = new_project()
    clip = tone(project, media, duration=2.0)
    store.project = project
    result = await store.execute("batch", {"commands": [
        {"name": "update_clip", "params": {"clipId": clip["id"], "patch": {"volume": 0.5}}},
        {"name": "get_audio_levels", "params": {"window": 1}},
    ]})
    assert_rows(result["results"][1], [0.0, 1.0], PEAK + db(0.5), RMS + db(0.5))


async def test_the_measurement_runs_on_a_snapshot(store, media, monkeypatch):
    project = new_project()
    tone(project, media, duration=2.0)
    store.project = project
    seen = []
    monkeypatch.setattr(render_commands, "audio_levels", lambda proj, *args: seen.append(proj) or audio_levels(proj, *args))
    await store.execute("get_audio_levels", {})
    assert seen[0] == store.project and seen[0] is not store.project
    assert seen[0]["tracks"][0]["clips"][0] is not store.project["tracks"][0]["clips"][0]


async def test_errors(store, media, tmp_path):
    await expect_error(store, "invalid_state", "get_audio_levels", {}, "timeline is empty")
    project = new_project()
    clip = tone(project, media, duration=2.0)
    store.project = project
    await expect_error(store, "invalid_state", "get_audio_levels", {"start": 2}, "start 2s is at or after the end")
    await expect_error(store, "invalid_params", "get_audio_levels", {"start": 1, "end": 1.005}, "at least 0.01s after start")
    await expect_error(store, "invalid_params", "get_audio_levels", {"window": 0}, "below the minimum 0.01")
    await expect_error(store, "not_found", "get_audio_levels", {"trackIds": ["nope"]}, "No track with id 'nope'")
    await expect_error(store, "not_found", "get_audio_levels", {"clipIds": ["nope"]}, f"Existing clip ids: {clip['id']}")
    project["assets"][0]["path"] = str(tmp_path / "gone.wav")
    await expect_error(store, "invalid_state", "get_audio_levels", {}, "is missing")


async def test_over_mcp_it_is_a_read_only_tool_that_returns_json(app, store, media):  # noqa: F811
    project = new_project()
    tone(project, media, duration=1.0)
    store.project = project
    async with connected(app) as client:
        tool = next(t for t in (await client.list_tools()).tools if t.name == "get_audio_levels")
        result = await client.call_tool("get_audio_levels", {"window": 0.5})
    assert tool.annotations.read_only_hint and not tool.annotations.destructive_hint
    assert not result.is_error
    [block] = result.content
    assert isinstance(block, types.TextContent)
    data = json.loads(block.text)
    assert data == result.structured_content and data["columns"] == ["time", "peak", "rms"]
    assert [row[0] for row in data["levels"]] == [0.0, 0.5]
