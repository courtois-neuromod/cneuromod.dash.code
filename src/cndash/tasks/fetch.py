"""Fetch tasks: the cneuromod.all link, the run list, timeseries, physio, video, nilearn assets.

Everything sits under the standard `cneuromod.all/<dataset>` layout; a dataset's own inputs
(annotations, ...) are fetched by its adapter's optional `extra_fetch(c)`, which `fetch` calls
(with `subject`, `group`, `segment` when it takes them).
"""

import inspect
from pathlib import Path

from invoke import task

from cndash.tasks import common
from cndash.tasks.common import SELECTION_HELP


@task(help={
    "source": "Existing cneuromod.all checkout to symlink instead of cloning "
              "(default: the `source:` key in invoke.yaml, ../cneuromod.all).",
})
def fetch_cneuromod(c, source=None):
    """
    Make the cneuromod.all superdataset available under source_data/.

    Symlinks an existing local checkout (or clones the remote when none is found). Tree only:
    no annexed content. Later fetch steps install subdatasets and get content *inside that
    checkout*, which is the intended sharing, not a side effect. No-op when it exists.
    """
    from airoh.datalad import install_dataset

    install_dataset(c, "cneuromod_all", source=source)


@task(help={**SELECTION_HELP, "strict": "Fail if <dataset>/bids cannot be installed."})
def fetch_runs(c, subject=None, group=None, segment=None, strict=False):
    """
    List the dataset's BOLD runs and write source_data/runs.tsv.

    Installs <dataset>/bids (no content; sidecars are plain git), then records per run:
    subject, session, segment, bids_run, group, bold_volumes (the sidecar's dcmmeta_shape[3])
    and repetition_time. runs.tsv is a derived listing, regenerated on every call and gitignored.
    """
    from cndash.sources.listing import write_runs_tsv

    common.install_subdataset_once(f"{common.dataset_name(c)}/bids", common.cneuromod_dir(c),
                                   strict=strict)
    runs = common.selected_runs(c, subject, group, segment)
    n_rows = write_runs_tsv(common.runs_tsv(c), runs)
    print(f"📝 {n_rows} runs written to {common.runs_tsv(c)}")


def get_paths(c, relpaths, failures):
    """`datalad get` cneuromod.all-relative paths, tolerantly, remembering what fails.

    Mutates `failures` and returns `(present, fetched, skipped, failed)` counts.
    """
    from airoh.datalad import datalad_get

    from cndash.sources.presence import classify_attempts, split_pending

    root = common.cneuromod_dir(c)
    present, to_attempt, skipped = split_pending(root, relpaths, failures)
    fetched, failed = set(), set()
    if to_attempt:
        datalad_get(to_attempt, root)
        fetched, failed = classify_attempts(root, to_attempt)
    failures |= failed
    failures -= fetched | set(present)
    return len(present), len(fetched), len(skipped), len(failed)


def print_counts(label, counts):
    present, fetched, skipped, failed = counts
    print(f"   {label}: {present} present, {fetched} fetched, "
          f"{skipped} skipped (known failures), {failed} failed")


@task(help={**SELECTION_HELP, "strict": "Fail if <dataset>/timeseries cannot be installed."})
def fetch_timeseries(c, subject=None, group=None, segment=None, strict=False):
    """
    Retrieve the parcel timeseries (h5, dseg, mask) of the selected subjects.

    One h5 per subject holds every run, so --group / --segment only decide which subjects are
    needed. Content needs CNeuroMod S3 credentials: without them this warns and skips (exit 0),
    remembering the failure in source_data/.fetch_failures.json. Adds `h5_trs` to runs.tsv for
    subjects whose h5 is present.
    """
    from airoh.datalad import load_known_failures, prefetch_pattern, save_known_failures

    from cndash.sources.listing import update_runs_h5_trs

    root, name, parc = common.cneuromod_dir(c), common.dataset_name(c), common.parcellation(c)
    runs = common.selected_runs(c, subject, group, segment)
    subjects = {run.subject for run in runs}
    common.install_subdataset_once(f"{name}/timeseries", root, strict=strict)

    failures = load_known_failures(common.source_dir(c))
    subdir = f"{name}/timeseries/timeseries/{parc}"
    totals = [0, 0, 0, 0]
    print(f"📥 Timeseries ({parc}) for {len(subjects)} subject(s): {', '.join(sorted(subjects))}")
    for pattern in ("*_timeseries.h5", "*_dseg.nii.gz", "*_mask.nii.gz"):
        present, fetched, skipped, new_failures, resolved = prefetch_pattern(
            root, pattern, subdir=subdir, skip_set=failures,
            match=lambda path: path.parent.name in subjects,
        )
        failures |= new_failures
        failures -= resolved
        for index, value in enumerate((present, fetched, skipped, len(new_failures))):
            totals[index] += value
    save_known_failures(common.source_dir(c), failures)
    print_counts("files", totals)
    if totals[2] or totals[3]:
        print("   Inaccessible content is expected without CNeuroMod S3 credentials; "
              "see source_data/CONTENT.md.")
    if common.runs_tsv(c).is_file():
        summary = update_runs_h5_trs(common.runs_tsv(c), runs, common.dataset_root(c), parc)
        for sub, (n_runs, n_found, n_mismatch) in summary.items():
            print(f"   {sub}: h5_trs filled for {n_found}/{n_runs} runs, "
                  f"{n_mismatch} differ from bold_volumes")
        absent = sorted(subjects - set(summary))
        if absent:
            print(f"   h5 not present for {', '.join(absent)}: h5_trs left empty.")


