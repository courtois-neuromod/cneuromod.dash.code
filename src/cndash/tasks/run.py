"""Pipeline tasks: one `run-*` per step, the `run` umbrella, the fixture and the validator."""

import sys
from pathlib import Path

from invoke import task

from cndash.tasks import common
from cndash.tasks.common import STEP_HELP


def report(counts, step):
    print(f"✅ {counts.line(step)}")
    return counts


@task(help=STEP_HELP)
def run_atlas(c, subject=None, group=None, segment=None, smoke=False, bundle=None):
    """
    Build atlas/<subject>/ (labels.png, bg.png, surface pictures, parcels.json) from each dseg.
    """
    from cndash.pipeline.steps import atlas_step

    runs, _ = common.step_runs(c, subject, group, segment, smoke)
    subjects = sorted({run.subject for run in runs})
    return report(atlas_step(common.settings(c, smoke, bundle), subjects), "run-atlas")


@task(help=STEP_HELP)
def run_brain(c, subject=None, group=None, segment=None, smoke=False, bundle=None):
    """
    Build <subject>/<run>/brain.bin: z-scored parcel timeseries on acquisition time.
    """
    from cndash.pipeline.steps import brain_step

    runs, ids = common.step_runs(c, subject, group, segment, smoke)
    return report(brain_step(common.settings(c, smoke, bundle), runs, ids), "run-brain")


@task(help=STEP_HELP)
def run_physio(c, subject=None, group=None, segment=None, smoke=False, bundle=None):
    """
    Build <subject>/<run>/physio.bin (PPG ECG RSP EDA at 50 Hz, QC, peak events).
    """
    from cndash.pipeline.steps import physio_step

    runs, ids = common.step_runs(c, subject, group, segment, smoke)
    return report(physio_step(common.settings(c, smoke, bundle), runs, ids), "run-physio")


@task(help=STEP_HELP)
def run_video(c, subject=None, group=None, segment=None, smoke=False, bundle=None):
    """
    Encode stim/<segment>/video.mp4 (H.264, bundle.video) for segments whose source is on disk.
    """
    from cndash.pipeline.steps import video_step
    from cndash.sources.selection import segments_of

    runs, _ = common.step_runs(c, subject, group, segment, smoke)
    return report(video_step(common.settings(c, smoke, bundle), segments_of(runs)), "run-video")


@task(help=STEP_HELP)
def run_events(c, subject=None, group=None, segment=None, smoke=False, bundle=None):
    """
    Build stim/<segment>/events.json, gaze_model.* and audio_envelope.* (needs video.mp4).
    """
    from cndash.pipeline.stim import events_step
    from cndash.sources.selection import segments_of

    runs, _ = common.step_runs(c, subject, group, segment, smoke)
    return report(events_step(common.settings(c, smoke, bundle), segments_of(runs)),
                  "run-events")


@task(help={**STEP_HELP, "strict": "Exit 1 if any run is flagged."})
def run_alignment(c, subject=None, group=None, segment=None, smoke=False, strict=False):
    """
    Add the selected runs to the alignment report (durations, speech-BOLD lag).
    """
    from cndash.pipeline.stim import alignment_step
    from cndash.sources.presence import read_tsv

    settings = common.settings(c, smoke)
    runs, _ = common.step_runs(c, subject, group, segment, smoke)
    counts = report(alignment_step(settings, runs), "run-alignment")
    if strict and settings.alignment_file.is_file():
        wanted = {(r.subject, r.session, r.segment) for r in runs}
        flagged = [row for row in read_tsv(settings.alignment_file)
                   if (row["subject"], row["session"], row["segment"]) in wanted
                   and row["status"] == "flagged"]
        if flagged:
            print(f"❌ --strict: {len(flagged)} flagged run(s)")
            sys.exit(1)
    return counts


@task(help={"bundle": "Bundle directory (default: bundle.dir in invoke.yaml)."})
def run_index(c, bundle=None):
    """
    Rewrite index.json from the bundle on disk, then validate the whole bundle.
    """
    from cndash.pipeline.stim import index_step

    problems = index_step(common.settings(c, bundle=bundle))
    for problem in problems:
        print(f"PROBLEM: {problem}")
    if problems:
        sys.exit(1)
    print("✅ run-index: index.json written, bundle valid.")


@task(help={**STEP_HELP, "force": "Clean the selection's outputs first, then run."})
def run(c, subject=None, group=None, segment=None, smoke=False, force=False):
    """
    Full pipeline: atlas, brain, physio, video, events, alignment, index, player.

    Steps are called in the body (not pre=), so the flags reach each of them.
    Does not call `run-fixture`: the fixture is a tracked test asset.
    """
    from airoh.provenance import record_run

    from cndash.tasks.clean import clean
    from cndash.tasks.player import run_player

    selection = {"subject": subject, "group": group, "segment": segment, "smoke": smoke}
    if force:
        print("--force: removing the selection's outputs before running")
        clean(c, **selection)
    for step in (run_atlas, run_brain, run_physio, run_video, run_events):
        step(c, **selection)
    run_alignment(c, **selection)
    run_index(c)
    run_player(c)
    record_run(c, tasks="run-atlas run-brain run-physio run-video run-events "
                        "run-alignment run-index run-player")


@task(help={"video": "Also re-encode the two fixture videos (depends on the ffmpeg build)."})
def run_fixture(c, video=False):
    """
    Regenerate the synthetic fixture bundle (fixture_dir, default the package's own).

    Deterministic, except video.mp4: it is committed and only re-encoded with --video. Not
    called by `run`, and `clean` never touches it: a tracked test asset, not a computed output.
    """
    from cndash.bundle.fixture import build_fixture
    from cndash.tasks.player import fixture_dir

    target = fixture_dir(c)
    build_fixture(target, video=video)
    print(f"Fixture written to {target}")


@task(help={"bundle": "Path to the bundle directory to validate."})
def validate_bundle(c, bundle):
    """
    Validate any bundle against the format spec; exit non-zero on problems.
    """
    from cndash.bundle.validate import validate_bundle as validate

    problems = validate(Path(bundle))
    for problem in problems:
        print(f"PROBLEM: {problem}")
    if problems:
        sys.exit(1)
    print(f"{bundle}: no problem found.")
