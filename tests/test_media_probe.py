"""probe(), proxy decisions and file-name helpers (no server needed)."""

import pytest
from PIL import Image

from clipwright.core.errors import CommandError
from clipwright.media import files, transcode
from clipwright.media.probe import describe, has_alpha, probe
from media_fixtures.samples import have_ffmpeg, samples

needs_ffmpeg = pytest.mark.skipif(not have_ffmpeg(), reason="ffmpeg/ffprobe not on PATH")


@pytest.fixture(scope="session")
def media(tmp_path_factory):
    return samples(tmp_path_factory.getbasetemp() / "media-samples")


@needs_ffmpeg
def test_probe_video_with_audio(media):
    info = probe(media["v.mp4"])
    assert info["kind"] == "video" and info["hasVideo"] and info["hasAudio"]
    assert (info["width"], info["height"], info["fps"]) == (160, 90, 25.0)
    assert info["duration"] == pytest.approx(2.0, abs=0.05)
    assert info["codecs"] == {"video": "h264", "audio": "aac"}
    assert info["size"] == media["v.mp4"].stat().st_size
    assert info["path"] == media["v.mp4"].resolve().as_posix()


@needs_ffmpeg
@pytest.mark.parametrize("name, kind", [("a.wav", "audio"), ("one.png", "image"), ("one.tiff", "image"),
                                        ("onef.mp4", "image"), ("anim.gif", "video"), ("silent.mp4", "video")])
def test_probe_kinds(media, name, kind):
    info = probe(media[name])
    assert info["kind"] == kind
    if kind == "image":
        assert info["duration"] is None and info["fps"] is None and (info["width"], info["height"]) == (160, 90)
    if kind == "audio":
        assert info["width"] is None and not info["hasVideo"] and info["duration"] == pytest.approx(2.0, abs=0.05)
    if name == "silent.mp4":
        assert not info["hasAudio"] and info["codecs"]["audio"] is None


@needs_ffmpeg
def test_probe_reports_transparency(media, tmp_path):
    Image.new("RGBA", (16, 16), (255, 0, 0, 128)).save(tmp_path / "see-through.png")
    assert probe(tmp_path / "see-through.png")["hasAlpha"] is True
    assert probe(media["one.png"])["hasAlpha"] is False and probe(media["v.mp4"])["hasAlpha"] is False
    assert probe(media["a.wav"])["hasAlpha"] is False
    # A WebM says it only in a tag: its pixel format reads as plain yuv420p.
    tagged = {"codec_type": "video", "codec_name": "vp9", "pix_fmt": "yuv420p", "tags": {"ALPHA_MODE": "1"}}
    assert has_alpha(tagged) and not has_alpha({**tagged, "tags": {}})


@needs_ffmpeg
def test_probe_applies_rotation(media):
    info = probe(media["rot.mp4"])
    assert (info["width"], info["height"]) == (90, 160)


@needs_ffmpeg
def test_probe_live_webm_has_no_duration(media):
    info = probe(media["live.webm"])
    assert info["kind"] == "video" and info["duration"] is None


@needs_ffmpeg
def test_probe_errors(media, tmp_path):
    with pytest.raises(CommandError) as missing:
        probe(tmp_path / "nope.mp4")
    assert missing.value.code == "invalid_params" and "File not found" in missing.value.message
    with pytest.raises(CommandError) as folder:
        probe(tmp_path)
    assert "folder" in folder.value.message
    with pytest.raises(CommandError) as garbage:
        probe(media["not-media.mp4"])
    assert garbage.value.code == "invalid_params" and "not readable media" in garbage.value.message


