# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Overview

`cndash` is the shared code of the CNeuroMod dataset dashboards: the bundle format, the pipeline
that builds a bundle, the demo cutter and the static player. Each dataset has its own repository
(`friends.dash`, `movie10.dash`) that pins this package by commit in its `pyproject.toml`, names
its adapter module in `invoke.yaml`, and does `from cndash.tasks import *` in its `tasks.py`.
Extracted from `friends.dash` at `17590bc` (2026-12-06), where the work log of Parts 0 to 6 lives.

**Pinning:** a dataset repository pins a sha of this repository. A change here reaches a dataset
only when its pin moves; after moving it, rebuild that dataset's demo and demo player and check
them in the browser.

## Layout

- `src/cndash/dataset.py`: the adapter contract (required and optional members, documented in
  the module docstring). Nothing else in the package knows a dataset.
- `src/cndash/sources/`: `presence` (annex-aware presence, tsv io), `cneuromod` (the standard
  `<dataset>/{bids,timeseries,physprep}` layout: h5 keys, physprep names), `selection` (`Run`,
  discovery from BIDS sidecar names, `--subject --group --segment` with prefix match on
  segments), `listing` (runs.tsv, availability.tsv).
- `src/cndash/bundle/`: format (the only reader / writer of bundle binaries), paths, validator,
  index, run meta, sprite layout, the synthetic fixture (`fixture.py` builds
  `fixture_bundle/`, shipped as package data so dataset repos can serve and smoke-test it).
- `src/cndash/lanes/`: one module per lane (atlas, surface, parcel labels, brain, physio,
  video, audio, events, alignment).
- `src/cndash/pipeline/`: the steps behind `run-*` (`steps`, `stim`), `clean`, `counts`.
- `src/cndash/demo/`: the demo cutter (`clip` pure window arithmetic, `build`, `check`).
- `src/cndash/player/`: `build` (copies `assets/`, a dataset overlay and the pinned
  brainsprite.js), `serve` (Range-capable static server), `assets/` (the player).
- `src/cndash/tasks/`: the invoke tasks a dataset repository imports.

## Adapter

A step whose optional adapter member is absent is skipped with a `skipped: no <input>` line
(events, gaze model, alignment). BIDS names: `sub-XX_ses-YYY_task-<segment>[_run-NN]`; the
run entity is kept (`Run.bids_run`) because the h5 key writes it unpadded (`run-1`) and physprep
names carry it. Physprep event files are `_desc-physio_events.tsv` (Friends) or `_events.tsv`
(movie10); movie10's quality json has no run entity. `cneuromod.physio_relpaths_of` picks the
name listed in the tree.

A segment is the task label unless the adapter has `segment_of` (shinobi: every run is
`task-shinobi` and shows its own gameplay, so each run is its segment, `sub01-ses002-run01`);
`Run.task` then keeps the task label for the BIDS, h5 and physprep names
(`cneuromod.task_label`). An adapter with `stimulus_parts` instead of `stimulus_path` has its
video assembled (`lanes/assemble.py`: each part stretched to its interval, black in between,
silent, frame-exact boundaries); `fetch-stimuli` then leaves the parts to `extra_fetch`.

## Player

