"""Run the complete local backend/Node/browser acceptance suite offline.

Run from backend with the CI test environment. Integration resets are
opt-in, validated by the existing PostgreSQL safety guard; no DB is created
or reset by default. Real provider credentials are stripped for child runs.
"""
import argparse
import os
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
BROWSER=ROOT/"tests"/"browser"


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--integration",action="store_true",help="Run destructive tests on the explicitly configured disposable PostgreSQL test database")
    parser.add_argument("--no-browser",action="store_true",help="Run pytest and Node only (not full browser acceptance)")
    args=parser.parse_args(argv)
    env=os.environ.copy()
    env.update(ENVIRONMENT="test",ENABLE_LIVE_FIXTURE="false",ENABLE_PUBLIC_OPENF1="false",
               ENABLE_PRIVATE_WEEKEND_HISTORY="false",INGESTION_MODE="replay",LIVE_INGESTION_SOURCE="fixture",
               REPLAY_TEST_CHUNKED="false")
    # Ensure only offline adapters/fixtures can be exercised by this runner.
    for key in ("OPENF1_USERNAME","OPENF1_PASSWORD","OPENF1_ACCESS_TOKEN",
                "LAPLYTICS_LIVE_APPROVAL_REFERENCE","LAPLYTICS_REPLAY_APPROVAL_REFERENCE"):
        env.pop(key,None)
    if not all(env.get(key) for key in ("DATABASE_URL","TEST_DATABASE_URL","SECRET_KEY")):
        parser.error("Set disposable DATABASE_URL, TEST_DATABASE_URL and SECRET_KEY first (see docs/local-acceptance.md)")
    if args.integration:
        if (not env.get("TEST_DATABASE_URL") or env.get("RUN_INTEGRATION_TESTS","").lower() not in ("1","true")
                or env.get("ALLOW_TEST_DB_RESET","").lower()!="true"):
            parser.error("Integration requires explicit TEST_DATABASE_URL, RUN_INTEGRATION_TESTS=1, ALLOW_TEST_DB_RESET=true")
    else:
        env.update(RUN_INTEGRATION_TESTS="false",ALLOW_TEST_DB_RESET="false")
    env["PYTHONPATH"]=str(ROOT)+os.pathsep+env.get("PYTHONPATH","")
    def run(title,command,*,extra=None):
        print(f"\n=== {title} ===",flush=True)
        subprocess.run(command,cwd=ROOT,env=env|(extra or {}),check=True)
    try:
        pytest=[sys.executable,"-m","pytest","-q"]
        no_reset={"RUN_INTEGRATION_TESTS":"false","ALLOW_TEST_DB_RESET":"false"}
        run("Backend pytest (integration disabled)",pytest,extra=no_reset)
        if args.integration:
            run("Disposable PostgreSQL integration",pytest+["-m","integration","--run-integration"])
        files=sorted((ROOT/"tests"/"frontend").glob("*.test.mjs"))
        run("Frontend Node tests",["node","--test",*(str(p) for p in files)])
        if not args.no_browser:
            # Browser scripts use SQLite/fictional in-process sources; reset
            # opt-in flags are never passed to the acceptance browsers.
            local={"RUN_INTEGRATION_TESTS":"false","ALLOW_TEST_DB_RESET":"false"}
            def browser(name,filename,*arguments,**extra):
                run(name,[sys.executable,str(BROWSER/filename),*arguments],extra=local|extra)
            browser("Public synthetic dashboard","live_dashboard_browser.py",
                    BROWSER_EVIDENCE_DIR="browser-evidence/live")
            browser("Compressed synthetic dashboard","live_dashboard_browser.py",
                    LIVE_INGESTION_SOURCE="signalr_fixture",BROWSER_EVIDENCE_DIR="browser-evidence/signalr")
            browser("Private staging dashboard","staging_dashboard_browser.py",
                    BROWSER_EVIDENCE_DIR="browser-evidence/staging")
            browser("Historical replay","staging_replay_browser.py")
            browser("Chunked replay (P21.4+)","staging_replay_browser.py",REPLAY_TEST_CHUNKED="true")
            browser("Weekend history","weekend_history_browser.py")
            browser("Processed telemetry workspace (P23)","processed_laps_browser.py")
            browser("Private historical batch (P25 fixture)","private_history_batch_browser.py","--fixture")
            browser("Pit-wall UI (P24)","pitwall_theme_browser.py")
    except (subprocess.CalledProcessError,OSError):
        return 1
    print("\nLocal acceptance passed"+(" (browser intentionally skipped)" if args.no_browser else ""),flush=True)
    return 0


if __name__=="__main__":
    raise SystemExit(main())
