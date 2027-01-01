"""Browser acceptance with fictional archive-shaped records, not provider evidence."""
import asyncio
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import socket
from tempfile import TemporaryDirectory

from playwright.async_api import async_playwright, expect
from browser_launcher import launch_chromium
from uvicorn import Config, Server

from app.live.staging.archive import ArchivedReplay, load_archive
from app.live.staging.config import replay_config
from app.live.staging.chunked_playback import prepare_chunked_replay,ChunkedReplay
from app.live.staging.server import create_stage_app
from scripts.prepare_replay_manifest import prepare


def make_source(directory):
    start = datetime(2025, 1, 1, tzinfo=timezone.utc)
    manifest = prepare([dict(session_key=42, meeting_key=7, session_name="Fictional archive browser test",
                            date_start=start.isoformat(), date_end=(start+timedelta(minutes=2)).isoformat())],
                       [dict(session_key=42, driver_number=n, full_name=f"Example driver {n}") for n in (11, 22)],
                       42)
    path = directory / "manifest.json"
    path.write_text(manifest.model_dump_json())
    config = replay_config(path, confirm_private_authorization=True,
                           env={"LAPLYTICS_REPLAY_APPROVAL_REFERENCE": "fictional test only"})
    cars, locations, positions = [], [], []
    for t in range(0, 25):
        for i, driver in enumerate((11, 22)):
            row = dict(session_key=42, meeting_key=7, driver_number=driver,
                       date=(start+timedelta(seconds=t)).isoformat())
            cars.append(dict(row, speed=200+10*i+t, throttle=90, brake=0, n_gear=6, rpm=10000))
            locations.append(dict(row, x=t*10, y=i*30+t))
            positions.append(dict(row, position=i+1))
    for name, rows in (("car", cars), ("location", locations), ("position", positions)):
        (directory / f"{name}.json").write_text(json.dumps(rows))
    if os.environ.get("REPLAY_TEST_CHUNKED")=="true":
        chunks=[]
        boundary=(start+timedelta(seconds=12)).isoformat()
        for i in range(2):
            chunk=directory/f"chunk-{i}"
            chunk.mkdir()
            (chunk/"manifest.json").write_text(manifest.model_dump_json())
            for name,rows in (("car",cars),("location",locations),("position",positions)):
                selected=[row for row in rows if (row["date"]<boundary)==(i==0)]
                (chunk/f"{name}.json").write_text(json.dumps(selected))
            chunks.append(chunk)
        plan=prepare_chunked_replay(chunks,confirm_private_authorization=True,
            env={"LAPLYTICS_REPLAY_APPROVAL_REFERENCE":"fictional test only"})
        config,source=plan.config,ChunkedReplay(plan,speed=2)
    else:
        source = ArchivedReplay(load_archive(config, car_data=directory/"car.json",
                                             location=directory/"location.json",
                                             position=directory/"position.json"), speed=2)
    return config, source


async def run(directory):
    config, source = make_source(directory)
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.bind(("127.0.0.1", 0))
    port = listener.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    app = create_stage_app(config, source.packets, port=port, interval=.2)
    server = Server(Config(app, log_level="warning", proxy_headers=False, access_log=False))
    serving = asyncio.create_task(server.serve(sockets=[listener]))
    try:
        async with asyncio.timeout(35):
            while not server.started:
                if serving.done():
                    serving.result()
                    raise RuntimeError("Replay stage exited")
                await asyncio.sleep(.01)
            async with async_playwright() as p:
                browser = await launch_chromium(p)
                page = await browser.new_page(viewport={"width": 1440, "height": 1000})
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                try:
                    await page.goto(base)
                    await expect(page.locator("#stage-title")).to_have_text("Historical telemetry replay")
                    await expect(page.locator("#source")).to_contain_text("NOT LIVE")
                    await expect(page.locator("#source")).to_contain_text("not original receipt")
                    await expect(page.locator("#drivers tr")).to_have_count(2)
                    await expect(page.locator("#freshness")).to_contain_text("archive timestamp 2025")
                    await expect(page.locator("#receipt-label")).to_have_text("Last local playback delivery")
                    await page.locator("#driver").select_option("22")
                    await page.locator("#reference").select_option("11")
                    await expect(page.locator("#delta")).to_have_text("10.0")
                    await expect(page.locator("#mean")).not_to_have_text("—")
                    await expect(page.locator("#drivers tr").first.locator("td").nth(2)).to_have_text("—")
                    await expect(page.locator("#timing-note")).to_contain_text("not established")
                    await expect(page.locator("#model")).to_have_count(0)
                    await expect(page.locator("#operational")).to_contain_text("Private viewing")
                    await page.locator("#freeze-view").click()
                    await expect(page.locator("#viewer-note")).to_contain_text("Display paused")
                    await expect(page.locator("#freeze-view")).to_have_text("Resume display")
                    frozen=await page.locator("#accepted").inner_text()
                    await page.wait_for_timeout(600)
                    assert await page.locator("#accepted").inner_text()==frozen
                    await page.locator("#freeze-view").click()
                    await expect(page.locator("#viewer-note")).to_be_hidden()
                    await expect(page.locator("#freeze-view")).to_have_text("Pause display")
                    await page.set_viewport_size({"width": 390, "height": 844})
                    await page.wait_for_function("document.documentElement.scrollWidth <= window.innerWidth")
                    await expect(page.locator("#state")).to_have_text("completed", timeout=18000)
                    await expect(page.locator("#freshness")).to_contain_text("Historical playback ended")
                    await expect(page.locator("#stop-reason")).to_have_text("Source finished")
                    assert not errors, errors
                finally:
                    await browser.close()
    finally:
        server.should_exit = True
        try:
            await asyncio.wait_for(serving, 5)
        finally:
            listener.close()


if __name__ == "__main__":
    with TemporaryDirectory() as temp:
        asyncio.run(run(Path(temp)))
    print("Private historical replay Chromium acceptance passed (fictional input only).")
