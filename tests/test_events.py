"""events.json through the adapter: clipping, skipped tracks, and a dataset with no events."""

import json

import pandas as pd

from cndash.bundle.format import read_signal_block
from cndash.lanes.events import build_events, build_gaze_model, clip_events, write_events
from cndash.pipeline.steps import Settings
from cndash.pipeline.stim import events_step
from tests.adapters import FriendsLike, MovieLike


def test_build_events_clips_and_skips():
    events, skipped = build_events(FriendsLike, {}, "s01e01a", 20.0, ("scenes", "speech"))
    assert skipped == ["speech"]
    (scenes,) = events["tracks"]
    assert [e["label"] for e in scenes["events"]] == ["first", "late"]
    assert scenes["events"][1]["duration_s"] == 15.0
    assert (events["duration_s"], scenes["kind"]) == (20.0, "interval")


def test_clip_events_clamps_words():
    words = [{"onset_s": 9.0, "duration_s": 2.0, "text": "end"}]
    (event,) = clip_events([{"onset_s": 8.0, "duration_s": 5.0, "label": "x", "words": words}],
                           10.0)
    assert event["duration_s"] == 2.0 and event["words"][0]["duration_s"] == 1.0


def test_write_events(tmp_path):
    write_events(tmp_path, {"duration_s": 1.0, "tracks": []})
    assert json.loads((tmp_path / "events.json").read_text())["tracks"] == []


def test_gaze_model_names_its_model(tmp_path):
    table = tmp_path / "gaze.tsv"
    pd.DataFrame({"h": [10, 20], "w": [40, 80], "p": [1, 2]}).to_csv(table, sep="\t", index=False)
    descriptor = build_gaze_model(table, tmp_path, 25.0, 160, 100, 2, model="DeepGaze MR")
    assert descriptor["label"] == "DeepGaze MR (model prediction)"
    values = read_signal_block(tmp_path / "gaze_model.bin", descriptor)
    assert abs(values["x"][1] - 0.5) < 1e-3


def test_dataset_without_event_tracks_writes_no_events(tmp_path, capsys, monkeypatch):
    stim = tmp_path / "bundle" / "stim" / "life01"
    stim.mkdir(parents=True)
    (stim / "video.mp4").write_bytes(b"")
    monkeypatch.setattr("cndash.lanes.video.probe", lambda path: {"duration_s": 1.0})
    monkeypatch.setattr("cndash.lanes.audio.build_audio_envelope", lambda *a: False)
    settings = Settings(bundle=tmp_path / "bundle", dataset_root=tmp_path, parcellation="p",
                        labels_tsv=tmp_path, template_dir=tmp_path, alignment_file=tmp_path,
                        adapter=MovieLike, event_tracks=("scenes",))
    counts = events_step(settings, ["life01"])
    assert not (stim / "events.json").exists() and counts.present == 1
    out = capsys.readouterr().out
    assert "events skipped: no event tracks" in out and "gaze_model skipped" in out


def test_clean_events_removes_every_run_events_output(tmp_path):
    from cndash.pipeline.clean import clean_events

    stim = tmp_path / "stim" / "life01"
    stim.mkdir(parents=True)
    names = ("video.mp4", "events.json", "gaze_model.json", "gaze_model.bin",
             "audio_envelope.json", "audio_envelope.bin")
    for name in names:
        (stim / name).write_text("x")
    assert clean_events(tmp_path, ["life01"]) == 1
    assert sorted(p.name for p in stim.iterdir()) == ["video.mp4"]


def test_gaze_model_row_count_checked(tmp_path):
    import pytest

    table = tmp_path / "gaze.tsv"
    table.write_text("h\tw\tp\n1\t1\t1\n1\t1\t1\n")
    build_gaze_model(table, tmp_path, 2.0, 10, 10, 3)  # off by one is tolerated
    with pytest.raises(ValueError, match="rows but the video has"):
        build_gaze_model(table, tmp_path, 2.0, 10, 10, 5)
