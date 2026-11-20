"""import_html: pages drawn by a headless browser, measured pixel by pixel.

Tests that draw need FFmpeg and a Chromium-family browser and are skipped without them;
the parameter checks at the top run everywhere.
"""

import base64
import functools
import http.server
import sys
import tempfile
import threading
from pathlib import Path

import pytest
from PIL import Image

from clipwright.core.errors import CommandError
from clipwright.media import browser, html
from conftest import expect_error, undo_restores
from test_render_support import (FFMPEG, FFPROBE, assert_box, assert_colour, bbox_of, png_image, video_frame_count,
                                 video_frames)

RED, GREEN, BLUE, YELLOW, MAGENTA = (255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0), (255, 0, 255)


def _can_draw():
    try:
        browser.find_browser()
    except CommandError:
        return False
    return bool(FFMPEG and FFPROBE)


draws = pytest.mark.skipif(not _can_draw(), reason="needs FFmpeg and Chrome, Edge or Chromium")

# A 320x180 page: a red card holding a blue chip (a layer of its own), and a green box with a 6 px outline.
PAGE = """<style>
  body { margin: 0 }
  div { position: absolute }
  #card { left: 40px; top: 30px; width: 100px; height: 50px; background: #ff0000 }
  #chip { left: 10px; top: 10px; width: 20px; height: 10px; background: #0000ff }
  #glow { left: 200px; top: 100px; width: 40px; height: 20px; background: #00ff00; box-shadow: 0 0 0 6px #00ff00 }
</style>
<div id="card"><div id="chip" data-layer="chip"></div></div><div id="glow"></div>"""

# Everything here moves in a straight line, so each frame's page time can be read off the picture.
MOVING = """<style>
  body { margin: 0 }
  div, svg { position: absolute; left: 0; height: 20px }
  #css { top: 0; width: 20px; background: #ff0000; animation: slide 2s linear forwards }
  @keyframes slide { to { left: 200px } }
  #script { top: 30px; background: #0000ff }
  #late { top: 60px; width: 20px; background: #ffff00; transition: left 1s linear }
  #late.go { left: 100px }
  svg { top: 90px }
</style>
<div id="css"></div><div id="script"></div><div id="late"></div>
<svg width="320" height="20"><rect height="20" width="10" fill="#ff00ff">
  <animate attributeName="width" from="10" to="110" dur="2s" fill="freeze"/></rect></svg>
<script>
  window.renderAt = (seconds) => {
    document.getElementById('script').style.width = `${40 + seconds * 100}px`;
    document.getElementById('late').classList.toggle('go', seconds > 0.65);
  };
</script>"""


@pytest.fixture
async def small(store):
    """The store with a 320x180 project, so a page pixel is a project pixel."""
    await store.execute("update_project", {"width": 320, "height": 180})
    return store


def media_files(store):
    folder = store.services.workspace.media_dir(store.project["id"])
    return sorted(p.name for p in folder.iterdir()) if folder.exists() else []


def rgba(path):
    return Image.open(path).convert("RGBA")


# ------------------------------------------------------------ parameter checks (no browser needed)

@pytest.mark.parametrize("params, fragment", [
    ({}, "either html (the markup) or source"),
    ({"html": "<p>x</p>", "source": "C:/page.html"}, "not both"),
    ({"html": "<p>x</p>", "layers": "p", "duration": 1}, "layers are stills"),
    ({"html": "<p>x</p>", "duration": 1, "width": 321}, "even width"),
    ({"html": "<p>x</p>", "duration": 31, "fps": 30}, "at most 900"),
    ({"source": "pages/card.html"}, "not an absolute path"),
    ({"html": "<p>x</p>", "pixelRatio": 5}, "pixelRatio"),
])
async def test_parameter_errors(small, params, fragment):
    await expect_error(small, "invalid_params", "import_html", params, fragment)
    assert media_files(small) == []


async def test_missing_source_file(small, tmp_path):
    await expect_error(small, "invalid_params", "import_html", {"source": str(tmp_path / "gone.html")},
                       "file not found")