def has_physprep(dataset_root) -> bool:
    """True if the dataset has a physprep subdataset (installed or not: its mount point exists).

    cneuromod.all keeps an empty directory for every uninstalled subdataset, so a dataset
    without the directory has no physiology at all.
    """
    return (Path(dataset_root) / "physprep").is_dir()


@task(help={**SELECTION_HELP, "strict": "Fail if <dataset>/physprep cannot be installed."})
def fetch_physprep(c, subject=None, group=None, segment=None, strict=False):
    """
    Retrieve the physio files (preproc physio and events) of the selected runs.

    Installs <dataset>/physprep (no content), then gets explicit paths for the selected runs
    only. A run with no physprep files is reported as "no physio", not as a failure; so is
    every run of a dataset with no physprep subdataset at all (e.g. mariostars), even with
    `--strict`. Content retrieval warns and skips on failure (exit 0) and is remembered.
    """
    from airoh.datalad import load_known_failures, save_known_failures

    from cndash.sources.cneuromod import has_physio_entry, physio_annexed

    root, name = common.cneuromod_dir(c), common.dataset_name(c)
    runs = common.selected_runs(c, subject, group, segment)
    if not has_physprep(common.dataset_root(c)):
        print(f"📥 Physio for {len(runs)} run(s): {name} has no physprep subdataset, "
              f"0 with physio, {len(runs)} no physio")
        return
    common.install_subdataset_once(f"{name}/physprep", root, strict=strict)

    failures = load_known_failures(common.source_dir(c))
    relpaths, no_physio = [], 0
    for run in runs:
        if has_physio_entry(common.dataset_root(c), run):
            relpaths += [f"{name}/{rel}" for rel in physio_annexed(common.dataset_root(c), run)]
        else:
            no_physio += 1
    print(f"📥 Physio for {len(runs)} run(s): {len(runs) - no_physio} with physio, "
          f"{no_physio} no physio")
    counts = get_paths(c, relpaths, failures)
    save_known_failures(common.source_dir(c), failures)
    print_counts("files", counts)
    if counts[2] or counts[3]:
        print("   Retrieval refused or unavailable without credentials; "
              "see source_data/CONTENT.md.")


@task(help={
    **SELECTION_HELP,
    "all": "Fetch every selected segment's video even with no --group / --segment.",
    "strict": "Fail if the stimuli subdataset cannot be installed.",
})
def fetch_stimuli(c, subject=None, group=None, segment=None, all_=False, strict=False):
    """
    Retrieve the source video of the selected segments.

    Segments come from the selected runs. With no --group and no --segment this prints the
    segment count and estimated size and stops (exit 0) unless --all is passed. Installs the
    stimuli subdataset (no recursion, no content). Content needs credentials: failures warn,
    skip and are cached.
    """
    from airoh.datalad import load_known_failures, save_known_failures

    from cndash.dataset import option
    from cndash.sources.listing import stimuli_estimate, stimuli_guard
    from cndash.sources.selection import segments_of

    dataset = common.adapter(c)
    if option(dataset, "stimulus_parts") is not None:
        print("🫧 fetch-stimuli: the video is assembled from parts; the adapter's extra_fetch "
              "retrieves them.")
        return
    mb_each = option(dataset, "STIMULUS_MB")
    segments = segments_of(common.selected_runs(c, subject, group, segment))
    refusal = stimuli_guard(segments, group, segment, all_, mb_each)
    if refusal:
        print(f"🛑 {refusal}")
        return
    root, name = common.cneuromod_dir(c), common.dataset_name(c)
    common.install_subdataset_once(f"{name}/{option(dataset, 'STIMULI_SUBDATASET')}", root,
                                   strict=strict)
    n_segments, gigabytes = stimuli_estimate(segments, mb_each)
    print(f"📥 Video: {n_segments} segment(s), up to {gigabytes:.1f} GB")
    failures = load_known_failures(common.source_dir(c))
    relpaths = [str(Path(name) / Path(dataset.stimulus_path(Path("."), seg)))
                for seg in segments]
    counts = get_paths(c, relpaths, failures)
    save_known_failures(common.source_dir(c), failures)
    print_counts("videos", counts)
    if counts[2] or counts[3]:
        print("   Videos need credentials; see source_data/CONTENT.md.")


