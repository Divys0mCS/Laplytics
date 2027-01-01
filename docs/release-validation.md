# Phase 12 — Private evidence collection and release review

This phase supplies acceptance tooling, **not real-world validation results**.
The release remains historical-only in production. Live stage and actual ML
are not enabled. All development/CI evidence is original synthetic data or
disposable local infrastructure. The external provider access, actual session,
authorized historical corpus, genuine semantic review and always-on host remain
unverified. The following commands run from `backend/` on the operator's host.

## Candidate revision

Merge the development PRs, select the exact deployed candidate revision and
check that the source/image matches it. From PowerShell:

```powershell
$rev = (git rev-parse HEAD).Trim()
New-Item -ItemType Directory -Force data/private | Out-Null
python -m scripts.review_release --release-revision $rev
```

This initially exits 3 with missing evidence. The revision is operator-declared,
not cryptographically attested to the running image. Each private evidence
envelope has a canonical SHA-256 over its report, kind, revision and timestamp.
It detects accidental changes and mismatches; it is not a signature or proof
that claimed source, clock or deployment is authentic. Keep all reports in
the ignored private directory or an approved secure location outside Git.
Never upload private reports, raw provider traffic, tokens or learned weights.

## P12.1/P12.2 — authorized provider review

Only if access and aggregate processing are authorized and the session is
actually active, follow the Phase 9 manifest and optional dependency setup.
Set the token and approval reference locally by the already documented secure
procedure. Do not share credentials in chat or command history. Verify the
clock and enough session time. Run the preflight without a revision or network:

```powershell
python -m scripts.validate_live_provider --manifest data/private/current-session.json --seconds 120 --preflight-only --confirm-private-authorization --confirm-aggregate-validation --confirm-clock-synchronized
```

Run the short 120–900-second review and a subsequent sustained 1800–21600-second
review only if actual authorized access and the declared session window allow.
Below is an example of the operator commands; no credential is embedded.
PowerShell's redirection can add a BOM or UTF-16 output in Windows PowerShell
5.1; pipe through `Set-Content -Encoding ASCII` to preserve plain ASCII JSON.

```powershell
python -m scripts.validate_live_provider --manifest data/private/current-session.json --seconds 120 --release-revision $rev --confirm-private-authorization --confirm-aggregate-validation --confirm-clock-synchronized | Set-Content -Encoding ASCII data/private/provider-sample.json
python -m scripts.validate_live_provider --manifest data/private/current-session.json --seconds 1800 --session-review --release-revision $rev --confirm-private-authorization --confirm-aggregate-validation --confirm-clock-synchronized | Set-Content -Encoding ASCII data/private/provider-session.json
```

Both reviews must use the same normalized manifest, with nonoverlapping
chronology, the sample first. Sustained review samples interior windows
every ten seconds: all scheduled observations must be present, >=90% ready
and <=3 consecutive unready. The existing strict transport, freshness,
field presence, coverage and accounting checks also apply. The window
percentage is not continuous service uptime. No dashboard is started,
no raw records saved, no actual-completion or clean-lap status inferred.
A short sample is not session-duration verification. Manually compare reported
source timing, lap/sector semantics and telemetry units against authorized
reference data, across multiple actual sessions; retain approved evidence
privately. If authorization or an active session is unavailable, stop here.
Do not reinterpret an offline fixture as an actual session.

## P12.3 — authorized historical review

The historical file must meet Phase 10's provenance, actual completion,
availability, and clean-lap evidence contract. The existing demo data does not.
After the independent authorization and dataset readiness audit:

```powershell
python -m scripts.review_historical_pace --data data/private/authorized-laps.json --confirm-private-authorization --release-revision $rev | Set-Content -Encoding ASCII data/private/historical-model.json
```

The release review checks classification, dataset and corpus digests, audit,
paired event metrics and receipt-order criteria. It does not certify real
accuracy or rights and does not persist coefficients or serve predictions.

## P12.4 — 24-hour host observation

Run outside the monitored service process, on the actual candidate host with
loopback access to the historical API. For example, one probe per 60 seconds:

```powershell
python -m scripts.monitor_service --service historical --samples 1441 --interval 60 --release-revision $rev | Set-Content -Encoding ASCII data/private/host-probes.jsonl
python -m scripts.assess_host_observation --input data/private/host-probes.jsonl --release-revision $rev | Set-Content -Encoding ASCII data/private/host-observation.json
```

Allow slightly more than 24 hours due to probe durations. This must be a
single completed, consistent-clock run with no missing samples, at least
24 hours elapsed, >=99.5% healthy **samples**, at most two consecutive
unhealthy probes and healthy beginning/end. This does not measure every
instant of uptime nor prove that the monitor ran on the intended host.
Independently validate external network reachability, TLS, reboot recovery,
deployment identity and availability beyond the probe cadence. Do not use
artificial traffic to evade a hosting provider's free-tier sleep policy.

## P12.5 — private release candidate matrix

```powershell
python -m scripts.review_release --release-revision $rev --provider-sample data/private/provider-sample.json --provider-session data/private/provider-session.json --historical-model data/private/historical-model.json --host-observation data/private/host-observation.json
```

Omit unavailable files to see explicit missing gates. Exit 0 is only a
candidate for independent review, exit 3 means blocked, exit 2 invalid input.
Digest or revision mismatch, synthetic classification, incomplete or invalid
criteria, and mixed session scope fail closed. Even passing reports do not
prove their authorship, truth or license, and never set public live, ML,
host verification or release approval to true. Independent semantic and
authorization review, deployment approval and actual race testing are
separate requirements. Never set production flags based on this report.

Offline acceptance:

```powershell
python -m scripts.review_release --self-test
```

The self-test deliberately confirms that original fictional provider and
model evidence is blocked and missing host/session reports remain missing.
It contacts no provider, reads no private files and is the only Phase 12
release-matrix exercise in CI. No automatic merge, tag, deployment or
production promotion is part of this milestone.