def test_describe_skips_cover_art_and_handles_sar(tmp_path):
    path = tmp_path / "song.mp3"
    path.write_bytes(b"x")
    info = describe({"format": {"duration": "3.5", "format_name": "mp3"}, "streams": [
        {"codec_type": "audio", "codec_name": "mp3"},
        {"codec_type": "video", "codec_name": "mjpeg", "width": 500, "height": 500,
         "disposition": {"attached_pic": 1}}]}, path)
    assert info["kind"] == "audio" and not info["hasVideo"] and info["duration"] == 3.5
    anamorphic = describe({"format": {"duration": "1"}, "streams": [
        {"codec_type": "video", "codec_name": "mpeg2video", "width": 720, "height": 576, "nb_frames": "25",
         "sample_aspect_ratio": "16:15", "avg_frame_rate": "25/1"}]}, path)
    assert (anamorphic["width"], anamorphic["height"]) == (768, 576)


def _asset(kind, path, video=None, audio=None):
    return {"kind": kind, "path": path, "codecs": {"video": video, "audio": audio}}


@pytest.mark.parametrize("asset, expected", [
    (_asset("video", "C:/a/x.mp4", "h264", "aac"), None),
    (_asset("video", "C:/a/x.webm", "vp9", "opus"), None),
    (_asset("video", "C:/a/x.mov", "h264", None), None),
    (_asset("video", "C:/a/x.MP4", "av1", "mp3"), None),
    (_asset("video", "C:/a/x.mov", "hevc", "aac"), "video"),
    (_asset("video", "C:/a/x.mov", "prores", "pcm_s16le"), "video"),
    (_asset("video", "C:/a/x.mp4", "h264", "ac3"), "video"),
    (_asset("video", "C:/a/x.mkv", "h264", "aac"), "video"),
    (_asset("video", "C:/a/x.gif", "gif"), "video"),
    (_asset("audio", "C:/a/x.mp3", None, "mp3"), None),
    (_asset("audio", "C:/a/x.wav", None, "pcm_s16le"), None),
    (_asset("audio", "C:/a/x.aiff", None, "pcm_s16be"), "audio"),
    (_asset("audio", "C:/a/x.wma", None, "wmav2"), "audio"),
    (_asset("image", "C:/a/x.png", "png"), None),
    (_asset("image", "C:/a/x.jpg", "mjpeg"), None),
    (_asset("image", "C:/a/x.tiff", "tiff"), "image"),
    (_asset("image", "C:/a/x.bmp", "bmp"), "image"),
    (_asset("image", "C:/a/x.heic", "hevc"), "image"),
    (_asset("image", "C:/a/x.mp4", "h264"), "image"),
])
def test_proxy_kind(asset, expected):
    assert transcode.proxy_kind(asset) == expected


def test_proxy_size():
    assert transcode.proxy_size(3840, 2160) == (1920, 1080)
    assert transcode.proxy_size(1080, 1920) == (1080, 1920)
    assert transcode.proxy_size(2160, 3840) == (1080, 1920)
    assert transcode.proxy_size(641, 359) == (640, 360)        # never upscaled, always even
    assert transcode.proxy_size(5000, 1000) == (1920, 384)


def test_safe_filename_and_claim_path(tmp_path):
    assert files.safe_filename("../../etc/passwd") == "passwd"
    assert files.safe_filename("C:\\Users\\x\\my clip?.mp4") == "my clip_.mp4"
    assert files.safe_filename("CON.mp4") == "_CON.mp4"
    assert files.safe_filename("...") == "media"
    first, second = files.claim_path(tmp_path, "a.mp4"), files.claim_path(tmp_path, "a.mp4")
    assert (first.name, second.name) == ("a.mp4", "a-1.mp4")


def test_filename_from_response():
    assert files.filename_from_response("https://x.org/v/clip%20one.mp4?sig=1", {}) == "clip one.mp4"
    assert files.filename_from_response("https://x.org/dl", {"content-disposition": 'attachment; filename="a b.mov"'}) \
        == "a b.mov"
    assert files.filename_from_response("https://x.org/dl", {
        "content-disposition": "attachment; filename*=UTF-8''caf%C3%A9.mp3"}) == "café.mp3"
    assert files.filename_from_response("https://x.org/", {"content-type": "video/webm"}) == "download.webm"
