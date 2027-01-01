"""Local browser acceptance with generated files and an isolated SQLite store."""
import asyncio
import socket
import tempfile
from pathlib import Path

from playwright.async_api import async_playwright, expect
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from uvicorn import Config, Server

from app.config.settings import settings
from app.database.base import Base
from app.database.dependencies import get_db
from app.historical.processed_laps import read_processed_laps
from app.historical.processed_lap_store import save_laps
from app.main import app
from tests.fixtures.processed_lap_files import fixture,ENV


async def run():
    settings.environment="test"
    settings.enable_private_weekend_history=True
    engine=create_engine("sqlite://",poolclass=StaticPool,connect_args={"check_same_thread":False})
    Base.metadata.create_all(engine)
    with tempfile.TemporaryDirectory() as tmp:
        items=read_processed_laps(fixture(Path(tmp)),["AAA:1","BBB:2"],
            confirm_private_authorization=True,env=ENV)
        with Session(engine) as db,db.begin():
            a,b=save_laps(db,items)
    def override():
        with Session(engine) as db:
            yield db
    app.dependency_overrides[get_db]=override
    listener=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
    listener.bind(("127.0.0.1",0))
    base=f"http://127.0.0.1:{listener.getsockname()[1]}"
    server=Server(Config(app,log_level="error"))
    serving=asyncio.create_task(server.serve(sockets=[listener]))
    try:
        async with asyncio.timeout(35):
            while not server.started:
                if serving.done():
                    serving.result()
                    raise RuntimeError("Server stopped")
                await asyncio.sleep(.01)
            async with async_playwright() as p:
                browser=await p.chromium.launch(headless=True)
                try:
                    page=await browser.new_page(viewport={"width":1440,"height":900})
                    errors=[]
                    page.on("pageerror",lambda error:errors.append(str(error)))
                    await page.goto(base+"/overview.html")
                    await page.locator(".workspace-card[href='/processed.html']").click()
                    await expect(page.locator("#processed-primary")).to_be_enabled()
                    await page.locator("#processed-primary").select_option(str(a["id"]))
                    await expect(page.locator("#processed-rows tr")).to_have_count(1)
                    await page.locator("#processed-reference").select_option(str(b["id"]))
                    await expect(page.locator("#processed-rows tr")).to_have_count(2)
                    await expect(page.locator("#processed-legend")).to_contain_text("AAA L1")
                    await expect(page.locator("#processed-legend")).to_contain_text("BBB L2")
                    await page.locator("#processed-channel").select_option("brake_active")
                    await expect(page.locator("#processed-analysis-status")).to_contain_text("Brake state")
                    assert await page.locator("#processed-chart").evaluate("""c => {
                        const d=c.getContext('2d').getImageData(0,0,c.width,c.height).data;
                        return d.some((v,i)=>i%4===3&&v>0);
                    }""")
                    await page.set_viewport_size({"width":390,"height":844})
                    await page.wait_for_function("document.documentElement.scrollWidth <= window.innerWidth")
                    await page.locator("#processed-season").fill("2024")
                    await page.locator("#processed-form button").click()
                    await expect(page.locator("#processed-catalog-status")).to_contain_text("No processed laps")
                    await expect(page.locator("#processed-primary")).to_be_disabled()
                    await expect(page.locator("#processed-content")).to_be_hidden()
                    assert not errors,errors
                finally:
                    await browser.close()
    finally:
        server.should_exit=True
        try:
            await asyncio.wait_for(serving,5)
        finally:
            listener.close()
            app.dependency_overrides.pop(get_db,None)
            engine.dispose()


if __name__=="__main__":
    asyncio.run(run())
    print("Processed trace import-to-browser acceptance passed (fictional data).")
