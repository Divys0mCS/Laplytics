# P24 — Pit-wall dashboard (original development notes)

The later [liquid-glass workspace and private RB22 studio](liquid-glass-ui.md)
replaces the original visual theme and removes the illustrative car from
the dashboard. The notes below describe the P24 baseline.

Laplytics retains its five static FastAPI pages, existing charts, APIs, and
private-history gates. P24.1 introduced the shared carbon theme; P24.2
adds the responsive dashboard and recorded-sample/live-observation HUD;
P24.3 introduces the local 3D viewer; P24.4 adds team-aware paint; P24.5
covers regression and accessibility acceptance.

## Data and layout

- Historical: the primary car follows the selected primary **lap**, using its
  historical team relation (not a driver's present team). The inspection
  slider selects actual sample indices, independent of the estimated delta.
  Swapping laps resets the inspector to the new primary. Missing data is
  shown as an em dash, never a simulated speed or RPM. Historical circuit
  position is not inferred from elapsed time or distance-only traces.
- Synthetic replay: the timing tower, circuit map, car telemetry, sectors,
  traces and analysis remain connected to the same existing state and
  WebSocket. The car follows the selected synthetic driver; without
  session team metadata it is neutral. Binary brake is shown ON/OFF and a
  discrete indicator, never as a fabricated percentage.
- No new real-time provider access, radio, standings, tyre temperatures,
  logos, driver photos or official F1 brand assets are introduced.
- The existing public historical routes now include additive optional
  team/colour fields from existing records and allowed provider responses.
  No new upstream requests or database migrations.

## Car asset configuration

The procedural 3D geometry is original and intentionally illustrative. It
has a dedicated paint material, separate carbon, tyres, hubs and cockpit.
Three.js r180 (0.180.0) and GLTFLoader are vendored with their MIT licence.
The renderer is loaded only when visible, has capped pixel ratio, renders
on demand, pauses when hidden, and uses the original static Canvas2D
illustration if WebGL fails. Manual rotation/reset are keyboard accessible;
livery/rotation transitions respect reduced motion.

For an approved, self-contained, unbranded model:

1. Inspect the GLB meshes, material names and embedded textures; verify
   written redistribution/modification rights before adding the file.
2. Put it under `backend/app/web/assets/models/`, and set `modelPath`
   in `car-config.mjs` to `/assets/models/<filename>.glb`. Exact names
   in `paintMaterialNames` opt materials into recolouring; textured or
   vertex-coloured materials are intentionally excluded. Set
   `modelRotationY` in radians if the orientation needs adjustment.
3. Optional exact normalized team-name entries in `teams` override the
   model path and paint material names. The base model remains shared;
   each approved model is fetched once per page, and external resources
   are rejected. Session hex colour takes priority over the illustrative
   editable team palette. Unknown teams are neutral; no driver roster is
   hardcoded.
4. The supplied branded RB22 GLB is **not** committed or bundled. The later
   local-only studio integrates the privately installed supplied model without
   recolouring or associating its fixed livery with selected telemetry. See
   the [new setup guide](liquid-glass-ui.md).

## Run and inspect

From repository root with existing local environment configured:

```powershell
docker compose -p racepulse-historical up --build -d
node --test backend/tests/frontend/*.test.mjs
```

Open http://localhost:8000/ and http://localhost:8000/live.html. The
live page remains labelled synthetic; enable `ENABLE_LIVE_FIXTURE=true`
in the local .env and recreate the backend only for development replay.
Do not enable external providers or expose private history publicly.

Select and swap historical laps; move the sample slider using arrow
keys; compare values against the trace export. Connect replay and select
another driver in the tower. Check no invented data appears while waiting.
With the optional private model enabled, rotate/reset the reference car;
turn on system reduced motion, check 1440, 390 and 320px widths, use
Tab/Enter on the skip link. Without WebGL the saved supplied-model preview
is shown if installed; no procedural car is displayed.

## Automated acceptance

With the environment in [local acceptance](local-acceptance.md), from backend:

```powershell
python -m pytest tests/unit/test_pitwall_theme.py tests/unit/test_historical_catalogue.py -q
node --test tests/frontend/*.test.mjs
$env:PYTHONPATH = "."
python tests/browser/pitwall_theme_browser.py
python -m scripts.run_local_acceptance
```

The browser suite verifies the five local workspace pages, actual primary
samples and swaps, fallback without WebGL, reduced motion, responsive
layout and keyboard navigation. The independent replay browser tests
check driver switching and HUD observations. CI screenshots are saved
under `backend/browser-evidence/`. The Node tests verify GLTFLoader
against an original in-memory GLB, exact material selection, team
resolution and truthful HUD values. All test paths are offline/fixture-only.
