"""The invoke tasks of a dataset dashboard. A dataset repository's tasks.py does

    from cndash.tasks import *  # noqa: F403

and adds its own tasks (e.g. fetching its annotations) next to them.
"""

from cndash.tasks.clean import (
    clean,
    clean_alignment,
    clean_atlas,
    clean_brain,
    clean_cneuromod,
    clean_events,
    clean_index,
    clean_physio,
    clean_source,
    clean_video,
)
from cndash.tasks.demo import clean_demo, clean_demo_player, run_demo, run_demo_player
from cndash.tasks.fetch import (
    fetch,
    fetch_cneuromod,
    fetch_parcel_labels,
    fetch_physprep,
    fetch_runs,
    fetch_stimuli,
    fetch_template,
    fetch_timeseries,
)
from cndash.tasks.player import clean_player, run_player, serve
from cndash.tasks.run import (
    run,
    run_alignment,
    run_atlas,
    run_brain,
    run_events,
    run_fixture,
    run_index,
    run_physio,
    run_video,
    validate_bundle,
)
from cndash.tasks.smoke import run_smoke

__all__ = [
    "clean", "clean_alignment", "clean_atlas", "clean_brain", "clean_cneuromod", "clean_demo",
    "clean_demo_player", "clean_events", "clean_index", "clean_physio", "clean_player",
    "clean_source", "clean_video", "fetch", "fetch_cneuromod", "fetch_parcel_labels",
    "fetch_physprep", "fetch_runs", "fetch_stimuli", "fetch_template", "fetch_timeseries", "run",
    "run_alignment", "run_atlas", "run_brain", "run_demo", "run_demo_player", "run_events",
    "run_fixture", "run_index", "run_physio", "run_player", "run_smoke", "run_video", "serve",
    "validate_bundle",
]
