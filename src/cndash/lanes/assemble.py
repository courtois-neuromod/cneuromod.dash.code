"""Assemble a segment video from several source files placed on one clock.

Shinobi plays one recording per game repetition; the segment is the whole BOLD run. Each part
is stretched to its interval (`setpts`: the recording runs at the emulator's nominal 60 Hz, the
game at 59.92 Hz), and the time between parts is black. Every boundary is rounded to a frame of
the output, so no error builds up from part to part. Silent, H.264/yuv420p, constant frame rate,
`+faststart`, starting at 0, like `video.encode_video`.
"""

import subprocess
from pathlib import Path

from cndash.bundle.paths import atomic_output
from cndash.lanes.video import START_TOLERANCE_S, probe

DEFAULT_FPS = 60


def frame_plan(parts, duration_s, fps) -> list:
    """[("black", n_frames) or ("part", index, n_frames, skip_s)] covering [0, duration_s).

    `parts` is [(onset_s, duration_s)], in any order. A part overlapping the previous one
    starts late (`skip_s` seconds of it, on the bundle clock, are dropped); a part past the
    end is cut.
    """
    total = round(duration_s * fps)
    plan, cursor = [], 0
    for index, (onset, length) in sorted(enumerate(parts), key=lambda item: item[1][0]):
        first, stop = round(onset * fps), min(round((onset + length) * fps), total)
        start = max(first, cursor)
        if stop <= start:
            continue
        if start > cursor:
            plan.append(("black", start - cursor))
        plan.append(("part", index, stop - start, (start - first) / fps))
        cursor = stop
    if total > cursor:
        plan.append(("black", total - cursor))
    return plan


def _part_filter(k, stretch, n_frames, skip_s, size, fps):
    width, height = size
    return (f"[{k}:v]setpts=(PTS-STARTPTS)*{stretch:.9f},fps={fps},"
            f"scale={width}:{height},setsar=1,trim=start={skip_s:.6f},setpts=PTS-STARTPTS,"
            f"tpad=stop_mode=clone:stop=-1,trim=end_frame={n_frames},settb=1/{fps}")


def _black_filter(n_frames, size, fps):
    width, height = size
    return (f"color=c=black:s={width}x{height}:r={fps},trim=end_frame={n_frames},"
            f"setsar=1,settb=1/{fps}")


def assemble_command(parts, duration_s, dst, size, fps, crf=26, preset="medium", gop_s=1,
                     part_durations=None, smoke_seconds=None) -> list:
    """The ffmpeg command assembling `parts` ([(path, onset_s, duration_s)]) into `dst`.

    `part_durations` are the video durations of the files (ffprobe), for the stretch factor;
    `size` is the output (width, height).
    """
    plan = frame_plan([(onset, length) for _, onset, length in parts], duration_s, fps)
    used = sorted({step[1] for step in plan if step[0] == "part"})
    inputs = {index: k for k, index in enumerate(used)}
    chains = []
    for n, step in enumerate(plan):
        if step[0] == "black":
            chains.append(f"{_black_filter(step[1], size, fps)}[s{n}]")
        else:
            _, index, n_frames, skip_s = step
            stretch = parts[index][2] / part_durations[index]
            chains.append(f"{_part_filter(inputs[index], stretch, n_frames, skip_s, size, fps)}"
                          f"[s{n}]")
    chains.append("".join(f"[s{n}]" for n in range(len(plan)))
                  + f"concat=n={len(plan)}:v=1:a=0[out]")
    gop = str(round(fps * gop_s))
    command = ["ffmpeg", "-y", "-loglevel", "error"]
    for index in used:
        command += ["-i", str(parts[index][0])]
    command += ["-filter_complex", ";".join(chains), "-map", "[out]", "-an",
                "-c:v", "libx264", "-preset", preset, "-crf", str(crf), "-pix_fmt", "yuv420p",
                "-g", gop, "-keyint_min", gop, "-r", str(fps), "-movflags", "+faststart"]
    if smoke_seconds is not None:
        command += ["-t", str(smoke_seconds)]
    return command + ["-f", "mp4", str(dst)]


def output_size(first_part_facts, height) -> tuple:
    """(width, height): `height` lines (default the source's), display aspect kept, even."""
    height = int(height or first_part_facts["height"])
    sar = first_part_facts["sample_aspect_ratio"]
    num, den = (int(v) for v in sar.split(":")) if ":" in sar and sar != "0:1" else (1, 1)
    aspect = first_part_facts["width"] * num / (first_part_facts["height"] * den)
    return 2 * round(height * aspect / 2), 2 * round(height / 2)


def _check_assembled(facts, duration_s, fps, smoke):
    if facts["has_audio"]:
        raise RuntimeError("the assembled video has an audio stream")
    if abs(facts["start_s"]) > START_TOLERANCE_S:
        raise RuntimeError(f"assembled video starts at {facts['start_s']} s, not 0")
    if not smoke and abs(facts["video_duration_s"] - duration_s) > 1 / fps + 1e-6:
        raise RuntimeError(f"assembled video lasts {facts['video_duration_s']:.3f} s, "
                           f"expected {duration_s:.3f} s")


def assemble_video(parts, duration_s, dst, settings, smoke_seconds=None):
    """Assemble `parts` into `dst` atomically; check start, duration and silence.

    `settings` holds height (default: the first part's), fps (default 60), crf, preset and
    gop_s; other keys (audio_bitrate) are ignored. Raises RuntimeError (and leaves no `dst`)
    when the checks fail; ValueError when there is no part.
    """
    if not parts:
        raise ValueError("assemble_video: no part to assemble")
    facts = [probe(path) for path, _, _ in parts]
    fps = settings.get("fps", DEFAULT_FPS)
    options = {k: settings[k] for k in ("crf", "preset", "gop_s") if k in settings}
    size = output_size(facts[0], settings.get("height"))
    with atomic_output(Path(dst)) as tmp:
        command = assemble_command(parts, duration_s, tmp, size, fps,
                                   part_durations=[f["video_duration_s"] for f in facts],
                                   smoke_seconds=smoke_seconds, **options)
        subprocess.run(command, check=True)
        _check_assembled(probe(tmp), duration_s, fps, smoke_seconds is not None)
