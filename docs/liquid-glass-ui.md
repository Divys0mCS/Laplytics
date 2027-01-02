# Liquid-glass workspace and private RB22 studio

The existing Laplytics pages and private operator stage now share a dark
liquid-glass visual treatment: translucent frosted panels, restrained ambient
blue/violet light, polished pill controls, rounded HUD tiles, readable chart
surfaces and responsive layouts. The original supplied Laplytics logo is used in all five workspace pages,
the private stage, the browser tab, and the repository README. The compact
header frames the emblem and retains a high-contrast text wordmark.
Existing telemetry controls, API contracts,
source labels, charts and private-ingestion gates are unchanged.

The previous illustrative car is no longer rendered in the dashboard. The
supplied RB22 GLB is a **fixed 3D reference**, not a representation of the
historical or current selected driver's actual car. Driver identity and
measured telemetry are independent of the model's original textured livery.
It can be viewed in Lap comparison, Live telemetry, and the private operator
stage (including the local SignalR source). The original GLB is not altered.
The Three.js viewer adds a studio environment, soft-box lighting,
camera framing, keyboard-accessible rotation/reset and pointer drag. It
loads only when visible, renders on demand, pauses when hidden, caps pixel
ratio at 1.35, limits oversized textures to 2048 pixels at runtime, and
respects reduced motion. These are optimizations, not a measured hardware
performance guarantee.

## Install your private supplied model

The actual GLB contains branded textures and decals; only use it privately
unless you have separately verified redistribution rights. It is intentionally
outside the web root, ignored by Git and excluded from Docker builds.
Do not add it to the public assets directory or a public deployment.

Place your original file under this exact path:

```text
backend/data/private/models/2026_redbull_rb22.glb
```

The optional static fallback is a transparent render of the same supplied
model. If you have that preview, place it alongside the GLB:

```text
backend/data/private/models/2026_redbull_rb22-preview.png
```

When WebGL fails, the viewer displays the preview if installed; otherwise
it displays an unavailable state. With neither an explicitly enabled model
nor an installed file, the old illustrated car is not displayed and the
telemetry HUD remains usable.

### Windows / local Docker

From the repository root, create the private model folder and copy the
original GLB from your authorized local files:

```powershell
New-Item -ItemType Directory -Force backend/data/private/models
Copy-Item "C:\path\to\2026_redbull_rb22.glb" backend/data/private/models/
```

Use the supplied local-only override file (the existing Docker project,
database volume and loopback binding are retained):

```powershell
docker compose -p racepulse-historical -f docker-compose.yml -f docker-compose.private-car.yml up --build -d
```

The override enables `ENABLE_PRIVATE_CAR_MODEL=true` and read-only mounts
only that model directory into the backend container. Make sure the
non-root container process can read the files, while keeping the files
protected from other users on your own host. Open http://localhost:8000/
and http://localhost:8000/live.html. Ordinary Compose without the override
does not enable the private asset, even if it is installed.

### Standalone private operator stage

Use the private stage's existing authorization and source configuration,
plus this opt-in flag exported in the shell. Example with the fictional
fixture (no upstream connection):

```powershell
cd backend
$env:ENABLE_PRIVATE_CAR_MODEL = "true"
$env:INGESTION_MODE = "authorized_live"
python -m scripts.run_ingestion_stage --fixture
```

Open http://127.0.0.1:8765/. For an actual, explicitly authorized session,
use the existing [private SignalR transport setup](local-live-signalr.md).
The viewer is still available on the separate replay or OpenF1 private
operator stage when started with the same model flag.

Retain the existing loopback-only network setup (or authenticated SSH tunnel
to that loopback address). The model endpoints require the private feature
flag, a nonproduction environment, a local Host header and an installed
file. Production rejects the flag and cannot serve private model bytes.
This is not an authentication system: never expose an enabled development
workspace or mount its private directory to a public web server.

## Visual and functional verification

The existing synthetic, historical and private data semantics remain intact.
Unit and browser checks use locally made test fixtures when the private model
is unavailable; no branded assets are committed for CI. The supplied GLB was
also rendered locally in Chromium from its exact provided bytes on desktop
and mobile, with the fallback rendered from the same asset. Actual frame rate
on the intended laptop or tablet and on a real race weekend remain to be
tested by the operator.
