"""Demo tasks: the public demo bundle cut from the full bundle, and its standalone player."""

import sys
from pathlib import Path

from invoke import task

from cndash.tasks import common


def demo_settings(c, bundle=None, demo=None):
    """DemoSettings from the `demo:` block (dseg and template found like the atlas step)."""
    from cndash.demo.build import settings_from_config
    from cndash.pipeline.steps import template_t1
    from cndash.sources.cneuromod import dseg_path

    cfg = common.demo_cfg(c)
    subjects = [f"sub-{str(s).removeprefix('sub-')}" for s in cfg["subjects"]]
    dsegs = {s: dseg_path(common.dataset_root(c), s, common.parcellation(c)) for s in subjects}
    return settings_from_config(
        cfg, bundle or common.bundle_dir(c), demo or cfg["dir"], subjects, cfg["clips"], dsegs,
        template_t1(common.asset_path(c, "template_t1")))


def _print_pinned_starts(settings, starts):
    """The chosen start of each clip, as lines to paste into `demo.clips` of invoke.yaml."""
    print("start_s of each clip (paste into demo.clips of invoke.yaml once reviewed):")
    for entry in settings.clips:
        if entry["segment"] in starts:
            label = f", label: {entry['label']!r}" if "label" in entry else ""
            print(f"    - {{segment: {entry['segment']}, "
                  f"start_s: {starts[entry['segment']]:g}{label}}}")


@task(help={
    "strict": "Exit 1 if any clip was skipped because a full-bundle input is missing.",
    "bundle": "Full bundle to cut the demo from (default: bundle.dir in invoke.yaml).",
    "demo": "Where to write the demo (default: demo.dir in invoke.yaml).",
})
def run_demo(c, strict=False, bundle=None, demo=None):
    """
    Build the public demo bundle (demo.dir) from the full bundle, then check it.

    Idempotent by existence: skipped when `<demo>/index.json` exists (`clean-demo` first to
    rebuild). A clip whose inputs are not in the full bundle is skipped with the `fetch` and
    `run` commands that produce them. NOT called by `run` or `clean`: the demo is a tracked
    release artifact built from a fixed clip list (like the fixture).
    """
    from cndash.bundle.index import write_index
    from cndash.demo.build import build_demo
    from cndash.demo.check import check_demo

    settings = demo_settings(c, bundle, demo)
    if (settings.demo_dir / "index.json").is_file():
        print(f"🫧 run-demo: {settings.demo_dir} already built (clean-demo to rebuild).")
        return
    counts = build_demo(settings)
    print(f"✅ {counts.line('run-demo')}")
    if not counts.built:
        sys.exit(1 if strict and counts.skipped else 0)
    labels = {entry["segment"]: entry["label"] for entry in settings.clips if "label" in entry}
    write_index(settings.demo_dir, kind="demo", time_scale=settings.time_scale,
                source_starts=counts.starts, adapter=common.adapter(c), labels=labels)
    problems = check_demo(settings.demo_dir, common.demo_cfg(c))
    for problem in problems:
        print(f"PROBLEM: {problem}")
    _print_pinned_starts(settings, counts.starts)
    if counts.skipped:
        print("Some clips were skipped: `clean-demo`, then `run-demo` again once built.")
    sys.exit(1 if problems or (strict and counts.skipped) else 0)


@task(help={"demo": "Demo directory to remove (default: demo.dir in invoke.yaml)."})
def clean_demo(c, demo=None):
    """
    Remove the demo bundle (demo.dir). NOT called by `clean`: a tracked release artifact.
    """
    common.remove_tree(demo or common.demo_cfg(c).get("dir", "output_data/demo"), "clean-demo")


@task
def run_demo_player(c):
    """
    Build the standalone demo player (demo.player_dir, output_data/demo_player).

    The package's player, the dataset's player.overlay, the pinned brainsprite.js and the
    `demo.player` overrides, bundle URL `bundle/`. A tracked release artifact: cneuromod.dash
    copies it to site/<id>/ and the demo bundle to site/<id>/bundle/. Idempotent by existence
    (`clean-demo-player` first to rebuild). NOT part of `run` or `clean`.
    """
    from cndash.player.build import build_player

    cfg, demo_cfg = common.player_cfg(c), common.demo_cfg(c)
    out = Path(demo_cfg.get("player_dir", "output_data/demo_player"))
    if (out / "index.html").is_file():
        print(f"🫧 run-demo-player: {out} already built (clean-demo-player to rebuild).")
        return
    build_player(out=out, bundle_url="bundle/", overlay=cfg["overlay"],
                 config_overrides=dict(demo_cfg.get("player", {})))
    print(f"✅ run-demo-player: demo player built in {out}")


@task
def clean_demo_player(c):
    """Remove the demo player (demo.player_dir). NOT called by `clean`."""
    common.remove_tree(common.demo_cfg(c).get("player_dir", "output_data/demo_player"),
                       "clean-demo-player")
