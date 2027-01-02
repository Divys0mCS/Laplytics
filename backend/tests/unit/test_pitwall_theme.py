"""Static contract and colour-contrast checks for the public theme."""
from html.parser import HTMLParser
import asyncio
import re

from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient
from sqlalchemy.orm import Session

from app.config.settings import settings
from app.database.dependencies import get_db
from app.main import app
from tests.fixtures.pitwall_demo_db import pitwall_demo_engine


PAGES = {
    "/": "explorer.js",
    "/overview.html": "overview.mjs",
    "/weekend.html": "weekend.mjs",
    "/processed.html": "processed.mjs",
    "/live.html": "live.js",
}


class PageMarkup(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.styles = []
        self.scripts = []
        self.current = []
        self.skip_links = []
        self.main = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attr = dict(attrs)
        if tag == "link" and attr.get("rel") == "stylesheet":
            self.styles.append(attr.get("href"))
        elif tag == "script":
            self.scripts.append(attr.get("src"))
        elif tag == "a":
            if attr.get("aria-current") == "page":
                self.current.append(attr.get("href"))
            if attr.get("class") == "skip-link":
                self.skip_links.append(attr.get("href"))
        elif tag == "main":
            self.main.append(attr)


def contrast(a, b):
    def luminance(color):
        values = [int(color[index:index + 2], 16) / 255 for index in (1, 3, 5)]
        linear = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
                  for v in values]
        return sum(v * weight for v, weight in zip(linear, (0.2126, 0.7152, 0.0722)))
    high, low = sorted((luminance(a), luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def test_theme_is_locally_served_and_preserves_public_page_contracts(monkeypatch):
    monkeypatch.setattr(settings, "environment", "production")
    monkeypatch.setattr(settings, "enable_live_fixture", False)
    monkeypatch.setattr(settings, "enable_private_weekend_history", False)
    with TestClient(app) as client:
        css = client.get("/pitwall-theme.css")
        assert css.status_code == 200
        assert css.headers["content-type"].startswith("text/css")
        assert "@import" not in css.text
        assert "url(" not in css.text  # Self-contained CSS; no fonts/images fetched.
        for path, script in PAGES.items():
            page = client.get(path)
            assert page.status_code == 200
            markup = PageMarkup(page.text)
            assert markup.styles[-1] == ("/pitwall-layout.css" if path in ("/", "/live.html") else "/pitwall-theme.css")
            assert markup.styles.count("/pitwall-theme.css") == 1
            assert markup.scripts == ["/" + script]
            assert all(style.startswith("/") for style in markup.styles)
            assert markup.current == [path]
            assert markup.skip_links == ["#main-content"]
            assert len(markup.main) == 1
            assert markup.main[0]["id"] == "main-content"
            assert markup.main[0]["tabindex"] == "-1"
        assert "Synthetic replay only" in client.get("/live.html").text
        assert client.get("/api/v1/live/sessions/42/health").status_code == 404
        assert client.get("/api/v1/weekend-history/sessions").status_code == 404
        assert client.get("/api/v1/processed-traces/sessions").status_code == 404
        assert app.state.dashboard_runtime is None


def test_theme_palette_contrast():
    with TestClient(app) as client:
        css = client.get("/pitwall-theme.css").text
    palette = dict(re.findall(r"--pit-([a-z-]+):\s*(#[0-9a-fA-F]{6});", css))
    # WCAG AA ratio for normal text and the 3:1 target for control/focus boundaries.
    for foreground in ("text", "muted", "primary", "reference", "throttle", "brake", "warning"):
        for background in ("bg", "header", "panel", "raised", "input", "chart"):
            assert contrast(palette[foreground], palette[background]) >= 4.5, (foreground, background)
    assert contrast(palette["ink"], palette["primary"]) >= 4.5
    assert contrast(palette["control-line"], palette["input"]) >= 3
    assert contrast(palette["reference"], palette["panel"]) >= 3
    assert "prefers-reduced-motion: reduce" in css
    assert "forced-colors: active" in css


def test_demo_database_supports_parallel_lap_reads(monkeypatch):
    """Reproduce the browser's two-lap reload with independent connections."""
    monkeypatch.setattr(settings, "environment", "test")
    with pitwall_demo_engine() as engine:
        # Guarantee that active requests cannot share the same SQLite handle.
        with engine.connect() as first, engine.connect() as second:
            assert first.connection.driver_connection is not second.connection.driver_connection

        def override_database():
            with Session(engine) as db:
                yield db

        monkeypatch.setitem(app.dependency_overrides, get_db, override_database)

        async def check():
            async with AsyncClient(transport=ASGITransport(app=app),
                                   base_url="http://test") as client:
                listing = await client.get("/api/v1/telemetry/laps?limit=100")
                assert listing.status_code == 200
                assert all(item["team"] for item in listing.json())
                ids = [item["lap_id"] for item in listing.json()]
                assert len(ids) == 2
                for _ in range(16):
                    responses = await asyncio.gather(*[
                        client.get(f"/api/v1/telemetry/laps/{lap_id}") for lap_id in ids
                    ])
                    for lap_id, response in zip(ids, responses):
                        assert response.status_code == 200
                        data = response.json()
                        assert data["lap_id"] == lap_id
                        assert data["source"] == "Synthetic demo"
                        assert len(data["samples"]) >= 2

        asyncio.run(check())
