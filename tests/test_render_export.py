"""Exports measured with ffprobe and decoded frames/samples: animation parity, audio, jobs, commands, routes."""

import asyncio
import base64
import math
import subprocess
import time
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI

import saor.render

from saor.core import timing
from saor.core.errors import CommandError
from saor.render.graph import audio_channels, build_graph
from saor.server.app import create_app
from conftest import BASE_URL
from test_render_support import (add_asset, add_clip, add_track, assert_box, audio_samples, bright_bbox,  # noqa: F401
                                 colour_names, media, needs_ffmpeg, new_project, png_image, probe, rms,
                                 rotated_bounds, shape_clip, video_frames)

pytestmark = needs_ffmpeg
TONE_RMS = 0.5 / math.sqrt(2)     # the 1 kHz test tones have amplitude 0.5


async def wait_job(services, job_id, timeout=120):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        job = services.jobs.get(job_id)
        if job["status"] in ("done", "failed", "cancelled"):
            return dict(job)
        await asyncio.sleep(0.05)
    raise AssertionError(f"export {job_id} did not finish: {services.jobs.get(job_id)}")


async def export(store, project, **params):
    store.project = project
    result = await store.execute("export_video", params)
    job = await wait_job(store.services, result["jobId"])
    assert job["status"] == "done", job
    return Path(result["outputPath"]), job


def streams(info, kind):
    return [s for s in info["streams"] if s["codec_type"] == kind]


def white_box_project(seconds=3.0):
    project = new_project()
    shape_clip(project, add_track(project), 80, 40, duration=seconds)
    return project


# ------------------------------------------------------------------ formats

async def test_mp4_export_streams_size_fps_duration_and_faststart(store, media):
    project = white_box_project()
    asset = add_asset(project, media["stereo"], "audio", duration=4.0, has_video=False, has_audio=True)
    add_clip(project, add_track(project), "audio", asset, duration=3.0)
    path, job = await export(store, project)
    assert job["progress"] == 1.0 and job["outputPath"] == str(path) and job["error"] is None
    assert path.parent == store.services.workspace.exports_dir and path.name.startswith("Render test-")
    info = probe(path)
    (video,), (audio,) = streams(info, "video"), streams(info, "audio")
    assert (video["codec_name"], video["pix_fmt"], video["width"], video["height"]) == ("h264", "yuv420p", 320, 180)
    assert video["avg_frame_rate"] == "10/1" and int(video["nb_frames"]) == 30
    assert (audio["codec_name"], audio["sample_rate"], audio["channels"]) == ("aac", "48000", 2)
    assert abs(float(info["format"]["duration"]) - 3.0) < 0.05
    data = path.read_bytes()
    assert data.find(b"moov") < data.find(b"mdat")     # +faststart


async def test_webm_and_gif_exports(store, media):
    project = white_box_project(2.0)
    path, _ = await export(store, project, format="webm", width=160, quality="low")
    info = probe(path)
    assert [s["codec_name"] for s in info["streams"]] == ["vp9", "opus"]
    assert (info["streams"][0]["width"], info["streams"][0]["height"]) == (160, 90)
    assert abs(float(info["format"]["duration"]) - 2.0) < 0.05
    path, job = await export(store, project, format="gif")
    info = probe(path)
    assert [s["codec_name"] for s in info["streams"]] == ["gif"] and job["fps"] == 15
    assert len(video_frames(path, (320, 180))) == 30
    with pytest.raises(CommandError) as err:
        await store.execute("export_video", {"format": "gif", "fps": 60})
    assert err.value.code == "invalid_params"


async def test_range_export_and_odd_width(store):
    project = white_box_project()
    project["tracks"][0]["clips"][0]["keyframes"] = {
        "x": [{"time": 0, "value": 40, "easing": "linear"}, {"time": 3, "value": 280, "easing": "linear"}]}
    path, job = await export(store, project, start=1.0, end=2.0, width=321)
    info = probe(path)
    video = streams(info, "video")[0]
    assert int(video["nb_frames"]) == 10 and video["width"] == 320 and job["width"] == 320
    first = video_frames(path, (320, 180))[0]
    state = timing.resolve_visual(project["tracks"][0]["clips"][0], 1.0, project)
    assert_box(bright_bbox(first), rotated_bounds({"width": 80, "height": 40}, state), tol=2)


