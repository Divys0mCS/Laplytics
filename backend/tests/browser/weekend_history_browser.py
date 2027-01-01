"""Real browser flow on fictional processed session data, no provider access."""
import asyncio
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
from app.historical.weekend_csv import WeekendSession
from app.historical.weekend_store import save_sessions
from app.main import app


async def run():
    settings.environment = "test"
    settings.enable_private_weekend_history = True
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread":False})
    Base.metadata.create_all(engine)
    laps = []
    for driver, number, time in (("AAA",11,90.0),("BBB",22,91.0)):
        for n in (1,2,3):
            laps.append({"driver_code":driver,"driver_number":number,"team":"Example",
                         "lap_number":n,"lap_time_seconds":time+n if n!=3 else None,
                         "sector_1_seconds":30,"sector_2_seconds":30,"sector_3_seconds":30,
                         "speed_trap_kph":280,"compound":"HARD","deleted":False,
                         "accurate":n==1,"generated":False})
    item = WeekendSession(2025,"Fictional GP","Race",laps,
        [{"session_elapsed_seconds":60,"air_temp_c":21,"track_temp_c":31,"rainfall":False},
         {"session_elapsed_seconds":120,"air_temp_c":22,"track_temp_c":32,"rainfall":True}],
        "a"*64,"b"*64)
    with Session(engine) as db,db.begin():
        save_sessions(db,[item])
    def override_db():
        with Session(engine) as db:
            yield db
    app.dependency_overrides[get_db]=override_db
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
                browser=await launch_chromium(p)
                try:
                    page=await browser.new_page(viewport={"width":1440,"height":900})
                    errors=[]
                    page.on("pageerror",lambda error:errors.append(str(error)))
                    await page.goto(base+"/overview.html")
                    await expect(page.locator("#api-status")).to_have_text("Responding")
                    await expect(page.locator("#db-status")).to_have_text("Ready")
                    await expect(page.locator("#weekend-status")).to_have_text("Imports available")
                    await expect(page.locator("#live-status")).to_have_text("Not enabled")
                    await page.set_viewport_size({"width":390,"height":844})
                    await page.wait_for_function("document.documentElement.scrollWidth <= window.innerWidth")
                    await page.set_viewport_size({"width":1440,"height":900})
                    await page.locator("nav a[href='/weekend.html']").click()
                    await expect(page.locator("#session")).to_be_enabled()
                    await page.locator("#session").select_option("1")
                    await expect(page.locator("#session-title")).to_contain_text("Fictional GP")
                    await expect(page.locator("#lap-count")).to_have_text("6")
                    await expect(page.locator("#timed-count")).to_have_text("4")
                    await expect(page.locator("#lap-rows tr")).to_have_count(6)
                    await expect(page.locator("#lap-rows")).to_contain_text("—")
                    await expect(page.locator("#rain-count")).to_have_text("1 of 2 known")
                    await page.locator("#reliable-only").check()
                    await expect(page.locator("#lap-rows tr")).to_have_count(2)
                    await page.locator("#reference").select_option("")
                    await expect(page.locator("#lap-rows tr")).to_have_count(1)
                    for selector in ("#lap-chart","#weather-chart"):
                        assert await page.locator(selector).evaluate("""c => {
                          const data=c.getContext('2d').getImageData(0,0,c.width,c.height).data;
                          return data.some((v,i)=>i%4===3 && v>0);
                        }""")
                    await expect(page.locator("#coverage-sessions")).to_have_text("1")
                    await expect(page.locator("#coverage-timed")).to_have_text("4")
                    await expect(page.locator("#coverage-missing")).to_have_text("2")
                    await page.locator("#session-filter").select_option("Practice 1")
                    await page.locator("#load-sessions").click()
                    await expect(page.locator("#coverage-sessions")).to_have_text("0")
                    await expect(page.locator("#session")).to_be_disabled()
                    await page.locator("#session-filter").select_option("Race")
                    await page.locator("#event-filter").fill("Fictional GP")
                    await page.locator("#load-sessions").click()
                    await expect(page.locator("#coverage-sessions")).to_have_text("1")
                    await expect(page.locator("#session")).to_be_enabled()
                    await page.locator("#session").select_option("1")
                    await expect(page.locator("#session-title")).to_contain_text("Fictional GP")
                    await page.set_viewport_size({"width":390,"height":844})
                    await page.wait_for_function("document.documentElement.scrollWidth <= window.innerWidth")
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
    print("Processed weekend browser acceptance passed (fictional data, desktop/mobile).")
