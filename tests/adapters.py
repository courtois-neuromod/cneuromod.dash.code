"""Two test adapters (cndash.dataset): one shaped like Friends, one like movie10."""

import re
from pathlib import Path

FRIENDS_TASK = re.compile(r"^s(\d{2})e(\d{2})([a-z])$")
MOVIE_TASK = re.compile(r"^(bourne|wolf|life|figures)(\d{2})$")
MOVIES = {"bourne": "The Bourne Supremacy", "wolf": "The Wolf of Wall Street",
          "life": "Life", "figures": "Hidden Figures"}


class FriendsLike:
    GROUP_LABEL = "Season"
    STIMULUS_MB = 580

    @staticmethod
    def parse_task(task):
        match = FRIENDS_TASK.match(task)
        if not match:
            return None
        return f"s{match[1]}", f"Episode {int(match[2])}, part {match[3]}"

    @staticmethod
    def group_label(group):
        return f"Season {int(group[1:])}"

    @staticmethod
    def normalise_group(value):
        return f"s{int(value.removeprefix('s')):02d}"

    @staticmethod
    def stimulus_path(root, segment):
        return Path(root) / "bids" / "stimuli" / f"s{int(segment[1:3])}" / f"friends_{segment}.mkv"

    @staticmethod
    def event_tracks(roots, segment, tracks):
        found = {"scenes": {"label": "Scenes", "kind": "interval",
                            "events": [{"onset_s": 5.0, "duration_s": 50.0, "label": "late"},
                                       {"onset_s": 0.0, "duration_s": 4.0, "label": "first"},
                                       {"onset_s": 30.0, "duration_s": 1.0, "label": "after"}]}}
        return {track: found[track] for track in tracks if track in found}


class MovieLike:
    GROUP_LABEL = "Movie"

    @staticmethod
    def parse_task(task):
        match = MOVIE_TASK.match(task)
        return (match[1], f"Part {int(match[2])}") if match else None

    @staticmethod
    def group_label(group):
        return MOVIES[group]

    @staticmethod
    def stimulus_path(root, segment):
        return Path(root) / "bids" / "stimuli" / segment[:-2] / f"{segment}.mkv"


def touch(path, text="{}"):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def sidecar(root, subject, session, task, run=None, volumes=10, tr=1.49):
    """A BOLD sidecar under root/bids with the given entities."""
    name = f"{subject}_{session}_task-{task}" + (f"_run-{run}" if run else "") + "_bold.json"
    text = f'{{"RepetitionTime": {tr}, "dcmmeta_shape": [2, 2, 2, {volumes}]}}'
    return touch(Path(root) / "bids" / subject / session / "func" / name, text)


GAME_SEGMENT = re.compile(r"^sub(\d+)-ses(\d+)-run(\d+)$")


class GameLike:
    """Shaped like shinobi: one task label, one segment per run, the video assembled."""

    GROUP_LABEL = "Session"

    @staticmethod
    def parse_task(task):
        if task == "game":
            return "game", "Game"
        match = GAME_SEGMENT.match(task)
        return (f"ses-{match[2]}", f"Run {int(match[3])}") if match else None

    @staticmethod
    def segment_of(subject, session, task, bids_run):
        return f"{subject.replace('-', '')}-{session.replace('-', '')}-run{bids_run}"

    @staticmethod
    def group_label(group):
        return f"Session {int(group[4:])}"

    @staticmethod
    def stimulus_parts(root, segment):
        folder = Path(root) / "bids" / "gamelogs"
        return 30.0, [(folder / f"{segment}_a.mp4", 1.0, 10.0),
                      (folder / f"{segment}_b.mp4", 15.0, 10.0)]