def test_names_come_from_the_source():
    assert html.default_name({"html": "<p>x</p>"}) == "html"
    assert html.default_name({"source": "C:/pages/lower third.html"}) == "lower third"
    assert html.default_name({"source": "https://example.test/cards/intro.html?v=2"}) == "intro"
    assert html.default_name({"source": "https://example.test/"}) == "example.test"


def test_browser_lookup(monkeypatch, tmp_path):
    monkeypatch.delenv(browser.ENV, raising=False)
    monkeypatch.setattr(browser, "candidates", lambda: [tmp_path / "missing", Path(__file__)])
    assert browser.find_browser() == __file__                       # the first candidate that exists
    monkeypatch.setattr(browser, "candidates", lambda: [])
    with pytest.raises(CommandError) as err:
        browser.find_browser()
    assert err.value.code == "unsupported" and browser.ENV in err.value.message
    monkeypatch.setenv(browser.ENV, str(tmp_path / "no-such-browser"))
    with pytest.raises(CommandError) as err:
        browser.find_browser()
    assert err.value.code == "unsupported" and "no-such-browser" in err.value.message


async def test_without_a_browser_the_error_says_what_to_install(small, monkeypatch):
    monkeypatch.delenv(browser.ENV, raising=False)
    monkeypatch.setattr(browser, "candidates", lambda: [])
    await expect_error(small, "unsupported", "import_html", {"html": PAGE}, "Chrome, Edge or Chromium")


@pytest.fixture
def profiles(monkeypatch):
    """The throwaway browser profile folders created during the test."""
    made, real = [], tempfile.mkdtemp

    def recording(*args, **options):
        folder = real(*args, **options)
        if "clipwright-browser-" in folder:
            made.append(folder)
        return folder

    monkeypatch.setattr(tempfile, "mkdtemp", recording)
    return made


async def test_a_browser_that_does_not_start_is_reported_with_what_it_said(small, monkeypatch, profiles):
    monkeypatch.setenv(browser.ENV, sys.executable)     # Python is no browser: it rejects the flags and exits
    error = await expect_error(small, "unsupported", "import_html", {"html": PAGE}, "did not start in headless mode")
    assert "unknown option" in error.message.lower() and browser.ENV in error.message
    assert len(profiles) == 1 and not Path(profiles[0]).exists() and media_files(small) == []


# ------------------------------------------------------------ stills and layers

@draws
async def test_still_is_the_page_with_its_transparency(small, profiles):
    result = await small.execute("import_html", {"html": PAGE, "name": "page"})
    assert len(profiles) == 1 and not Path(profiles[0]).exists()      # the browser's profile is gone again
    [asset], [placement] = result["assets"], result["placements"]
    assert (asset["kind"], asset["name"], asset["width"], asset["height"]) == ("image", "page", 320, 180)
    assert asset["hasAlpha"] and Path(asset["path"]).name == "page.png" and media_files(small) == ["page.png"]
    assert placement == {"assetId": asset["id"], "name": "page", "props": {"x": 160, "y": 90, "scale": 1}}
    picture = rgba(asset["path"])
    assert picture.getpixel((100, 70)) == (*RED, 255) and picture.getpixel((55, 45)) == (*BLUE, 255)
    assert picture.getpixel((5, 5))[3] == 0                           # nothing painted there
    assert small.project["assets"] == [asset]

    sharp = await small.execute("import_html", {"html": PAGE, "name": "page", "pixelRatio": 2})
    assert (sharp["assets"][0]["width"], sharp["assets"][0]["height"]) == (640, 360)
    assert sharp["placements"][0]["props"] == {"x": 160, "y": 90, "scale": 1}   # still fills the frame
    assert Path(sharp["assets"][0]["path"]).name == "page-1.png"      # never overwrites


