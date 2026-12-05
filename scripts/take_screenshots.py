"""Capture the README screenshots of a running Fund Selector instance (desktop and mobile).

Usage::

    streamlit run app.py            # in another terminal
    pip install playwright          # not in requirements: only needed for this script
    python scripts/take_screenshots.py [--url http://localhost:8501]

Uses the locally installed Google Chrome (``channel="chrome"``), so no browser download is
needed. Images are written to ``docs/screenshots/``.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

OUT = Path(__file__).resolve().parents[1] / "docs" / "screenshots"


def wait_idle(page: Page, extra_ms: int = 1200) -> None:
    """Wait until Streamlit has finished running the script and charts are drawn."""
    page.wait_for_timeout(600)
    page.wait_for_function(
        "() => !document.querySelector('[data-testid=\"stStatusWidget\"]')", timeout=60_000
    )
    page.wait_for_timeout(extra_ms)


def go_to(page: Page, link_text: str) -> None:
    page.get_by_role("link", name=link_text).first.click()
    wait_idle(page)


def show(page: Page, heading: str) -> None:
    """Scroll so that the given section heading sits at the top of the viewport."""
    page.get_by_role("heading", name=heading).first.evaluate(
        "el => el.scrollIntoView({block: 'start'})"
    )
    page.wait_for_timeout(800)


def shot(page: Page, name: str) -> None:
    path = OUT / f"{name}.png"
    page.screenshot(path=str(path))
    print(f"  {path.relative_to(OUT.parents[1])}")


def desktop(browser, url: str) -> None:  # type: ignore[no-untyped-def]
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    page.goto(url)
    wait_idle(page)
    shot(page, "01_home")
    page.get_by_role("button", name="Carica un confronto di esempio").click()
    wait_idle(page, 2500)
    shot(page, "02_performance_tabella")
    show(page, "Performance cumulata")
    shot(page, "03_performance_grafici")
    show(page, "Robustezza rispetto al periodo")
    shot(page, "10_robustezza")
    go_to(page, "Confronto vs benchmark")
    shot(page, "04_benchmark")
    go_to(page, "Impatto dei costi")
    show(page, "Risultati")
    shot(page, "05_costi")
    go_to(page, "Scheda PDF")
    shot(page, "06_scheda_pdf")
    go_to(page, "Selezione e periodo")
    shot(page, "07_selezione")
    # S&P 500 ETFs against the official index, then the cost simulator with taxation
    page.get_by_role("combobox", name="Categoria").click()
    page.keyboard.type("USA")
    page.keyboard.press("Enter")
    wait_idle(page)
    page.get_by_text("Indice ufficiale (total return, convertito in euro)").click()
    wait_idle(page)
    go_to(page, "Confronto vs benchmark")
    show(page, "Metriche relative")
    shot(page, "11_benchmark_indice")
    go_to(page, "Impatto dei costi")
    page.get_by_text("Includi la fiscalità italiana").click()
    wait_idle(page, 2000)
    show(page, "Risultati")
    shot(page, "12_costi_fiscalita")
    page.close()


def mobile(browser, url: str) -> None:  # type: ignore[no-untyped-def]
    context = browser.new_context(
        viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True
    )
    page = context.new_page()
    page.goto(url)
    wait_idle(page)
    shot(page, "08_mobile_home")
    page.get_by_role("button", name="Carica un confronto di esempio").click()
    wait_idle(page, 2500)
    show(page, "Performance cumulata")
    shot(page, "09_mobile_performance")
    context.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--url", default="http://localhost:8501")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        print("Screenshot salvati:")
        desktop(browser, args.url)
        mobile(browser, args.url)
        browser.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