async def test_export_errors(store, media, tmp_path):
    with pytest.raises(CommandError) as err:
        await store.execute("export_video", {})
    assert err.value.code == "invalid_state" and "empty" in err.value.message
    store.project = white_box_project()
    with pytest.raises(CommandError) as err:
        await store.execute("export_video", {"start": 2, "end": 2})
    assert err.value.code == "invalid_state"
    with pytest.raises(CommandError) as err:
        await store.execute("export_video", {"outputPath": "relative/out.mp4"})
    assert err.value.code == "invalid_params"
    project = white_box_project()
    asset = add_asset(project, tmp_path / "missing.mp4", "video", 64, 36, 4.0, 10)
    add_clip(project, add_track(project), "video", asset)
    store.project = project
    with pytest.raises(CommandError) as err:
        await store.execute("export_video", {})
    assert err.value.code == "invalid_state" and asset["id"] in err.value.message
    with pytest.raises(CommandError) as err:
        await store.execute("get_export_status", {"jobId": "job_99"})
    assert err.value.code == "not_found"


async def test_range_past_the_timeline_end(store):
    store.project = white_box_project(1.0)
    with pytest.raises(CommandError) as err:
        await store.execute("export_video", {"start": 3, "end": 4})
    assert err.value.code == "invalid_state"
    assert "start 3s is at or after the end of the timeline (1s long)" in err.value.message
    result = await store.execute("export_video", {"start": 0.5, "end": 4})
    assert result["warnings"] == ["end 4s is past the end of the timeline (1s long); the export ends at 1s"]
    job = await wait_job(store.services, result["jobId"])
    assert job["status"] == "done" and job["end"] == 1.0
    assert abs(float(probe(Path(result["outputPath"]))["format"]["duration"]) - 0.5) < 0.05
    result = await store.execute("export_video", {"end": 1.0000001})     # within tolerance: no warning
    assert "warnings" not in result
    await wait_job(store.services, result["jobId"])


async def test_output_path_extension_parents_and_no_overwrite(store, tmp_path):
    project = white_box_project(1.0)
    target = tmp_path / "deep" / "dir" / "clip"
    first, _ = await export(store, project, outputPath=str(target))
    assert first == target.with_name("clip.mp4") and first.is_file()
    second, _ = await export(store, project, outputPath=str(first))
    assert second == first.with_name("clip-1.mp4") and first.is_file() and second.is_file()


async def test_progress_list_and_status(store):
    published, deliver = [], store.services.jobs.publish
    store.services.jobs.publish = lambda message: (published.append(message["job"]), deliver(message))
    path, job = await export(store, white_box_project(2.0))
    status = (await store.execute("get_export_status", {"jobId": job["id"]}))["job"]
    assert status["status"] == "done" and status["progress"] == 1.0 and status["finishedAt"]
    assert status["downloadUrl"] == f"/api/exports/{job['id']}/download"
    _, job2 = await export(store, white_box_project(1.0))
    jobs = (await store.execute("list_exports", {}))["jobs"]
    assert [j["id"] for j in jobs] == [job2["id"], job["id"]]
    mine = [j for j in published if j["id"] == job["id"]]
    assert mine[0]["status"] == "queued" and "running" in [j["status"] for j in mine]
    assert mine[-1]["status"] == "done" and mine[-1]["progress"] == 1.0
    with pytest.raises(CommandError) as err:
        await store.execute("cancel_export", {"jobId": job["id"]})
    assert err.value.code == "invalid_state"


async def test_slow_cancel_kills_ffmpeg_and_removes_the_file(store, media):
    project = new_project(1920, 1080, 30)
    asset = add_asset(project, media["hd"], "video", 1920, 1080, 12.0, 30)
    add_clip(project, add_track(project), "video", asset, effects={"blur": 20})
    store.project = project
    result = await store.execute("export_video", {})
    deadline = time.monotonic() + 30
    while store.services.jobs.get(result["jobId"])["status"] != "running" and time.monotonic() < deadline:
        await asyncio.sleep(0.05)
    await asyncio.sleep(0.5)
    job = (await store.execute("cancel_export", {"jobId": result["jobId"]}))["job"]
    assert job["status"] == "cancelled"
    worker = store.services.exporter.threads[result["jobId"]]
    worker.join(timeout=15)
    assert not worker.is_alive()                 # FFmpeg really stopped: the worker waits for it to exit
    await asyncio.sleep(0.2)
    assert services_job(store, result["jobId"])["status"] == "cancelled"
    assert not Path(result["outputPath"]).exists()


