"""Standard CNeuroMod layout: h5 keys, physprep names, listings, presence."""

import h5py
import numpy as np

from cndash.sources.cneuromod import (
    bids_stem,
    h5_path,
    h5_run_key,
    has_physio_entry,
    physio_paths,
    physio_present,
    read_h5_trs,
)
from cndash.sources.listing import (
    availability_rows,
    run_rows,
    stimuli_guard,
    update_runs_h5_trs,
    write_runs_tsv,
)
from cndash.sources.presence import is_present, read_tsv
from cndash.sources.selection import discover_runs
from tests.adapters import FriendsLike, MovieLike, sidecar, touch


def _movie_runs(root):
    sidecar(root, "sub-01", "ses-001", "bourne01", volumes=12)
    sidecar(root, "sub-01", "ses-006", "life01", run="01", volumes=8)
    return discover_runs(root, MovieLike)


def test_names_with_and_without_run_entity(tmp_path):
    bourne, life = _movie_runs(tmp_path)
    assert bids_stem(life) == "sub-01_ses-006_task-life01_run-01"
    assert h5_run_key(life) == "ses-006/ses-006_task-life01_run-1_timeseries"
    assert h5_run_key(bourne) == "ses-001/ses-001_task-bourne01_timeseries"


def test_physio_names_follow_the_tree(tmp_path):
    bourne, life = _movie_runs(tmp_path)
    func = tmp_path / "physprep" / "sub-01" / "ses-006" / "func"
    touch(func / "sub-01_ses-006_task-life01_run-01_desc-preproc_physio.tsv.gz")
    touch(func / "sub-01_ses-006_task-life01_run-01_events.tsv")
    touch(func / "sub-01_ses-006_task-life01_desc-quality.json")  # movie10: no run entity
    paths = physio_paths(tmp_path, life)
    assert paths["events"].name == "sub-01_ses-006_task-life01_run-01_events.tsv"
    assert paths["quality"].name == "sub-01_ses-006_task-life01_desc-quality.json"
    assert has_physio_entry(tmp_path, life) and physio_present(tmp_path, life)
    # Friends' name when nothing is listed, and no physio for that run
    assert physio_paths(tmp_path, bourne)["events"].name.endswith("_desc-physio_events.tsv")
    assert not has_physio_entry(tmp_path, bourne)


def test_broken_annex_link_is_absent(tmp_path):
    link = tmp_path / "x.h5"
    link.symlink_to(tmp_path / "missing")
    assert not is_present(link)


def test_runs_tsv_and_h5_trs(tmp_path):
    runs = _movie_runs(tmp_path)
    folder = tmp_path / "timeseries" / "timeseries" / "p" / "sub-01"
    folder.mkdir(parents=True)
    with h5py.File(folder / "sub-01_timeseries.h5", "w") as handle:
        handle["ses-001/ses-001_task-bourne01_timeseries"] = np.zeros((12, 3))
        handle["ses-006/ses-006_task-life01_run-1_timeseries"] = np.zeros((7, 3))
    assert h5_path(tmp_path, "sub-01", "p") is not None
    assert sorted(read_h5_trs(folder / "sub-01_timeseries.h5", runs).values()) == [7, 12]
    tsv = tmp_path / "runs.tsv"
    assert write_runs_tsv(tsv, runs) == 2
    assert update_runs_h5_trs(tsv, runs, tmp_path, "p") == {"sub-01": (2, 2, 1)}
    rows = {r["segment"]: r for r in read_tsv(tsv)}
    assert (rows["life01"]["bids_run"], rows["life01"]["h5_trs"]) == ("01", "7")
    assert run_rows(runs)[0]["repetition_time"] == 1.49


def test_availability_without_annotations(tmp_path):
    runs = _movie_runs(tmp_path)
    touch(MovieLike.stimulus_path(tmp_path, "life01"))
    rows = {r["segment"]: r for r in availability_rows(runs, tmp_path, "p", MovieLike, {})}
    assert rows["life01"]["video"] == "yes" and rows["bourne01"]["video"] == "no"
    assert rows["life01"]["annotations"] == "none" and rows["life01"]["timeseries"] == "no"


def test_stimuli_guard():
    assert "Refusing" in stimuli_guard(["a", "b"], None, None, False, FriendsLike.STIMULUS_MB)
    assert stimuli_guard(["a"], "s01", None, False, 580) is None
    assert stimuli_guard(["a"], None, None, True, 580) is None


def test_split_pending_and_classify(tmp_path):
    from cndash.sources.presence import classify_attempts, split_pending

    touch(tmp_path / "here.h5")
    present, to_attempt, skipped = split_pending(tmp_path, ["here.h5", "known.h5", "new.h5"],
                                                 {"known.h5"})
    assert (present, to_attempt, skipped) == (["here.h5"], ["new.h5"], ["known.h5"])
    touch(tmp_path / "new.h5")
    assert classify_attempts(tmp_path, ["new.h5", "gone.h5"]) == ({"new.h5"}, {"gone.h5"})


def test_remove_symlink_never_follows_and_real_dir_needs_clone_flag(tmp_path):
    import pytest

    from cndash.sources.presence import remove_link_or_tree

    target = tmp_path / "shared"
    touch(target / "keep.txt")
    link = tmp_path / "link"
    link.symlink_to(target)
    assert remove_link_or_tree(link) == "unlinked" and (target / "keep.txt").is_file()
    assert remove_link_or_tree(link) == "absent"
    with pytest.raises(RuntimeError, match="not a symlink"):
        remove_link_or_tree(target)
    assert remove_link_or_tree(target, is_clone=True) == "removed" and not target.exists()


def test_assembled_stimulus_present_only_with_every_part(tmp_path):
    from cndash.dataset import stimulus_files, stimulus_present
    from tests.adapters import GameLike

    segment = "sub01-ses002-run01"
    files = stimulus_files(GameLike, tmp_path, segment)
    assert [f.name for f in files] == [f"{segment}_a.mp4", f"{segment}_b.mp4"]
    assert not stimulus_present(GameLike, tmp_path, segment)
    touch(files[0], "x")
    assert not stimulus_present(GameLike, tmp_path, segment)
    touch(files[1], "x")
    assert stimulus_present(GameLike, tmp_path, segment)


def test_has_physprep_is_the_subdataset_mount_point(tmp_path):
    from cndash.tasks.fetch import has_physprep

    assert not has_physprep(tmp_path)  # e.g. mariostars: no physiology at all
    (tmp_path / "physprep").mkdir()  # uninstalled subdataset: an empty mount point
    assert has_physprep(tmp_path)
