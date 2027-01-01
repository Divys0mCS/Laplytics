"""Static contract and colour-contrast checks for the public theme."""
from html.parser import HTMLParser
import re

from fastapi.testclient import TestClient

from app.config.settings import settings
from app.main import app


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
            assert markup.styles[-1] == "/pitwall-theme.css"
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
