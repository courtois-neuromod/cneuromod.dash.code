# cneuromod.dash.code

`cndash`, the shared code of the CNeuroMod dataset dashboards (`friends.dash`, `movie10.dash`,
...): the bundle format, the pipeline that builds a bundle from the standard
`cneuromod.all/<dataset>/{bids,timeseries,physprep}` layout, the demo cutter, and the static
player. A dataset repository pins this package, names its adapter module in `invoke.yaml`, and
imports the tasks.

Extracted from `friends.dash` at `17590bc`.

- Bundle format: [`src/cndash/FORMAT.md`](src/cndash/FORMAT.md).
- Adapter contract: [`src/cndash/dataset.py`](src/cndash/dataset.py).

## Development

```bash
uv sync
uv run pytest        # Python tests, plus the player's node tests (tests/js) when node is installed
uv run ruff check .
```
