"""Player tasks: build the static player, clean it, serve it with a bundle."""

import sys
from pathlib import Path

from invoke import task

from cndash.tasks import common


@task(help={"bundle_url": "URL of the bundle, relative to the player (default: bundle/)."})
def run_player(c, bundle_url="bundle/"):
    """
    Build the static player into player.dir (output_data/player).

    The package's player plus the dataset's player.overlay (config.json, lanes/). Idempotent:
    skipped when index.html is already there, so edits need `clean-player` first (`serve`
    always rebuilds).
    """
    from cndash.player.build import build_player

    cfg = common.player_cfg(c)
    if (Path(cfg["dir"]) / "index.html").is_file():
        print(f"🫧 run-player: {cfg['dir']} already built (clean-player to rebuild).")
        return
    build_player(out=cfg["dir"], bundle_url=bundle_url, overlay=cfg["overlay"])
    print(f"✅ run-player: player built in {cfg['dir']}")


@task
def clean_player(c):
    """Remove the built player (player.dir)."""
    common.remove_tree(common.player_cfg(c)["dir"], "clean-player")


@task(help={
    "bundle": "Bundle directory to serve (default: bundle.dir in invoke.yaml).",
    "fixture": "Serve the committed synthetic bundle (the package's fixture) instead.",
    "demo": "Serve the demo bundle (demo.dir) with the demo.player config overrides.",
    "port": "Port (default: player.port).",
    "host": "Interface to bind (default 127.0.0.1: the data is registered-access).",
})
def serve(c, bundle=None, fixture=False, demo=False, port=None, host="127.0.0.1"):
    """
    Rebuild the player, then serve it with the bundle under /bundle/.

    Always rebuilds player.dir. With --demo, serves the demo bundle and builds the player with
    the `demo.player` overrides of invoke.yaml. Not part of `run`.
    """
    from cndash.player.build import build_player
    from cndash.player.serve import make_server

    cfg, demo_cfg = common.player_cfg(c), common.demo_cfg(c)
    if demo:
        bundle_dir = Path(bundle or demo_cfg.get("dir", "output_data/demo"))
    elif fixture:
        bundle_dir = fixture_dir(c)
    else:
        bundle_dir = Path(bundle or common.bundle_dir(c))
    if not bundle_dir.is_dir():
        print(f"❌ Bundle directory not found: {bundle_dir} "
              "(run `invoke run`, `invoke run-demo`, or use --fixture).")
        sys.exit(1)
    build_player(out=cfg["dir"], bundle_url="bundle/", overlay=cfg["overlay"],
                 config_overrides=dict(demo_cfg.get("player", {})) if demo else None)
    wanted = int(port or cfg["port"])
    server = make_server(cfg["dir"], bundle_dir, host, wanted, fallback=20)
    if server.server_port != wanted:
        print(f"Port {wanted} is busy; using {server.server_port} instead.")
    print(f"🌐 Player: http://{host}:{server.server_port}/  (bundle: {bundle_dir}; Ctrl-C stops)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("stopped.")
    finally:
        server.server_close()


def fixture_dir(c) -> Path:
    """`fixture_dir` of invoke.yaml, else the fixture shipped with the package."""
    from cndash.bundle.fixture import PACKAGED_FIXTURE

    configured = c.config.get("fixture_dir")
    return Path(configured) if configured else PACKAGED_FIXTURE
