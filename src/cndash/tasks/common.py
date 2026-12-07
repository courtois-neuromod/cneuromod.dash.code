"""Config lookups shared by the tasks: the `dataset:` block, `datasets:` roots, selections.

invoke.yaml of a dataset repository (keys read here):

    dataset:
      name: friends                 # top-level folder in cneuromod.all
      adapter: analysis.dataset     # the adapter module (cndash.dataset), project root on path
      parcellation: cneuromod2026
      groups: [s01, s02]            # groups in scope (default: every group the adapter knows)
      smoke: {subject: "01", segment: s01e02a}
      event_tracks: [scenes]        # tracks of stim/<segment>/events.json (default: none)
      audio_envelope: {rate_hz: 50}
    datasets: {cneuromod_all: {output_dir, url, source}, <other>: {...}}
    files: {parcel_labels: {output_file}, template_t1: {output_dir}}
    bundle: {...}  demo: {...}  player: {overlay, dir, port}
"""

import sys
from pathlib import Path

SELECTION_HELP = {
    "subject": "Comma-separated subjects, e.g. 01,02 or sub-01 (default: all).",
    "group": "Comma-separated groups, e.g. a season or a movie (default: all in scope).",
    "segment": "Comma-separated segments or segment prefixes, e.g. s01e02 (both halves).",
}
STEP_HELP = {**SELECTION_HELP,
             "smoke": "Only the dataset.smoke run, video cut to bundle.video.smoke_seconds."}


def dataset_cfg(c) -> dict:
    return c.config.get("dataset", {}) or {}


def adapter(c):
    """The dataset adapter module named by `dataset.adapter`."""
    from cndash.dataset import load_adapter

    return load_adapter(dataset_cfg(c).get("adapter", "analysis.dataset"), Path.cwd())


def dataset_dir(c, name) -> Path:
    """Where a `datasets:` entry is made available under source_data/."""
    return Path(c.config.get("datasets", {})[name]["output_dir"])


def cneuromod_dir(c) -> Path:
    return dataset_dir(c, "cneuromod_all")


def dataset_name(c) -> str:
    return dataset_cfg(c)["name"]


def dataset_root(c) -> Path:
    """The dataset inside the (symlinked) cneuromod.all superdataset."""
    return cneuromod_dir(c) / dataset_name(c)


def roots(c) -> dict:
    """Each `datasets:` name -> its directory, plus `dataset` -> the dataset root."""
    found = {name: Path(entry["output_dir"])
             for name, entry in (c.config.get("datasets", {}) or {}).items()}
    return {**found, "dataset": dataset_root(c)}


def parcellation(c) -> str:
    return dataset_cfg(c).get("parcellation", "cneuromod2026")


def source_dir(c) -> Path:
    return Path(c.config.get("source_data_dir"))


def runs_tsv(c) -> Path:
    return source_dir(c) / "runs.tsv"


def availability_tsv(c) -> Path:
    return source_dir(c) / "availability.tsv"


def asset_path(c, name) -> Path:
    entry = c.config.get("files", {})[name]
    return Path(entry.get("output_file") or entry.get("output_dir"))


def bundle_dir(c) -> Path:
    return Path(c.config.get("bundle", {}).get("dir", "output_data/bundle"))


def demo_cfg(c) -> dict:
    return c.config.get("demo", {}) or {}


def player_cfg(c) -> dict:
    """`overlay`: the dataset's own player/ (config.json, lanes/), merged over the package's."""
    cfg = c.config.get("player", {}) or {}
    overlay = cfg.get("overlay", "player")
    return {"overlay": overlay if Path(overlay).is_dir() else None,
            "dir": cfg.get("dir", "output_data/player"), "port": cfg.get("port", 8000)}


def selected_runs(c, subject=None, group=None, segment=None):
    """Runs of the groups in scope, narrowed by the selection flags."""
    from cndash.sources.selection import discover_runs, parse_selection, select_runs

    dataset = adapter(c)
    runs = discover_runs(dataset_root(c), dataset, dataset_cfg(c).get("groups"))
    if not runs:
        print(f"❌ No BOLD sidecar found under {dataset_root(c) / 'bids'}.")
        print("   Run `invoke fetch-runs` first (and `invoke fetch-cneuromod` before it).")
        sys.exit(1)
    try:
        return select_runs(runs, parse_selection(dataset, subject, group, segment))
    except ValueError as error:
        print(f"❌ {error}")
        sys.exit(1)


def step_runs(c, subject=None, group=None, segment=None, smoke=False):
    """Selected runs (--smoke = the dataset.smoke subject and segment) and their run ids."""
    from cndash.bundle.paths import run_ids

    if smoke:
        smoke_cfg = dataset_cfg(c).get("smoke", {})
        subject, group, segment = smoke_cfg["subject"], None, smoke_cfg["segment"]
    runs = selected_runs(c, subject, group, segment)
    return runs, run_ids(runs)


def settings(c, smoke=False, bundle=None):
    """The steps' settings from invoke.yaml (bundle dir overridable for run-smoke)."""
    from cndash.pipeline.steps import Settings

    data, cfg = dataset_cfg(c), c.config.get("bundle", {})
    return Settings(
        bundle=Path(bundle or bundle_dir(c)), dataset_root=dataset_root(c),
        parcellation=parcellation(c), labels_tsv=asset_path(c, "parcel_labels"),
        template_dir=asset_path(c, "template_t1"),
        alignment_file=Path(cfg.get("alignment_file", "output_data/alignment.tsv")),
        adapter=adapter(c), roots=roots(c),
        clip_z=float(cfg.get("clip_z", 4.0)), physio=dict(cfg.get("physio", {})),
        video=dict(cfg.get("video", {})), alignment=dict(cfg.get("alignment", {})),
        event_tracks=tuple(data.get("event_tracks") or ()), smoke=smoke,
        audio_rate_hz=float((data.get("audio_envelope") or {}).get("rate_hz", 50)),
        surface=dict(cfg.get("surface", {})),
    )


def install_subdataset_once(path, root, strict=False):
    """Install a subdataset (no content) unless it is already installed.

    `airoh.datalad.install_subdataset` also runs `datalad update --merge` on an installed
    subdataset, which can move its commit inside the shared cneuromod.all checkout. Fetching
    must not change that checkout's pins, so an installed subdataset is left alone.
    """
    from airoh.datalad import install_subdataset

    if (Path(root) / path / ".git").exists():
        print(f"🫧 {path} already installed (left untouched).")
        return
    install_subdataset(path, root, strict=strict)


def remove_tree(path, label):
    import shutil

    path = Path(path)
    existed = path.exists()
    shutil.rmtree(path, ignore_errors=True)
    print(f"🧹 {label}: {'removed' if existed else 'nothing to remove'}")
