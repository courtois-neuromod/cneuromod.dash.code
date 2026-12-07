import shutil
import subprocess

import pytest

from cndash.lanes.assemble import assemble_video, frame_plan, output_size
from cndash.lanes.video import probe

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")


def test_frame_plan_black_between_parts_and_to_the_end():
    plan = frame_plan([(1.0, 2.0), (4.0, 1.0)], 6.0, 10)
    assert plan == [("black", 10), ("part", 0, 20, 0.0), ("black", 10), ("part", 1, 10, 0.0),
                    ("black", 10)]
    assert sum(step[-1] if step[0] == "black" else step[2] for step in plan) == 60


def test_frame_plan_overlap_starts_late_and_end_cuts():
    plan = frame_plan([(2.0, 3.0), (0.0, 2.5)], 4.0, 10)
    assert plan == [("part", 1, 25, 0.0), ("part", 0, 15, 0.5)]


def test_output_size_keeps_the_display_aspect():
    facts = {"width": 320, "height": 224, "sample_aspect_ratio": "1:1"}
    assert output_size(facts, None) == (320, 224)
    assert output_size({**facts, "width": 720, "height": 480, "sample_aspect_ratio": "8:9"},
                       240) == (320, 240)


def _clip(path, seconds, rate):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                    f"testsrc=duration={seconds}:size=64x48:rate={rate}", "-f", "lavfi", "-i",
                    f"sine=duration={seconds}", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", str(path)], check=True)
    return path


@needs_ffmpeg
def test_assemble_video_is_silent_and_lasts_the_run(tmp_path):
    a, b = _clip(tmp_path / "a.mp4", 2, 25), _clip(tmp_path / "b.mp4", 1, 25)
    out = tmp_path / "video.mp4"
    # part a stretched from 2 s to 2.5 s, part b from 1 s to 0.8 s
    assemble_video([(a, 0.5, 2.5), (b, 3.5, 0.8)], 5.0, out, {"fps": 20, "preset": "ultrafast"})
    facts = probe(out)
    assert not facts["has_audio"]
    assert facts["n_frames"] == 100
    assert abs(facts["video_duration_s"] - 5.0) < 1 / 20 + 1e-6
    assert (facts["width"], facts["height"]) == (64, 48)


def test_assemble_video_needs_a_part(tmp_path):
    with pytest.raises(ValueError):
        assemble_video([], 5.0, tmp_path / "v.mp4", {})
