"""`run-smoke`: fixture, demo and player legs, then a real-data leg when the smoke h5 is local."""

import json
import sys
import tempfile
from pathlib import Path

from invoke import task

from cndash.tasks import common


@task
def run_smoke(c):
    """
    Smoke test: fixture leg, demo leg, player leg, then a real-data leg when the h5 is local.

    Fixture leg: rebuild the package's fixture into a temp dir, validate it and compare it byte
    for byte with the shipped one (video.mp4 excluded). Demo leg: a tiny demo cut from the
    fixture and checked (needs ffmpeg). Player leg: build the player with the dataset's overlay.
    Real-data leg: fetch the dataset.smoke run, check runs.tsv against the h5 and physio, then
    build it (run --smoke) into a temp bundle and validate it; video and events only when the
    smoke segment's source video is on disk.
    """
    from cndash.bundle.fixture import PACKAGED_FIXTURE, build_fixture, compare_bundles
    from cndash.bundle.validate import validate_bundle

    with tempfile.TemporaryDirectory() as tmp:
        rebuilt = Path(tmp) / "bundle"
        build_fixture(rebuilt, video=False, video_from=PACKAGED_FIXTURE)
        _fail_on(validate_bundle(rebuilt) + compare_bundles(rebuilt, PACKAGED_FIXTURE))
    print("Fixture leg complete.")
    _smoke_demo()
    _smoke_player(c)
    _smoke_real_data(c)
    print("Smoke test complete.")


def _fail_on(problems):
    for problem in problems:
        print(f"PROBLEM: {problem}")
    if problems:
        sys.exit(1)


def _smoke_demo():
    """Demo leg: a 4 s clip played 2x faster, cut from the fixture (atlas copied). Needs ffmpeg."""
    import shutil

    from cndash.bundle.fixture import PACKAGED_FIXTURE, FixtureAdapter
    from cndash.bundle.index import write_index
    from cndash.demo.build import FIXTURE_DEMO, build_demo, settings_from_config
    from cndash.demo.check import check_demo

    if shutil.which("ffmpeg") is None:
        print("Demo leg skipped: ffmpeg not on PATH.")
        return
    with tempfile.TemporaryDirectory() as tmp:
        settings = settings_from_config(FIXTURE_DEMO, PACKAGED_FIXTURE, Path(tmp) / "demo",
                                        ["sub-01"], [{"segment": "s01e01a", "start_s": 6.0}])
        counts = build_demo(settings)
        write_index(settings.demo_dir, kind="demo", time_scale=settings.time_scale,
                    source_starts=counts.starts, adapter=FixtureAdapter)
        problems = check_demo(settings.demo_dir, FIXTURE_DEMO)
        if not counts.built:
            problems.append("demo leg: nothing was built")
    _fail_on(problems)
    print("Demo leg complete.")


def _smoke_player(c):
    """Player leg: build the player with the dataset's overlay; its extra lanes must exist."""
    from cndash.player.build import build_player

    cfg = common.player_cfg(c)
    with tempfile.TemporaryDirectory() as tmp:
        out = build_player(out=Path(tmp) / "player", overlay=cfg["overlay"])
        config = json.loads((out / "config.json").read_text())
        problems = [f"extra lane {lane['id']}: no js/lanes/{lane['module']}"
                    for lane in config.get("extra_lanes", [])
                    if not (out / "js" / "lanes" / lane["module"]).is_file()]
    _fail_on(problems)
    print("Player leg complete.")


