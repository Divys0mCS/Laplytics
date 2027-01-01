# P22 — Historical analysis workspace

The historical explorer, weekend timing/weather view and processed trace
view remain distinct data products. All public workspace pages link to the
processed trace view; private endpoints retain the existing development-only
authorization gate and no-store responses.

In **Processed traces**, use an optionally season-filtered session inventory
to pick a source session. The new read-only `GET /api/v1/processed-traces/sessions`
returns paginated scope metadata and counts, not sample arrays (maximum
100 scopes per page, offsets through 10,000). A source session key may still
be entered manually. The lap selector loads bounded pages. Filter the loaded
primary lap choices by exact driver code/number or lap number (e.g. AAA L1);
reference choices remain available for other loaded laps in the exact same
source session. Load more pages when needed. The source key is not inferred
from timing-only CSV data.

Choose a channel to view its supplied trace, and use the source-relative
cursor or local playback (1x, 2x, 5x or 10x) to inspect all five channels.
Pause and reset affect only the browser cursor. The inspector never
interpolates or looks ahead: it displays the last sample at or before the
cursor if it is within the recorded time range and at most 0.25 s old.
Missing values, including entirely missing samples, stay blank; zero and
false are displayed. Sample timestamps are shown for each lap independently.
Playback automatically pauses when the tab is hidden.

There is no inferred circuit map, distance, synchronized real session time,
lap-time delta or original provider receipt data in processed arrays.
Incomplete historical sources remain incomplete. No live connection or ML
features are enabled by this page.

Regression: existing private API tests, PostgreSQL store acceptance, Node
sample/cursor tests and Chromium import-to-viewer acceptance (fictional data).

## Private replay viewer resilience

The standalone stage adds a browser-only **Pause display / Resume display**
control. It freezes a clearly labelled retained snapshot while the producer
continues; resume jumps to the latest received snapshot (no archive rewind or
source command). Terminal states always clear the freeze and show the final
source status. The viewer clears stale data on disconnect; idle snapshot
delivery triggers a local reconnect after 12 seconds. Up to three consecutive
reconnect attempts use 1/2/4 second delays. Driver changes or manual reconnect
reset the viewer state. These are browser reconnects, not extra upstream
provider connections. The read-only four-viewer limit remains enforced; tests
verify shared producer behavior and that viewer commands do not alter it.

The private stage and its historical archive viewer are not public live
services. This phase does not certify a real provider stream or wall-clock
host capacity.
