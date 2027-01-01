# Phase 9 — Authorized live-source validation workflow

The code and synthetic checks are implemented. **Genuine live-source validation
remains pending**: no real provider connection, token, authorized live metadata,
packet recording or completed race-window verification was available during
development. The operator must not interpret synthetic success or a configuration
check as authenticated live coverage. The public app, real ML gate and data
retention policy are unchanged.

## Offline verification (no provider or host Python required with Compose)

After rebuilding the local Compose image:

```powershell
docker compose -p racepulse-historical exec backend python -m scripts.validate_live_provider --self-test
```

Or from `backend/` in the local Python environment:

```powershell
python -m scripts.validate_live_provider --self-test
```

The command generates 75 source-clock seconds with four fictional drivers
and two deliberate gaps. It prints aggregate JSON with
`classification: synthetic_self_test`, `assessment: synthetic_only` and
`provider_connection_verified: false`. CI checks these classifications and
saves only the synthetic aggregate artifact `provider-validation-self-test`.
It cannot fetch data or certify access. The separate fake MQTT pipeline test
checks subscription-to-normalization accounting and confirms that a short
fabricated sample remains insufficient.

## Authorized operator preparation (no live data yet)

Verify your permission to use the official OpenF1 live source privately, to
process the required fields and to retain the local session metadata. Confirm
that aggregate validation output is allowed. Check your provider's terms;
a token or subscription by itself is not permission to retain, train on or
redistribute data. This workflow neither obtains nor bypasses credentials.
Do not use a protected or unauthorized feed. If authorized access is unavailable,
stop here; continue using the synthetic dashboard and historical workflow.

On your own machine, with the Phase 7 host Python environment:

```powershell
cd C:\Users\hp\Laplytics\backend
.\.venv\Scripts\python.exe -m pip install -r requirements-live.txt
```

Use your authorized local metadata snapshots (JSON arrays of session objects
and driver objects in the shape expected by `app.live.discovery.discover_session`).
Keep both snapshots outside Git or under ignored `backend/data/private/`.
Prepare the manifest for a specific, actually active session; replace
`$sessionKey` with the real authorized provider session ID. Do not guess an ID.

```powershell
$sessionKey = Read-Host "Authorized current session ID"
.\.venv\Scripts\python.exe -m scripts.prepare_live_manifest --sessions data/private/sessions.json --drivers data/private/drivers.json --session-key $sessionKey --output data/private/current-session.json --confirm-local-metadata-retention
```

The helper reads bounded files, checks the exact active window, creates a
minimal manifest in an ignored path (or a path outside the repo), and refuses to
overwrite any existing file. The command outputs no driver identities. On
Windows use an appropriately private directory and file ACLs. On POSIX the
new file is created with mode 0600. Do not commit metadata, manifests or tokens.

Ensure the operator host clock is synchronized. Set the current authorized
access token in the local process environment without putting it in the command
history or transmitting it to chat, and a nonsecret approval reference:

```powershell
$env:OPENF1_ACCESS_TOKEN = [System.Net.NetworkCredential]::new("", (Read-Host "Authorized access token" -AsSecureString)).Password
$env:LAPLYTICS_LIVE_APPROVAL_REFERENCE = Read-Host "Private approval reference"
```

Run configuration-only preflight before attempting any network connection:

```powershell
.\.venv\Scripts\python.exe -m scripts.validate_live_provider --manifest data/private/current-session.json --seconds 120 --confirm-private-authorization --confirm-aggregate-validation --confirm-clock-synchronized --preflight-only
```

This checks the explicit authorization declaration, current session, time budget,
token presence, and optional client installation. It does NOT check that a
token is valid, connect to a provider or confirm a license. Read the result
locally. Run a sample only during an approved active session with sufficient
remaining time and after verifying all confirmations truthfully:

```powershell
.\.venv\Scripts\python.exe -m scripts.validate_live_provider --manifest data/private/current-session.json --seconds 120 --confirm-private-authorization --confirm-aggregate-validation --confirm-clock-synchronized
```

The script uses the existing TLS-verified official MQTT adapter, 120–900 seconds
of wall time and at most two retries. It runs without a public web server,
database, packet recording or model. It prints aggregate JSON only; no raw
payloads, token, approval reference, driver identity list or provider session
IDs. Do not upload any real output unless explicitly permitted to do so.
Afterward clear the local environment:

```powershell
Remove-Item Env:OPENF1_ACCESS_TOKEN -ErrorAction SilentlyContinue
Remove-Item Env:LAPLYTICS_LIVE_APPROVAL_REFERENCE -ErrorAction SilentlyContinue
```

## Interpreting the candidate sample

A report is either `needs_review` (exit 1) or `reviewable_private_sample`
(exit 0). No automatic success promotion occurs: even reviewable results keep
`provider_connection_verified`, `production_live_enabled` and
`real_ml_enabled` false pending human verification. Configuration failure exits
2 without echoing private values. The sample-review thresholds below are
conservative project acceptance criteria, not official provider guarantees:

- At least one confirmed MQTT connection and corresponding successful
  subscription acknowledgement; no rejection, overflow, transport timeout,
  disconnect or observed gap during the sample.
- Exact callback/queue accounting (including retained-message rejection and
  pending queue items discarded on shutdown), and normalized packet accounting.
  Queue high-water is sampled; no complete upstream sequence or loss guarantee.
- The requested observation window elapsed, with at least 20 accepted reports
  in each car and location stream, and fresh measurements for at least 80% of
  declared drivers in both streams. A partial field/driver feed is not silently
  called complete.
- At least 90% of accepted car and location reports have a nonnegative
  source-to-receipt age of 0–10 seconds; future timestamps require clock/source
  review. The p95 uses a bounded ring of up to 1,024 signed accepted sample ages
  per timed topic. This includes upstream delay and clock error, not just
  transport latency.
- Invalid/conflicting reports at most 1% of received reports. At least 90%
  presence among accepted car observations for each speed, throttle, brake,
  gear and RPM. Zero/false readings count as present.
- At least one position report and one directly reported lap duration.
  A missing lap duration or sparse position updates can be legitimate, especially
  with shorter or noncompetitive sessions; mark the sample inconclusive and
  rerun in an appropriate window. Never synthesize values.
- Lap `date_start` is approximate and excluded from source-age measurements.
  It does not establish actual completion or clean-lap eligibility.

Manually review source access permission, session scope, semantic field units,
current versus delayed data, provider coverage, gaps and any invalid messages.
For source schema surprises, use only permitted local observations to refine the
adapter; never publish raw packets or secrets. Independently compare genuine
timing/telemetry with authorized reference evidence and repeat for longer
sessions on the intended host. Do not call a short sample production-ready.
Real-data ML and public distribution remain separate gates.