def _smoke_real_data(c):
    """Real-data leg: fetch the smoke run and check runs.tsv, h5 and physio agree.

    Skipped with a message when the smoke subject's h5 is not present locally. Video is not
    fetched here (large, credentialed). Rewrites runs.tsv for the smoke selection only.
    """
    from cndash.sources.cneuromod import (
        h5_path,
        has_physio_entry,
        physio_present,
        read_h5_trs,
    )
    from cndash.sources.presence import read_tsv
    from cndash.tasks.fetch import fetch_physprep, fetch_runs, fetch_timeseries

    smoke = common.dataset_cfg(c).get("smoke", {})
    subject, segment = f"sub-{smoke['subject']}", smoke["segment"]
    root, parc = common.dataset_root(c), common.parcellation(c)
    h5_file = h5_path(root, subject, parc)
    if h5_file is None:
        print(f"Real-data leg skipped: no {parc} h5 for {subject} under {root} "
              "(needs the local cneuromod.all and S3 access).")
        return
    for step in (fetch_runs, fetch_timeseries, fetch_physprep):
        step(c, subject=smoke["subject"], segment=segment, strict=True)

    runs, _ = common.step_runs(c, smoke=True)
    rows = {(r["session"], r["segment"], r["bids_run"]): r for r in read_tsv(common.runs_tsv(c))
            if r["subject"] == subject}
    trs = read_h5_trs(h5_file, runs)
    problems = [] if runs else [f"no run of {subject} {segment}"]
    for run in runs:
        row = rows.get((run.session, run.segment, run.bids_run or ""))
        where = f"{run.segment} {run.session}"
        if row is None:
            problems.append(f"runs.tsv has no row for {subject} {where}")
        elif run not in trs:
            problems.append(f"{h5_file.name}: no key for {where}")
        elif trs[run] != int(row["bold_volumes"]) or row["h5_trs"] != str(trs[run]):
            problems.append(f"{where}: h5 has {trs[run]} TRs, runs.tsv bold_volumes "
                            f"{row['bold_volumes']}, h5_trs {row['h5_trs']!r}")
        if not has_physio_entry(root, run):
            print(f"   {where}: no physio for this run (not a failure).")
        elif physio_present(root, run):
            print(f"   {where}: physio files present.")
        else:
            print(f"   {where}: physio retrieval refused or unavailable (warning, not a failure).")
    _fail_on(problems)
    _smoke_bundle(c)
    print("Real-data leg complete.")


def _smoke_bundle(c):
    """Build the smoke run into a temporary bundle (alignment row included) and validate it.

    Without the smoke segment's source video, only atlas, brain and physio are built and checked.
    """
    from cndash.pipeline.stim import alignment_step, index_step
    from cndash.sources.cneuromod import physio_present
    from cndash.sources.presence import read_tsv
    from cndash.tasks.run import run_atlas, run_brain, run_events, run_physio, run_video

    segment = common.dataset_cfg(c)["smoke"]["segment"]
    has_video = common.settings(c, smoke=True).has_stimulus(segment)
    has_physio = all(physio_present(common.dataset_root(c), run)
                     for run in common.step_runs(c, smoke=True)[0])
    with tempfile.TemporaryDirectory() as tmp:
        steps = [run_atlas, run_brain, run_physio] + ([run_video, run_events] if has_video else [])
        built = [step(c, smoke=True, bundle=tmp) for step in steps]
        settings = common.settings(c, smoke=True, bundle=tmp)
        settings.alignment_file = Path(tmp) / "alignment.tsv"
        alignment_step(settings, common.step_runs(c, smoke=True)[0])
        rows = read_tsv(settings.alignment_file) if settings.alignment_file.is_file() else []
        # physio is expected only when the smoke run's physprep files are on disk
        expected = [step for step in steps if step is not run_physio or has_physio]
        problems = [f"{step.__name__}: nothing built" for step, counts in zip(steps, built)
                    if counts.built == 0 and step in expected] + index_step(settings)
        problems += [f"alignment {row['segment']}: {row['status']} {row['flags']}"
                     for row in rows if row["status"] != "ok"]
    if not has_video:
        print(f"   no source video for {segment}: video, events and gaze_model not built or "
              "checked.")
    _fail_on(problems)
    print("Smoke bundle built and valid.")
