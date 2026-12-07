"""Build `index.json` by scanning a bundle on disk (spec: cndash/FORMAT.md)."""

import json
from pathlib import Path

from cndash.bundle.format import FORMAT_VERSION, write_json
from cndash.bundle.validate import LANE_FILES, LANES, validate_bundle
from cndash.dataset import group_of, segment_label
from cndash.lanes.video import probe as probe_video


def _segment_entry(directory: Path, probe, adapter, source_start_s: float = 0.0,
                   label: str | None = None) -> dict:
    facts = probe(directory / "video.mp4")
    segment = directory.name
    entry = {
        "id": segment, "group": group_of(adapter, segment),
        "label": label or segment_label(adapter, segment), "video": f"stim/{segment}/video.mp4",
        "duration_s": facts["duration_s"], "width": facts["width"], "height": facts["height"],
        "fps": facts["fps"], "has_audio": facts["has_audio"],
        "source_start_s": float(source_start_s),
    }
    for name in ("events", "gaze_model", "audio_envelope"):
        if (directory / f"{name}.json").is_file():
            entry[name] = f"stim/{segment}/{name}.json"
    return entry


def _segments(bundle: Path, probe, adapter, source_starts: dict, labels: dict) -> list:
    directories = sorted((bundle / "stim").glob("*")) if (bundle / "stim").is_dir() else []
    return [_segment_entry(d, probe, adapter, source_starts.get(d.name, 0.0),
                           labels.get(d.name))
            for d in directories if (d / "video.mp4").is_file()]


def _groups(segments: list, adapter) -> list:
    groups = {}
    for segment in segments:
        groups.setdefault(segment["group"], []).append(segment["id"])
    label = adapter.group_label if adapter is not None else str
    return [{"id": g, "label": label(g), "segments": ids} for g, ids in sorted(groups.items())]


def _run_entry(bundle: Path, meta_path: Path) -> dict:
    meta = json.loads(meta_path.read_text())
    directory = meta_path.parent
    return {
        "subject": directory.parent.name, "segment": meta["segment"], "run": directory.name,
        "session": meta["session"], "path": f"{directory.parent.name}/{directory.name}",
        "lanes": {lane: lane in meta and (directory / LANE_FILES[lane]).is_file()
                  for lane in LANES},
    }


def _runs(bundle: Path, segment_ids: set) -> list:
    runs = [_run_entry(bundle, path) for path in sorted(bundle.glob("sub-*/*/meta.json"))]
    return [run for run in runs if run["segment"] in segment_ids]


def _atlas_of(bundle: Path, subject: str) -> str:
    """The subject's own atlas directory, else the only shared one."""
    own = bundle / "atlas" / subject
    if own.is_dir():
        return f"atlas/{subject}"
    atlases = sorted(p.name for p in (bundle / "atlas").glob("*") if p.is_dir())
    return f"atlas/{atlases[0] if len(atlases) == 1 else subject}"


def build_index(bundle_dir, kind="full", probe=probe_video, time_scale=1,
                source_starts=None, adapter=None, labels=None) -> dict:
    """The index.json content of the bundle at `bundle_dir`; `probe(path)` reads a video.

    `source_starts` maps a segment id to its `source_start_s` (default 0.0). `adapter` (the
    dataset adapter, `cndash.dataset`) names groups and segments; without one, every segment
    is its own label in group `unknown`. `labels` maps a segment id to a label that replaces
    the adapter's (a demo clip's `label`, e.g. "Level 1 to level 4").
    """
    bundle = Path(bundle_dir)
    segments = _segments(bundle, probe, adapter, source_starts or {}, labels or {})
    runs = _runs(bundle, {s["id"] for s in segments})
    subjects = sorted({run["subject"] for run in runs})
    return {
        "format_version": FORMAT_VERSION, "kind": kind, "time_scale": time_scale,
        "group_label": adapter.GROUP_LABEL if adapter is not None else "Group",
        "groups": _groups(segments, adapter), "segments": segments, "runs": runs,
        "subjects": [{"id": s, "atlas": _atlas_of(bundle, s)} for s in subjects],
    }


def write_index(bundle_dir, kind="full", probe=probe_video, time_scale=1,
                source_starts=None, adapter=None, labels=None) -> list:
    """Write index.json, then return the problems of validate_bundle (empty when valid)."""
    index = build_index(bundle_dir, kind, probe, time_scale, source_starts, adapter, labels)
    write_json(Path(bundle_dir) / "index.json", index)
    return validate_bundle(bundle_dir)
