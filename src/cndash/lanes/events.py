"""Annotation tracks (`events.json`) and the model gaze (`gaze_model.*`) of one segment.

The dataset adapter reads its own annotation files (`event_tracks`, `gaze_model_path`); this
module clips what it returns to the video and writes the bundle files (FORMAT.md).
"""

import pandas as pd

from cndash.bundle.format import write_json, write_signal_block
from cndash.bundle.paths import atomic_output

MAX_ROW_MISMATCH = 1


def _clamp_word(word, lo, hi) -> dict:
    """The word moved inside [lo, hi]: kept even when outside, so the sentence stays whole."""
    onset = min(max(word["onset_s"], lo), hi)
    end = min(max(word["onset_s"] + word["duration_s"], onset), hi)
    return {**word, "onset_s": onset, "duration_s": end - onset}


def clip_events(events, duration_s) -> list:
    """Sort by onset, drop events starting at or after the end, truncate durations to fit.

    Each of an event's `words` is clamped to `[0, duration_s]`; none is dropped.
    """
    kept = [e for e in sorted(events, key=lambda e: e["onset_s"])
            if 0 <= e["onset_s"] < duration_s]
    out = []
    for e in kept:
        e = {**e, "duration_s": max(0.0, min(e["duration_s"], duration_s - e["onset_s"]))}
        if "words" in e:
            e["words"] = [_clamp_word(w, 0.0, duration_s) for w in e["words"]]
        out.append(e)
    return out


def build_events(adapter, roots, segment, duration_s, tracks) -> tuple:
    """events.json content of one segment -> (events dict, skipped track ids).

    `adapter.event_tracks(roots, segment, tracks)` returns `{id: {label, kind, events}}` for
    the tracks it found; a requested track it did not return is skipped, not an error.
    """
    found = adapter.event_tracks(roots, segment, tuple(tracks))
    built = [{"id": track, "label": found[track]["label"], "kind": found[track]["kind"],
              "events": clip_events(found[track]["events"], duration_s)}
             for track in tracks if track in found]
    return {"duration_s": duration_s, "tracks": built}, [t for t in tracks if t not in found]


def write_events(stim_dir, events):
    """Write stim/<segment>/events.json."""
    write_json(stim_dir / "events.json", events)


def build_gaze_model(tsv_path, stim_dir, fps, width, height, n_frames,
                     model="gaze model") -> dict:
    """A per-frame gaze table (h, w, p per frame, source pixels) -> gaze_model.bin and .json.

    `width` and `height` are the source frame size the pixels refer to; `model` names the
    saliency model (e.g. "DeepGaze MR"). Returns the descriptor written to gaze_model.json.
    """
    table = pd.read_csv(tsv_path, sep="\t")
    if abs(len(table) - n_frames) > MAX_ROW_MISMATCH:
        raise ValueError(f"{tsv_path}: {len(table)} rows but the video has {n_frames} frames")
    channels = [
        {"name": "x", "unit": "frame_fraction", "values": table["w"] / width,
         "scale": 1e-4, "offset": 0.0},
        {"name": "y", "unit": "frame_fraction", "values": table["h"] / height,
         "scale": 1e-4, "offset": 0.0},
        {"name": "n_peaks", "unit": "count", "values": table["p"], "scale": 1.0, "offset": 0.0},
    ]
    with atomic_output(stim_dir / "gaze_model.bin") as tmp:
        descriptor = write_signal_block(tmp, channels, 0.0, fps, name="gaze_model.bin")
    descriptor.update(kind="model", model=model, label=f"{model} (model prediction)")
    write_json(stim_dir / "gaze_model.json", descriptor)
    return descriptor
