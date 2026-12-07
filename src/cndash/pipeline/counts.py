"""What a step did: built, already there, skipped (one `skipped: no <input>` line each)."""

from dataclasses import dataclass


@dataclass
class Counts:
    built: int = 0
    present: int = 0
    skipped: int = 0

    def line(self, step):
        return f"{step}: {self.built} built, {self.present} already there, {self.skipped} skipped"


def skip_input(counts, what, reason):
    """Count a skipped item and print one `skipped: no <input>` line."""
    counts.skipped += 1
    print(f"   {what}: skipped: no {reason}")
