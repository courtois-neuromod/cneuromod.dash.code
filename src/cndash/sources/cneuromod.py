"""Inputs under the standard CNeuroMod layout of one dataset: `<root>/{bids,timeseries,physprep}`.

`root` is `source_data/cneuromod.all/<dataset>`. Nothing here knows a dataset: run names come
from BIDS file names (`sub-XX_ses-YYY_task-<segment>[_run-NN]`), and a dataset adapter turns a
task label into a segment of a group (`cndash.dataset`). Paths only, plus the h5 and sidecar
readers; presence follows `presence.is_present` (a missing annex target counts as absent).
"""

import json
import os
from pathlib import Path

from cndash.sources.presence import first_present, is_present

# Physprep event file names, newest first: Friends has `desc-physio_events`, movie10 `events`.
PHYSIO_EVENTS_SUFFIXES = ("_desc-physio_events.tsv", "_events.tsv")


def task_label(run) -> str:
    """The BIDS task label of a run: its `task` when set, else its segment (Friends, movie10)."""
    return getattr(run, "task", None) or run.segment


def bids_stem(run) -> str:
    """`sub-01_ses-001_task-bourne01` or, with a BIDS run entity, `..._task-life01_run-01`."""
    stem = f"{run.subject}_{run.session}_task-{task_label(run)}"
    bids_run = getattr(run, "bids_run", None)
    return f"{stem}_run-{bids_run}" if bids_run else stem


def h5_run_key(run) -> str:
    """The run's key in the subject h5; the h5 writes the run entity unpadded (`run-1`)."""
    bids_run = getattr(run, "bids_run", None)
    task = f"task-{task_label(run)}" + (f"_run-{int(bids_run)}" if bids_run else "")
    return f"{run.session}/{run.session}_{task}_timeseries"


def read_sidecar(bold_json: Path) -> tuple[int, float]:
    """Return ``(bold_volumes, repetition_time)`` from a BOLD sidecar."""
    sidecar = json.loads(Path(bold_json).read_text())
    try:
        return int(sidecar["dcmmeta_shape"][3]), float(sidecar["RepetitionTime"])
    except (KeyError, IndexError, TypeError) as error:
        raise ValueError(f"{bold_json}: no dcmmeta_shape[3] / RepetitionTime ({error!r})")


def timeseries_dir(root: Path, subject: str, parcellation: str) -> Path:
    return Path(root) / "timeseries" / "timeseries" / parcellation / subject


def h5_path(root: Path, subject: str, parcellation: str) -> Path | None:
    """The subject's parcel timeseries h5, or None when absent."""
    return first_present(timeseries_dir(root, subject, parcellation), "*_timeseries.h5")


def dseg_path(root: Path, subject: str, parcellation: str) -> Path | None:
    """The subject's parcellation dseg, or None when absent."""
    return first_present(timeseries_dir(root, subject, parcellation), "*_dseg.nii.gz")


def timeseries_present(root: Path, subject: str, parcellation: str) -> bool:
    """True if the subject's parcel timeseries h5 can be read."""
    return h5_path(root, subject, parcellation) is not None


def _physio_relfolder(run) -> str:
    return f"physprep/{run.subject}/{run.session}/func"


def _listed(root: Path, candidates: list[str]) -> str:
    """The first candidate listed in the tree (even unretrieved), else the first one."""
    return next((c for c in candidates if os.path.lexists(Path(root) / c)), candidates[0])


def physio_relpaths_of(root: Path, run) -> dict:
    """{physio, events, quality} paths relative to the dataset root (they may be absent).

    Movie10 names the quality file without the run entity: both names are tried.
    """
    folder, stem = _physio_relfolder(run), bids_stem(run)
    plain = f"{run.subject}_{run.session}_task-{task_label(run)}"
    return {
        "physio": f"{folder}/{stem}_desc-preproc_physio.tsv.gz",
        "events": _listed(root, [f"{folder}/{stem}{s}" for s in PHYSIO_EVENTS_SUFFIXES]),
        "quality": _listed(root, [f"{folder}/{name}_desc-quality.json"
                                  for name in dict.fromkeys((stem, plain))]),
    }


def physio_paths(root: Path, run) -> dict:
    """{physio, events, quality} absolute paths of a run's physprep files."""
    return {key: Path(root) / rel for key, rel in physio_relpaths_of(root, run).items()}


def physio_annexed(root: Path, run) -> list[str]:
    """The physprep files `fetch` retrieves for a run (physio and events), root-relative."""
    paths = physio_relpaths_of(root, run)
    return [paths["physio"], paths["events"]]


def has_physio_entry(root: Path, run) -> bool:
    """True if the run's physprep files are listed in the tree (even if not retrieved).

    ``os.path.lexists`` is True for a broken git-annex symlink, which marks a run that has
    physio; a run with no entry at all has no physio.
    """
    return all(os.path.lexists(Path(root) / rel) for rel in physio_annexed(root, run))


def physio_present(root: Path, run) -> bool:
    """True if the run's physio and events files are readable."""
    return all(is_present(Path(root) / rel) for rel in physio_annexed(root, run))


def read_h5_trs(h5_file: Path, runs) -> dict:
    """Map each run to its TR count in the subject h5 (runs whose key is missing are absent)."""
    import h5py

    trs = {}
    with h5py.File(h5_file, "r") as handle:
        for run in runs:
            key = h5_run_key(run)
            if key in handle:
                trs[run] = int(handle[key].shape[0])
    return trs
