"""UI theme (invariant T1): the demo UI uses a permanent light palette with WCAG AA contrast.

Everything is read the way the browser gets it: ``/static/app.css`` and ``/static/app.js`` are
fetched from the running app. The palette lives only in the ``:root`` custom properties of
``app.css``; the rest of ``app.css`` and all of ``app.js`` refer to it and contain no hex colour.

Thresholds come from the approved plan and WCAG 2.x:

* relative luminance of ``--bg`` and ``--card`` >= 0.85, of ``--text`` <= 0.2;
* contrast against ``--card``: ``--text``, ``--buy``, ``--sell``, ``--accent`` >= 4.5,
  ``--muted`` >= 3;
* white text on ``--buy``, ``--sell`` (``.submit``) and ``--accent`` (active buttons) >= 4.5.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

PKG = Path(__file__).resolve().parents[2]
WHITE = (255, 255, 255)

# ---- helpers (pure, no dependency on the code under test) ----------------------------------------

_COMMENT = re.compile(r"/\*.*?\*/", re.S)
_ROOT = re.compile(r":root\s*\{(?P<body>[^}]*)\}", re.S)
_DECL = re.compile(r"(--[\w-]+)\s*:\s*([^;]+?)\s*(?:;|$)")
_HEX = re.compile(r"#[0-9a-fA-F]{3,8}(?![\w-])")
_NAMED = {"white": "#ffffff", "black": "#000000"}


def strip_comments(css: str) -> str:
    return _COMMENT.sub("", css)


def root_vars(css: str) -> dict[str, str]:
    """Custom properties declared in every ``:root`` block (later declarations win)."""
    out: dict[str, str] = {}
    for m in _ROOT.finditer(strip_comments(css)):
        for name, value in _DECL.findall(m.group("body")):
            out[name] = value.strip()
    return out


def outside_root(css: str) -> str:
    return _ROOT.sub("", strip_comments(css))


def hex_colors(text: str) -> list[str]:
    return _HEX.findall(text)


def parse_color(value: str, env: dict[str, str] | None = None, depth: int = 0) -> tuple[int, int, int]:
    """Parse ``#rgb``, ``#rrggbb`` (alpha ignored only if fully opaque), ``rgb()``, ``white``/``black``
    and ``var(--x)`` against ``env``."""
    v = value.strip().lower()
    if depth > 10:
        raise ValueError(f"var() cycle at {value!r}")
    m = re.fullmatch(r"var\(\s*(--[\w-]+)\s*(?:,\s*(.+))?\)", v)
    if m:
        name, fallback = m.group(1), m.group(2)
        if env and name in env:
            return parse_color(env[name], env, depth + 1)
        if fallback:
            return parse_color(fallback, env, depth + 1)
        raise KeyError(name)
    v = _NAMED.get(v, v)
    if v.startswith("#"):
        h = v[1:]
        if len(h) in (3, 4):
            h = "".join(c * 2 for c in h)
        if len(h) == 8:
            assert h[6:] == "ff", f"translucent colour {value!r} has no fixed contrast"
            h = h[:6]
        if len(h) != 6:
            raise ValueError(value)
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    m = re.fullmatch(r"rgba?\(\s*(\d+)[\s,]+(\d+)[\s,]+(\d+)\s*(?:[,/]\s*([\d.]+%?)\s*)?\)", v)
    if m:
        alpha = m.group(4)
        assert alpha in (None, "1", "1.0", "100%"), f"translucent colour {value!r} has no fixed contrast"
        return int(m.group(1)), int(m.group(2)), int(m.group(3))
    raise ValueError(f"unsupported colour {value!r}")


def luminance(rgb: tuple[int, int, int]) -> float:
    def ch(c: int) -> float:
        s = c / 255
        return s / 12.92 if s <= 0.04045 else ((s + 0.055) / 1.055) ** 2.4

    r, g, b = (ch(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: tuple[int, int, int], b: tuple[int, int, int]) -> float:
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


# ---- fixtures -------------------------------------------------------------------------------------


@pytest.fixture
async def css(client) -> str:
    r = await client.get("/static/app.css")
    assert r.status_code == 200
    return r.text


@pytest.fixture
async def js(client) -> str:
    r = await client.get("/static/app.js")
    assert r.status_code == 200
    return r.text


@pytest.fixture
def palette(css) -> dict[str, str]:
    return root_vars(css)


def color(palette: dict[str, str], name: str) -> tuple[int, int, int]:
    assert name in palette, f"{name} is not declared in :root"
    return parse_color(palette[name], palette)


# ---- T1: light palette ----------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["--bg", "--card"])
def test_page_and_card_backgrounds_are_light(palette, name):
    assert luminance(color(palette, name)) >= 0.85


def test_body_text_is_dark(palette):
    assert luminance(color(palette, "--text")) <= 0.2


def test_stylesheet_declares_a_light_color_scheme(css):
    assert re.search(r"color-scheme\s*:\s*light\s*[;}]", strip_comments(css))


@pytest.mark.parametrize(
    ("name", "minimum"),
    [("--text", 4.5), ("--buy", 4.5), ("--sell", 4.5), ("--accent", 4.5), ("--muted", 3.0)],
)
def test_foreground_colours_meet_aa_contrast_on_the_card(palette, name, minimum):
    fg, card = color(palette, name), color(palette, "--card")
    assert luminance(fg) < luminance(card), f"{name} must be darker than --card in a light theme"
    ratio = contrast(fg, card)
    assert ratio >= minimum, f"{name} on --card is {ratio:.2f}:1, needs {minimum}:1"


@pytest.mark.parametrize("name", ["--buy", "--sell", "--accent"])
def test_white_text_on_submit_and_active_buttons_meets_aa(palette, name):
    ratio = contrast(WHITE, color(palette, name))
    assert ratio >= 4.5, f"white on {name} is {ratio:.2f}:1, needs 4.5:1"


def test_former_hardcoded_colours_are_root_variables(palette):
    assert "--input-bg" in palette
    assert "--ref" in palette
    assert any(n.startswith("--badge") for n in palette), "no --badge* variable in :root"
    for name in ["--input-bg", "--ref", *[n for n in palette if n.startswith("--badge")]]:
        color(palette, name)  # every one of them must resolve to a concrete colour


def test_input_text_is_readable_on_the_input_background(palette):
    ratio = contrast(color(palette, "--text"), color(palette, "--input-bg"))
    assert ratio >= 4.5, f"--text on --input-bg is {ratio:.2f}:1"


# ---- T1: one palette, no hex outside :root ---------------------------------------------------------


def test_app_css_has_no_hex_colour_outside_root(css):
    assert hex_colors(outside_root(css)) == []


def test_app_js_has_no_hex_colour(js):
    assert hex_colors(js) == []


def test_every_css_variable_used_in_app_css_is_declared_in_root(css, palette):
    used = set(re.findall(r"var\(\s*(--[\w-]+)", outside_root(css)))
    assert used - set(palette) == set()


def test_chart_reads_its_colours_from_css_variables(js):
    assert "getComputedStyle" in js
    for name in ["--card", "--text", "--buy", "--sell", "--accent", "--ref"]:
        assert re.search(rf"[\"'`]{re.escape(name)}[\"'`]", js), f"app.js does not read {name}"


def test_every_css_variable_app_js_reads_is_declared_in_root(js, palette):
    used = set(re.findall(r"[\"'`](--[\w-]+)[\"'`]", js))
    assert used, "app.js reads no CSS variable"
    assert used - set(palette) == set()


def test_invariants_doc_lists_t1_with_its_test():
    text = (PKG / "INVARIANTS.md").read_text(encoding="utf-8")
    m = re.search(r"^##\s+UI theme\s*$(?P<body>.*?)(?=^##\s|\Z)", text, re.M | re.S)
    assert m, "INVARIANTS.md has no '## UI theme' section"
    assert "T1" in m.group("body")
    assert "tests/unit/test_theme.py" in m.group("body")


# ---- the measuring tools themselves (property-based) ----------------------------------------------

channel = st.integers(min_value=0, max_value=255)
rgb = st.tuples(channel, channel, channel)


def test_contrast_matches_known_wcag_values():
    assert contrast((0, 0, 0), WHITE) == pytest.approx(21.0)
    assert contrast((0x76, 0x76, 0x76), WHITE) == pytest.approx(4.54, abs=0.01)
    assert contrast((0x77, 0x77, 0x77), WHITE) < 4.5


@given(rgb, rgb)
def test_contrast_is_symmetric_and_between_1_and_21(a, b):
    r = contrast(a, b)
    assert r == pytest.approx(contrast(b, a))
    assert 1.0 <= r <= 21.0 + 1e-9


@given(rgb)
def test_hex_colours_parse_back_to_their_channels(c):
    assert parse_color("#%02x%02x%02x" % c) == c
    assert parse_color("#%02X%02X%02XFF" % c) == c
    assert parse_color("rgb(%d, %d, %d)" % c) == c


hex_literal = st.builds(
    lambda c, short: ("#%x%x%x" % tuple(v >> 4 for v in c)) if short else ("#%02x%02x%02x" % c), rgb, st.booleans()
)
prop = st.sampled_from(["color", "background", "border-color", "fill"])


@given(hex_literal, prop)
def test_hex_scan_flags_a_hex_colour_in_any_rule_outside_root(lit, p):
    css = f":root {{ --card: #ffffff; }}\n.x {{ {p}: {lit}; }}\n"
    assert hex_colors(outside_root(css)) == [lit]


@given(hex_literal)
def test_hex_scan_ignores_root_comments_and_id_like_selectors(lit):
    css = f":root {{ --card: {lit}; --ref: var(--card); }}\n/* was {lit} */\n#tf-bar button {{ color: var(--card); }}\n"
    assert hex_colors(outside_root(css)) == []
    assert parse_color(root_vars(css)["--ref"], root_vars(css)) == parse_color(lit)


@given(hex_literal)
def test_hex_scan_flags_a_hex_string_in_javascript(lit):
    assert hex_colors(f'chart.applyOptions({{ color: "{lit}" }});') == [lit]