`src/cndash/player/assets/` is vanilla ES modules, no framework, no build step, no third-party request (the
`tests/test_player_build.py` rule, the same as cneuromod.dash's). Pure modules (`bundle`,
`timeline`, `state`, `plot`, `colormap`) are tested with `node --test` through
`tests/test_player_js.py`; the UI (`main`, `transport`, `selectors`, `lanes/*`) is checked in a
browser. Everything that differs between datasets, or between the full player and the demo, goes in `config.json`: the package's defaults, then the dataset's `player/config.json` (`overlay`), then the demo's `demo.player` overrides (`build_player`). `title` and `notice_html` (the footer under the player, e.g. the copyright of the video; hidden when null) are per dataset. The group selector is labelled by `index.group_label`; `config.selectors` lists `group`, `segment`, `subject`, `run`.
`config.embedded: true` hides the `<h1>` and trims the outer padding, for a host page that frames the player; nothing else changes. No build sets it today (cneuromod.dash links to the demo instead of framing it).
`autoplay` starts the first run loaded (the video is muted); `default_parcel` is the parcel shown
when the address names none (null: none). `shift_by_default` starts with the brain display shifted by
`hemodynamic_shift_s`. `text_tracks` (default `["speech"]`) are interval tracks drawn as a ticker in
the parcel lane: each sentence is stretched over its speaking time so the text being said sits at
the cursor (`tickerLayout` / `tickerAt` in `timeline.js`); that row's x axis is text, not time,
and a click on it seeks to when the clicked text is said.
The video lane draws three annotation tracks over the picture, as DOM overlays sized to the
displayed frame: the active sentence as a karaoke subtitle, the active scene as a chip (top left), and a
`CUT` badge plus frame outline that fades over 0.5 real seconds after each shot cut (`flashAt`,
a function of t only, so a paused frame shows the same state). `video_events.flash` may also be
a list `[{track, text}]`: one badge per track (its text, its colour, stacked top right), the
outline in the colour of the freshest flash; an interval track flashes at its onsets. `video_events` (default
`{"subtitle": "speech", "label": "scenes", "flash": "shots"}`) maps each role to a track id
(`subtitle_position: "top"` moves the subtitle up, below a game's score bar; default bottom);
tracks are filtered by `tracks` first, and an overlay takes its row's colour in the parcel lane
(`trackColor` in `timeline.js`). The subtitle is one `<span class="word">` per word, filled
left to right in that colour as the word is said (`--fill` on a `background-clip: text`
gradient, set only on words whose fill changed): `wordTimes` reads the event's `words` (format
`0.6.0`) or, without them, shares the sentence time out by word length; `spokenAt` is a
function of t only, like `flashAt`. An `annotations` checkbox in the lane header turns them off.
The brain lane has two views, switched by a `surface | volume` control and the `view` hash key:
the fsaverage montage (`surf_*.png`, mesh and dpi from the dataset's `bundle.surface`, brainsprite's single-panel `view: "sagittal"` on a one-slice
sprite) and the three-panel volume. `config.brain.default_view` is `"surface"`; an atlas without
a `surface` block offers the volume only. Each view has its own parcel painter and viewer, made on
first use; only the view on screen is painted. A parcel with a null `surface.centers` entry
(subcortex, cerebellum) is flagged in the readout.
The selected parcel (`state.parcel`, not the one under the crosshair) is outlined in both views
(brainsprite's `outlineHighlight`, drawn by `parcels.drawOutline`; style `config.brain.outline`
`{color, width}`, null: no outline); a parcel off the surface has no outline there.
`brainsprite.js` is copied from the pinned package at build time (`brainsprite.min.js` when the
package has no unminified copy, as from `a9b4331` on), never committed in `assets/`. The video is
the master clock; each lane is `{element, load(ctx), draw(t), unload()}` and `draw` gets bundle
seconds only. Lanes come from a registry in `main.js`: the built-in ones, then `config.extra_lanes` (`[{id, module, column}]`), modules of `js/lanes/` that `build_player` copies from the dataset's `player/lanes/` and that export `createLane()`; no dataset uses one yet. The built-in `buttons` lane (off unless `config.lanes.buttons`) draws the interval tracks of
`config.button_tracks` as a horizontal piano roll in the same window and cursor as the physio and
parcel lanes (`barsIn` in `timeline.js`): one row per button, the part already played brighter,
a key cap lit while the button is held; those tracks are left out of the parcel lane's rows and
of the video lane's colour ranks. `config.demo_notice` replaces the demo banner text
(`{time_scale}` is substituted); a demo with `demo.video.blur_sigma: 0` is not blurred, one with
`demo.video.pad: true` keeps each clip's aspect ratio inside `width` x `height` (black bars;
ood mixes 4:3 and 16:9 sources), and a
`demo.clips` entry may carry a `label` that replaces the segment label in the demo index.
A segment may have no `events` (movie10): the video plays without overlays and the parcel lane has no event rows. `window.player = {state, lanes, t()}` is a debug hook for scripted checks.

## Bundle format

The format is specified in `src/cndash/FORMAT.md` (`0.8.0`). **`cndash/bundle/format.py` is the
only code that writes or reads bundle binaries**, and a format change bumps `FORMAT_VERSION`, the
spec and the fixture in one commit (`uv run invoke run-fixture`, then the tests). There is no TR
constant anywhere: each run's `dt_s` comes from the `RepetitionTime` of its BOLD sidecar.

## Commands

```bash
uv sync
uv run pytest                          # Python tests, plus node --test tests/js through test_player_js.py
uv run ruff check .
uv run invoke run-fixture              # Regenerate src/cndash/bundle/fixture_bundle/ (--video re-encodes the mp4)
uv run invoke validate-bundle --bundle PATH
uv run invoke serve --fixture          # The player on the fixture
```

## Code style

Each module covers one concern (split past ~200 lines); functions under ~30 lines; self-explanatory
names. Pipeline steps only read what `fetch` left on disk, skip absent inputs with one line, and are
idempotent by existence. Umbrella tasks call their steps in the body, not with `pre=` (a `pre=`
chain does not run when a task is called as a function).