async def test_server_shutdown_cancels_running_export(store, media):
    project = new_project(1920, 1080, 30)
    asset = add_asset(project, media["hd"], "video", 1920, 1080, 12.0, 30)
    add_clip(project, add_track(project), "video", asset, effects={"blur": 20})
    store.project = project
    result = await store.execute("export_video", {})
    exporter = store.services.exporter
    deadline = time.monotonic() + 30
    while result["jobId"] not in exporter._procs and time.monotonic() < deadline:
        await asyncio.sleep(0.05)
    proc = exporter._procs[result["jobId"]]
    async with saor.render.mount(FastAPI(), store.services):   # what the server enters and exits
        pass
    assert proc.poll() is not None                                    # FFmpeg was killed
    assert not exporter.threads[result["jobId"]].is_alive()
    assert not Path(result["outputPath"]).exists()                    # no partial file left
    await asyncio.sleep(0.1)
    job = services_job(store, result["jobId"])
    assert job["status"] == "cancelled" and "shut down" in job["message"]


async def test_failed_start_leaves_no_reserved_file(store, tmp_path, monkeypatch):
    store.project = white_box_project(1.0)
    monkeypatch.setattr(store.services.jobs, "create", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    with pytest.raises(CommandError):
        await store.execute("export_video", {"outputPath": str(tmp_path / "exports" / "out.mp4")})
    assert list((tmp_path / "exports").iterdir()) == []


def services_job(store, job_id):
    return store.services.jobs.get(job_id)


async def test_slow_export_10s_1080p_timing(store, media):
    project = new_project(1920, 1080, 30)
    asset = add_asset(project, media["hd"], "video", 1920, 1080, 12.0, 30)
    add_clip(project, add_track(project), "video", asset, duration=10.0)
    add_clip(project, add_track(project), "video", asset, duration=10.0, scale=0.3, x=1500, y=250,
             transitionIn={"type": "slide-left", "duration": 1})
    add_clip(project, add_track(project), "text", text={"content": "Saor Studios", "fontSize": 120}, y=900,
             duration=10.0, transitionIn={"type": "fade", "duration": 1})
    started = time.perf_counter()
    path, _ = await export(store, project)
    elapsed = time.perf_counter() - started
    print(f"\n10 s 1080p30 mp4 export (2 video layers + text): {elapsed:.1f} s")
    assert int(streams(probe(path), "video")[0]["nb_frames"]) == 300


# ------------------------------------------------------------------ animation parity

def check_frames(project, clip, frames, natural, fps=10, tol=2):
    """Every exported frame vs timing.resolve_visual: rotated bounds and brightness (white on black)."""
    checked = 0
    for n, img in enumerate(frames):
        t = n / fps
        state = timing.resolve_visual(clip, t, project) if timing.is_active(clip, t) else None
        want = rotated_bounds(natural, state) if state else (0, 0, 0, 0)
        want = (max(0, want[0]), max(0, want[1]), min(320, want[2]), min(180, want[3]))
        if want[2] <= want[0] or want[3] <= want[1] or state["opacity"] < 0.05:
            assert bright_bbox(img, 40) is None, f"frame {n}: drawn while inactive or off-screen"
            continue
        if want[2] - want[0] < 4 or want[3] - want[1] < 4:
            continue  # a sliver at the frame edge
        level = 255 * state["opacity"]
        cx, cy = round(min(max(state["x"], want[0] + 1), want[2] - 2)), round(min(max(state["y"], want[1] + 1), want[3] - 2))
        grey = img.convert("L").crop((cx - 1, cy - 1, cx + 2, cy + 2))
        mean = sum(grey.getextrema()) / 2
        assert abs(mean - level) <= 4, f"frame {n}: brightness {mean} != {level:.0f}"
        if level >= 60:
            assert_box(bright_bbox(img, level / 2), want, tol=tol)
            checked += 1
    return checked


@pytest.mark.parametrize("transition", ["fade", "zoom", "slide-left", "slide-right", "slide-up", "slide-down"])
async def test_transitions_in_exported_video_match_resolve_visual(store, transition):
    project = new_project()
    clip = shape_clip(project, add_track(project), 100, 60, start=0.3, duration=2.2, x=170, y=80,
                      transitionIn={"type": transition, "duration": 1.0},
                      transitionOut={"type": transition, "duration": 0.8})
    shape_clip(project, add_track(project), 2, 2, duration=2.8, opacity=0)   # invisible: the timeline runs on
    path, _ = await export(store, project, includeAudio=False)
    frames = video_frames(path, (320, 180))
    assert len(frames) == 28                                                 # incl. 3 frames after the clip ends
    assert check_frames(project, clip, frames, {"width": 100, "height": 60}) >= 8


async def test_keyframed_position_scale_rotation_opacity_in_exported_video(store):
    project = new_project()
    clip = shape_clip(project, add_track(project), 80, 40, start=0.2, duration=3.0, keyframes={
        "x": [{"time": 0, "value": 60, "easing": "easeInOut"}, {"time": 2.5, "value": 250, "easing": "linear"}],
        "y": [{"time": 0.5, "value": 60, "easing": "easeOut"}, {"time": 2.0, "value": 120, "easing": "hold"},
              {"time": 2.6, "value": 90, "easing": "linear"}],
        "scale": [{"time": 0, "value": 0.6, "easing": "easeIn"}, {"time": 2, "value": 1.6, "easing": "linear"}],
        "rotation": [{"time": 0, "value": 0, "easing": "linear"}, {"time": 3, "value": 135, "easing": "linear"}],
        "opacity": [{"time": 0, "value": 0.4, "easing": "linear"}, {"time": 1.5, "value": 1, "easing": "linear"}]})
    path, _ = await export(store, project, includeAudio=False)
    assert streams(probe(path), "audio") == []
    frames = video_frames(path, (320, 180))
    assert check_frames(project, clip, frames, {"width": 80, "height": 40}) >= 25


@pytest.mark.parametrize("rotation, points", [
    (0, [(100, 90), (140, 90), (180, 90), (220, 90)]),         # static and upright: overlaid without the warp
    (90, [(160, 30), (160, 70), (160, 110), (160, 150)]),      # rotated: the perspective warp
])
async def test_flipped_cropped_video_in_exported_file(store, media, rotation, points):
    """The bands video (red | green | blue | white) cropped to hide red, then flipped: the visible part is
    mirrored in place, as in test_render_frame.test_flip_x_mirrors_the_visible_part_in_place."""
    project = new_project()
    asset = add_asset(project, media["bands_video"], "video", 200, 100, duration=1.0, fps=10)
    add_clip(project, add_track(project), "video", asset, scale=0.5, rotation=rotation, flipX=True,
             crop={"left": 0.25})
    path, _ = await export(store, project, includeAudio=False)
    frames = video_frames(path, (320, 180))
    assert len(frames) == 10
    for n in (0, 5, 9):
        assert colour_names(frames[n], points) == ["black", "white", "blue", "green"], f"frame {n}"


# ------------------------------------------------------------------ audio

def render_audio(project, tmp, start=0.0):
    """Run the graph with lossless audio (PCM in MKV) and decode it."""
    out = Path(tmp) / "audio.mkv"
    argv = build_graph(project, start, timing.project_duration(project), 16, project["fps"], True, tmp)
    subprocess.run(argv + ["-c:v", "libx264", "-preset", "ultrafast", "-c:a", "pcm_f32le", str(out)], check=True)
    return audio_samples(out)


def test_audio_channels_come_from_the_asset_field(media):
    assert audio_channels({"channels": 2, "path": str(media["mono"])}) == 2   # the field wins, no ffprobe
    assert audio_channels({"path": str(media["mono"])}) == 1                  # older projects: probed


def tone_project(media, name="stereo", tracks=1, **fields):
    project = new_project()
    asset = add_asset(project, media[name], "audio", duration=4.0, has_video=False, has_audio=True)
    shape_clip(project, add_track(project), 10, 10, duration=3.0)       # fixes the duration at 3 s
    clips = [add_clip(project, add_track(project), "audio", asset, **fields) for _ in range(tracks)]
    return project, clips


def zero_crossings(samples, start, end, rate=48000):
    chunk = samples[int(start * rate):int(end * rate)]
    return sum(1 for a, b in zip(chunk, chunk[1:]) if (a < 0) != (b < 0)) / (end - start)


def test_audio_placement_silence_and_mono_duplication(media, tmp_path):
    project, _ = tone_project(media, "mono", start=1.0, duration=1.5)
    left, right = render_audio(project, tmp_path)
    assert abs(len(left) / 48000 - 3.0) < 0.03
    assert rms(left, 0.1, 0.95) < 1e-4 and rms(left, 2.55, 2.95) < 1e-4
    for ch in (left, right):                              # mono duplicated at unity gain, not -3 dB
        assert abs(rms(ch, 1.1, 2.4) - TONE_RMS) < 0.01
    onset = next(i for i, v in enumerate(left) if abs(v) > 0.01) / 48000
    assert abs(onset - 1.0) < 0.002


@pytest.mark.parametrize("volume", [0.5, 2.0])
def test_audio_volume(media, tmp_path, volume):
    project, _ = tone_project(media, volume=volume, duration=3.0)
    left, _ = render_audio(project, tmp_path)
    assert abs(rms(left, 0.5, 2.5) - TONE_RMS * volume) < 0.01


def test_audio_fades_are_linear(media, tmp_path):
    project, (clip,) = tone_project(media, duration=3.0, audioFadeIn=1.0, audioFadeOut=0.5)
    left, _ = render_audio(project, tmp_path)
    for t in (0.25, 0.5, 0.75, 1.5, 2.6, 2.75, 2.9):
        want = TONE_RMS * timing.audio_gain(clip, t)
        assert abs(rms(left, t - 0.01, t + 0.01) - want) < 0.012, t
    # A range starting inside the fade-in continues the ramp where it is.
    left, _ = render_audio(project, tmp_path, start=0.5)
    assert abs(len(left) / 48000 - 2.5) < 0.03
    for t in (0.51, 0.75, 1.5):
        want = TONE_RMS * timing.audio_gain(clip, t)
        assert abs(rms(left, t - 0.5 - 0.01, t - 0.5 + 0.01) - want) < 0.012, t


@pytest.mark.parametrize("speed", [2.0, 0.5])
def test_audio_speed_keeps_pitch_and_timeline_length(media, tmp_path, speed):
    project, _ = tone_project(media, speed=speed, duration=min(3.0, 4.0 / speed), start=0.0)
    left, _ = render_audio(project, tmp_path)
    end = min(3.0, 4.0 / speed)
    assert abs(zero_crossings(left, 0.2, end - 0.2) - 2000) < 40      # still 1 kHz
    assert abs(rms(left, 0.2, end - 0.2) - TONE_RMS) < 0.03


def test_audio_mix_sums_and_mutes(media, tmp_path):
    project, clips = tone_project(media, tracks=2, duration=3.0)
    left, _ = render_audio(project, tmp_path)
    assert abs(rms(left, 0.5, 2.5) - 2 * TONE_RMS) < 0.02          # amix normalize=0: plain sum
    project["tracks"][1]["muted"] = True
    clips[1]["muted"] = True
    left, _ = render_audio(project, tmp_path)
    assert rms(left, 0.5, 2.5) < 1e-4


def test_video_clip_audio_follows_trim_and_hidden_track(media, tmp_path):
    project = new_project()
    asset = add_asset(project, media["count"], "video", 64, 36, 4.0, 10, has_audio=True)
    track = add_track(project, hidden=True)
    add_clip(project, track, "video", asset, start=0.5, trimStart=1.0, duration=2.0)
    left, _ = render_audio(project, tmp_path)
    assert rms(left, 0.05, 0.45) < 1e-3 and rms(left, 0.6, 2.4) > 0.05


# ------------------------------------------------------------------ commands and routes

async def test_render_frame_and_list_fonts_commands(store):
    store.project = white_box_project()
    result = await store.execute("render_frame", {"time": 1.0, "width": 200})
    assert (result["width"], result["height"], result["time"]) == (200, 112, 1.0)
    img = png_image(base64.b64decode(result["image"]["data"]))
    assert img.size == (200, 112) and result["image"]["mimeType"] == "image/png"
    fonts = (await store.execute("list_fonts", {}))["fonts"]
    assert any(f["family"] == "Inter" and {"weight": 700, "italic": True} in f["styles"] for f in fonts)


@pytest.fixture
async def http(config, services):
    app = create_app(config, services)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=BASE_URL) as client:
        yield client


