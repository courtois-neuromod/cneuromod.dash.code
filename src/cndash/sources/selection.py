"""Discover the BOLD runs of a dataset and filter them by subject, group and segment.

Only file names are inspected, no file is ever opened (sidecars may be git-annex symlinks
that are not retrieved). The dataset adapter (`cndash.dataset`) turns a BIDS task label into
`(group, segment label)`; a task it does not know is not a run of the dashboard.
"""

import re
from dataclasses import dataclass
from pathlib import Path

SIDECAR_GLOB = "bids/sub-*/ses-*/func/sub-*_ses-*_task-*_bold.json"
SIDECAR_NAME = re.compile(
    r"^(?P<subject>sub-[^_]+)_(?P<session>ses-[^_]+)_task-(?P<task>[^_]+)"
    r"(?:_run-(?P<run>[^_]+))?_bold\.json$"
)
SUBJECT_LABEL = re.compile(r"^(?:sub-)?(\w+)$")


@dataclass(frozen=True)
class Run:
    subject: str
    session: str
    segment: str  # the BIDS task label, e.g. s01e02a or life01
    group: str  # e.g. s01 or life
    bold_json: Path
    bids_run: str | None = None  # the BIDS run entity (`01` of `_run-01`), when present


@dataclass(frozen=True)
class Selection:
    """None for a field means "all"."""

    subjects: frozenset[str] | None = None
    groups: frozenset[str] | None = None
    segments: frozenset[str] | None = None  # prefixes: s01e02 matches s01e02a and s01e02b


def discover_runs(root: Path, adapter, groups=None) -> list[Run]:
    """List runs from BIDS sidecar file names, restricted to `groups` (all when None)."""
    wanted = None if groups is None else set(groups)
    runs = []
    for sidecar_path in Path(root).glob(SIDECAR_GLOB):
        match = SIDECAR_NAME.match(sidecar_path.name)
        parsed = adapter.parse_task(match["task"]) if match else None
        if parsed is None or (wanted is not None and parsed[0] not in wanted):
            continue
        runs.append(Run(subject=match["subject"], session=match["session"],
                        segment=match["task"], group=parsed[0], bold_json=sidecar_path,
                        bids_run=match["run"]))
    return sorted(runs, key=run_order)


def run_order(run: Run) -> tuple:
    return (run.subject, run.session, run.segment, run.bids_run or "")


def _split_values(flag_name: str, raw_value: str) -> list[str]:
    values = [value.strip().lower() for value in str(raw_value).split(",")]
    if not all(values):
        raise ValueError(f"Empty value in --{flag_name} {raw_value!r}")
    return values


def _normalise_subject(value: str) -> str:
    match = SUBJECT_LABEL.match(value)
    if match is None:
        raise ValueError(f"Malformed subject {value!r}; use e.g. 01 or sub-01")
    return f"sub-{match[1]}"


def parse_selection(adapter, subject=None, group=None, segment=None) -> Selection:
    """Turn comma-separated flag strings into a Selection.

    Group and segment values go through the adapter's optional `normalise_group` /
    `normalise_segment` (e.g. Friends reads `--group 1` as `s01`).
    """
    def parse(flag_name, raw_value, normalise):
        if raw_value is None:
            return None
        return frozenset(normalise(v) for v in _split_values(flag_name, raw_value))

    return Selection(
        subjects=parse("subject", subject, _normalise_subject),
        groups=parse("group", group, getattr(adapter, "normalise_group", str)),
        segments=parse("segment", segment, getattr(adapter, "normalise_segment", str)),
    )


def _segment_matches(run: Run, prefixes) -> bool:
    return any(run.segment.startswith(prefix) for prefix in prefixes)


def _check_values_exist(runs, selection: Selection) -> None:
    checks = [
        ("subject", selection.subjects, {run.subject for run in runs}),
        ("group", selection.groups, {run.group for run in runs}),
    ]
    for flag_name, requested, available in checks:
        unknown = (requested or frozenset()) - available
        if unknown:
            raise ValueError(
                f"Unknown {flag_name} {sorted(unknown)}; valid values: {sorted(available)}"
            )
    segments = {run.segment for run in runs}
    unknown = [p for p in sorted(selection.segments or ()) if
               not any(s.startswith(p) for s in segments)]
    if unknown:
        raise ValueError(f"Unknown segment {unknown}; valid values: {sorted(segments)}")


def select_runs(runs: list[Run], selection: Selection) -> list[Run]:
    """Filter runs; a requested value matching no run is an error."""
    _check_values_exist(runs, selection)
    return [
        run
        for run in runs
        if (selection.subjects is None or run.subject in selection.subjects)
        and (selection.groups is None or run.group in selection.groups)
        and (selection.segments is None or _segment_matches(run, selection.segments))
    ]


def segments_of(runs: list[Run]) -> list[str]:
    """Sorted unique segment ids."""
    return sorted({run.segment for run in runs})
