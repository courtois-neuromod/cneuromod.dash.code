"""Steps that work per segment or over the whole bundle: events, alignment report, index.

Same rules as cndash/pipeline/steps.py: read only, skip absent inputs, idempotent by existence
(except index.json, always rewritten because it is cheap and must match the bundle on disk).
Inputs that only some datasets have (annotation tracks, model gaze, transcripts) come from the
adapter's optional members; a dataset without one skips that output.
"""

from cndash.bundle.paths import stim_dir
from cndash.dataset import option
from cndash.pipeline.counts import Counts, skip_input
from cndash.sources.cneuromod import h5_path, physio_paths
from cndash.sources.presence import is_present, read_tsv

ROW_KEY = ("subject", "session", "segment")


def events_step(settings, segments):
    """events.json (needs video.mp4 for duration_s), gaze_model and audio_envelope."""
    from cndash.lanes.audio import build_audio_envelope
    from cndash.lanes.video import probe

    counts = Counts()
    for segment in segments:
        out_dir = stim_dir(settings.bundle, segment)
        mp4 = out_dir / "video.mp4"
        if not mp4.is_file():
            skip_input(counts, segment, "video.mp4 in the bundle (run `invoke run-video` first)")
            continue
        built = False
        if not (out_dir / "events.json").is_file():
            built |= _events(settings, segment, out_dir, probe(mp4)["duration_s"])
        if not (out_dir / "gaze_model.json").is_file():
            built |= _gaze_model(settings, segment, out_dir, probe)
        if not (out_dir / "audio_envelope.json").is_file():
            if build_audio_envelope(mp4, out_dir, settings.audio_rate_hz):
                built = True
            else:
                print(f"   {segment}: audio_envelope skipped: video.mp4 has no audio")
        counts.built += built
        counts.present += not built
    return counts


def _events(settings, segment, out_dir, duration_s):
    """Write events.json when the adapter has event tracks and some are configured."""
    from cndash.lanes.events import build_events, write_events

    if option(settings.adapter, "event_tracks") is None or not settings.event_tracks:
        print(f"   {segment}: events skipped: no event tracks for this dataset")
        return False
    events, skipped = build_events(settings.adapter, settings.roots, segment, duration_s,
                                   settings.event_tracks)
    write_events(out_dir, events)
    for track in skipped:
        print(f"   {segment}: track {track} skipped: no annotation file")
    return True


def _gaze_model(settings, segment, out_dir, probe):
    """Build gaze_model.*; the source video gives the frame size the pixels refer to."""
    from cndash.lanes.events import build_gaze_model

    locate = option(settings.adapter, "gaze_model_path")
    tsv = locate(settings.roots, segment) if locate else None
    if tsv is None or not settings.has_stimulus(segment):
        reason = "gaze annotation" if tsv is None else "source video (frame size)"
        print(f"   {segment}: gaze_model skipped: no {reason}")
        return False
    source = probe(settings.stimulus(segment))
    build_gaze_model(tsv, out_dir, source["fps"], source["width"], source["height"],
                     source["n_frames"], model=option(settings.adapter, "GAZE_MODEL"))
    return True


def _alignment_inputs(settings, run):
    """(video duration or None, physio samples or None, physio rate or None)."""
    from cndash.lanes.alignment import physio_duration
    from cndash.lanes.video import probe

    video_s = None
    if settings.has_stimulus(run.segment):
        video_s = probe(settings.stimulus(run.segment))["duration_s"]
    physio_file = physio_paths(settings.dataset_root, run)["physio"]
    if not is_present(physio_file):
        return video_s, None, None
    n_samples, rate_hz = physio_duration(physio_file)
    return video_s, n_samples, rate_hz


def alignment_step(settings, runs):
    """Add a row per selected run missing from alignment.tsv; existing rows are kept.

    Needs the adapter's `transcript_path`: a dataset without transcripts skips every run.
    """
    from cndash.lanes.alignment import run_alignment, summarize, write_alignment

    path = settings.alignment_file
    rows = read_tsv(path) if path.is_file() else []
    done = {tuple(row[k] for k in ROW_KEY) for row in rows}
    locate = option(settings.adapter, "transcript_path")
    counts = Counts()
    for run in runs:
        if (run.subject, run.session, run.segment) in done:
            counts.present += 1
            continue
        h5_file = h5_path(settings.dataset_root, run.subject, settings.parcellation)
        transcript = locate(settings.roots, run.segment) if locate else None
        if h5_file is None or transcript is None:
            skip_input(counts, f"{run.subject} {run.segment}",
                       "timeseries h5" if h5_file is None else "transcript")
            continue
        video_s, n_samples, rate_hz = _alignment_inputs(settings, run)
        rows.append(run_alignment(run, h5_file, transcript, video_s, n_samples, rate_hz,
                                  cfg=settings.alignment))
        counts.built += 1
    if counts.built:
        rows.sort(key=lambda row: tuple(row[k] for k in ROW_KEY))
        write_alignment(rows, path)
    if rows:
        print(f"   alignment: {summarize(rows)}")
    return counts


def index_step(settings):
    """Rewrite index.json from the bundle on disk; return the validator's problems."""
    from cndash.bundle.index import write_index

    if not settings.bundle.is_dir():
        return [f"no bundle at {settings.bundle}"]
    return write_index(settings.bundle, kind="full", adapter=settings.adapter)
