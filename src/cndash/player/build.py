"""Build the static player: copy the player sources (and a dataset's overlay), add brainsprite.js
and a generated config.json."""

import json
import shutil
from importlib import metadata, resources
from pathlib import Path


def brainsprite_js_path():
    """The viewer script shipped in the installed `brainsprite` package.

    `brainsprite.js` when the package has it (a development build), else `brainsprite.min.js`
    (what a release ships; brainsprite's own Python makes the same choice). The player serves
    either as `brainsprite.js`.
    """
    js_dir = Path(str(resources.files("brainsprite") / "data" / "js"))
    full = js_dir / "brainsprite.js"
    return full if full.is_file() else js_dir / "brainsprite.min.js"


def brainsprite_version():
    """Pinned commit of the installed brainsprite (direct_url.json), else its version string."""
    dist = metadata.distribution("brainsprite")
    try:
        info = json.loads(dist.read_text("direct_url.json") or "{}")
        commit = info.get("vcs_info", {}).get("commit_id")
        if commit:
            return commit[:7]
    except ValueError:
        pass
    return dist.version


ASSETS = Path(__file__).parent / "assets"


def _read_config(folder) -> dict:
    path = Path(folder) / "config.json" if folder else None
    return json.loads(path.read_text()) if path and path.is_file() else {}


def build_player(src=None, out="output_data/player", bundle_url="bundle/",
                 brainsprite_js=None, config_overrides=None, overlay=None):
    """Build the player into `out` (atomically, via `<out>.tmp`) and return its path.

    `src` is the player source (default: the assets shipped in this package). `overlay` is a
    dataset's own `player/` directory: its `config.json` keys override the source's, and its
    `lanes/*.js` are copied into `js/lanes/` (lanes named in `config.extra_lanes`).
    `config_overrides` (e.g. the demo's) apply last.
    """
    src, out = Path(src or ASSETS), Path(out)
    if not src.is_dir():
        raise FileNotFoundError(f"player source directory not found: {src}")
    js = Path(brainsprite_js) if brainsprite_js else brainsprite_js_path()
    config = {**_read_config(src), **_read_config(overlay)}
    config["bundle"] = bundle_url
    config["brainsprite_version"] = brainsprite_version()
    config.update(config_overrides or {})

    tmp = out.with_name(out.name + ".tmp")
    if tmp.exists():
        shutil.rmtree(tmp)
    try:
        shutil.copytree(src, tmp, ignore=shutil.ignore_patterns("__pycache__"))
        for lane in sorted(Path(overlay).glob("lanes/*.js")) if overlay else ():
            shutil.copyfile(lane, tmp / "js" / "lanes" / lane.name)
        shutil.copyfile(js, tmp / "brainsprite.js")
        (tmp / "config.json").write_text(json.dumps(config, indent=2) + "\n")
        if out.exists():
            shutil.rmtree(out)
        tmp.rename(out)
    finally:
        if tmp.exists():
            shutil.rmtree(tmp)
    return out
