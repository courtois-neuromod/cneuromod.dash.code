# Bundle format

The data bundle every CNeuroMod dashboard player reads. `src/cndash/bundle/format.py` is the only
code that writes or reads bundle binaries; a format change bumps `FORMAT_VERSION`, this spec and
the fixture (`src/cndash/bundle/fixture_bundle/`, shipped with the package) in one commit.

## Global conventions

- All binaries are headerless and little-endian; shape, dtype and scaling live in JSON.
- **One clock.** Every time is in *bundle seconds*, equal to `video.currentTime`. `t = 0` is the
  first frame of `video.mp4`. Each lane has its own `start_s` (may be negative) and may run past
  the end of the video. The player never rescales time.
- **Time-compressed bundles** (`time_scale = k`, meaning fixed since `0.3.0`). Every stored time
  is still bundle seconds (`video.currentTime`). A lane is compressed by relabelling, never by
  resampling: `brain.dt_s = TR / k`, the physio `rate_hz` is multiplied by `k`, and event onsets
  and durations are divided by `k`. Real stimulus time is `source_start_s + t * time_scale`
  (`source_start_s` is per segment, in `index.json`). A full bundle has `1` and `0`. Player
  options that are durations (`hemodynamic_shift_s`, `window_s`) are real seconds; the
  player divides them by `time_scale`.
- BOLD is stored on acquisition time, with no hemodynamic shift. A display shift is a player
  option, never baked into data.
- Missing-value sentinels: `-128` (int8) and `-32768` (int16).
- JSON is written with sorted keys, floats rounded to 9 significant digits, a trailing newline.
- No `http(s)://` URL appears in any JSON file: bundles are self-contained.

## Layout

```
index.json
atlas/<atlas_id>/  bg.webp  labels.png  parcels.json  [surf_bg.png  surf_labels.png]
stim/<segment>/    video.mp4  [events.json]  [gaze_model.bin  gaze_model.json]  [audio_envelope.bin  audio_envelope.json]
<subject>/<run>/   brain.bin  meta.json  [physio.bin]  [gaze.bin]
```

`<segment>` is one stimulus video: usually a BIDS task label, e.g. `s01e01a` (Friends) or `life01`
(movie10), or an id the dataset adapter gives a run whose video is its own (shinobi's gameplay,
e.g. `sub01-ses002-run01`); `<run>` is the
segment, or `<segment>_run-2` for a repeated viewing (the k-th viewing of a segment by a subject,
in session order, e.g. movie10's `task-life01_run-02`).

## `index.json`

`format_version`, `kind` (`full` | `demo` | `fixture`), `time_scale`, `group_label` (what a group
is called in this dataset: `Season`, `Movie`), `groups` (`id`, `label`, `segments`: segment ids;
each segment is in exactly one group), `segments` (`id`, `group`, `label`, `video`, `duration_s`,
`width`, `height`, `fps`, `has_audio`, `source_start_s`, and optionally `events`, `gaze_model` and
`audio_envelope`: the path of the segment's `events.json` / `gaze_model.json` /
`audio_envelope.json`), `subjects` (`id`,
`atlas`: path of the atlas directory), `runs` (`subject`, `segment`, `run`, `session`, `path`,
`lanes: {brain, physio, gaze}` booleans that must match the files on disk). A subject may point
to a shared atlas or to its own.

Since `0.7.0` the hierarchy is generic: `seasons` became `groups` (plus `group_label`), a
segment's `season` became `group`, and `events` is optional (a dataset without annotations, such
as movie10, has none). Group and segment labels come from the dataset adapter
(`cndash/dataset.py`).

A `demo` bundle (since `0.3.0`) has `has_audio: false` on every segment, and the `source` of
its `meta.json` holds dataset commits and the clip window only, no file paths.

## `atlas/<id>/parcels.json`

- `sprite`: the label sprite — `nb_slice {X, Y, Z}`, `n_cols`, `n_rows`, `affine` (4x4),
  `layout: "brainsprite"`. Layout is brainsprite's `_data_to_sprite`: `n_rows = ceil(sqrt(X))`,
  `n_cols = ceil(X / n_rows)`; the tile of slice `x` is `data[x, :, ::-1].T` (Y wide, Z high),
  placed row by row. PNG size is `n_cols * Y` by `n_rows * Z`.
- `bg_sprite`: same fields for the background picture, which may be finer than the labels.
- `bg_file` (optional, since `0.8.0`; default `bg.png`): the background picture, a path relative
  to the atlas directory. The pipeline writes `bg.webp`. A host that serves several bundles may
  point it outside the bundle (e.g. `../../../../shared/templates/<hash>/bg.webp`) so that one
  copy of a template serves all of them; the validator then resolves it on disk the same way.
- `parcels`: array ordered by **column index** of `brain.bin`, each
  `{index, atlas_label, name, network, centroid_mni}`. `atlas_label` is the id in the source
  atlas and need not be contiguous.

`labels.png` is RGBA with value `v = index + 1` (0 = background): `R = v & 255`, `G = v >> 8`,
`B = 0`, `A = 255`. Nearest-neighbour only, never smoothed. Its values are exactly `0..n_parcels`.
The background is a greyscale anatomical sprite, PNG or lossy WebP (the pipeline writes WebP
at quality 85): only the anatomy may be lossy, never a label sprite.

**Surface view (optional, since `0.5.0`).** `parcels.json` may hold a `surface` block, with two
more files in the atlas directory:

