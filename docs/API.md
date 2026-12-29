# MyAstroShine API

Base URL: `http://localhost:8002/api` (configurable via `VITE_API_URL` on the
frontend). Using the app is open: upload, processing, presets, stacking and
download need no credentials. The **administration surface** (`/admin/*`,
`/tokens`, `/auth/password`, `/auth/sessions`) needs an admin login - see
[Admin authentication](#admin-authentication). The Astrodex
handoff routes (`/astrodex/handoff/resume`, `/astrodex/handoff/return`) are
authenticated by the signed handoff token in the request body, not a bearer
header - the token's `kid` selects the webhook token (created in the Settings UI,
`/api/tokens`) whose `signing_secret` verifies it.

## Contents

- [Rate limiting](#rate-limiting)
- [Endpoints](#endpoints)
- [Upload formats](#upload-formats)
- [Processing parameters](#processing-parameters)
- [WebSocket messages](#websocket-messages)
- [Presets](#presets)
- [Depth shift](#depth-shift)
- [Star mask](#star-mask)
- [Auto Astro](#auto-astro)
- [Client config](#client-config)
- [External ML engines](#external-ml-engines)
- [Update check](#update-check)
- [Admin authentication](#admin-authentication)
- [Webhook tokens](#webhook-tokens)
- [Astrodex integration](#astrodex-integration)
- [Stacking](#stacking)

The runtime topology (services, job queue, storage) is in
[ARCHITECTURE.md](ARCHITECTURE.md); the maths behind the parameters is in
[ALGORITHMS.md](ALGORITHMS.md).

All error responses share this shape:

```json
{
  "error": "Human-readable message",
  "error_code": "INVALID_PARAMETER",
  "details": { "parameter": "contrast", "reason": "must be between 0.5 and 3.0" },
  "request_id": "req_abc123",
  "timestamp": "2026-09-03T14:32:31Z"
}
```

Common codes: `INVALID_PARAMETER` (400), `UNAUTHORIZED` (401), `FORBIDDEN` (403),
`NOT_FOUND` / `SESSION_NOT_FOUND` (404), `UNSUPPORTED_FORMAT` (415),
`DUPLICATE_RESOURCE` (400), `PAYLOAD_TOO_LARGE` (413), `SESSION_EXPIRED` (410),
`PROCESSING_FAILED` (500), `ASTRODEX_UNREACHABLE` (503), `RATE_LIMITED` (429).
Engine uploads add `INVALID_ENGINE_ARCHIVE` (400). Admin authentication adds
`ADMIN_LOGIN_REQUIRED` (401), `INVALID_CREDENTIALS`
(401), `ADMIN_SETUP_REQUIRED` (403) and `ADMIN_ALREADY_CONFIGURED` (409).

## Rate Limiting

Per client IP (under a Home Assistant ingress, the browser's address restored
from the Supervisor's `X-Forwarded-For`, see docs/DEPLOYMENT.md), on `/upload`, `/process/{id}`, `/presets/{id}/apply/{session_id}`,
`/star-mask/{id}`, `/auto-astro/{id}`, and `/stack/*`:

- **Requests per minute** (`rate_limit_per_minute`, default **600**): a fixed
  60-second window, shared across all of the routes above (not per-route). Sized
  well above a busy session - the editor re-processes on every slider change
  (500ms debounced, ~120/min on its own) and a stacking upload burst lands on
  top. It is an abuse guard for a public instance, not a fairness mechanism; one
  user doing real work should never hit it (raise it further if a shared
  household IP does).
- **Concurrent processing jobs** (`max_concurrent_jobs_per_ip`, default 5):
  checked against non-terminal rows in the `jobs` table. A new `/process` for a session first
  retires (`superseded`) any still-pending job for that same session, so a burst
  of slider edits can't exhaust this budget against itself.

Both settings, plus a `rate_limit_enabled` switch, are editable from
**Settings -> Security** (`app_settings.json`, see docs/DEPLOYMENT.md) - no
restart needed. Over either limit returns `429` with `error_code:
"RATE_LIMITED"`.

## Endpoints

Every route is implemented and tested end to end.

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/health` | System health: DB connectivity, data-volume disk usage |
| GET | `/config` | Public runtime limits (upload cap, stacking limits, engine lists) - no admin gate |
| GET | `/auth/status` | Admin API enabled / admin password set / this browser logged in |
| POST | `/auth/setup` | Set the first admin password and log in (only while none exists) |
| POST | `/auth/login` | Log in with the admin password (failures throttled per IP) |
| POST | `/auth/logout` | End this browser's admin session |
| POST | `/auth/password` | Change the admin password (admin); logs every other browser out |
| GET | `/auth/sessions` | Logged-in admin browsers (admin) |
| DELETE | `/auth/sessions/{id}` | Log one admin browser out (admin) |
| GET | `/admin/app-settings` | Current runtime settings (`app_settings.json`) - every `/admin/*` route needs an admin login |
| POST | `/admin/app-settings` | Replace runtime settings |
| GET | `/admin/engine-status` | Probe the configured StarNet2 / DeepSNR paths |
| POST | `/admin/engines/{engine}/stage` | Upload + check an engine package; returns its licence |
| POST | `/admin/engines/{engine}/install` | Install a staged package once its licence is accepted |
| DELETE | `/admin/engines/{engine}/stage/{staging_id}` | Drop a staged package |
| DELETE | `/admin/engines/{engine}` | Remove the uploaded package |
| GET | `/admin/logs` | Tail the log file, newest first (`limit`, `offset`, `level`) |
| GET / POST | `/admin/logs/level` | Read / change the file and console log levels |
| POST | `/admin/logs/clear` | Empty `myastroshine.log` |
| GET | `/admin/logs/export` | ZIP of the log file and its rotations |
| GET | `/admin/jobs` | Recent processing jobs, newest first (`status`, `limit`, `offset`) - hides `superseded` unless `status` asks for it explicitly |
| GET | `/admin/disk-usage` | The data volume's total/used/free bytes, plus a breakdown by images / stacks / database / logs |
| GET | `/admin/config-export` | Settings + user presets (never the 5 built-ins), bundled for backup or moving to a new instance |
| POST | `/admin/config-import` | Restore settings + presets from a `config-export` file - a name collision is skipped, never overwritten |
| POST | `/upload` | Upload an image, open a session |
| GET | `/preview/{session_id}` | Session image: `?full=true` full-res result, `?original=true` untouched upload (add `&geometry=true` to apply the session's current crop/rotate/flip/straighten, no colour/tone enhancement), `?starless=true` the edited sky without its stars from the latest render (404 unless that render separated them - the editor's "sky alone" view), default downscaled result. `?v=` cache-buster |
| POST | `/process/{session_id}` | Apply enhancement parameters |
| WS | `/ws/processing-status/{job_id}` | Real-time job progress |
| POST | `/download/{session_id}` | Download the processed image. Body: `format` (`jpeg` \| `png` \| `tiff`), `quality` (1-100), `style` (default `true`; with a "Style" look active, `false` exports the same edit without it). A styled export names its look in the file's metadata (JPEG comment, PNG `Description`, TIFF ImageDescription) |
| GET | `/looks/{session_id}` | The "Style" gallery's catalogue: `{"scene": <the group it opens on>, "groups": [{"scene": "nightscape" \| "general" \| "nebula" \| "galaxy" \| "cluster" \| "moon" \| "planet", "looks": [...]}, ...]}` in display order - the `nightscape` group (`galactic_core`, `blue_hour`) first, and only, when the session's composite has a sky mask |
| GET | `/looks/{session_id}/thumbnail` | The "Style" gallery: the edit before its look, ~400 px JPEG, with `?look=<look_id>&amount=<0-100>` applied (no `look`: as is). Never re-runs the pipeline |
| POST | `/depth-shift/{session_id}` | Generate depth map + parallax layers |
| GET | `/depth-shift/{session_id}/metadata` | Depth statistics + layer URLs |
| GET | `/depth-shift/{session_id}/depth_map` | Depth map as a grayscale PNG |
| GET | `/depth-shift/{session_id}/layer_{index}` | Single BGRA layer PNG |
| POST | `/star-mask/{session_id}` | Detect stars in the original image for a mask overlay |
| POST | `/auto-astro/{session_id}` | Analyse the picture the edit starts from and apply a one-click parameter set |
| GET | `/presets` | List presets (5 built-ins + user presets) |
| POST | `/presets` | Save a user preset |
| DELETE | `/presets/{preset_id}` | Delete a user preset (403 for built-ins) |
| POST | `/presets/{preset_id}/apply/{session_id}` | Apply a preset |
| POST | `/stack/initiate` | Open a stacking session |
| POST | `/stack/{stack_id}/upload-frame` | Upload one frame |
| POST | `/stack/{stack_id}/upload-frames` | Upload a batch of frames in one request |
| POST | `/stack/{stack_id}/upload-archive` | Upload a `.zip` of frames in one request |
| POST | `/stack/{stack_id}/frame/{index}/exclude` | Include / exclude a frame (and rescue it from auto-reject) |
| GET | `/stack/{stack_id}/frame/{index}/thumb` | A frame's ~256 px thumbnail |
| POST | `/stack/{stack_id}/calibration/{kind}/frames` | Upload `dark` / `flat` / `bias` / `dark_flat` subs |
| DELETE | `/stack/{stack_id}/calibration/{kind}` | Drop every sub of one calibration kind |
| POST | `/stack/{stack_id}/process` | Align + combine frames (optional body re-stacks with a changed setting) |
| GET | `/stack/{stack_id}` | Stack result, statistics, and the frame list |
| GET | `/stack/latest` | The current folder-watch stack, or `null` |
| WS | `/ws/stack-status/{job_id}` | Real-time stacking progress |
| GET | `/tokens` | List webhook tokens (metadata only) - every `/tokens` route needs an admin login |
| POST | `/tokens` | Create a webhook token (raw value shown once) |
| DELETE | `/tokens/{token_id}` | Revoke a token |
| POST | `/astrodex/handoff/resume` | Open a session from an Astrodex handoff token |
| POST | `/astrodex/handoff/return` | Send the enhanced image back to Astrodex |
| GET | `/version` | The version this instance is running |
| GET | `/version/check-updates` | Latest GitHub release, cached ~4h |

## Upload formats

`POST /upload` and `POST /stack/{stack_id}/upload-frame` accept:

- **8-bit JPEG/PNG/TIFF** - used as-is.
- **FITS** (`.fits` / `.fit` / `.fts`, via `astropy`) and **16-bit PNG/TIFF**
  (e.g. a stacked frame exported from Siril/DeepSkyStacker/PixInsight, or a
  Seestar / ASIAIR live stack) - linear, full-bit-depth data. These open as a
  **composite session** (`is_stack: true` in the response): the 32-bit data is
  kept as `composite.npy`, the field-rotation / vignette border is trimmed, and
  the editor's linear "Stack" step (background extraction, colour calibration,
  tunable deep stretch - see `docs/ALGORITHMS.md`) drives every render. 2D data
  is read as monochrome; a 3-plane array as RGB; a CFA mosaic is debayered.
- **Linear DNG** (an Apple ProRAW: already demosaiced RGB) - also a composite
  session, `is_stack: true`. A ProRAW's sky matte, when it shows a landscape, is
  kept with the composite and makes the "Stack" step measure the sky only (and
  skips the border trim).
- **Camera RAW** (`.cr2` `.cr3` `.nef` `.arw` `.dng` `.orf` `.rw2` `.pef`
  `.raf`, via `rawpy`/libraw; a Bayer `.dng`) - demosaiced with the camera's as-shot white
  balance, standard sRGB-ish tone response (a normal starting point to edit
  further, not a scientific stretch like FITS).

`415 UNSUPPORTED_FORMAT` for anything else, an unreadable file, or a decoded
pixel count over the configured cap (`MAX_IMAGE_PIXELS` - a decompression-bomb
guard, independent of `max_image_size_mb`'s compressed-byte-size check).

**Size limits.** Every file is capped at `max_image_size_mb` (default 100), and
checked from its spooled size before it is read: an oversized file is a `413
PAYLOAD_TOO_LARGE` without being decoded. A request whose `Content-Length`
already exceeds what its route can carry - one file plus 1 MiB of multipart
framing for `/upload`, `/upload-frame` and `/upload-archive`, a full batch of
20 files for `/upload-frames` and `/calibration/{kind}/frames` - is refused
with the same `413` before its body is even received. A batch route accepts at
most **20 files** per request (`400` above that). Uploads are read from disk a
file at a time and never held in memory as a whole.

The `/upload` response is `{ session_id, image_url, dimensions, file_size_bytes,
histogram, upload_timestamp, expires_at, is_stack }`. `is_stack` is `true` when
the upload opened as a composite session (linear stack data, above).

## Processing parameters

| Parameter | Min | Max | Default | Type |
|-----------|-----|-----|---------|------|
| contrast | 0.5 | 3.0 | 1.0 | float |
| exposure | -1.0 | 1.0 | 0.0 | float |
| saturation | 0.0 | 2.0 | 1.0 | float |
| highlights | -1.0 | 1.0 | 0.0 | float |
| shadows | -1.0 | 1.0 | 0.0 | float |
| whites | -1.0 | 1.0 | 0.0 | float |
| blacks | -1.0 | 1.0 | 0.0 | float |
| clarity | -1.0 | 1.0 | 0.0 | float |
| vibrance | 0.0 | 2.0 | 1.0 | float |
| denoise | 0 | 100 | 0 | int |
| denoise_engine | - | - | `"classic"` | `"classic"` \| `"deepsnr"` |
| chroma_denoise | 0 | 100 | 0 | int |
| vignette_correction | -100 | 100 | 0 | int (+brightens corners, -darkens) |
| gradient_reduction | 0 | 100 | 0 | int |
| dehaze | 0 | 100 | 0 | int |
| star_reduction | 0 | 100 | 0 | int |
| star_sensitivity | 0 | 100 | 50 | int |
| star_max_size | 0 | 100 | 30 | int |
| star_removal | 0 | 100 | 0 | int |
| star_recombine | 0 | 100 | 0 | int |
| star_removal_engine | - | - | `"classic"` | `"classic"` \| `"starnet2"` |
| sharpness | 0.0 | 2.0 | 1.0 | float |
| temperature | 2000 | 8000 | 6500 | int (Kelvin) |
| tint | -50 | 50 | 0 | int |
| green_removal | 0 | 100 | 0 | int (SCNR: green capped at the red/blue mean) |
| curve_points | - | - | `[]` | array of `{x, y}` |
| red_curve_points | - | - | `[]` | array of `{x, y}` |
| green_curve_points | - | - | `[]` | array of `{x, y}` |
| blue_curve_points | - | - | `[]` | array of `{x, y}` |

`geometry` is a nested object applied **before** enhancement (rotate -> flip ->
straighten -> crop; crop coordinates are fractions of the rotated/flipped image):

| Field | Min | Max | Default | Type |
|-------|-----|-----|---------|------|
| straighten | -45 | 45 | 0 | float (degrees) |
| rotate_quarters | 0 | 3 | 0 | int (90 deg clockwise turns) |
| flip_horizontal | - | - | false | bool |
| flip_vertical | - | - | false | bool |
| crop_x / crop_y | 0.0 | 1.0 | 0.0 | float |
| crop_w / crop_h | >0 | 1.0 | 1.0 | float |

`crop_x + crop_w` and `crop_y + crop_h` must not exceed 1. A crop or a quarter
turn changes the result's dimensions.

`stack` is a nested object, used **only** for a composite session - one produced
by the stacker, or a linear upload (FITS / 16-bit / linear DNG, `is_stack: true`). It runs as
a non-destructive pre-stage on the 32-bit linear composite, ahead of every other
stage; it is ignored for an ordinary 8-bit image upload.

| Field | Min | Max | Default | Type |
|-------|-----|-----|---------|------|
| deconvolution | 0 | 100 | 0 | int (Richardson-Lucy against the stars' own PSF, run first - before any noise reduction) |
| stretch | 0.0 | 1.0 | 0.5 | float (auto-stretch intensity: 0 subtle, 1 aggressive) |
| stretch_mode | - | - | `"adaptive"` | `"adaptive"` (colour-preserving, fitted to the image) \| `"classic"` (the original per-channel auto-stretch) |
| background_extraction | 0 | 100 | 100 | int (how much of the fitted sky gradient to remove) |
| color_calibration | - | - | true | bool (neutralise the sky, white-balance on the star field) |

`look` is a nested object: the optional "Style" finishing look, applied **last**,
after every other stage (see `docs/ALGORITHMS.md` "Looks"). `look_id: null` (the
default) adds no stage at all, so the output is byte-identical to an edit without
it. A saved user preset never stores a look (it is reset to the default), and
applying a preset or Auto Astro keeps the session's current look. When only the
look changed since the last render, the job reuses the stored pre-look result
instead of re-running the pipeline.

| Field | Min | Max | Default | Type |
|-------|-----|-----|---------|------|
| look_id | - | - | `null` | `null` \| `"vivid"` \| `"soft_glow"` \| `"cinematic"` \| `"galactic_core"` \| `"blue_hour"` (these two use the session's sky mask when it has one) \| `"luminous"` \| `"structure"` \| `"deep_field"` \| `"warm_core"` \| `"sparkle"` \| `"night_velvet"` \| `"moon_crisp"` \| `"moonlight"` \| `"planet_crisp"` \| `"rich_colour"` |
| amount | 0 | 100 | 60 | int (how strongly the look applies; 0 = identity) |

`curve_points` is a tone curve: a list of `{x, y}` 8-bit input/output level
pairs (both 0-255). `[]` (the default) means no curve. Otherwise: at least 2
points, the first at `x=0` and the last at `x=255`, and `x` strictly
increasing across the list - the backend interpolates a smooth curve between
them (see `docs/ALGORITHMS.md` "Tone curve"), so the frontend only needs to
send the points the user actually dragged, not a full 256-entry table:

```json
{ "curve_points": [{ "x": 0, "y": 0 }, { "x": 128, "y": 150 }, { "x": 255, "y": 255 }] }
```

`star_removal` (v0.3) turns star removal on: when it is above 0 the pipeline
splits after the sky corrections and the noise reduction - the stars are pulled
out, every creative stage runs on the starless image, and `star_recombine`
screen-blends the removed star flux back at the end (0 = fully starless output,
100 = stars at full strength), after `star_reduction` has shrunk that stars
layer. Detection reuses `star_sensitivity` / `star_max_size`. `0` (the
default) is byte-identical to the flat pipeline. See `docs/ALGORITHMS.md`
"Star removal (starless)".

`star_removal_engine` / `denoise_engine` pick the backend for the split / the
`denoise` stage. `"classic"` (default) is the built-in code. `"starnet2"` /
`"deepsnr"` route through the operator-installed binary when one is configured and
working (see "External ML engines"), and silently fall back to `"classic"`
otherwise - so a client may always request them. With `"starnet2"`,
`star_sensitivity` / `star_max_size` have no effect; with `"deepsnr"`, denoise
runs early - on a composite session, on the linear data before the stretch - and
`chroma_denoise` still runs classically.

The canonical model is `app/models/processing.py`; keep this table in sync with it.

## WebSocket messages

`/ws/processing-status/{job_id}` and `/ws/stack-status/{job_id}` behave the same:
on connect the server sends the current job state from the DB (catch-up for late
subscribers), then, while the job is running, relays its live progress events
until a terminal status arrives, then closes. Every 3 s without an event it
re-reads the job from the DB, so a client never waits on an event it missed.

```json
{
  "job_id": "job-abc123def456",
  "session_id": "550e8400-...",
  "status": "processing",
  "progress_percent": 45,
  "current_step": "denoise",
  "detail": null,
  "error": null,
  "timestamp": "2026-09-03T14:32:15Z"
}
```

`detail` is an optional short string for the current step - for stacking it is a
`"340/1066"` frame counter.

`status`: `queued`, `processing`, `completed`, `failed`, `superseded` (or
`unknown` if the `job_id` is not found). `superseded` means a newer `/process`
for the same session arrived while this job was still queued - it will not run
and its result should be ignored. Image steps, in the editor's workflow order:
`geometry`, `vignette_correction`, `gradient_reduction`, `dehaze`,
`color_correction`, `green_removal`, `denoise`, `chroma_denoise`, `exposure`,
`contrast`, `highlights_shadows`, `whites_blacks`, `tone_curve`,
`channel_curves`, `saturation`, `vibrance`, `clarity`, `sharpness`,
`star_reduction`, `rendering`, `done`. With `star_removal` set, `star_removal`
(after `chroma_denoise`) and `star_recombine` (last, in place of
`star_reduction`, which then shrinks the stars layer) bracket the creative
stages. For a stacked-composite session a `stack_base` step runs
first (the linear `stack` pre-stage). Stack steps: `calibration`,
`registration`, `normalization`, `integration`, `post-processing`, `done`.

`POST /process` / `POST /presets/{id}/apply/{sid}` return
`{ session_id, job_id, status, preview_url, estimated_time_seconds, ws_status_url }`
as soon as the job is recorded - `status` is `queued` - and the pipeline runs in
the background: follow `ws_status_url`. A job that fails after that answer ends
`failed` on the socket (with `error`), not as an HTTP error. A job still running
when the server stops ends `failed` ("interrupted by a server shutdown"); one
left over from a crash is failed at the next start ("interrupted by a
restart").

## Presets

`GET /presets` returns `{ "presets": [...], "total": N }`. Each preset is
`{ preset_id, name, category, description, parameters, author, is_favorite }`
where `parameters` is a full `ProcessingParameters` object (missing fields filled
with their defaults).

Five built-ins are always present (`author: "system"`): **Nebula**, **Galaxy**,
**Deep Field**, **Lunar**, **Cluster**. They cannot be deleted (403).

`POST /presets` takes `{ name, parameters, description?, category? }` and returns
`201 { preset_id, name, created_at }`. Duplicate names give `400
DUPLICATE_RESOURCE`; more than 50 user presets gives `413 PAYLOAD_TOO_LARGE`.

`POST /presets/{preset_id}/apply/{session_id}` runs the pipeline with that
preset's parameters and returns the same body as `POST /process`.

`DELETE /presets/{preset_id}` returns `204`; deleting a built-in gives `403`.
The editor shows a delete affordance only on `author != "system"` presets.

## Depth shift

`POST /depth-shift/{session_id}` takes `{ intensity?, focus_point?, num_layers? }`
(`num_layers` 2-12, default 7) and returns:

```json
{
  "session_id": "...",
  "num_layers": 7,
  "depth_map_url": "/api/depth-shift/{id}/depth_map",
  "depth_layers": [
    { "layer_id": 0, "depth_range": [0.0, 0.143], "image_url": "/api/depth-shift/{id}/layer_0" }
  ],
  "statistics": { "min_depth": 0, "max_depth": 255, "mean_depth": 40,
                  "median_depth": 12, "bright_areas_percent": 6.2 }
}
```

Layers are ordered far (index 0, shifts most in the parallax) to near. Each
`/layer_{index}` is a BGRA PNG (transparent outside its depth band);
`/depth_map` is a grayscale PNG. `GET /depth-shift/{id}/metadata` reports
`depth_map_generated` and, once generated, the statistics and layer URLs.

`focus_point` (`{ x, y }`, both 0-1, image-space fractions) is optional and
**omitted by default** - not sent means "no focal point chosen", pure
gradient-based depth (detail reads as near), exactly as before this field did
anything. When sent, a radial field centred on that point is blended in, so
the chosen point reads as "near" too - see `docs/ALGORITHMS.md` "Focal point".
`(0.5, 0.5)` is a real, deliberately-picked center, not a default, so it's
distinguished from "omitted" by the field's *presence*, not its value.

## Star mask

`POST /star-mask/{session_id}` takes `{ sensitivity?, max_size? }` (both 0-100,
defaults 50 / 30, same semantics as the `star_sensitivity` / `star_max_size`
processing parameters) and returns:

```json
{
  "session_id": "...",
  "source_count": 42,
  "stars": [
    { "x": 0.42, "y": 0.13, "radius": 0.006 }
  ]
}
```

Detection runs against the session's full-resolution **original** image - the
same input the `star_reduction` pipeline stage analyses - so the reported
count matches what actually gets shrunk. (An earlier version ran this against
the downscaled preview image to stay fast; detection is now cheap enough
(~140ms even at 24MP) that there's no accuracy/speed trade-off left to make.)
`x` / `y` / `radius` are fractions (0-1) of the image's width / height /
longest side, so the frontend can position an overlay without needing the
image's pixel dimensions.

## Auto Astro

`POST /auto-astro/{session_id}` takes no body. It analyses the picture the
session's edit starts from - a stacked composite's "Stack" render with the
session's own Stack settings, or the uploaded photo - (sky and object levels,
sky colour, noise, star density, kind of picture) and applies a computed
parameter set - a dynamic alternative to a fixed preset. Returns the same shape as
`POST /process/{session_id}` plus the computed `parameters`, so the frontend
can sync its sliders in one round trip:

```json
{
  "session_id": "...",
  "job_id": "job-...",
  "status": "completed",
  "preview_url": "/api/preview/{id}",
  "estimated_time_seconds": 0,
  "ws_status_url": "/ws/processing-status/job-...",
  "parameters": { "curve_points": [{ "x": 0, "y": 0 }, "..."], "denoise": 32, "..." : "..." }
}
```

It sets `curve_points` (and, for a sky colour cast, `red_curve_points` /
`green_curve_points` / `blue_curve_points`), `denoise`, `chroma_denoise`,
`green_removal`, `vibrance`, `star_reduction` and, for the Moon or a planet,
`sharpness`. The session's `stack`, `geometry` and `look` come back unchanged;
everything else (the tone sliders, saturation, clarity, white balance,
`gradient_reduction`, `vignette_correction`, the engines) stays at its
`ProcessingParameters` default. See `docs/ALGORITHMS.md` "Auto Astro" for the
rules and why gradient reduction specifically was tried and reverted.

## Client config

`GET /config` returns the non-sensitive runtime limits the web UI needs before a
session exists - the upload size cap it pre-checks against and shows, and the
stacking limits. No admin login needed (unlike `GET /admin/app-settings`,
which returns the full settings object):

```json
{
  "max_image_size_mb": 100,
  "stacking_enabled": true,
  "stacking_max_frames": 2000,
  "starless_engines": ["classic"],
  "denoise_engines": ["classic"]
}
```

Values track `app_settings.json` - change `max_image_size_mb` in Settings and
the upload screen's hint and pre-flight check follow.

`starless_engines` / `denoise_engines` list the processing engines the editor may
offer. `"classic"` is always present; `"starnet2"` / `"deepsnr"` appear only when
the operator has configured a working external binary (see "External ML engines"
below, `docs/DEPLOYMENT.md`, and `THIRD_PARTY.md`).

## External ML engines

Optional star removal (StarNet2) and denoise (DeepSNR) via an operator-installed
binary, invoked as a subprocess. **Nothing is bundled** - the operator downloads
the tool from `starnetastro.com`, mounts it into the container,
and sets `starnet2_path` / `deepsnr_path` (and optional `starnet2_stride` /
`deepsnr_stride`) in Settings. Empty paths (the default) leave the classical
engines as the only option; a configured, working engine then appears in
`starless_engines` / `denoise_engines` and as a per-edit picker in the editor.

`GET /admin/engine-status` (admin login) probes the configured paths
with `<binary> --version` and drives the status line in Settings:

```json
{
  "starnet2": {
    "configured": true,
    "found": true,
    "version": "2.6.1",
    "known_good": true,
    "detail": "StarNet2 2.6.1 detected"
  },
  "deepsnr": {
    "configured": false,
    "found": false,
    "version": null,
    "known_good": false,
    "detail": "No path configured"
  }
}
```

`known_good` is false when the binary's version falls outside the range this
release was tested against - the engine still runs, with a warning in Settings.
The probe result is memoised until the next settings change. An engine installed
by upload (below) also carries `installed: { version, archive_name,
license_accepted_at, path }`; `installed` is `null` otherwise.

**Installing an engine package (admin).** Two steps, so the licence is read
before anything is installed:

1. `POST /admin/engines/{engine}/stage` (multipart `file` = the CLI archive as
   downloaded, `.zip` / `.tar.gz` / `.tar.xz`, up to 1 GiB; `engine` =
   `starnet2` / `deepsnr`) -> `201 { staging_id, engine, archive_name, status,
   license_text }`. The archive is unpacked into a staging directory and checked:
   no path or link leaving the package, no special files, at most 5000 entries
   and 2 GiB unpacked, exactly one `starnet2` / `deepsnr` executable with
   `*weights*.onnx` and `LICENSE.txt` next to it, an ELF binary for this server's
   architecture, and a `--version` that runs. Any failure is `400
   INVALID_ENGINE_ARCHIVE` with the reason.
2. `POST /admin/engines/{engine}/install { staging_id, accept_license: true }`
   -> `200` the engine's fresh status. Without `accept_license` it is a `400`.
   The package replaces any previous one atomically in `DATA_DIR/engines/<engine>/`
   and `<engine>_path` is set to it.

`DELETE /admin/engines/{engine}/stage/{staging_id}` drops a staged package
(staged packages are also pruned after an hour). `DELETE /admin/engines/{engine}`
removes the installed package and clears the path setting if it pointed into it
(`404` when nothing was uploaded). The engine files are never served back.

## Update check

`GET /version` reads the running version directly (no caching needed - it's a
constant for the life of the process). `GET /version/check-updates` reports
whether a newer GitHub release exists:

```json
{
  "current_version": "0.1.0",
  "latest_version": "0.2.0",
  "update_available": true,
  "release_url": "https://github.com/myastroboard/myastroshine/releases/tag/v0.2.0",
  "release_name": "v0.2.0",
  "release_notes": "### Added\n- ...",
  "published_at": "2026-09-05T00:00:00Z",
  "error": null
}
```

Backed by `VersionCheckService` (`app/services/version_check.py`): queries
`GET https://api.github.com/repos/myastroboard/myastroshine/releases/latest`
and caches the result in memory for 4 hours, so polling this endpoint never
translates into hammering GitHub's (unauthenticated, 60 req/hour) rate limit.
Every failure path (timeout, 404, GitHub's own rate limit, a malformed
response, ...) is caught and returned as a normal 200 with a non-null `error`
and `update_available: false` - this endpoint never 5xxs on a GitHub outage.
The frontend (`useVersionCheck.ts`) polls this every 4h and re-verifies
`update_available` itself before showing the discreet update banner
(`UpdateBanner.tsx`), so a stale or incorrect cache can never present as a
downgrade.

## Admin authentication

One admin password protects the administration surface: `/admin/*`, `/tokens`,
and the `/auth` routes that manage the login itself. Everything else stays open.
There are no user accounts.

**First run.** `GET /auth/status` answers:

```json
{ "admin_enabled": true, "configured": false, "authenticated": false }
```

While `configured` is `false`, every admin route answers `403
ADMIN_SETUP_REQUIRED`: the surface is locked, never open. `POST /auth/setup
{ "password": "..." }` (10-256 characters) stores the password and logs the
caller in (`204` + cookie). Once a password exists, setup answers `409
ADMIN_ALREADY_CONFIGURED`.

**Login.** `POST /auth/login { "password": "..." }` -> `204` + cookie, or `401
INVALID_CREDENTIALS`. Failures are throttled per client IP, independently of the
general rate limit and always on: 5 failures within a minute lock the IP out for
60 s, each further lockout doubles (capped at 1 h); a locked-out login answers
`429 RATE_LIMITED` with `details.retry_after_seconds`. An admin route called
without a live session answers `401 ADMIN_LOGIN_REQUIRED`.

**The session cookie** is `myastroshine_admin`: `HttpOnly`, `SameSite=Strict`,
`Secure` when the request is https (directly or per `X-Forwarded-Proto`), and
`Path` set to the app root (`/`, or the path prefix the app is served under). It
holds a random token; the database keeps only its SHA-256 hash. A session ends
after `admin_session_idle_days` (Settings -> Security, default 7) without use,
and after 30 days whatever the use. `POST /auth/logout` ends it at once.

**Password and sessions.** `POST /auth/password { "current_password",
"new_password" }` changes the password and logs every other browser out.
`GET /auth/sessions` lists the logged-in browsers (`id`, `client_ip`,
`user_agent`, `created_at`, `last_seen_at`, `current`); `DELETE
/auth/sessions/{id}` logs one out.

**Cross-origin writes.** A state-changing request (`POST`, `DELETE`, ...) to an
admin or `/auth` route that carries an `Origin` header must come from the app's
own origin (`Host`, or the `X-Forwarded-Host` set by a reverse proxy) or from
`cors_origins`; anything else is `403`. `SameSite` alone would still let another
app on the same host and a different port send the cookie.

**Lost password.** Run `python -m app.cli reset-admin` inside the container,
or create an empty `reset-admin` file in the data directory (the Home Assistant
app: its `addon_configs` folder) and restart (see docs/DEPLOYMENT.md): it forgets
the password and every session, and the next visit to Settings asks for a new
one.

`ADMIN_ENABLED=false` (structural, see docs/DEPLOYMENT.md) still turns the whole
admin surface off: every admin route and `/auth/setup` / `/auth/login` answer
`403`.

## Webhook tokens

A webhook token pairs the Astrodex integration with this instance. Create one
from the Settings UI or `POST /tokens { name, expires_in_days? }` -> `201`:

```json
{
  "id": "...", "name": "Astrodex prod", "token_prefix": "mas_1wZcTkdO",
  "created_at": "...", "expires_at": null, "revoked": false,
  "token": "mas_<long secret>",        // the value; its first 12 chars are the kid
  "signing_secret": "<64 hex chars>"   // HMAC key, both directions
}
```

`token` and `signing_secret` are shown **only** in this response. `GET /tokens`
never returns them. `DELETE /tokens/{id}` revokes immediately. Paste both into
MyAstroBoard's MyAstroShine connector; it mints the handoff tokens below.

## Astrodex integration

The browser is opened here from MyAstroBoard with a signed **handoff token** in
the URL. This instance never needs to be reachable *from* the board - it only
ever calls out - so the flow works whether the board is on the LAN or behind a
public reverse proxy. The board side (connector setup, its
`/api/astrodex/integration/*` endpoints, the duplicated picture) is documented
in MyAstroBoard's
[docs/MYASTROSHINE.md](https://github.com/myastroboard/myastroboard/blob/main/docs/MYASTROSHINE.md).

**Handoff token** - `b64url(payload).b64url(HMAC_SHA256(b64url(payload), secret))`,
b64url without padding, the signature segment is the raw digest (not hex). The
payload claims: `kid` (first 12 chars of the webhook token), `callback_base`
(the board origin, set by the board), `item_id`, `picture_id`, `user_id`, `iat`,
`exp` (12 h), `jti` (single-use, enforced by the board on return), and `sig` (the
newest return signature version the board understands; absent on older boards).

**`POST /astrodex/handoff/resume`** `{ handoff }` -> verify the signature and
expiry, check `callback_base` against the `astrodex_callback_urls` allowlist,
`GET {callback_base}/api/astrodex/integration/source` (+ `/source/image`) for the
picture and its metadata, open a session. Returns
`200 { session_id, image_url, dimensions, histogram, object_name, astrodex_item_id }`.

**`POST /astrodex/handoff/return`** `{ session_id }` -> encode the processed
image, POST it back as `multipart/form-data` to
`{callback_base}/api/astrodex/integration/enhanced` with fields `handoff`,
`payload` (`canonical_json({ parameters, myastroshine_version })`), and `image`.
The board files the result as a **new** picture on the same object (the original
is never replaced). Retries `astrodex_max_retries` times with backoff; a `409`
means the board already has it. Returns
`200 { session_id, status, astrodex_item_id }`; a delivery failure is `502`.

**Return signature** - the `X-Webhook-Signature` header, an HMAC-SHA256 keyed by
the webhook token's `signing_secret`. The handoff's `sig` claim picks the version:

| `sig` claim | Header | Signing input |
|---|---|---|
| 2 or more | `v2=<hex>` | `"v2\n" + sha256_hex(handoff) + "\n" + canonical_json(payload) + "\n" + sha256_hex(image_bytes)` |
| absent or lower | `sha256=<hex>` | `canonical_json(payload) + "\n" + sha256_hex(image_bytes)` |

`handoff` is the token string exactly as received, so a `v2` signature is worth
nothing with another handoff. A refused `v2` return is never signed again as
`sha256=`: once the board has accepted a `v2` return for a webhook token, it
refuses the former version for that token.

`callback_base` must match `astrodex_callback_urls` when that allowlist is set
(empty = every URL refused - the main SSRF guard).

## Stacking

Frames are ingested as linear `float32` (FITS CFA mosaics kept intact, camera RAW
demosaiced linearly, 8-bit previews sRGB-linearised). The pipeline calibrates
each frame (master dark/flat/bias when uploaded), scores every sub and
auto-rejects the worst, registers by asterism matching, normalises to the
reference, and combines with sigma rejection and weighting, all in bounded
memory. Full detail: [ALGORITHMS.md](ALGORITHMS.md#stacking).

1. `POST /stack/initiate` `{ frame_count, registration_transform?, combination_method?,
   rejection_algo?, weighting?, cosmetic_correction?, quality_filter?, post_process?,
   drizzle_factor? }`
   -> `202 { stack_id, status: "waiting_for_frames", frame_count, received_frames }`.
   - `registration_transform`: `translation` / `similarity` (default) / `affine`
   - `combination_method`: `average` (default) / `median`
   - `rejection_algo`: `none` / `sigma` / `winsorized_sigma` (default)
   - `weighting`: `none` / `noise` (default) / `quality` (the frame-quality score)
   - `cosmetic_correction`: bool (default `true`) - replace hot/dead pixels
     (from the master dark/flat) with a neighbour median
   - `quality_filter`: `off` / `lenient` / `moderate` (default) / `strict` -
     auto-reject strength for the per-frame quality scorer
   - `post_process`: bool (default `true`) - crop the field-rotation wedge of
     the composite before it opens in the editor (the stretch / background /
     colour steps moved into the editor's non-destructive "Stack" step)
   - `drizzle_factor`: `1` (default, off) / `2` / `3` - variable-pixel
     reconstruction onto a finer grid, an extra pass after the normal stack.
     Slower, correlates neighbouring-pixel noise; for a large, well-dithered set
2. `POST /stack/{stack_id}/upload-frame` (multipart: `frame_index`, `file`) ->
   `202 { frame_index, received_frames, frame_count, status }`. `status` becomes
   `"ready"` once every frame is in.
3. `POST /stack/{stack_id}/upload-frames` (multipart: `start_index`, `files` =
   up to 20 files) -> `202 { stack_id, status, frame_count, received_frames }`.
   The frontend sends batches of 20, so a thousand-frame session is tens of
   requests, not a thousand. The frames are decoded and written a few at a time.
4. `POST /stack/{stack_id}/upload-archive` (multipart: `file` = a `.zip`) ->
   the same response. Image members are ingested in filename order and assigned
   indices from `received_frames` upward, up to `frame_count`. The archive is read
   member by member from disk; a member whose declared size is over
   `max_image_size_mb` is a `413` without being unpacked.
5. `POST /stack/{stack_id}/frame/{index}/exclude` `{ excluded: bool }` ->
   `200 { index, thumb_url, excluded, quality }`. Toggles a frame in or out of
   the stack. `excluded: false` also **rescues** the frame from the quality
   auto-reject on the next run; `excluded: true` drops that protection.
6. `GET /stack/{stack_id}/frame/{index}/thumb` -> a ~256 px auto-stretched JPEG
   for the frame grid. Not rate-limited.
7. `POST /stack/{stack_id}/calibration/{kind}/frames` (multipart: `files` = up
   to 20 files; the frontend batches a larger set), `kind` = `dark` / `flat` / `bias` / `dark_flat` -> `202
   { frames: { dark, flat, bias, dark_flat }, cosmetic_correction }`. Appends
   calibration subs; masters (per-pixel median) are built and cached at `process`,
   and rebuilt when more subs arrive.
8. `DELETE /stack/{stack_id}/calibration/{kind}` -> the same body. Drops every
   sub of that kind and any master derived from it.
9. `POST /stack/{stack_id}/process` -> `200` with status `processing`, a
   `job_id` and a `ws_status_url`; the stack runs in the background (follow
   `/ws/stack-status/{job_id}`). An optional body
   `{ registration_transform?, combination_method?, rejection_algo?, weighting?,
   cosmetic_correction?, quality_filter?, post_process?, drizzle_factor? }`
   re-stacks with a changed setting - no re-upload, each run makes a fresh
   composite session. Changing only the combination / rejection / weighting /
   drizzle resumes from the aligned frames of the previous run (within ~30 min):

```json
{
  "stack_id": "...",
  "status": "completed",
  "job_id": "job-...",
  "ws_status_url": "/ws/stack-status/job-...",
  "session_id": "<composite session>",
  "stacked_image_url": "/api/preview/<session_id>?full=true",
  "statistics": {
    "frames_stacked": 46, "frames_excluded": 4, "frames_auto_rejected": 2,
    "combination_method": "average", "registration_transform": "similarity",
    "snr_improvement": 6.78, "measured_noise_reduction": 5.1, "calibrated": true,
    "post_processed": true
  },
  "frames": [{ "index": 0, "thumb_url": "/api/stack/.../frame/0/thumb", "excluded": false,
    "quality": { "star_count": 1180, "fwhm": 2.8, "roundness": 0.86, "background": 0.008,
      "snr": 74.0, "score": 88.0, "weight": 1.05, "accepted": true, "reject_reason": null } }],
  "calibration": { "frames": { "dark": 20, "flat": 15, "bias": 0, "dark_flat": 0 },
    "cosmetic_correction": true }
}
```

An auto-rejected frame comes back with `excluded: true` and
`quality.accepted: false` (`reject_reason` one of `clouds` / `soft` / `trailed`
/ `bright_sky`); `quality` is `null` until the stack has been run once.

The composite is a normal session: enhance it with `POST /process`, fetch it with
`GET /preview`, download it with `POST /download`. `GET /stack/{stack_id}` returns
the same body at any time, always with the current `frames` list (`error` is set
when `status` is `"failed"`). See docs/ALGORITHMS.md for the pipeline.
