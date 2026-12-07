"""The bundle-building steps behind the `run-*` tasks: selection in, files out, counts back.

Every step only reads what `invoke fetch` left on disk (it never fetches), skips an input that
is absent with one `skipped: no <input>` line, and is idempotent by existence: an output that is
already there is left alone. Format details live in the per-lane modules; this one loops.
"""

from dataclasses import dataclass, field
from pathlib import Path

from cndash.bundle.paths import atlas_dir, run_dir, stim_dir
from cndash.dataset import stimulus_files, stimulus_present
from cndash.pipeline.counts import Counts, skip_input
from cndash.sources.cneuromod import dseg_path, h5_path, physio_paths, physio_present

__all__ = ["Counts", "Settings", "skip_input"]


@dataclass
class Settings:
    """Everything the steps read from invoke.yaml, resolved to paths."""

    bundle: Path
    dataset_root: Path  # source_data/cneuromod.all/<dataset>
    parcellation: str
    labels_tsv: Path
    template_dir: Path
    alignment_file: Path
    adapter: object = None  # the dataset adapter module (cndash.dataset)
    roots: dict = field(default_factory=dict)  # `datasets:` name -> directory
    clip_z: float = 4.0
    physio: dict = field(default_factory=dict)
    video: dict = field(default_factory=dict)
    alignment: dict = field(default_factory=dict)
    event_tracks: tuple = ()
    audio_rate_hz: float = 50.0
    surface: dict = field(default_factory=dict)
    smoke: bool = False

    def stimulus(self, segment) -> Path:
        """The segment's source video (may be absent); the first part of an assembled one."""
        return stimulus_files(self.adapter, self.dataset_root, segment)[0]

    def stimulus_parts(self, segment):
        """(duration_s, parts) of an assembled stimulus, None for a single source video."""
        parts = getattr(self.adapter, "stimulus_parts", None)
        return parts(self.dataset_root, segment) if parts else None

    def has_stimulus(self, segment) -> bool:
        return stimulus_present(self.adapter, self.dataset_root, segment)


def identity(run, run_id):
    return {"subject": run.subject, "segment": run.segment, "run": run_id,
            "session": run.session}


def template_t1(template_dir):
    """The MNI152NLin2009cAsym T1 left by `fetch-template`, or None (never downloads)."""
    from cndash.lanes.parcel_labels import TEMPLATE_NAME

    found = sorted(Path(template_dir).rglob(TEMPLATE_NAME))
    return found[0] if found else None


def h5_columns(h5_file):
    """Column count of the subject h5 (any run key; all share the parcellation)."""
    import h5py

    with h5py.File(h5_file, "r") as handle:
        session = next(iter(handle.values()))
        return int(next(iter(session.values())).shape[1])


def atlas_step(settings, subjects):
    from cndash.lanes.atlas import build_atlas

    counts, t1 = Counts(), template_t1(settings.template_dir)
    for subject in subjects:
        out_dir = atlas_dir(settings.bundle, subject)
        dseg = dseg_path(settings.dataset_root, subject, settings.parcellation)
        h5_file = h5_path(settings.dataset_root, subject, settings.parcellation)
        if (out_dir / "parcels.json").is_file():
            counts.present += 1
        elif not settings.labels_tsv.is_file():
            skip_input(counts, subject, f"{settings.labels_tsv} (run `invoke fetch-parcel-labels`)")
        elif t1 is None:
            skip_input(counts, subject, f"template under {settings.template_dir} "
                                        "(run `invoke fetch-template`)")
        elif dseg is None:
            skip_input(counts, subject, "dseg")
        else:
            n_columns = h5_columns(h5_file) if h5_file else None
            build_atlas(dseg, t1, settings.labels_tsv, out_dir, n_columns=n_columns,
                        surface=settings.surface)
            counts.built += 1
    return counts


def brain_step(settings, runs, ids):
    from cndash.bundle.run_meta import lane_built
    from cndash.lanes.brain import BRAIN_FILE, build_brain

    counts = Counts()
    for run in runs:
        out_dir = run_dir(settings.bundle, run.subject, ids[run])
        h5_file = h5_path(settings.dataset_root, run.subject, settings.parcellation)
        if lane_built(out_dir, "brain", BRAIN_FILE):
            counts.present += 1
        elif h5_file is None:
            skip_input(counts, f"{run.subject} {ids[run]}", "timeseries h5")
        else:
            build_brain(h5_file, run, out_dir, identity(run, ids[run]), clip_z=settings.clip_z)
            counts.built += 1
    return counts


def physio_step(settings, runs, ids):
    from cndash.bundle.run_meta import lane_built
    from cndash.lanes.physio import PHYSIO_FILE, build_physio

    counts = Counts()
    for run in runs:
        out_dir = run_dir(settings.bundle, run.subject, ids[run])
        if lane_built(out_dir, "physio", PHYSIO_FILE):
            counts.present += 1
        elif not physio_present(settings.dataset_root, run):
            skip_input(counts, f"{run.subject} {ids[run]}", "physio")
        else:
            build_physio(physio_paths(settings.dataset_root, run), out_dir,
                         identity(run, ids[run]),
                         rate_hz=settings.physio.get("rate_hz", 50),
                         channels=tuple(settings.physio.get("channels", ("PPG", "ECG", "RSP",
                                                                          "EDA"))))
            counts.built += 1
    return counts


def video_step(settings, segments):
    from cndash.lanes.assemble import assemble_video
    from cndash.lanes.video import encode_video

    counts = Counts()
    options = {k: v for k, v in settings.video.items() if k != "smoke_seconds"}
    smoke_seconds = settings.video.get("smoke_seconds", 60) if settings.smoke else None
    for segment in segments:
        target = stim_dir(settings.bundle, segment) / "video.mp4"
        if target.is_file():
            counts.present += 1
        elif not settings.has_stimulus(segment):
            skip_input(counts, segment, "video (run `invoke fetch-stimuli --segment ...`)")
        else:
            print(f"   {segment}: encoding video ...")
            assembled = settings.stimulus_parts(segment)
            if assembled is None:
                encode_video(settings.stimulus(segment), target, options,
                             smoke_seconds=smoke_seconds)
            else:
                duration_s, parts = assembled
                assemble_video(parts, duration_s, target, options, smoke_seconds=smoke_seconds)
            counts.built += 1
    return counts
