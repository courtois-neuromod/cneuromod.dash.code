"""Clean tasks: one `clean-*` per pipeline step, the `clean` umbrella, and source removal."""

from pathlib import Path

from invoke import task

from cndash.tasks import common
from cndash.tasks.common import STEP_HELP


def _selection(c, subject, group, segment, smoke):
    """(runs, ids) for a selection, or (None, None) for "everything" (no flags)."""
    if not (subject or group or segment or smoke):
        return None, None
    return common.step_runs(c, subject, group, segment, smoke)


def _segments(c, selection):
    from cndash.sources.selection import segments_of

    runs, _ = _selection(c, *selection)
    return None if runs is None else segments_of(runs)


@task(help=STEP_HELP)
def clean_atlas(c, subject=None, group=None, segment=None, smoke=False):
    """
    Remove atlas/<subject>/ for the selection (all atlases without flags).
    """
    from cndash.pipeline.clean import clean_atlas as remove

    runs, _ = _selection(c, subject, group, segment, smoke)
    subjects = None if runs is None else sorted({run.subject for run in runs})
    print(f"🧹 clean-atlas: {remove(common.bundle_dir(c), subjects)} removed")


def _clean_lane(c, lane, filename, selection):
    from cndash.pipeline.clean import clean_lane

    runs, ids = _selection(c, *selection)
    print(f"🧹 clean-{lane}: {clean_lane(common.bundle_dir(c), lane, filename, runs, ids)} "
          "removed")


@task(help=STEP_HELP)
def clean_brain(c, subject=None, group=None, segment=None, smoke=False):
    """
    Remove brain.bin and its meta.json entry for the selection.
    """
    _clean_lane(c, "brain", "brain.bin", (subject, group, segment, smoke))


@task(help=STEP_HELP)
def clean_physio(c, subject=None, group=None, segment=None, smoke=False):
    """
    Remove physio.bin and the `physio` key of meta.json for the selection.
    """
    _clean_lane(c, "physio", "physio.bin", (subject, group, segment, smoke))


@task(help=STEP_HELP)
def clean_video(c, subject=None, group=None, segment=None, smoke=False):
    """
    Remove stim/<segment>/video.mp4 for the selection's segments.
    """
    from cndash.pipeline.clean import clean_video as remove

    segments = _segments(c, (subject, group, segment, smoke))
    print(f"🧹 clean-video: {remove(common.bundle_dir(c), segments)} removed")


@task(help=STEP_HELP)
def clean_events(c, subject=None, group=None, segment=None, smoke=False):
    """
    Remove events.json, gaze_model.* and audio_envelope.* for the selection's segments.
    """
    from cndash.pipeline.clean import clean_events as remove

    segments = _segments(c, (subject, group, segment, smoke))
    print(f"🧹 clean-events: {remove(common.bundle_dir(c), segments)} segment(s) cleaned")


@task(help=STEP_HELP)
def clean_alignment(c, subject=None, group=None, segment=None, smoke=False):
    """
    Remove the selection's rows from the alignment report (the whole file without flags).
    """
    from cndash.pipeline.clean import clean_alignment as remove

    runs, _ = _selection(c, subject, group, segment, smoke)
    path = Path(c.config.get("bundle", {}).get("alignment_file", "output_data/alignment.tsv"))
    print(f"🧹 clean-alignment: {remove(path, runs)} row(s) removed")


@task
def clean_index(c):
    """
    Remove index.json (rewritten by every run-index).
    """
    from cndash.pipeline.clean import clean_index as remove

    print(f"🧹 clean-index: {remove(common.bundle_dir(c))} removed")


@task(help=STEP_HELP)
def clean(c, subject=None, group=None, segment=None, smoke=False):
    """
    Remove computed outputs (the selection's, or all of them without flags).

    Never touches the fixture, the demo, the demo player or source_data/.
    """
    from cndash.pipeline.clean import prune_empty
    from cndash.tasks.player import clean_player

    selection = {"subject": subject, "group": group, "segment": segment, "smoke": smoke}
    for step in (clean_atlas, clean_brain, clean_physio, clean_video, clean_events,
                 clean_alignment):
        step(c, **selection)
    clean_index(c)
    if not (subject or group or segment or smoke):
        clean_player(c)
    if common.bundle_dir(c).is_dir():
        prune_empty(common.bundle_dir(c))


def remove_source(c, name, is_clone):
    """Remove a `datasets:` entry under source_data/ (a symlink, or a clone if `is_clone`)."""
    from cndash.sources.presence import remove_link_or_tree

    path = common.dataset_dir(c, name)
    print(f"{path}: {remove_link_or_tree(path, is_clone=is_clone)}")


@task
def clean_cneuromod(c):
    """
    Remove the source_data/cneuromod.all symlink (never its target).
    """
    remove_source(c, "cneuromod_all", is_clone=False)


@task
def clean_source(c):
    """
    Remove all fetched source data: datasets, nilearn assets, derived listings.

    Calls the adapter's `extra_clean_source(c)` when it has one. Never drops or removes
    anything inside the shared cneuromod.all checkout.
    """
    import shutil

    from cndash.dataset import option

    clean_cneuromod(c)
    extra = option(common.adapter(c), "extra_clean_source")
    if extra:
        extra(c)
    common.asset_path(c, "parcel_labels").unlink(missing_ok=True)
    shutil.rmtree(common.asset_path(c, "template_t1"), ignore_errors=True)
    for listing in (common.runs_tsv(c), common.availability_tsv(c)):
        listing.unlink(missing_ok=True)
