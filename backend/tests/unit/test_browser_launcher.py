"""Browser resolution tests use fake launch calls; no Playwright installation."""
import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests.browser import browser_launcher as launcher


class FakeError(Exception):
    pass


class FakeChromium:
    def __init__(self, outcomes):
        self.outcomes=iter(outcomes);self.calls=[]
    async def launch(self, **kwargs):
        self.calls.append(kwargs)
        result=next(self.outcomes)
        if isinstance(result,Exception):raise result
        return result


def run(chromium, env):
    return asyncio.run(launcher.launch_chromium(SimpleNamespace(chromium=chromium),env=env,error_type=FakeError))


def test_prefer_bundled_and_do_not_scan_if_present(monkeypatch):
    monkeypatch.setattr(launcher,"system_candidates",lambda _:pytest.fail("unexpected scan"))
    browser=FakeChromium(["bundled"])
    assert run(browser,{})=="bundled" and browser.calls==[{"headless":True}]


def test_missing_bundle_falls_back_to_working_system_browser(monkeypatch):
    monkeypatch.setattr(launcher,"system_candidates",lambda _:["bad-wrapper","edge"])
    monkeypatch.setattr(launcher,"usable",lambda _:True)
    browser=FakeChromium([FakeError("Executable doesn't exist at bundled"),FakeError("wrapper error"),"edge"])
    assert run(browser,{})=="edge"
    assert browser.calls[-1]=={"headless":True,"executable_path":"edge"}


def test_explicit_path_precedence_and_legacy_override(monkeypatch):
    monkeypatch.setattr(launcher,"usable",lambda path:path in ("chrome","edge"))
    browser=FakeChromium(["explicit"])
    assert run(browser,{"PLAYWRIGHT_CHROMIUM_EXECUTABLE":"chrome","REPLAY_TEST_CHROMIUM":"edge"})=="explicit"
    assert browser.calls==[{"headless":True,"executable_path":"chrome"}]
    browser=FakeChromium(["legacy"])
    assert run(browser,{"REPLAY_TEST_CHROMIUM":"edge"})=="legacy"
    with pytest.raises(RuntimeError,match="not an executable"):
        run(FakeChromium([]),{"PLAYWRIGHT_CHROMIUM_EXECUTABLE":"missing"})


def test_fail_real_launch_error_and_exhausted_fallback(monkeypatch):
    monkeypatch.setattr(launcher,"system_candidates",lambda _:[])
    with pytest.raises(FakeError,match="permission"):
        run(FakeChromium([FakeError("permission denied")]),{})
    with pytest.raises(RuntimeError,match="No working local"):
        run(FakeChromium([FakeError("Executable doesn't exist at package")]),{})


def test_windows_standard_locations_and_path_detection():
    candidates=launcher.system_candidates({"PROGRAMFILES":"C:/Program Files","LOCALAPPDATA":"C:/Users/Test/AppData/Local"},
        platform="win32",which=lambda name:"custom-edge" if name=="msedge" else None)
    assert str(Path("C:/Program Files/Microsoft/Edge/Application/msedge.exe")) in candidates
    assert str(Path("C:/Users/Test/AppData/Local/Google/Chrome/Application/chrome.exe")) in candidates
    assert "custom-edge" in candidates
