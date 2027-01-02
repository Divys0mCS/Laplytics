"""P24: local theme, responsive panels, sample HUD, viewer and fallback.

All five pages use the isolated local app; no external data or provider access.
The existing detailed browser suites still exercise replay and private history.
"""
import asyncio
import os
import base64
import tempfile
from pathlib import Path
import socket

from playwright.async_api import async_playwright, expect
from browser_launcher import launch_chromium
from sqlalchemy.orm import Session
from uvicorn import Config, Server

from app.config.settings import settings
from app import ui_assets
from app.database.dependencies import get_db
from app.main import app
from tests.fixtures.pitwall_demo_db import pitwall_demo_engine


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
    settings.enable_private_car_model = False
    with pitwall_demo_engine() as engine:
        await run_browser(engine)


async def run_browser(engine):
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
        async with asyncio.timeout(90):
            while not server.started:
                if serving.done():
                    serving.result()
                    raise RuntimeError("Server exited")
                await asyncio.sleep(.01)
            async with async_playwright() as playwright:
                browser = await launch_chromium(playwright)
                page = None
                errors, external, sockets, server_errors = [], [], [], []
                try:
                    page = await browser.new_page(viewport={"width": 1440, "height": 900})
                    page.on("pageerror", lambda error: errors.append(str(error)))
                    page.on("websocket", lambda ws: sockets.append(ws.url))
                    page.on("response", lambda response: server_errors.append(
                        (response.status, response.url)) if response.status >= 500 else None)

                    async def local_only(route):
                        if route.request.url.startswith(base + "/"):
                            await route.continue_()
                        else:
                            external.append(route.request.url)
                            await route.abort()

                    await page.route("**/*", local_only)
                    for path, (name, selector, status) in PAGES.items():
                        print(f"Checking pit-wall theme: {path}", flush=True)
                        await page.set_viewport_size({"width": 1440, "height": 900})
                        await page.emulate_media(reduced_motion="no-preference")
                        await page.goto(base + path)
                        logo = page.locator(".brand-emblem img")
                        await expect(logo).to_be_visible()
                        await expect(logo).to_have_js_property("naturalWidth", 1024)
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
                            # Inspect the actual primary trace, not a generated sample or the comparison.
                            async def check_primary_sample():
                                selected = await page.locator("#primary").input_value()
                                response = await page.request.get(base + "/api/v1/telemetry/laps/" + selected)
                                trace = await response.json()
                                slider = page.locator("#historical-sample")
                                await expect(slider).to_be_enabled()
                                await expect(slider).to_have_attribute("max", str(len(trace["samples"]) - 1))
                                await expect(page.locator("#historical-speed")).to_have_text(
                                    str(round(trace["samples"][0]["speed_kph"])))
                                await slider.press("End")
                                await expect(page.locator("#historical-speed")).to_have_text(
                                    str(round(trace["samples"][-1]["speed_kph"])))
                                await expect(page.locator("#historical-sample-location")).to_contain_text(
                                    f"Sample {len(trace['samples'])}/{len(trace['samples'])}")
                            await check_primary_sample()
                            await page.locator("#swap").click()
                            await expect(page.locator("#primary")).to_have_value(reference)
                            await expect(page.locator("#legend span")).to_have_count(2)
                            await check_primary_sample()
                            await expect(page.locator("[data-car-identity]")).to_contain_text("Telemetry:")
                            await expect(page.locator("[data-car-status]")).to_have_text(
                                "Private 3D reference not installed")
                            await expect(page.locator(".car-stage")).to_be_hidden()

                        else:
                            await expect(page.locator(selector)).to_contain_text(status)
                        nav = page.locator('nav a[aria-current="page"]')
                        await expect(nav).to_have_attribute("href", path)
                        shadow = await nav.evaluate("node => getComputedStyle(node).boxShadow")
                        assert "inset" in shadow and shadow != "none", shadow
                        assert await nav.evaluate("node => parseFloat(getComputedStyle(node).borderRadius)") >= 12
                        await expect(page.locator("html")).to_have_css("color", "rgb(241, 244, 247)")
                        panel = await page.locator("section").first.evaluate("""node => ({
                            background: getComputedStyle(node).backgroundColor,
                            blur: getComputedStyle(node).backdropFilter,
                            radius: parseFloat(getComputedStyle(node).borderRadius)
                        })""")
                        assert "rgba(" in panel["background"] and "blur(" in panel["blur"] and panel["radius"] >= 17, panel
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
                        assert not server_errors, server_errors
                    # Force WebGL failure with temporary unbranded fixture bytes;
                    # CI never needs or distributes the supplied model itself.
                    await page.add_init_script("""(() => {
                        const original = HTMLCanvasElement.prototype.getContext;
                        HTMLCanvasElement.prototype.getContext = function (kind, ...args) {
                            if (kind === 'webgl' || kind === 'webgl2' || kind === 'experimental-webgl') return null;
                            return original.call(this, kind, ...args);
                        };
                    })();""")
                    await page.set_viewport_size({"width": 1440, "height": 900})
                    original_dir = ui_assets.PRIVATE_MODELS
                    try:
                        with tempfile.TemporaryDirectory() as private_dir:
                            ui_assets.PRIVATE_MODELS = Path(private_dir)
                            (Path(private_dir) / ui_assets.MODEL_NAME).write_bytes(b"test-only model; no WebGL attempted")
                            (Path(private_dir) / ui_assets.POSTER_NAME).write_bytes(base64.b64decode(
                                "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jx9sAAAAASUVORK5CYII="))
                            settings.enable_private_car_model = True
                            await page.goto(base + "/")
                            await expect(page.locator("[data-car-status]")).to_contain_text("Saved model preview")
                            await expect(page.locator("[data-car-fallback]")).to_be_visible()
                            await expect(page.locator("[data-car-canvas]")).to_be_hidden()
                            await expect(page.locator(".car-rotation")).to_be_hidden()
                            await page.wait_for_function("document.querySelector('[data-car-fallback]').naturalWidth > 0")
                            await expect(page.locator("#chart")).to_be_visible()
                    finally:
                        ui_assets.PRIVATE_MODELS = original_dir
                        settings.enable_private_car_model = False
                    assert not errors, errors
                    assert not server_errors, server_errors
                    assert not external, external
                    assert not sockets, sockets
                    assert app.state.dashboard_runtime is None
                except Exception:
                    # Capture the failing state and server errors even if a
                    # locator assertion fails before the normal screenshot.
                    print(f"Browser errors: {errors}; HTTP 5xx: {server_errors}", flush=True)
                    if page is not None and not page.is_closed():
                        await page.screenshot(path=str(evidence / "theme-failure.png"), full_page=True)
                    raise
                finally:
                    await browser.close()
    finally:
        server.should_exit = True
        try:
            await asyncio.wait_for(serving, 5)
        finally:
            listener.close()
            app.dependency_overrides.pop(get_db, None)


if __name__ == "__main__":
    asyncio.run(run())
    print("Liquid-glass acceptance passed (five local workspace pages, HUD and private model fallback).")
