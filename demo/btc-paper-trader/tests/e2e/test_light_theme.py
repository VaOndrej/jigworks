"""Browser e2e (opt-in, BTC_E2E=1): the light theme as rendered at 1440x900.

Evidence for invariant T1, not part of the gate. Saves tests/e2e/screenshots/04-light-theme-1440.png.
Needs lightweight-charts vendored in static/vendor/ and ``uv run playwright install chromium``.
"""

import re

import pytest

from .test_trade_flow import SHOTS, server  # noqa: F401 - reuse the live-server fixture

pytestmark = pytest.mark.e2e


def _luminance(css_rgb: str) -> float:
    r, g, b = (int(x) / 255 for x in re.findall(r"\d+(?:\.\d+)?", css_rgb)[:3])
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in (r, g, b)]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def test_the_page_renders_in_the_light_theme(server):  # noqa: F811
    from playwright.sync_api import expect, sync_playwright

    SHOTS.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.goto(server)
        expect(page.get_by_test_id("feed-status")).to_contain_text("live", timeout=15_000)
        expect(page.get_by_test_id("ladder-ask-row").first).to_be_visible(timeout=15_000)
        bg = page.evaluate("getComputedStyle(document.body).backgroundColor")
        fg = page.evaluate("getComputedStyle(document.body).color")
        assert _luminance(bg) >= 0.85
        assert _luminance(fg) <= 0.2
        page.screenshot(path=str(SHOTS / "04-light-theme-1440.png"))
        browser.close()
