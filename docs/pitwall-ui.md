# P24.1 — Carbon pit-wall theme

Laplytics retains its five static FastAPI pages, their original page-specific
stylesheets, and their existing JavaScript module/element contracts. The new
`backend/app/web/pitwall-theme.css` loads last on each page. It provides an
original carbon-toned shell, HUD panel finish, warm primary/cyan comparison
accents, high-contrast controls, and system-font tabular numerals. It never
fetches fonts or images. The skip link takes keyboard users straight to the
existing main content; native focus, disabled controls and selected navigation
remain visible. Reduced-motion and forced-colour settings are respected.
Existing page grids are preserved with narrow-screen overflow adjustments.

This is a visual foundation only. No 3D model, team livery, new telemetry data,
additional analysis, API contract changes, or upstream provider access is
introduced. The live screen remains a labelled synthetic replay, and private
history remains gated.

## Run and inspect

From the repository root (with the existing local .env configured):

```powershell
docker compose -p racepulse-historical up --build -d
node --test backend/tests/frontend/*.test.mjs
```

Open http://localhost:8000/ and the Overview, Weekend history, Processed traces
and Live telemetry links. To exercise the existing fictional replay, set
`ENABLE_LIVE_FIXTURE=true` in the local .env (development only) and recreate the
backend. Do not enable external providers or expose private history publicly.

Expected: each page has the same carbon theme, identifiable active navigation,
visible keyboard focus, no whole-document horizontal scrolling on a 390px
screen, and retains its previous data states and controls. Use Tab then Enter
on "Skip to main content"; the main content becomes focused. With the system
reduced-motion preference enabled, interface transitions stop. Orange and cyan
remain the existing primary/comparison chart colours. No new assertions about
real telemetry availability are made.

## Automated acceptance

With the environment in [local acceptance](local-acceptance.md), from backend:

```powershell
python -m pytest tests/unit/test_pitwall_theme.py -q
$env:PYTHONPATH = "."
python tests/browser/pitwall_theme_browser.py
python -m scripts.run_local_acceptance
```

The unit tests verify local stylesheet and page contracts and palette contrast.
The browser acceptance checks computed styles, keyboard skip navigation,
reduced motion, 1440/390/320px layout overflow, and production-gated-style
empty states on an isolated test app. The historical view uses the bundled
labelled synthetic demo; the other detailed browser suites continue to exercise
populated private history and replay. CI captures local desktop/mobile
screenshots under `backend/browser-evidence/pitwall-theme/`. No provider is
contacted. Review those screenshots before accepting the theme.

Next, only after user approval: P24.2 panel layouts and telemetry HUD, followed
by a separate P24.3 viewer and P24.4 team selection.
