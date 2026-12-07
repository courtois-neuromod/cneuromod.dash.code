"""Presence of datalad content, tsv input and output, and removal of fetched sources.

Pure Python, no datalad. A file counts as present only if it can be opened: a git-annex
symlink whose target is missing is *absent* (``Path.exists`` follows symlinks, so it returns
False for a broken one).
"""

import csv
import os
import shutil
from pathlib import Path


def is_present(path: Path) -> bool:
    """True if ``path`` exists and, for a symlink, its target exists too."""
    return Path(path).exists()


def first_present(folder: Path, pattern: str) -> Path | None:
    """The first readable file of ``folder`` matching ``pattern`` (sorted), or None."""
    return next((p for p in sorted(Path(folder).glob(pattern)) if is_present(p)), None)


def write_tsv(path: Path, columns: list[str], rows: list[dict]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, delimiter="\t")
        writer.writeheader()
        writer.writerows(rows)


def read_tsv(path: Path) -> list[dict]:
    with Path(path).open(newline="") as handle:
        return list(csv.DictReader(handle, delimiter="\t"))


def split_pending(root: Path, relpaths, failures) -> tuple[list[str], list[str], list[str]]:
    """Sort root-relative paths into ``(present, to_attempt, skipped_known_failures)``."""
    present, to_attempt, skipped = [], [], []
    for relpath in relpaths:
        if is_present(Path(root) / relpath):
            present.append(relpath)
        elif relpath in failures:
            skipped.append(relpath)
        else:
            to_attempt.append(relpath)
    return present, to_attempt, skipped


def classify_attempts(root: Path, attempted) -> tuple[set[str], set[str]]:
    """After a get: ``(fetched, failed)`` among the attempted root-relative paths."""
    fetched = {r for r in attempted if is_present(Path(root) / r)}
    return fetched, set(attempted) - fetched


def _make_writable_and_retry(function, path, _error):
    """Annex object stores are read-only; make the entry writable and retry."""
    os.chmod(Path(path).parent, 0o755)
    os.chmod(path, 0o755)
    function(path)


def remove_link_or_tree(path: Path, is_clone: bool = False) -> str:
    """Remove a symlink (never following it) or, if ``is_clone``, a real directory."""
    path = Path(path)
    if path.is_symlink():
        path.unlink()
        return "unlinked"
    if not path.exists():
        return "absent"
    if is_clone and path.is_dir():
        shutil.rmtree(path, onexc=_make_writable_and_retry)
        return "removed"
    raise RuntimeError(f"{path} is not a symlink; refusing to delete it")
