"""Run discovery and selection through a Friends-shaped and a movie-shaped adapter."""

import pytest

from cndash.bundle.paths import run_ids
from cndash.dataset import group_of, load_adapter, segment_label
from cndash.sources.selection import discover_runs, parse_selection, segments_of, select_runs
from tests.adapters import FriendsLike, MovieLike, sidecar, touch


@pytest.fixture
def friends(tmp_path):
    for task in ("s01e02a", "s01e02b", "s01e03a", "s02e01a"):
        sidecar(tmp_path, "sub-01", "ses-003", task)
    sidecar(tmp_path, "sub-02", "ses-004", "s01e02a")
    sidecar(tmp_path, "sub-01", "ses-100", "s07e01a")
    touch(tmp_path / "bids" / "sub-01" / "ses-003" / "func" / "sub-01_ses-003_task-x_bold.json")
    return tmp_path


@pytest.fixture
def movie(tmp_path):
    sidecar(tmp_path, "sub-01", "ses-001", "bourne01")
    sidecar(tmp_path, "sub-01", "ses-006", "life01", run="01")
    sidecar(tmp_path, "sub-01", "ses-009", "life01", run="02")
    sidecar(tmp_path, "sub-01", "ses-007", "figures01", run="01")
    return tmp_path


def test_friends_discovery_keeps_known_tasks_in_scope(friends):
    runs = discover_runs(friends, FriendsLike, ["s01", "s02"])
    assert [(r.subject, r.segment, r.group) for r in runs] == [
        ("sub-01", "s01e02a", "s01"), ("sub-01", "s01e02b", "s01"), ("sub-01", "s01e03a", "s01"),
        ("sub-01", "s02e01a", "s02"), ("sub-02", "s01e02a", "s01")]
    assert all(r.bids_run is None for r in runs)
    assert len(discover_runs(friends, FriendsLike)) == 6  # no scope: season 7 too


def test_segment_flag_matches_by_prefix(friends):
    runs = discover_runs(friends, FriendsLike, ["s01", "s02"])
    picked = select_runs(runs, parse_selection(FriendsLike, subject="01", segment="s01e02"))
    assert segments_of(picked) == ["s01e02a", "s01e02b"]
    picked = select_runs(runs, parse_selection(FriendsLike, group="2"))
    assert segments_of(picked) == ["s02e01a"]


def test_unknown_values_are_errors(friends):
    runs = discover_runs(friends, FriendsLike, ["s01"])
    for flags in ({"subject": "09"}, {"group": "s03"}, {"segment": "s09"}):
        with pytest.raises(ValueError, match="Unknown"):
            select_runs(runs, parse_selection(FriendsLike, **flags))
    with pytest.raises(ValueError, match="Empty"):
        parse_selection(FriendsLike, subject="01,")


def test_movie_runs_keep_the_bids_run_entity(movie):
    runs = discover_runs(movie, MovieLike)
    life = [r for r in runs if r.group == "life"]
    assert [(r.session, r.bids_run) for r in life] == [("ses-006", "01"), ("ses-009", "02")]
    ids = run_ids(runs)
    assert sorted(ids[r] for r in life) == ["life01", "life01_run-2"]
    assert segments_of(select_runs(runs, parse_selection(MovieLike, group="life"))) == ["life01"]


def test_adapter_labels():
    assert segment_label(FriendsLike, "s01e02a") == "Episode 2, part a"
    assert group_of(MovieLike, "wolf03") == "wolf"
    assert segment_label(MovieLike, "nope") == "nope" and group_of(MovieLike, "nope") == "unknown"


def test_load_adapter_checks_members(tmp_path):
    (tmp_path / "good_adapter.py").write_text(
        "GROUP_LABEL = 'G'\ndef parse_task(t): return None\ndef group_label(g): return g\n"
        "def stimulus_path(root, s): return root\n")
    (tmp_path / "bad_adapter.py").write_text("GROUP_LABEL = 'G'\n")
    assert load_adapter("good_adapter", tmp_path).GROUP_LABEL == "G"
    with pytest.raises(TypeError, match="parse_task"):
        load_adapter("bad_adapter", tmp_path)


def test_segment_of_makes_one_segment_per_run(tmp_path):
    from cndash.sources.cneuromod import bids_stem, h5_run_key
    from tests.adapters import GameLike

    sidecar(tmp_path, "sub-01", "ses-002", "game", run="01")
    sidecar(tmp_path, "sub-01", "ses-002", "game", run="02")
    sidecar(tmp_path, "sub-01", "ses-002", "other", run="01")
    runs = discover_runs(tmp_path, GameLike)
    assert [(r.segment, r.group, r.task) for r in runs] == [
        ("sub01-ses002-run01", "ses-002", "game"), ("sub01-ses002-run02", "ses-002", "game")]
    assert bids_stem(runs[0]) == "sub-01_ses-002_task-game_run-01"
    assert h5_run_key(runs[0]) == "ses-002/ses-002_task-game_run-1_timeseries"
    assert run_ids(runs)[runs[0]] == "sub01-ses002-run01"
    assert segment_label(GameLike, runs[1].segment) == "Run 2"
    assert select_runs(runs, parse_selection(GameLike, segment="sub01-ses002-run02")) == runs[1:]


def test_adapter_needs_a_stimulus_member(tmp_path):
    (tmp_path / "bare_adapter.py").write_text(
        "GROUP_LABEL = 'G'\ndef parse_task(t): return None\ndef group_label(g): return g\n")
    with pytest.raises(TypeError, match="stimulus_path or stimulus_parts"):
        load_adapter("bare_adapter", tmp_path)


def test_part_mag_sidecar_is_the_run_phase_and_dup_are_not(tmp_path):
    from tests.adapters import GameLike

    func = tmp_path / "bids" / "sub-01" / "ses-001" / "func"
    stem = "sub-01_ses-001_task-game_run-01"
    for suffix in ("_part-mag_bold.json", "_part-phase_bold.json",
                   "_part-mag_bold__dup-01.json", "_part-phase_bold__dup-01.json"):
        touch(func / f"{stem}{suffix}", '{"RepetitionTime": 1.49, "dcmmeta_shape": [2, 2, 2, 9]}')
    runs = discover_runs(tmp_path, GameLike)
    assert [(r.segment, r.bids_run, r.bold_json.name) for r in runs] == [
        ("sub01-ses001-run01", "01", f"{stem}_part-mag_bold.json")]
