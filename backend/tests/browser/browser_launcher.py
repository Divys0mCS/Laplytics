"""Launch bundled Chromium, or a locally installed Chrome/Edge/Chromium.

Only absence of the bundled executable triggers automatic fallback. Explicit
paths take precedence and fail clearly; the helper never downloads a binary.
"""
import os
from pathlib import Path
import shutil
import sys



def system_candidates(env=None, *, platform=None, which=shutil.which):
    env=os.environ if env is None else env
    platform=sys.platform if platform is None else platform
    candidates=[]
    if platform.startswith("win"):
        for key in ("PROGRAMFILES","PROGRAMFILES(X86)","LOCALAPPDATA","ProgramFiles","ProgramFiles(x86)"):
            root=env.get(key)
            if root:
                candidates.extend(Path(root)/part for part in (
                    "Google/Chrome/Application/chrome.exe","Microsoft/Edge/Application/msedge.exe",
                    "Chromium/Application/chrome.exe"))
    elif platform=="darwin":
        for root in (Path("/Applications"),Path(env.get("HOME","/nonexistent"))/"Applications"):
            candidates.extend(root/part for part in (
                "Google Chrome.app/Contents/MacOS/Google Chrome",
                "Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
                "Chromium.app/Contents/MacOS/Chromium"))
    for name in ("google-chrome-stable","google-chrome","chrome","msedge","microsoft-edge",
                 "microsoft-edge-stable","chromium","chromium-browser","chrome.exe","msedge.exe"):
        path=which(name)
        if path:
            candidates.append(Path(path))
    return list(dict.fromkeys(str(path) for path in candidates))


def usable(path):
    return Path(path).is_file() and os.access(path,os.X_OK)


async def launch_chromium(playwright, *, env=None, error_type=None):
    if error_type is None:
        from playwright.async_api import Error as error_type
    env=os.environ if env is None else env
    explicit=env.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE") or env.get("REPLAY_TEST_CHROMIUM")
    if explicit:
        if not usable(explicit):
            raise RuntimeError("Configured PLAYWRIGHT_CHROMIUM_EXECUTABLE / REPLAY_TEST_CHROMIUM is not an executable file")
        return await playwright.chromium.launch(headless=True,executable_path=explicit)
    try:
        # The default can be a headless-only bundle, even if executable_path
        # for the full browser is missing. Try Playwright's own resolution.
        return await playwright.chromium.launch(headless=True)
    except error_type as exc:
        message=str(exc).lower()
        if "executable doesn't exist" not in message and "executable does not exist" not in message:
            raise
    for path in system_candidates(env):
        if not usable(path):
            continue
        try:
            return await playwright.chromium.launch(headless=True,executable_path=path)
        except error_type:
            # E.g. an installed wrapper without the browser binary.
            continue
    raise RuntimeError("No working local Chromium/Chrome/Edge found. Install Playwright Chromium or set PLAYWRIGHT_CHROMIUM_EXECUTABLE to the real executable") from None
