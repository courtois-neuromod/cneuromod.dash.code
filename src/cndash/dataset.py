"""The adapter contract: what a dataset repository supplies, and how the package reads it.

A dataset repository names a module in invoke.yaml (`dataset.adapter: analysis.dataset`).
Everything under the standard `cneuromod.all/<dataset>/{bids,timeseries,physprep}` layout is
handled by `cndash.sources.cneuromod` with no adapter code; the adapter only says what a task
label means and where the dataset-specific inputs are.

Required members:

- `parse_task(task) -> (group, segment_label) or None`: `s01e02a` -> (`s01`,
  "Episode 2, part a"). None means the task is not a run of the dashboard.
- `GROUP_LABEL`: what a group is called ("Season", "Movie").
- `group_label(group) -> str`: "Season 1", "The Bourne Supremacy".
- `stimulus_path(root, segment) -> Path`: the segment's source video under the dataset root;
  or, instead of it, `stimulus_parts` below.

Optional members (a step whose member is absent is skipped with a `skipped: no <input>` line):

- `segment_of(subject, session, task, bids_run) -> str`: the segment of a run, when it is not
  the task label (shinobi: every run is `task-shinobi` and plays its own gameplay, so each run
  is its own segment, e.g. `sub01-ses002-run01`). `parse_task` must then accept both the task
  label (is it a run of the dashboard?) and the segment id (its group and label).
- `stimulus_parts(root, segment) -> (duration_s, [(path, onset_s, duration_s)])`: a segment
  whose video is assembled from several files (shinobi: one recording per game repetition),
  each stretched to its interval, black in between and up to `duration_s`. Replaces
  `stimulus_path`; the stimulus is present when every part is.

- `event_tracks(roots, segment, tracks) -> {track_id: {label, kind, events}}`: annotation
  tracks of a segment; `roots` maps each `datasets:` name of invoke.yaml to its directory.
- `gaze_model_path(roots, segment) -> Path or None` and `GAZE_MODEL` (the model's name): a
  per-frame predicted gaze table (`h`, `w`, `p` columns, source pixels).
- `transcript_path(roots, segment) -> Path or None`: a Speech2Text-style transcript, for the
  speech-to-BOLD alignment report.
- `extra_fetch(c[, subject, group, segment])`: retrieve the dataset's own inputs; called by
  `fetch`, with the selection flags when it has a `subject` parameter.
- `annotations_status(roots, segment) -> str`: the `annotations` column of availability.tsv.
- `normalise_group(value)` / `normalise_segment(value)`: read a `--group` / `--segment` flag.
- `STIMULUS_MB`: size of one source video, for the `fetch-stimuli` estimate (default 600).
- `STIMULI_SUBDATASET`: where the stimuli subdataset sits under the dataset root
  (default `bids/stimuli`).
"""

import importlib
import sys
from pathlib import Path

REQUIRED = ("parse_task", "GROUP_LABEL", "group_label")
STIMULUS = ("stimulus_path", "stimulus_parts")  # at least one of them
DEFAULTS = {"STIMULUS_MB": 600, "STIMULI_SUBDATASET": "bids/stimuli", "GAZE_MODEL": "gaze model"}


def load_adapter(name: str, project_root: Path | None = None):
    """Import the adapter module `name` (project root on sys.path); check its members."""
    root = str(Path(project_root or Path.cwd()).resolve())
    if root not in sys.path:
        sys.path.insert(0, root)
    module = importlib.import_module(name)
    missing = [member for member in REQUIRED if not hasattr(module, member)]
    if not any(hasattr(module, member) for member in STIMULUS):
        missing.append(" or ".join(STIMULUS))
    if missing:
        raise TypeError(f"dataset adapter {name}: missing {', '.join(missing)}")
    return module


def option(adapter, name):
    """An optional member of the adapter, or its default (None for a function)."""
    return getattr(adapter, name, DEFAULTS.get(name))


def segment_label(adapter, segment: str) -> str:
    """The adapter's label of a segment id (the id itself when it does not parse)."""
    parsed = adapter.parse_task(segment) if adapter is not None else None
    return parsed[1] if parsed else segment


def group_of(adapter, segment: str) -> str:
    parsed = adapter.parse_task(segment) if adapter is not None else None
    return parsed[0] if parsed else "unknown"


def stimulus_files(adapter, root: Path, segment: str) -> list[Path]:
    """Every source file of a segment's video: its parts, else its one stimulus_path."""
    parts = getattr(adapter, "stimulus_parts", None)
    if parts is not None:
        return [Path(path) for path, _, _ in parts(root, segment)[1]]
    return [Path(adapter.stimulus_path(root, segment))]


def stimulus_present(adapter, root: Path, segment: str) -> bool:
    """True when every source file of the segment's video can be read (none listed: False)."""
    from cndash.sources.presence import is_present

    try:
        files = stimulus_files(adapter, root, segment)
    except FileNotFoundError:  # the parts list itself comes from a file not retrieved
        return False
    return bool(files) and all(is_present(path) for path in files)
