"""P24.1: actual CSS, focus, reduced motion and responsive page smoke checks.

All five pages use the isolated local app; no external data or provider access.
The existing detailed browser suites still exercise replay and private history.
"""
import asyncio
import os
from pathlib import Path
import socket

from playwright.async_api import async_playwright, expect
from browser_launcher import launch_chromium
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from uvicorn import Config, Server

from app.config.settings import settings
from app.database.base import Base
from app.database.dependencies import get_db
from app.main import app
from scripts.import_telemetry import load_traces, store_traces
from scripts.seed_historic_data import load_plan, seed


DATA = Path(__file__).resolve().parents[2] / "data" / "sample"
PAGES = {
    "/": ("historical", "#chart", None),
    "/overview.html": ("overview", "#api-status", "Responding"),
    "/weekend.html": ("weekend", "#weekend-status", "Private weekend history is unavailable"),
    "/processed.html": ("processed", "#processed-catalog-status", "Private history is unavailable"),
    "/live.html": ("live", "#live-availability", "Live replay is disabled"),
}


async def run():
    settings.environment = "test"
    settings.enable_public_openf1 = False
    settings.enable_live_fixture = False
    settings.enable_private_weekend_history = False
    engine = create_engine("sqlite://", poolclass=StaticPool,
                           connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    with Session(engine) as db, db.begin():
        seed(db, load_plan(DATA / "sample_laps.csv", 2024, 10, ["RACE"]))
        store_traces(db, load_traces(DATA / "historical_demo_traces.csv"), season=2024,
                     round_number=10, session_type="RACE", source="Synthetic demo")

    def override_database():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[get_db] = override_database
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.bind(("127.0.0.1", 0))
    base = f"http://127.0.0.1:{listener.getsockname()[1]}"
    server = Server(Config(app, log_level="error"))
    serving = asyncio.create_task(server.serve(sockets=[listener]))
    evidence = Path(os.environ.get("BROWSER_EVIDENCE_DIR", "browser-evidence/pitwall-theme"))
    evidence.mkdir(parents=True, exist_ok=True)
    try:
        async with asyncio.timeout(65):
            while not server.started:
                if serving.done():
                    serving.result()
                    raise RuntimeError("Server exited")
                await asyncio.sleep(.01)
            async with async_playwright() as playwright:
                browser = await launch_chromium(playwright)
                try:
                    errors, external, sockets = [], [], []
                    page = await browser.new_page(viewport={"width": 1440, "height": 900})
                    page.on("pageerror", lambda error: errors.append(str(error)))
                    page.on("websocket", lambda ws: sockets.append(ws.url))

                    async def local_only(route):
                        if route.request.url.startswith(base + "/"):
                            await route.continue_()
                        else:
                            external.append(route.request.url)
                            await route.abort()

                    await page.route("**/*", local_only)
                    for path, (name, selector, status) in PAGES.items():
                        await page.set_viewport_size({"width": 1440, "height": 900})
                        await page.emulate_media(reduced_motion="no-preference")
                        await page.goto(base + path)
                        if status is None:
                            await expect(page.locator(selector)).to_be_visible()
                            await expect(page.locator("#primary")).to_be_enabled()
                            primary = await page.locator("#primary").input_value()
                            options = await page.locator("#comparison option").evaluate_all(
                                "nodes => nodes.map(node => node.value)")
                            reference = next(value for value in options if value and value != primary)
                            await page.locator("#comparison").select_option(reference)
                            await expect(page.locator("#legend span")).to_have_count(2)
                            await expect(page.locator("#timing-table")).to_be_visible()
                        else:
                            await expect(page.locator(selector)).to_contain_text(status)
                        nav = page.locator('nav a[aria-current="page"]')
                        await expect(nav).to_have_attribute("href", path)
                        shadow = await nav.evaluate("node => getComputedStyle(node).boxShadow")
                        assert "rgb(255, 150, 63)" in shadow and "inset" in shadow, shadow
                        await expect(page.locator("html")).to_have_css("color", "rgb(241, 244, 247)")
                        await expect(page.locator("section").first).to_have_css("background-color", "rgb(21, 25, 31)")
                        # Reload before keyboard check to restore natural tab order.
                        await page.reload()
                        await page.keyboard.press("Tab")
                        await expect(page.locator(".skip-link")).to_be_focused()
                        await expect(page.locator(".skip-link")).to_have_css("outline-style", "solid")
                        await page.keyboard.press("Enter")
                        await expect(page.locator("#main-content")).to_be_focused()
                        await page.emulate_media(reduced_motion="reduce")
                        await expect(nav).to_have_css("transition-duration", "0s")
                        # Check ordinary view (not the focused skip target) and wait
                        # for historical data to be rendered after reload.
                        await page.locator("#main-content").evaluate("node => node.blur()")
                        if status is None:
                            await expect(page.locator(selector)).to_be_visible()
                            await expect(page.locator("#legend span")).to_have_count(2)
                        else:
                            await expect(page.locator(selector)).to_contain_text(status)
                        await page.wait_for_function("document.documentElement.scrollWidth <= innerWidth")
                        await page.screenshot(path=str(evidence / f"{name}-desktop.png"), full_page=True)
                        for width in (390, 320):
                            await page.set_viewport_size({"width": width, "height": 844})
                            await page.wait_for_function("document.documentElement.scrollWidth <= innerWidth")
                            await expect(nav).to_be_visible()
                            if width == 390:
                                await page.screenshot(path=str(evidence / f"{name}-mobile.png"), full_page=True)
                        assert not errors, errors
                    assert not external, external
                    assert not sockets, sockets
                    assert app.state.dashboard_runtime is None
                finally:
                    await browser.close()
    finally:
        server.should_exit = True
        try:
            await asyncio.wait_for(serving, 5)
        finally:
            listener.close()
            app.dependency_overrides.pop(get_db, None)
            engine.dispose()


if __name__ == "__main__":
    asyncio.run(run())
    print("P24.1 theme acceptance passed (five local workspace pages).")
