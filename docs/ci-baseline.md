# Historical release CI baseline (KAN-19)

Baseline: `bb9c88b0d69ff9f87fe984f46b1101ac881510f5` (main).
The historical application revision `06b9517d8e1f1b54d44031baa7c2f224f999a436`
precedes two workflow-only commits. This does not prove which image is running
on Render; verify deployment revision and backups before any production release.

## CI diagnosis and security scanning

- [Tests run 50151463660](https://github.com/Divys0mCS/Laplytics/actions/runs/50151463660): migrations succeeded; 643 unit tests and 44 isolated PostgreSQL integration tests passed; frontend calculation tests passed.
- [Advanced CodeQL run 50151463564](https://github.com/Divys0mCS/Laplytics/actions/runs/50151463564): all three jobs performed analysis, but SARIF processing failed because default setup was enabled. The redundant scheduled workflow also failed on December 25.
- [Managed CodeQL run 51986826432](https://github.com/Divys0mCS/Laplytics/actions/runs/51986826432): December 26 default setup successfully scanned Actions, Python, and JavaScript/TypeScript at the same baseline commit.

Remove only the competing committed workflow; retain repository-managed default
CodeQL. Do not disable security scanning or suppress test failures. Confirm a
new managed analysis after merge. If switching to advanced setup in the future,
coordinate the change in repository settings and verify the replacement scanner.

## Local verification

A clean checkout of the baseline passed `git fsck --no-dangling`, 643 Python unit
tests (three dependency deprecation warnings, Python 3.12), and 13 Node frontend
tests (Node 24). The local environment has no PostgreSQL server or Docker;
PostgreSQL integration results above are from CI (Python 3.14.6, isolated DB).
No production credentials or database were used. This is not a complete security audit.

## Phase branch workflow

Each feature PR is stacked on the immediate predecessor, starting at
`fix/ci-baseline`, so each diff has only one sub-phase. Test workflows run for
PRs targeting `main`, `fix/ci-baseline`, or `phase-*`. Keep main and production
unchanged until phase acceptance; merge dependency PRs in order, retargeting
subsequent PRs to main as needed. Do not enable auto-merge for the stack.

Production release requires: review migrations against an isolated staging DB,
verify restored backup, verify historical browser/API regression, check provider
authorization for live ingestion/display/retention, and confirm the deployment
revision and rollback image. No public live provider is enabled by this change.
