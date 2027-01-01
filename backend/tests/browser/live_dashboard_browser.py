"""Headless Chromium UX acceptance with a real local ASGI WebSocket.

Requires Playwright Chromium; run from backend/ with the test settings.
No external traffic, live provider or DB connections.
"""
import asyncio
import os
from pathlib import Path
import socket

from playwright.async_api import async_playwright, expect
from uvicorn import Config, Server

from app.api.routes import live_stream
from app.config.settings import settings
from app.live.dashboard_fixture import dashboard_source
from app.main import app


async def run():
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.bind(("127.0.0.1", 0))
    base = f"http://127.0.0.1:{listener.getsockname()[1]}"
    settings.environment = "test"
    settings.enable_live_fixture = True
    settings.live_fixture_origins = base
    live_stream.dashboard_source = lambda: dashboard_source(speed=3)
    server = Server(Config(app, log_level="error", ws_max_size=4096, ws_max_queue=1))
    serving = asyncio.create_task(server.serve(sockets=[listener]))
    evidence = Path(os.environ.get("BROWSER_EVIDENCE_DIR", "browser-evidence"))
    evidence.mkdir(parents=True, exist_ok=True)
    try:
        async with asyncio.timeout(65):
            while not server.started:
                if serving.done():
                    serving.result()
                    raise RuntimeError("Server exited")
                await asyncio.sleep(.01)
            async with async_playwright() as p:
                browser = await p.chromium.launch(headless=True)
                try:
                    page = await browser.new_page(viewport={"width": 1440, "height": 1000})
                    errors = []
                    page.on("pageerror", lambda error: errors.append(str(error)))
                    await page.goto(base+"/live.html")
                    await expect(page.locator("#connect-stream")).to_be_enabled()
                    await expect(page.locator("#live-source")).to_contain_text("Synthetic replay only")
                    await expect(page.locator('nav a[href="/"]')).to_be_visible()
                    await page.locator("#connect-stream").click()
                    await expect(page.locator("#connection-state")).to_have_text("Connected")
                    await expect(page.locator("#driver-rows button")).to_have_count(4)
                    await expect(page.locator("#map-legend span")).to_have_count(4)
                    await page.locator("#driver-rows button").filter(has_text="BET").click()
                    await expect(page.locator("#selected-driver")).to_have_value("22")
                    await page.locator("#reference-driver").select_option("11")
                    await page.locator("#chart-window").select_option("30")
                    await expect(page.locator("#metric-speed")).not_to_have_text("—")
                    await expect(page.locator("#mean-speed")).not_to_have_text("—")
                    await page.locator("#disconnect-stream").click()
                    await expect(page.locator("#connection-state")).to_have_text("Disconnected")
                    await page.locator("#connect-stream").click()
                    await expect(page.locator("#connection-state")).to_have_text("Connected")
                    await expect(page.locator("#forecast-status")).to_contain_text("Synthetic estimate", timeout=15000)
                    await expect(page.locator("#forecast-baseline")).to_have_text("0:20.000")
                    await expect(page.locator("#forecast-range")).not_to_have_text("—")
                    await page.screenshot(path=str(evidence/"live-forecast.png"),full_page=True)
                    await expect(page.locator("#connection-state")).to_have_text("Replay complete", timeout=25000)
                    await expect(page.locator("#forecast-status")).to_contain_text("Replay complete")
                    await expect(page.locator("#forecast-value")).to_have_text("—")
                    await expect(page.locator("#session-status")).to_have_text("Completed")
                    await expect(page.locator("#sector-one")).not_to_have_text("—")
                    await expect(page.locator("#best-delta")).to_have_text("+2.000")
                    await expect(page.locator("#stream-sequence")).to_have_text("1308")
                    assert await page.locator("#map-legend span").count()==4
                    for selector in ["#circuit-map", "#live-traces"]:
                        assert await page.locator(selector).evaluate("""c => {
                          const data=c.getContext('2d').getImageData(0,0,c.width,c.height).data;
                          return data.some((v,i)=>i%4===3 && v>0);
                        }""")
                    await page.screenshot(path=str(evidence/"live-desktop.png"),full_page=True)
                    await page.set_viewport_size({"width":390,"height":844})
                    await page.wait_for_function("document.documentElement.scrollWidth <= window.innerWidth")
                    await page.screenshot(path=str(evidence/"live-mobile.png"),full_page=True)
                    assert not errors, errors
                    # Late join must show completed snapshot, not start a new stream.
                    await page.reload()
                    await expect(page.locator("#connect-stream")).to_be_enabled()
                    await page.locator("#connect-stream").click()
                    await expect(page.locator("#connection-state")).to_have_text("Replay complete")
                    await expect(page.locator("#stream-sequence")).to_have_text("1308")
                    # Production switch: public page remains visible but never starts a feed.
                    settings.environment="production"
                    await page.reload()
                    await expect(page.locator("#live-availability")).to_contain_text("disabled")
                    await expect(page.locator("#connect-stream")).to_be_disabled()
                    await expect(page.locator("#forecast-status")).to_contain_text("disabled")
                    await expect(page.locator("#forecast-value")).to_have_text("—")
                    assert not errors, errors
                except Exception:
                    # Preserve actionable browser diagnostics, including JS errors.
                    print("Browser page errors:", errors)
                    if not page.is_closed():
                        await page.screenshot(path=str(evidence/"live-failure.png"),full_page=True)
                    raise
                finally:
                    await browser.close()
    finally:
        server.should_exit=True
        try:
            await asyncio.wait_for(serving, 5)
        finally:
            listener.close()
    print("Live dashboard Chromium acceptance passed (desktop + mobile, resume, completion, production gate).")


if __name__=="__main__":
    asyncio.run(run())