@draws
async def test_layers_are_cut_to_what_they_draw_and_go_back_where_they_sat(small):
    result = await small.execute("import_html", {"html": PAGE, "name": "page", "pixelRatio": 2,
                                                 "layers": "#card, [data-layer], #glow"})
    assets = {a["name"]: a for a in result["assets"]}
    assert list(assets) == ["card", "chip", "glow"]
    assert media_files(small) == ["page-card.png", "page-chip.png", "page-glow.png"]
    assert [(a["width"], a["height"]) for a in assets.values()] == [(200, 100), (40, 20), (104, 64)]  # glow + outline
    assert rgba(assets["card"]["path"]).getpixel((40, 30)) == (*RED, 255)   # the chip is not baked into the card

    await small.execute("batch", {"commands": [
        {"name": "add_clip", "params": {"assetId": place["assetId"], "start": 0, "duration": 2,
                                        "props": place["props"]}}
        for place in result["placements"]]})
    frame = png_image((await _frame(small, 1.0))).convert("RGB")
    assert_box(bbox_of(frame, RED), (40, 30, 140, 80))
    assert_box(bbox_of(frame, BLUE), (50, 40, 70, 50))
    assert_box(bbox_of(frame, GREEN), (194, 94, 246, 126))


async def _frame(store, time):
    """PNG bytes of the composited timeline at `time`, one image pixel per project pixel."""
    result = await store.execute("render_frame", {"time": time, "width": 320})
    return base64.b64decode(result["image"]["data"])


@draws
async def test_bundled_fonts_are_available_by_family_name(small):
    page = """<style>span { position: absolute; left: 10px; font: 400 30px "IBM Plex Mono"; background: #f00 }</style>
              <span id="thin">iiii</span><span id="wide" style="top: 60px">MMMM</span>"""
    thin, wide = (await small.execute("import_html", {"html": page, "layers": "span"}))["assets"]
    assert thin["width"] == wide["width"] == 72     # 4 x 0.6 em of a monospace font; a fallback font would differ


@draws
async def test_page_file_with_neighbouring_files_and_a_ready_promise(small, tmp_path):
    Image.new("RGB", (20, 20), BLUE).save(tmp_path / "dot.png")
    (tmp_path / "lower third.html").write_text("""<!doctype html><body style="margin: 0">
        <img src="dot.png" style="position: absolute; left: 100px; top: 50px">
        <script>window.ready = new Promise((done) => setTimeout(() => {
            document.body.insertAdjacentHTML('beforeend',
                '<div style="position: absolute; left: 0; top: 0; width: 10px; height: 10px; background: #f00"></div>');
            done(); }, 300));</script>""", encoding="utf-8")
    [asset] = (await small.execute("import_html", {"source": str(tmp_path / "lower third.html")}))["assets"]
    assert asset["name"] == "lower third" and Path(asset["path"]).name == "lower third.png"
    picture = rgba(asset["path"])
    assert picture.getpixel((110, 60)) == (*BLUE, 255)      # the picture next to the page was found
    assert picture.getpixel((5, 5)) == (*RED, 255)          # drawn only after window.ready resolved


@draws
async def test_page_from_a_url(small, tmp_path):
    (tmp_path / "card.html").write_text(PAGE, encoding="utf-8")
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(tmp_path))
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            url = f"http://127.0.0.1:{server.server_address[1]}/card.html"
            [asset] = (await small.execute("import_html", {"source": url}))["assets"]
        finally:
            server.shutdown()
    assert asset["name"] == "card" and rgba(asset["path"]).getpixel((100, 70)) == (*RED, 255)
    await expect_error(small, "invalid_params", "import_html", {"source": "http://127.0.0.1:9/nothing.html"},
                       "Could not open http://127.0.0.1:9/nothing.html")


@draws
@pytest.mark.parametrize("params, fragment", [
    ({"html": PAGE, "layers": "div["}, "not a valid CSS selector"),
    ({"html": PAGE, "layers": ".nothing"}, "matches 0 element(s)"),
    ({"html": PAGE + "<div id='ghost' style='display: none'></div>", "layers": "#glow, #ghost"},
     "Layer 'ghost' draws nothing at 0 s"),
    ({"html": "<script>window.renderAt = () => { throw new Error('no scene'); }</script>", "duration": 0.2},
     "The page's script failed: Error: no scene"),
])
async def test_page_errors_leave_no_files_behind(small, params, fragment):
    await expect_error(small, "invalid_params", "import_html", params, fragment)
    assert media_files(small) == []


