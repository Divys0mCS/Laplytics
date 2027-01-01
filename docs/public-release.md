# Historical public release

## 1. Data-use approval

Record which provider and deployment are approved for public display,
telemetry download, caching, and retention. Consult the [OpenF1 access
page](https://openf1.org/) for tier information. Production online browsing
starts disabled. Once permission is confirmed for the actual use,
set `ENABLE_PUBLIC_OPENF1=true` in the production service environment.
Keep test fixtures and privately imported records out of the public database.

## 2. Anonymous traffic

Use `ENVIRONMENT=production` and one API process per provider budget for
this release. Production HTTP requests cannot mutate records. The historical
API admits 60 requests per minute per connection peer and 240 per minute
overall, per process. It returns 429 and Retry-After when the budget is full.
Configure client address forwarding only from your trusted ingress and add
ingress limits for requests to the entire service. Multiple processes need
a shared budget before scaling online browsing.

## 3. Upstream failures

The gateway coalesces identical misses, caps concurrent fetches and applies
rolling upstream request budgets. Cached successful responses remain
available within their cache window. Confirm that the history picker shows
a retry message if the provider is throttled or unavailable and that local
lap comparison remains available. Follow the historical_request log entries
for status and response latency. Configure alerts on sustained 429, 502 and
503 responses in the hosting environment.

## 4. Analysis acceptance

With approved data access, compare two drivers at Silverstone and repeat
at another event. Compare lap and sector times with the source, then verify
the estimated-distance chart stops before unsupported intervals. Check a
lap with missing telemetry and one with unavailable sector timing. Verify
both CSVs. Use the synthetic fixtures to test with the external feed disabled.

## 5. Stage, measure and recover

Deploy the image to a private staging environment with a separate database.
Apply migrations to staging first. Confirm /health and /health/ready return
200 and the browser can load a comparison from another network. Check stale
and partial data handling and capture browser errors. Measure latency and
error rates under your anticipated traffic using a provider stub first, then
run a small authorized provider smoke test within the request budget.
Verify your ingress limits and that a burst returns bounded 429 responses.
Before rollout, record the image revision and take a database backup if
storing data. Practice restoring that backup in staging. For an application
rollback, redeploy the previous known-good image after checking migration
compatibility. Reopen access only after the staging checks pass.

## Production process startup (Phase 11)

Use the historical image or `python -m scripts.serve_historical` from `backend/`.
The launcher uses one worker, bounded HTTP concurrency, bounded WebSocket
input, and a graceful shutdown timeout. It deliberately ignores forwarded
client headers; an ingress must apply its own visitor limits. Do not expose
the private stage through that ingress. Before using the new image set
`DEBUG=false`, a separately generated random `SECRET_KEY` (32+ characters;
64 hex recommended), a PostgreSQL+pg8000 `DATABASE_URL`, and explicit
`CORS_ORIGINS`. Set `ENABLE_LIVE_FIXTURE=false` and remove integration/reset
flags. Prefer same-origin HTTPS. `PORT` (1024–65535) overrides `API_PORT`.
`python -m scripts.serve_historical --check` validates startup without a DB
connection. The default Docker command retains pre-start migrations; for
production rollouts take a backup, migrate once, then use the launcher as the
start command. No live provider or actual model is enabled by this change.

The runtime pool has four persistent slots plus two overflow slots per API
process, a three-second checkout wait, five-minute recycle, and connection
pre-ping. Runtime PostgreSQL statements have an eight-second statement limit
and a three-second lock limit; the socket timeout is ten seconds. These are
per-operation limits, not a hard end-to-end request deadline. Production
uses a verifying TLS context with the system trust store; a server with a
self-signed/untrusted certificate is rejected, not silently downgraded.
Migrations use a separate 60-second socket timeout without the API statement
limit. Tune only after testing against the actual authorized database.
Compose bounds rotated logs and backend crash retries; healthcheck failure
alone does not restart a container, and nothing guarantees 24/7 uptime.
