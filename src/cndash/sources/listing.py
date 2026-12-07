"""The derived listings `fetch` writes under source_data/: runs.tsv and availability.tsv.

Both are regenerated on every call and gitignored. `root` is the dataset root
(`source_data/cneuromod.all/<dataset>`).
"""

from pathlib import Path

from cndash.dataset import option
from cndash.sources.cneuromod import h5_path, physio_present, read_h5_trs, read_sidecar
from cndash.sources.presence import is_present, read_tsv, write_tsv

RUNS_COLUMNS = [
    "subject", "session", "segment", "bids_run", "group", "bold_volumes", "repetition_time",
    "h5_trs",
]
AVAILABILITY_COLUMNS = [
    "segment", "group", "n_runs", "timeseries", "physio", "video", "annotations",
]
NOT_CHECKED = "unknown"
ROW_KEY = ("subject", "session", "segment", "bids_run")


def run_key(run) -> tuple:
    return (run.subject, run.session, run.segment, run.bids_run or "")


def run_rows(runs) -> list[dict]:
    rows = []
    for run in runs:
        bold_volumes, repetition_time = read_sidecar(run.bold_json)
        rows.append({
            "subject": run.subject, "session": run.session, "segment": run.segment,
            "bids_run": run.bids_run or "", "group": run.group, "bold_volumes": bold_volumes,
            "repetition_time": repetition_time, "h5_trs": "",
        })
    return rows


def write_runs_tsv(path: Path, runs) -> int:
    rows = run_rows(runs)
    write_tsv(path, RUNS_COLUMNS, rows)
    return len(rows)


def update_runs_h5_trs(runs_tsv: Path, runs, root: Path, parcellation: str) -> dict:
    """Rewrite runs.tsv with `h5_trs` filled for subjects whose h5 is readable.

    `runs` are the Run objects behind the rows. Returns
    `{subject: (n_runs, n_with_key, n_mismatch)}` for the subjects read.
    """
    rows = read_tsv(runs_tsv)
    by_key = {run_key(run): run for run in runs}
    summary = {}
    for subject in sorted({row["subject"] for row in rows}):
        h5_file = h5_path(root, subject, parcellation)
        if h5_file is None:
            continue
        own = [row for row in rows if row["subject"] == subject]
        trs = read_h5_trs(h5_file, [by_key[k] for k in (tuple(r[c] for c in ROW_KEY)
                                                         for r in own) if k in by_key])
        found = mismatch = 0
        for row in own:
            run = by_key.get(tuple(row[c] for c in ROW_KEY))
            row["h5_trs"] = trs.get(run, "")
            found += row["h5_trs"] != ""
            mismatch += row["h5_trs"] != "" and int(row["h5_trs"]) != int(row["bold_volumes"])
        summary[subject] = (len(own), found, mismatch)
    write_tsv(runs_tsv, RUNS_COLUMNS, rows)
    return summary


def _status(n_present: int, n_total: int) -> str:
    if n_total == 0 or n_present == 0:
        return "no"
    return "yes" if n_present == n_total else "partial"


def lane_status(flags: list[bool]) -> str:
    return _status(sum(flags), len(flags))


def availability_rows(runs, root, parcellation, adapter, roots) -> list[dict]:
    """One row per segment: each lane `yes` / `partial` / `no` over its selected runs.

    `annotations` comes from the adapter's optional `annotations_status`, `none` without it.
    """
    status = option(adapter, "annotations_status")
    rows = []
    for segment in sorted({run.segment for run in runs}):
        segment_runs = [run for run in runs if run.segment == segment]
        rows.append({
            "segment": segment, "group": segment_runs[0].group, "n_runs": len(segment_runs),
            "timeseries": lane_status([h5_path(root, r.subject, parcellation) is not None
                                       for r in segment_runs]),
            "physio": lane_status([physio_present(root, r) for r in segment_runs]),
            "video": "yes" if is_present(adapter.stimulus_path(root, segment)) else "no",
            "annotations": status(roots, segment) if status else "none",
        })
    return rows


def write_availability(path: Path, rows: list[dict]) -> None:
    write_tsv(path, AVAILABILITY_COLUMNS, rows)


def format_table(rows: list[dict], columns=AVAILABILITY_COLUMNS) -> str:
    widths = {c: max(len(c), *(len(str(r[c])) for r in rows)) if rows else len(c) for c in columns}
    lines = ["  ".join(c.ljust(widths[c]) for c in columns)]
    lines += ["  ".join(str(r[c]).ljust(widths[c]) for c in columns) for r in rows]
    return "\n".join(lines)


def stimuli_estimate(segments, mb_per_segment) -> tuple[int, float]:
    """`(n_segments, gigabytes)` to retrieve for `segments`."""
    return len(segments), len(segments) * mb_per_segment / 1000


def stimuli_guard(segments, group, segment, all_: bool, mb_per_segment) -> str | None:
    """Refusal message when no group / segment is given and --all is not set."""
    if all_ or group is not None or segment is not None:
        return None
    n_segments, gigabytes = stimuli_estimate(segments, mb_per_segment)
    return (
        f"Refusing to fetch every video: {n_segments} segments, about {gigabytes:.0f} GB "
        f"({mb_per_segment} MB each). Narrow with --group or --segment, or pass --all."
    )