- `sprite`: the sprite descriptor (same fields as above) of both pictures. A rendered surface
  montage of `H` rows and `W` columns is a volume with one sagittal slice:
  `nb_slice {X: 1, Y: W, Z: H}`, `n_cols = n_rows = 1`, identity `affine`. Voxel `(0, y, z)` is
  the pixel in column `y` and row `H - 1 - z`, so each PNG is simply the picture.
- `mesh`: the surface the parcels were projected on (e.g. `fsaverage5`); `views`: the panels of
  the montage, in reading order (e.g. `lateral_left`, `lateral_right`, `medial_left`,
  `medial_right`).
- `centers`: one entry per parcel, by column index: `[y, z]`, a voxel inside the parcel (the
  pixel of its largest blob nearest that blob's centre of mass), or `null` when the parcel is not
  visible on the surface.
- `bg_file` (optional, since `0.8.0`; default `surf_bg.png`): the shaded montage, a path relative
  to the atlas directory, as `bg_file` above.

`surf_labels.png` follows the `labels.png` encoding; its values lie within `0..n_parcels` (not
every parcel needs to appear). `surf_bg.png` is the greyscale shaded montage, pixel-aligned with
the labels. An atlas without `surface` is valid: the player then shows the volume only.

## `brain.bin`

int8, shape `(n_frames, n_parcels)`, frame-major so one frame is one contiguous slice.
`z = q * scale` with `scale = clip_z / 127` (default `clip_z = 4`); `-128` is missing.
Described in `meta.json` under `brain`:
`{file, dtype, n_frames, n_parcels, start_s, dt_s, scale, missing}`.
Frame `i` covers `[start_s + i * dt_s, start_s + (i + 1) * dt_s)`.

`dt_s` is required in every run's `meta.json` and is the only source of the frame period: the
pipeline copies it from `RepetitionTime` of that run's `*_bold.json` and fails on a run whose
sidecar lacks it. The player reads `dt_s` per run and may not assume runs share it. The
validator rejects a missing or non-positive `dt_s`. No TR constant exists anywhere.

## Signal block (`physio.bin` and `gaze.bin`)

int16, planar: channel `c` holds samples `[c*n, (c+1)*n)`. Descriptor in `meta.json`:
`{file, dtype, n_samples, start_s, rate_hz, missing, channels: [{name, unit, scale, offset}]}`;
value `= q * scale + offset`; `-32768` is missing.

- `physio`: channels from `PPG ECG RSP EDA` (any subset), unit `a.u.`, each with
  `qc: {percent_valid, pass}`; plus `events`, a map of name to sorted onset lists in bundle
  seconds (`r_peak`, `systolic_peak`, `scr_onset`, `scr_peak`, `inhale_max`, `exhale_max`).
- `gaze`: channels `x`, `y` (required) and `pupil`, `confidence` (optional). `x`, `y` are fractions
  of the **video frame**, origin top-left, x to the right, y down; off-frame values are allowed
  (`scale = 1e-4`). Run-level `gaze` is always **measured** eye tracking.

## `stim/<segment>/gaze_model.json` and `gaze_model.bin` (since `0.2.0`)

Gaze **predicted by a saliency model** from the video alone (DeepGaze MR for Friends). It is a
property of the stimulus, not of a subject, so it lives next to the video and is never mixed with
the run-level `gaze` lane. `gaze_model.json` is a signal block descriptor (as above) with
channels `x`, `y` (required, same convention and scale as `gaze`) and optionally `n_peaks` (the
number of competing saliency maxima in the frame), plus three keys: `kind: "model"`, `model`
(e.g. `"DeepGaze MR"`) and `label` (e.g. `"DeepGaze MR (model prediction)"`). One sample per video
frame: `rate_hz` is the video fps and `start_s` is `0`. The player draws it with its own marker
and a visible "model prediction" legend.

## `stim/<segment>/audio_envelope.json` and `audio_envelope.bin` (since `0.4.0`)

Loudness of the soundtrack, optional. A signal block descriptor (as above) with one channel
`rms` (unit `a.u.`): the soundtrack mixed to mono, RMS over consecutive windows of
`1 / rate_hz` seconds (default `rate_hz` 50), `start_s` is `0` on the bundle clock. A 50 Hz
broadband envelope does not carry intelligible speech, so a demo bundle (`has_audio: false`) may
include it. The player draws it as an "Audio" row of the parcel lane.

## `meta.json`

`subject`, `segment`, `run`, `session`, `source` (free-form: paths and datalad commits of the
inputs), `brain`, and optionally `physio` and `gaze` descriptors as above.

## `events.json` (optional since `0.7.0`)

`{duration_s, tracks: [{id, label, kind: "interval" | "point", events: [{onset_s, duration_s,
label}]}]}`. Generic on purpose: the annotation source must not change the format.

An interval event may hold `words` (optional, since `0.6.0`): `[{onset_s, duration_s, text}]`,
the timing of each word said, in the same seconds as the event, sorted by onset and inside
`[0, duration_s]` of the file. The `speech` track carries them (Speech2Text word timings); the
player fills its subtitle word by word with them, or shares the sentence time out by word length
when they are absent. A word said outside a demo clip is kept, clamped to the clip's start
(duration 0, already said) or end (never said), so the sentence text stays whole.

## `video.mp4`

H.264, yuv420p, `+faststart`, constant frame rate, audio optional (`has_audio`).
