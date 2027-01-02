"""Private source-to-dashboard check. No screenshots, external requests or configured DB.

Run only on authorized local batches or use --fixture for original fictional inputs.
"""
import argparse
import asyncio
import json
from pathlib import Path
import secrets
import socket
from tempfile import TemporaryDirectory

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from playwright.async_api import async_playwright, expect
from sqlalchemy import URL, create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool
from uvicorn import Config, Server

from app.api.routes.weekend_history import require_private, router as weekend_router
from app.api.routes.processed_laps import router as processed_router
from app.database.dependencies import get_db
from app.database.models.processed_lap import ProcessedLapModel
from app.database.models.weekend import HistoricalWeekendModel
from app.historical.batch_import import prepare_batch
from app.historical.batch_store import apply_batch
from browser_launcher import launch_chromium


async def verify_browser(batch):
    # Private local data is stored only in a short-lived database. Protect this
    # ephemeral loopback service with an unpredictable header; never publish it.
    with TemporaryDirectory(prefix="laplytics-private-verification-") as temporary:
        engine = create_engine(URL.create("sqlite", database=str(Path(temporary) / "history.sqlite")),
                               poolclass=NullPool, connect_args={"check_same_thread": False})
        HistoricalWeekendModel.__table__.create(engine)
        ProcessedLapModel.__table__.create(engine)
        with Session(engine) as db, db.begin():
            apply_batch(db, batch, expected_fingerprint=batch.fingerprint)

        def private_db():
            with Session(engine) as db:
                yield db

        app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
        app.dependency_overrides[get_db] = private_db
        # The real production gate is untouched. This local-only test app is
        # instantiated after the explicit private authorization check.
        app.dependency_overrides[require_private] = lambda: None
        app.include_router(weekend_router, prefix="/api/v1/weekend-history")
        app.include_router(processed_router, prefix="/api/v1/processed-traces")
        app.mount("/", StaticFiles(directory=Path(__file__).resolve().parents[2] / "app" / "web",
                                  html=True))
        token = secrets.token_urlsafe(32)

        @app.middleware("http")
        async def private_only(request: Request, call_next):
            if (request.client is None or request.client.host != "127.0.0.1"
                    or not secrets.compare_digest(request.headers.get("x-private-check", ""), token)):
                return JSONResponse({"detail": "Private test only"}, status_code=403)
            response = await call_next(request)
            response.headers["Cache-Control"] = "no-store"
            return response

        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        listener.bind(("127.0.0.1", 0))
        base = f"http://127.0.0.1:{listener.getsockname()[1]}"
        server = Server(Config(app, log_level="error", access_log=False, proxy_headers=False))
        serving = asyncio.create_task(server.serve(sockets=[listener]))
        verified = {"weekend_sessions": 0, "processed_laps": 0}
        try:
            async with asyncio.timeout(150):
                while not server.started:
                    if serving.done():
                        serving.result()
                        raise ValueError("Local private verifier stopped")
                    await asyncio.sleep(.01)
                async with async_playwright() as p:
                    browser = await launch_chromium(p)
                    try:
                        page = await browser.new_page(viewport={"width": 1440, "height": 900},
                                                      extra_http_headers={"X-Private-Check": token})
                        errors = []
                        external = []
                        page.on("pageerror", lambda e: errors.append(True))

                        async def local_only(route):
                            if route.request.url.startswith(base + "/"):
                                await route.continue_()
                            else:
                                external.append(True)
                                await route.abort()
                        await page.route("**/*", local_only)
                        if batch.weekends:
                            await page.goto(base + "/weekend.html")
                            await expect(page.locator("#coverage-results")).to_be_visible()
                            await expect(page.locator("#coverage-sessions")).to_have_text(f"{len(batch.weekends):,}")
                            await expect(page.locator("#coverage-laps")).to_have_text(
                                f"{sum(len(item.laps) for item in batch.weekends):,}")
                            expected = {(s.season, s.event, s.session): s for s in batch.weekends}
                            result = await page.request.get(base + "/api/v1/weekend-history/sessions?limit=100")
                            sessions = (await result.json())["sessions"]
                            if len(sessions) != len(expected):
                                raise ValueError("Session catalog count differs")
                            await expect(page.locator("#session")).to_be_enabled()
                            if len(sessions) > 40:
                                await page.locator("#more-sessions").click()
                                await expect(page.locator("#session option")).to_have_count(len(sessions)+1)
                            for session in sessions:
                                item = expected[(session["season"], session["event"], session["session"])]
                                await page.locator("#session").select_option(str(session["id"]))
                                await expect(page.locator("#session-title")).to_have_text(
                                    f"{item.season} {item.event} · {item.session}")
                                await expect(page.locator("#lap-count")).to_have_text(str(len(item.laps)))
                                await expect(page.locator("#timed-count")).to_have_text(str(item.summary()["timed_laps"]))
                                await expect(page.locator("#weather-count")).to_have_text(str(len(item.weather)))
                                await expect(page.locator("#session-source")).to_contain_text("No raw telemetry trace")
                                verified["weekend_sessions"] += 1
                        if batch.processed:
                            await page.goto(base + "/processed.html")
                            result = await page.request.get(base + "/api/v1/processed-traces/laps?limit=100")
                            rows = (await result.json())["laps"]
                            if len(rows) != len(batch.processed):
                                raise ValueError("Processed trace catalog count differs")
                            await expect(page.locator("#processed-primary")).to_be_enabled()
                            if len(rows) > 40:
                                await page.locator("#processed-more").click()
                                await expect(page.locator("#processed-primary option")).to_have_count(len(rows)+1)
                            for row in rows:
                                await page.locator("#processed-primary").select_option(str(row["id"]))
                                await expect(page.locator("#processed-content")).to_be_visible()
                                await expect(page.locator("#processed-rows tr").first).to_contain_text(row["driver_code"])
                                verified["processed_laps"] += 1
                        if errors or external:
                            raise ValueError("Browser error or attempted external request")
                    finally:
                        await browser.close()
        finally:
            server.should_exit = True
            try:
                await asyncio.wait_for(serving, 5)
            finally:
                listener.close()
                engine.dispose()
        return {"classification": "private_disposable_browser_acceptance", "passed": True,
                "verified": verified, "configured_database_used": False,
                "public_release_approved": False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--root", type=Path)
    parser.add_argument("--plan")
    parser.add_argument("--confirm-private-authorization", action="store_true")
    parser.add_argument("--fixture", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.fixture:
            if args.root or args.plan or args.confirm_private_authorization:
                parser.error("Fixture mode cannot include private source options")
            from tests.fixtures.history_batch_files import mixed
            from tests.fixtures.processed_lap_files import ENV
            with TemporaryDirectory() as directory:
                mixed(Path(directory))
                batch = prepare_batch(directory, "plan.json", confirm_private_authorization=True, env=ENV)
                report = asyncio.run(verify_browser(batch))
        else:
            if not args.root or not args.plan:
                parser.error("An authorized root and plan are required")
            batch = prepare_batch(args.root, args.plan,
                                  confirm_private_authorization=args.confirm_private_authorization)
            report = asyncio.run(verify_browser(batch))
        print(json.dumps(report, allow_nan=False))
        return 0
    except Exception:
        # Assertions can include private names/values. Never print the raw error.
        print(json.dumps({"classification": "private_disposable_browser_acceptance",
                          "passed": False, "reason": "private_browser_check_failed"}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