# ------------------------------------------------------------ video

def edges(frame, colour):
    """(left, right) of the pixels of `colour` in a frame."""
    box = bbox_of(frame, colour, tol=90)
    return box and (box[0], box[2])


@draws
async def test_video_steps_the_page_through_time(small):
    """Ten frames from 0.5 s: frame n must show page time 0.5 + n/10, whatever the drawing speed."""
    result = await small.execute("import_html", {"html": MOVING, "name": "moving", "duration": 1, "start": 0.5,
                                                 "fps": 10})
    [asset] = result["assets"]
    assert (asset["kind"], asset["width"], asset["height"], asset["fps"]) == ("video", 320, 180, 10)
    assert asset["duration"] == pytest.approx(1.0, abs=0.01) and asset["codecs"]["video"] == "h264"
    assert not asset["hasAlpha"] and Path(asset["path"]).name == "moving.mp4"
    assert result["placements"][0]["props"] == {"x": 160, "y": 90, "scale": 1}
    assert video_frame_count(asset["path"]) == 10
    for n, frame in enumerate(video_frames(asset["path"], (320, 180))):
        t = 0.5 + n / 10
        assert_colour(frame.getpixel((300, 170)), (255, 255, 255), tol=4)            # an opaque, white page
        assert edges(frame, RED)[0] == pytest.approx(100 * t, abs=1.5), f"CSS animation, frame {n}"
        assert edges(frame, BLUE)[1] == pytest.approx(40 + 100 * t, abs=1.5), f"renderAt, frame {n}"
        assert edges(frame, MAGENTA)[1] == pytest.approx(10 + 50 * t, abs=1.5), f"SVG animation, frame {n}"
        # The transition starts in the frame whose renderAt added the class (0.7 s) and runs from there.
        assert edges(frame, YELLOW)[0] == pytest.approx(max(0, 100 * (t - 0.7)), abs=1.5), f"transition, frame {n}"


@draws
async def test_transparent_video_shows_the_timeline_through_it(small):
    page = """<style>body { margin: 0 } div { position: absolute; top: 40px; width: 80px; height: 80px }</style>
              <div style="left: 20px; background: #ff0000"></div>
              <div style="left: 200px; background: rgba(255, 255, 255, 0.5)"></div>"""
    [asset] = (await small.execute("import_html", {"html": page, "name": "overlay", "duration": 0.5, "fps": 10,
                                                   "transparent": True}))["assets"]
    assert (asset["kind"], asset["codecs"]["video"], asset["hasAlpha"]) == ("video", "vp9", True)
    assert Path(asset["path"]).name == "overlay.webm"
    await small.execute("batch", {"commands": [
        {"name": "add_shape", "params": {"kind": "rect", "width": 320, "height": 180, "fill": "#0000ff",
                                         "start": 0, "duration": 0.5}},
        {"name": "add_track", "params": {"id": "over"}},
        {"name": "add_clip", "params": {"assetId": asset["id"], "trackId": "over", "start": 0}}]})
    frame = png_image(await _frame(small, 0.2))
    assert_colour(frame.getpixel((160, 20)), BLUE, tol=6)                 # the page painted nothing here
    assert_colour(frame.getpixel((60, 80)), RED, tol=12)                  # opaque red (VP9 is lossy)
    assert_colour(frame.getpixel((240, 80)), (128, 128, 255), tol=12)     # half-transparent white over blue


# ------------------------------------------------------------ as a project edit

@draws
async def test_undo_and_batch(small):
    result = await undo_restores(small, "import_html", {"html": PAGE, "layers": "#card"})
    assert [a["name"] for a in small.project["assets"]] == ["card"]
    assert Path(result["assets"][0]["path"]).is_file()                    # undo keeps the file
    batch = await small.execute("batch", {"commands": [{"name": "import_html", "params": {"html": PAGE}},
                                                       {"name": "list_assets", "params": {}}]})
    assert [a["name"] for a in batch["results"][1]["assets"]] == ["card", "html"]
    assert [e["summary"] for e in small.activity if e["name"] == "import_html"] == ["Drew HTML: card"]
