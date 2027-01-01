"""The birth form keeps what was typed, and a question typed there is answered right after
the reading. Customer feedback: going back lost the details, and the answer should come
straight after the details.

    python -m tests.e2e.test_birth_form
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from playwright.sync_api import sync_playwright  # noqa: E402

from tests.e2e.harness import BIRTH, Checker, Page, server  # noqa: E402
from tests.e2e.test_ask_first import no_llm, phone  # noqa: E402

check = Checker()
Q = "When will I get married?"


def kept_after_navigation(browser, base: str) -> None:
    print("\n[a. details kept when the visitor leaves and comes back]")
    ctx = phone(browser)
    pg = Page(ctx.new_page(), base)
    pg.open_home()
    pg.page.click("#home-cta")
    pg.page.wait_for_selector("#stage-birth.active", timeout=10000)
    pg.page.fill("#f-date", BIRTH["date"])
    pg.page.fill("#f-time", BIRTH["time"])
    pg.page.fill("#f-name", "Asha")
    pg.page.fill("#f-question", Q)
    pg.page.fill("#f-place", "Delhi")
    pg.page.wait_for_selector("#place-results li", timeout=15000)
    pg.page.click("#place-results li >> nth=0")

    pg.page.goto(base + "/pricing", wait_until="domcontentloaded")
    pg.page.go_back(wait_until="domcontentloaded")
    pg.page.wait_for_function("typeof showStage === 'function'")
    pg.page.click("#home-cta")
    pg.page.wait_for_selector("#stage-birth.active", timeout=10000)
    check("the date is still there", pg.page.input_value("#f-date") == BIRTH["date"],
          pg.page.input_value("#f-date"))
    check("the name is still there", pg.page.input_value("#f-name") == "Asha")
    check("the question is still there", pg.page.input_value("#f-question") == Q)
    check("the place is still chosen", pg.page.is_visible("#place-chosen"))
    check("no console errors", not pg.console_errors, "; ".join(pg.console_errors[:2]))
    ctx.close()


def asked_after_cast(browser, base: str) -> None:
    print("\n[b. a question typed on the birth form is answered right after the reading]")
    ctx = phone(browser)
    pg = Page(ctx.new_page(), base)
    pg.open_home()
    pg.page.wait_for_function("typeof acct !== 'undefined' && acct.freeKnown")
    no_llm(pg)
    pg.page.click("#home-cta")
    pg.page.wait_for_selector("#stage-birth.active", timeout=10000)
    pg.page.fill("#f-date", BIRTH["date"])
    pg.page.fill("#f-time", BIRTH["time"])
    pg.page.fill("#f-place", "Delhi")
    pg.page.wait_for_selector("#place-results li", timeout=15000)
    pg.page.click("#place-results li >> nth=0")
    pg.page.fill("#f-question", Q)
    pg.page.click("#cast")
    pg.page.wait_for_selector("#stage-chat.active", timeout=30000)
    pg.page.wait_for_function(
        """(q) => [...document.querySelectorAll('#thread .msg.user')].some(m => m.innerText.trim() === q)""",
        arg=Q, timeout=30000)
    check("the question is asked by itself after the reading", True)
    draft = pg.page.evaluate("sessionStorage.getItem('astro.birthDraft')")
    check("the saved form is cleared once the chart is cast", draft is None, str(draft)[:80])
    ctx.close()


def reading_size(browser, base: str) -> None:
    print("\n[c. text size: bigger by default]")
    ctx = phone(browser)
    pg = Page(ctx.new_page(), base)
    pg.open_home()
    pg.page.wait_for_function("typeof showStage === 'function'")
    scale = pg.page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--read-scale').trim()")
    check("the answer text starts at 1.15", scale == "1.15", scale)
    ctx.close()


def main() -> int:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            with server() as base:
                kept_after_navigation(browser, base)
                asked_after_cast(browser, base)
                reading_size(browser, base)
        finally:
            browser.close()
    return check.finish("birth form")


if __name__ == "__main__":
    raise SystemExit(main())
