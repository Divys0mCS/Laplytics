"""Real local Chromium acceptance of the original synthetic private stage."""
import asyncio
import os
from pathlib import Path
import socket

from playwright.async_api import async_playwright,expect
from browser_launcher import launch_chromium
from uvicorn import Config,Server

from app.live.access import SourceMode
from app.live.dashboard_fixture import dashboard_source
from app.live.staging.config import StageConfig
from app.live.staging.demo import demo_packets
from app.live.staging.server import create_stage_app


async def run():
    listener=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
    listener.bind(("127.0.0.1",0))
    port=listener.getsockname()[1]
    base=f"http://127.0.0.1:{port}"
    source=dashboard_source(speed=2)
    config=StageConfig(source.manifest,SourceMode.FIXTURE)
    app=create_stage_app(config,lambda:demo_packets(source),port=port,interval=.25)
    server=Server(Config(app,log_level="warning",proxy_headers=False,access_log=False,ws_max_size=1024,ws_max_queue=1))
    serving=asyncio.create_task(server.serve(sockets=[listener]))
    evidence=Path(os.environ.get("BROWSER_EVIDENCE_DIR","browser-evidence"))
    evidence.mkdir(parents=True,exist_ok=True)
    try:
        async with asyncio.timeout(65):
            while not server.started:
                if serving.done():
                    serving.result()
                    raise RuntimeError("Stage server exited")
                await asyncio.sleep(.01)
            async with async_playwright() as p:
                browser=await launch_chromium(p)
                page=await browser.new_page(viewport={"width":1440,"height":1000})
                errors=[]
                page.on("pageerror",lambda error:errors.append(str(error)))
                try:
                    await page.goto(base)
                    await expect(page.locator("#source")).to_contain_text("Synthetic replay")
                    await expect(page.locator("#connection-state")).to_contain_text("Connected")
                    await expect(page.locator("#drivers tr")).to_have_count(4)
                    await page.locator("#driver").select_option("22")
                    await page.locator("#reference").select_option("11")
                    await expect(page.locator("#speed")).not_to_have_text("—")
                    await expect(page.locator("#mean")).not_to_have_text("—")
                    await expect(page.locator("#model")).to_have_count(0)
                    await expect(page.locator("#operational")).to_contain_text("Private viewing")
                    await expect(page.locator("#drivers")).to_contain_text("20.000",timeout=18000)
                    for selector in ("#traces","#positions"):
                        assert await page.locator(selector).evaluate("""c => {
                          const data=c.getContext('2d').getImageData(0,0,c.width,c.height).data;
                          return data.some((v,i)=>i%4===3&&v>0);
                        }""")
                    await page.screenshot(path=str(evidence/"stage-desktop.png"),full_page=True)
                    await page.set_viewport_size({"width":390,"height":844})
                    await page.wait_for_function("document.documentElement.scrollWidth <= window.innerWidth")
                    await page.screenshot(path=str(evidence/"stage-mobile.png"),full_page=True)
                    await expect(page.locator("#state")).to_have_text("completed",timeout=20000)
                    await expect(page.locator("#stop-reason")).to_have_text("Source finished")
                    await expect(page.locator("#received")).not_to_have_text("—")
                    await expect(page.locator("#elapsed")).not_to_have_text("—")
                    assert not errors,errors
                except Exception:
                    print("Stage browser page errors:",errors)
                    await page.screenshot(path=str(evidence/"stage-failure.png"),full_page=True)
                    raise
                finally:
                    await browser.close()
    finally:
        server.should_exit=True
        try:
            await asyncio.wait_for(serving,5)
        finally:
            listener.close()
    print("Private staging Chromium acceptance passed (desktop/mobile, reports, comparison, stream health).")


if __name__=="__main__":
    asyncio.run(run())