async def test_http_frame_fonts_and_download(http, store):
    store.project = white_box_project()
    frame = await http.get("/api/frame", params={"time": 0.5, "width": 160, "rev": 7})
    assert frame.status_code == 200 and frame.headers["content-type"] == "image/png"
    assert png_image(frame.content).size == (160, 90)
    bad = await http.get("/api/frame", params={"time": -1})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "invalid_params"
    fonts = (await http.get("/api/fonts")).json()["fonts"]
    url = next(s["url"] for f in fonts if f["family"] == "Inter" for s in f["styles"])
    font = await http.get(url)
    assert font.status_code == 200 and font.headers["content-type"] == "font/ttf" and len(font.content) > 10000
    assert (await http.get("/fonts/README.md")).status_code == 404
    assert (await http.get("/api/exports/job_404/download")).status_code == 404
    result = await store.execute("export_video", {})
    early = await http.get(f"/api/exports/{result['jobId']}/download")
    if store.services.jobs.get(result["jobId"])["status"] != "done":
        assert early.status_code == 409
    await wait_job(store.services, result["jobId"])
    done = await http.get(f"/api/exports/{result['jobId']}/download")
    assert done.status_code == 200 and "attachment" in done.headers["content-disposition"]
    assert done.content == Path(result["outputPath"]).read_bytes()
