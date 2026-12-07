import json
import shutil

import pytest

from cndash.bundle.fixture import PACKAGED_FIXTURE, FixtureAdapter
from cndash.bundle.index import build_index, write_index
from cndash.bundle.validate import validate_bundle
from cndash.dataset import segment_label

FIXTURE = PACKAGED_FIXTURE
FACTS = {"duration_s": 20.0, "width": 160, "height": 90, "fps": 10, "has_audio": False}


@pytest.fixture
def bundle(tmp_path):
    target = tmp_path / "bundle"
    shutil.copytree(FIXTURE, target)
    (target / "index.json").unlink()
    return target


def test_index_matches_committed_fixture(bundle):
    built = build_index(bundle, kind="fixture", probe=lambda path: FACTS, adapter=FixtureAdapter)
    committed = json.loads((FIXTURE / "index.json").read_text())
    assert built == committed


def test_write_index_validates(bundle):
    assert write_index(bundle, kind="fixture", probe=lambda path: FACTS,
                       adapter=FixtureAdapter) == []
    assert (bundle / "index.json").read_text().endswith("\n")


def test_run_of_unindexed_segment_is_dropped(bundle):
    shutil.rmtree(bundle / "stim" / "s02e01a")
    index = build_index(bundle, kind="fixture", probe=lambda path: FACTS, adapter=FixtureAdapter)
    assert {run["segment"] for run in index["runs"]} == {"s01e01a"}
    assert [g["id"] for g in index["groups"]] == ["s01"]


def test_lane_needs_file_and_meta_key(bundle):
    (bundle / "sub-01" / "s01e01a" / "gaze.bin").unlink()
    index = build_index(bundle, kind="fixture", probe=lambda path: FACTS, adapter=FixtureAdapter)
    run = next(r for r in index["runs"] if r["path"] == "sub-01/s01e01a")
    assert run["lanes"] == {"brain": True, "physio": True, "gaze": False}


def test_labels_come_from_the_adapter():
    assert segment_label(FixtureAdapter, "s01e02a") == "s01e02a"
    assert segment_label(FixtureAdapter, "weird") == "weird"
    assert segment_label(None, "s01e02a") == "s01e02a"


def test_without_adapter_one_unknown_group(bundle):
    index = build_index(bundle, kind="fixture", probe=lambda path: FACTS)
    assert index["group_label"] == "Group"
    assert index["groups"] == [{"id": "unknown", "label": "unknown",
                                "segments": ["s01e01a", "s02e01a"]}]


def test_events_are_optional(bundle):
    (bundle / "stim" / "s02e01a" / "events.json").unlink()
    assert write_index(bundle, kind="fixture", probe=lambda path: FACTS,
                       adapter=FixtureAdapter) == []
    index = json.loads((bundle / "index.json").read_text())
    segments = {s["id"]: s for s in index["segments"]}
    assert "events" in segments["s01e01a"] and "events" not in segments["s02e01a"]
    assert {r["segment"] for r in index["runs"]} == {"s01e01a", "s02e01a"}


def test_validator_checks_groups(bundle):
    write_index(bundle, kind="fixture", probe=lambda path: FACTS, adapter=FixtureAdapter)
    index = json.loads((bundle / "index.json").read_text())
    index["groups"][0]["segments"].append("s02e01a")
    (bundle / "index.json").write_text(json.dumps(index))
    problems = validate_bundle(bundle)
    assert any("s02e01a" in p and "disagrees" in p for p in problems), problems


def test_time_scale_and_source_starts_reach_the_index(bundle):
    index = build_index(bundle, kind="demo", probe=lambda path: FACTS, time_scale=4,
                        source_starts={"s01e01a": 123.5}, adapter=FixtureAdapter)
    assert index["time_scale"] == 4
    starts = {s["id"]: s["source_start_s"] for s in index["segments"]}
    assert starts["s01e01a"] == 123.5
    assert all(v == 0.0 for k, v in starts.items() if k != "s01e01a")


def test_a_clip_label_replaces_the_adapter_label(bundle):
    index = build_index(bundle, kind="demo", probe=lambda path: FACTS, adapter=FixtureAdapter,
                        labels={"s01e01a": "Level 1 to level 4"})
    labels = {segment["id"]: segment["label"] for segment in index["segments"]}
    assert labels == {"s01e01a": "Level 1 to level 4", "s02e01a": "s02e01a"}
