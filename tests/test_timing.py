"""The Python reference maths against the shared vectors (JS: tests/js/timing.test.js)."""

import json
import math
from pathlib import Path

import pytest

from clipwright.core import timing

CASES = json.loads((Path(__file__).parent / "fixtures" / "timing_cases.json").read_text())["cases"]


def measure_from(spec, font_size):
    width = spec["charWidth"] * spec.get("fontSize", font_size)
    return lambda s: len(s) * width


def run(case):
    fn, args = case["fn"], case["args"]
    if fn == "wrap_lines":
        return timing.wrap_lines(args[0], args[1], measure_from(args[2], 0))
    if fn == "layout_text":
        return timing.layout_text(args[0], measure_from(args[1], args[0]["fontSize"]), args[2], args[3])
    out = getattr(timing, fn)(*args)
    return [item[case["pluck"]] for item in out] if case.get("pluck") else out


def assert_close(actual, expected, path="result"):
    if isinstance(expected, dict):
        assert isinstance(actual, dict) and set(actual) == set(expected), path
        for key in expected:
            assert_close(actual[key], expected[key], f"{path}.{key}")
    elif isinstance(expected, list):
        assert isinstance(actual, list) and len(actual) == len(expected), path
        for i, (a, e) in enumerate(zip(actual, expected)):
            assert_close(a, e, f"{path}[{i}]")
    elif isinstance(expected, bool) or expected is None or isinstance(expected, str):
        assert actual == expected, path
    else:
        assert math.isclose(actual, expected, rel_tol=0, abs_tol=1e-9), f"{path}: {actual} != {expected}"


@pytest.mark.parametrize("case", CASES, ids=[c["description"] for c in CASES])
def test_vector(case):
    assert_close(run(case), case["expected"])


def test_every_public_function_has_vectors():
    covered = {c["fn"] for c in CASES}
    public = {"ease", "keyframe_value", "resolve_visual", "source_time", "audio_gain", "is_active",
              "frame_index", "frame_time", "frame_count", "project_duration", "visible_clips",
              "audible_clips", "contain_size", "natural_size", "drawn_rect", "crop_rect",
              "wrap_lines", "layout_text"}
    assert public <= covered
