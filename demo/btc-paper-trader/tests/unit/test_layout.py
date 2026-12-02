"""Page layout: the Equity / Available / BTC status sits in the top-left corner of the top bar.

The page is read the way the browser gets it: ``GET /`` through the app, parsed with the
standard library ``html.parser`` into a small element tree (no third-party HTML library).

Spec (approved plan):

* ``header.topbar`` holds a left group ``.topbar-left`` with the ``h1`` title first and, after
  it, a one-line strip with the ``summary-equity``, ``summary-available`` and ``summary-btc``
  values (ids ``s-equity``, ``s-available``, ``s-btc`` unchanged, labels Equity / Available /
  BTC). None of them is in ``.topbar-right``.
* The three values are moved, not copied: each test id appears exactly once on the page, and
  none of them is inside ``aside.side`` (UI invariant: every ``summary-*`` test id is unique).
* Realized PnL, Unrealized PnL, Return, Fees and the Reset button stay in the Account card in
  ``aside.side``; the card no longer has Equity / Available / BTC rows.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from html.parser import HTMLParser

import pytest
from hypothesis import given
from hypothesis import strategies as st

MOVED = ["summary-equity", "summary-available", "summary-btc"]
MOVED_IDS = {"summary-equity": "s-equity", "summary-available": "s-available", "summary-btc": "s-btc"}
STAYING = ["summary-realized", "summary-unrealized", "summary-return", "summary-fees", "reset-account"]

# ---- a minimal DOM built on html.parser (pure, no dependency on the code under test) --------------

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}


@dataclass(eq=False)
class El:
    tag: str
    attrs: dict[str, str]
    parent: El | None = None
    children: list[El | str] = field(default_factory=list)

    @property
    def classes(self) -> set[str]:
        return set(self.attrs.get("class", "").split())

    def ancestors(self):
        p = self.parent
        while p is not None:
            yield p
            p = p.parent

    def elements(self):
        """All descendant elements in document order (pre-order)."""
        for c in self.children:
            if isinstance(c, El):
                yield c
                yield from c.elements()

    def text(self) -> str:
        return "".join(c if isinstance(c, str) else c.text() for c in self.children)

    def matches(self, sel: str) -> bool:
        """``tag``, ``.cls``, ``tag.cls`` (one class at most)."""
        tag, _, cls = sel.partition(".")
        return (not tag or self.tag == tag) and (not cls or cls in self.classes)

    def select(self, sel: str) -> list[El]:
        return [e for e in self.elements() if e.matches(sel)]

    def inside(self, other: El) -> bool:
        return any(a is other for a in self.ancestors())


class _TreeBuilder(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = El("#document", {})
        self.cur = self.root

    def handle_starttag(self, tag, attrs):
        el = El(tag, {k: (v or "") for k, v in attrs}, parent=self.cur)
        self.cur.children.append(el)
        if tag not in VOID:
            self.cur = el

    def handle_startendtag(self, tag, attrs):
        self.cur.children.append(El(tag, {k: (v or "") for k, v in attrs}, parent=self.cur))

    def handle_endtag(self, tag):
        node = self.cur
        while node is not self.root and node.tag != tag:
            node = node.parent
        if node is not self.root:
            self.cur = node.parent

    def handle_data(self, data):
        self.cur.children.append(data)


def parse(html: str) -> El:
    b = _TreeBuilder()
    b.feed(html)
    b.close()
    return b.root


def by_testid(root: El, tid: str) -> list[El]:
    return [e for e in root.elements() if e.attrs.get("data-testid") == tid]


def one(root: El, tid: str) -> El:
    found = by_testid(root, tid)
    assert len(found) == 1, f"data-testid={tid!r} appears {len(found)} times, expected exactly once"
    return found[0]


def position(root: El, el: El) -> int:
    for i, e in enumerate(root.elements()):
        if e is el:
            return i
    raise ValueError("element not in tree")


# ---- fixtures -------------------------------------------------------------------------------------


@pytest.fixture
async def page(client) -> El:
    r = await client.get("/")
    assert r.status_code == 200
    assert "text/html" in r.headers.get("content-type", "")
    return parse(r.text)


@pytest.fixture
def topbar(page) -> El:
    bars = page.select("header.topbar")
    assert len(bars) == 1, "expected exactly one header.topbar"
    return bars[0]


@pytest.fixture
def topbar_left(topbar) -> El | None:
    """The single ``.topbar-left`` group, or ``None``; tests assert on it so a missing group
    is a test failure, not a fixture error."""
    groups = topbar.select(".topbar-left")
    return groups[0] if len(groups) == 1 else None


def need(group: El | None) -> El:
    assert group is not None, "header.topbar has no (or more than one) .topbar-left group"
    return group


@pytest.fixture
def account_card(page) -> El:
    sides = page.select("aside.side")
    assert len(sides) == 1
    cards = [c for c in sides[0].select("section.card") if c.select("h2") and "Account" in c.select("h2")[0].text()]
    assert len(cards) == 1, "the Account card is no longer in aside.side"
    return cards[0]


# ---- gate test 1: the three values are in the top-left corner --------------------------------------


@pytest.mark.parametrize("tid", MOVED)
def test_status_value_sits_in_the_left_group_of_the_top_bar(page, topbar, topbar_left, tid):
    topbar_left = need(topbar_left)
    el = one(page, tid)
    assert el.inside(topbar), f"{tid} is not inside header.topbar"
    assert el.inside(topbar_left), f"{tid} is not inside .topbar-left"
    for right in topbar.select(".topbar-right"):
        assert not el.inside(right), f"{tid} is inside .topbar-right"


def test_title_is_the_first_thing_in_the_left_group_and_values_follow_it(page, topbar_left):
    topbar_left = need(topbar_left)
    titles = topbar_left.select("h1")
    assert len(titles) == 1, "the h1 title must be inside .topbar-left"
    h1 = titles[0]
    assert "BTC/USD" in h1.text()
    first = next(topbar_left.elements())
    assert first is h1, "the title must come first in .topbar-left"
    for tid in MOVED:
        el = one(page, tid)
        assert not el.inside(h1), f"{tid} must not be part of the title"
        assert position(page, el) > position(page, h1), f"{tid} must come after the h1"


def test_left_group_comes_before_the_right_group_in_the_top_bar(topbar, topbar_left):
    topbar_left = need(topbar_left)
    rights = topbar.select(".topbar-right")
    assert len(rights) == 1, ".topbar-right must stay in the top bar"
    assert position(topbar, topbar_left) < position(topbar, rights[0])
    assert not rights[0].inside(topbar_left)


def test_values_appear_in_the_order_equity_available_btc(page):
    pos = [position(page, one(page, tid)) for tid in MOVED]
    assert pos == sorted(pos)


@pytest.mark.parametrize("tid", MOVED)
def test_moved_value_keeps_its_element_id_for_app_js(page, tid):
    assert one(page, tid).attrs.get("id") == MOVED_IDS[tid]


def test_strip_is_labelled_equity_available_and_btc(topbar_left):
    topbar_left = need(topbar_left)
    h1 = topbar_left.select("h1")[0]
    strip_text = topbar_left.text().replace(h1.text(), "", 1)
    for label in ["Equity", "Available", "BTC"]:
        assert label in strip_text, f"label {label!r} missing from the top-left strip"
    i_eq, i_av, i_btc = (strip_text.index(lbl) for lbl in ["Equity", "Available", "BTC"])
    assert i_eq < i_av < i_btc


def test_usd_values_are_shown_with_a_dollar_sign(page, topbar_left):
    topbar_left = need(topbar_left)
    text = topbar_left.text()
    for tid in ["summary-equity", "summary-available"]:
        assert "$" + one(page, tid).text() in text, f"{tid} is not shown as a $ amount"


def test_binance_ref_last_trade_and_feed_badge_stay_on_the_right(page, topbar):
    right = topbar.select(".topbar-right")[0]
    for el in [*(e for e in page.elements() if e.attrs.get("id") in {"ref-price", "last-price"}), one(page, "feed-status")]:
        assert el.inside(right), f"{el.attrs} left .topbar-right"


# ---- gate test 2: moved, not copied (UI invariant: summary-* test ids are unique) -----------------


@pytest.mark.parametrize("tid", MOVED)
def test_moved_value_appears_exactly_once_and_not_in_the_sidebar(page, tid):
    el = one(page, tid)
    for side in page.select("aside.side"):
        assert not el.inside(side), f"{tid} is still inside aside.side"


@pytest.mark.parametrize("dom_id", sorted(MOVED_IDS.values()))
def test_moved_element_id_is_unique_on_the_page(page, dom_id):
    assert len([e for e in page.elements() if e.attrs.get("id") == dom_id]) == 1


def test_every_summary_testid_on_the_page_is_unique(page):
    tids = [e.attrs["data-testid"] for e in page.elements() if e.attrs.get("data-testid", "").startswith("summary-")]
    assert set(MOVED + STAYING[:-1]) <= set(tids)
    dupes = sorted({t for t in tids if tids.count(t) > 1})
    assert dupes == [], f"duplicate summary test ids: {dupes}"


def test_account_card_has_no_equity_available_or_btc_rows(account_card):
    labels = [dt.text().strip() for dt in account_card.select("dt")]
    for gone in ["Equity", "Available", "BTC"]:
        assert gone not in labels, f"Account card still has a {gone!r} row"


# ---- gate test 3: the rest of the Account card stays where it is ------------------------------------


@pytest.mark.parametrize("tid", STAYING)
def test_remaining_account_value_stays_in_the_account_card(page, account_card, tid):
    assert one(page, tid).inside(account_card)


def test_account_card_keeps_its_remaining_rows(account_card):
    labels = [dt.text().strip() for dt in account_card.select("dt")]
    assert labels == ["Realized PnL", "Unrealized PnL", "Return vs $100", "Fees paid"]


def test_account_card_is_still_the_last_card_in_the_sidebar(page, account_card):
    side = page.select("aside.side")[0]
    cards = [c for c in side.children if isinstance(c, El) and c.matches("section.card")]
    assert cards[-1] is account_card


# ---- behaviour that must not change: app.js updates the values by id --------------------------------


async def test_app_js_still_updates_the_moved_values_by_id(client):
    r = await client.get("/static/app.js")
    assert r.status_code == 200
    for dom_id in MOVED_IDS.values():
        assert f'"{dom_id}"' in r.text or f"'{dom_id}'" in r.text


# ---- the measuring tool itself (property-based) -------------------------------------------------

TAGS = st.sampled_from(["div", "section", "aside", "header", "span", "dl", "dd", "h1", "h2", "strong"])
TIDS = st.sampled_from(["summary-equity", "summary-btc", "summary-fees", "x"])


@st.composite
def trees(draw, depth=0):
    """A random well-formed element tree as (tag, testid|None, children)."""
    tag = draw(TAGS)
    tid = draw(st.none() | TIDS)
    kids = [] if depth >= 3 else draw(st.lists(trees(depth=depth + 1), max_size=3))
    return (tag, tid, kids)


def render(node, void_every: bool = False) -> str:
    tag, tid, kids = node
    attr = f' data-testid="{tid}"' if tid else ""
    inner = "".join(render(k, void_every) for k in kids)
    br = "<br><input>" if void_every else ""
    return f"<{tag}{attr}>{br}{inner}</{tag}>"


def count_tid(node, tid) -> int:
    t, x, kids = node
    return (x == tid) + sum(count_tid(k, tid) for k in kids)


def depth_of(node, tid, d=0):
    t, x, kids = node
    out = [d] if x == tid else []
    for k in kids:
        out += depth_of(k, tid, d + 1)
    return out


@given(trees(), TIDS, st.booleans())
def test_parser_counts_and_nests_test_ids_like_the_source(tree, tid, voids):
    root = parse(render(tree, voids))
    found = by_testid(root, tid)
    assert len(found) == count_tid(tree, tid)
    # void elements (br, input) never swallow their siblings, so depth matches the source
    assert sorted(len(list(e.ancestors())) - 1 for e in found) == sorted(depth_of(tree, tid))


@given(st.lists(TIDS, max_size=6), st.sampled_from(["aside", "header", "section"]))
def test_inside_is_true_exactly_for_elements_nested_in_the_container(outside, container):
    html = "".join(f'<span data-testid="{t}"></span>' for t in outside)
    html += f'<{container} class="box"><p><span data-testid="in"></span></p></{container}>'
    root = parse(html)
    box = root.select(f"{container}.box")[0]
    assert one(root, "in").inside(box)
    for e in root.elements():
        if e.tag == "span" and e.attrs.get("data-testid") != "in":
            assert not e.inside(box)
