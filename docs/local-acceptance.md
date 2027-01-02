# Local full acceptance — P22–P27

Use a checkout containing P21.4, P22, P23 and P24.1. From the repository root
in Windows PowerShell (Python 3.14 and Node.js 22 as in CI):

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -U pip
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt -r backend/requirements-live.txt playwright==1.62.0
$env:ENVIRONMENT = "test"
$env:DATABASE_URL = "postgresql+pg8000://racepulse:racepulse@127.0.0.1:55432/racepulse_guard"
$env:TEST_DATABASE_URL = "postgresql+pg8000://racepulse:racepulse@127.0.0.1:55432/racepulse_test"
$env:SECRET_KEY = "local-acceptance-only"
cd backend
..\.venv\Scripts\python.exe -m scripts.run_local_acceptance
```

The default command runs full pytest collection (destructive integration
tests skipped), Node frontend tests, and nine loopback browser exercises:
synthetic live, compressed SignalR fixture, private stage, single archive,
chunked archive, weekend history, processed traces, mixed historical batch import-to-browser, and the shared pit-wall
theme. P25–P27 historical round-trip, fictional adapter parity and multi-viewer loopback streaming checks are included in pytest. P22 OAuth, reconnect, buffer and adapter tests are included in pytest. No real credentials are
needed, and the runner strips provider environment secrets. A failed test
returns a nonzero exit status. `--no-browser` explicitly skips browser tests
and is not full browser acceptance.

## Browser installation and fallback

The shared launcher prefers Playwright's bundled Chromium, including the
headless shell. If it is missing, it tries system Chrome, Edge and Chromium in
standard Windows/macOS locations and on PATH. An explicit executable path
overrides both options; the legacy `REPLAY_TEST_CHROMIUM` remains supported.

For example, if installed at this path:
```powershell
$env:PLAYWRIGHT_CHROMIUM_EXECUTABLE = "C:\Program Files\Google\Chrome\Application\chrome.exe"
```

Or install the standard Playwright browser using:
```powershell
..\.venv\Scripts\python.exe -m playwright install chromium
```

## Opt-in PostgreSQL integration tests

**Only against a new disposable test database.** These tests truncate
application tables repeatedly. Never use an existing development, production,
or historical data database. From the backend directory, with Docker running
and the test environment defined above, create an isolated container:

```powershell
docker run --name laplytics-acceptance-db --rm -d -p 127.0.0.1:55432:5432 -e POSTGRES_USER=racepulse -e POSTGRES_PASSWORD=racepulse -e POSTGRES_DB=racepulse_test postgres:15
docker exec laplytics-acceptance-db pg_isready -U racepulse -d racepulse_test
```

Wait until the disposable server reports accepting connections. The guard
URL and test URL must remain different. Migrate only the test database,
then explicitly opt into destructive tests:

```powershell
..\.venv\Scripts\python.exe -m alembic upgrade head
$env:RUN_INTEGRATION_TESTS = "1"
$env:ALLOW_TEST_DB_RESET = "true"
..\.venv\Scripts\python.exe -m scripts.run_local_acceptance --integration
```

When finished, remove the opt-in flags and stop only the named disposable
container:

```powershell
Remove-Item Env:RUN_INTEGRATION_TESTS, Env:ALLOW_TEST_DB_RESET -ErrorAction SilentlyContinue
docker stop laplytics-acceptance-db
```

The existing integration guard validates the actual target before truncation.
The runner never starts Docker, migrates a database, or sets integration
reset opt-ins on your behalf.