@task
def fetch_parcel_labels(c):
    """
    Write the parcel names table (files.parcel_labels: atlas_label, name, network).

    Cortical names from nilearn's Schaefer 2018 (1000 parcels, 7 networks), then
    subcortex_Tian_<n> (1001-1050) and cerebellum_Nettekoven_<n> (above 1050), restricted to the
    labels of the smoke subject's dseg and checked against the expected per-network counts.
    Needs that dseg (`fetch-timeseries`) and network access for nilearn. No-op if present.
    """
    from cndash.lanes.parcel_labels import write_parcel_labels
    from cndash.sources.cneuromod import dseg_path

    target = common.asset_path(c, "parcel_labels")
    if target.is_file():
        print(f"🫧 {target} already there.")
        return
    subject = f"sub-{common.dataset_cfg(c).get('smoke', {}).get('subject', '01')}"
    dseg = dseg_path(common.dataset_root(c), subject, common.parcellation(c))
    if dseg is None:
        print(f"🛑 No dseg for {subject}: run `invoke fetch-timeseries --subject "
              f"{subject[4:]}` first.")
        return
    write_parcel_labels(target, common.asset_path(c, "template_t1"), dseg_path=dseg)
    print(f"📝 {target} written from {dseg.name}")


@task
def fetch_template(c):
    """
    Download the 1 mm MNI152NLin2009cAsym T1 (TemplateFlow) into files.template_t1.

    The atlas background, in the space of the 09c asymmetric parcellation. No-op if cached.
    """
    from cndash.lanes.parcel_labels import fetch_template as fetch_mni

    print(f"📥 template T1: {fetch_mni(common.asset_path(c, 'template_t1'))}")


@task(help={
    **SELECTION_HELP,
    "source": "Existing cneuromod.all checkout to symlink.",
    "all": "Fetch videos even with no --group / --segment.",
    "strict": "Fail if a subdataset cannot be installed (content stays tolerant).",
})
def fetch(c, subject=None, group=None, segment=None, source=None, all_=False, strict=False):
    """
    Retrieve every source for the selection and record where it came from.

    Writes source_data/runs.tsv, source_data/availability.tsv (which lanes exist per segment)
    and source_data/MANIFEST.json. Calls the adapter's `extra_fetch(c)` when it has one.
    Retrieval only: no run-* step ever pulls.
    """
    from airoh.provenance import record_sources

    from cndash.dataset import option
    from cndash.sources.listing import availability_rows, format_table, write_availability

    selection = {"subject": subject, "group": group, "segment": segment}
    fetch_cneuromod(c, source=source)
    fetch_runs(c, **selection, strict=strict)
    fetch_timeseries(c, **selection, strict=strict)
    fetch_physprep(c, **selection, strict=strict)
    fetch_stimuli(c, **selection, all_=all_, strict=strict)
    extra = option(common.adapter(c), "extra_fetch")
    if extra:
        takes_selection = "subject" in inspect.signature(extra).parameters
        extra(c, **selection) if takes_selection else extra(c)
    fetch_template(c)
    fetch_parcel_labels(c)

    runs = common.selected_runs(c, subject, group, segment)
    rows = availability_rows(runs, common.dataset_root(c), common.parcellation(c),
                             common.adapter(c), common.roots(c))
    write_availability(common.availability_tsv(c), rows)
    print(format_table(rows))
    print(f"📝 availability written to {common.availability_tsv(c)}")
    record_sources(c)
    print("✅ fetch complete.")
