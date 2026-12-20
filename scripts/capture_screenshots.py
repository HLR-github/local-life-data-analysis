"""Capture reproducible, real-browser screenshots of the Streamlit dashboard.

Install the optional tools once, start the dashboard in another terminal, then:

    python -m pip install -r requirements-dev.txt
    python -m playwright install chromium
    python scripts/capture_screenshots.py

The script only reads the running local dashboard.  Use ``--executable`` if
Chromium/Chrome is already installed elsewhere, or ``--url`` for another port.
"""
from __future__ import annotations

import argparse
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "reports" / "screenshots"


def wait_for_overview(page: Page) -> None:
    """Wait until Streamlit has rendered the real overview, not the loading skeleton."""
    page.get_by_text("核心经营指标", exact=True).wait_for(state="visible", timeout=60_000)
    page.wait_for_timeout(2_500)


def open_module(page: Page, label: str, marker: str) -> None:
    """Select one module using the visible radio label and wait for its content."""
    option = page.get_by_test_id("stRadioOption").filter(has_text=label)
    option.wait_for(state="visible", timeout=20_000)
    option.click()
    page.get_by_text(marker, exact=True).first.wait_for(state="visible", timeout=60_000)
    page.wait_for_timeout(2_500)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://localhost:8501", help="running Streamlit dashboard")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="screenshot directory")
    parser.add_argument("--executable", help="optional Chromium/Chrome executable path")
    args = parser.parse_args()

    args.output.mkdir(parents=True, exist_ok=True)
    launch_options = {"headless": True}
    if args.executable:
        launch_options["executable_path"] = str(Path(args.executable).resolve())

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(**launch_options)
        context = browser.new_context(viewport={"width": 1560, "height": 1080}, device_scale_factor=1)
        page = context.new_page()
        page.goto(args.url, wait_until="domcontentloaded", timeout=60_000)
        wait_for_overview(page)
        page.screenshot(path=str(args.output / "01_overview.png"))

        open_module(page, "用户分析", "用户增长与价值指标")
        page.screenshot(path=str(args.output / "02_users.png"))

        open_module(page, "商家分析", "商家经营规模与质量")
        page.screenshot(path=str(args.output / "03_merchants.png"))

        open_module(page, "履约分析", "履约核心指标")
        page.screenshot(path=str(args.output / "04_delivery.png"))

        open_module(page, "营销活动 & A/B 实验", "活动参与与补贴效率")
        page.screenshot(path=str(args.output / "05_marketing.png"))

        # The experiment is below the descriptive campaign section on the same page.
        page.locator(".ab-banner").evaluate(
            "(element) => element.scrollIntoView({block: 'start'})"
        )
        page.wait_for_timeout(1_200)
        page.screenshot(path=str(args.output / "06_ab_test.png"))
        browser.close()

    for name in (
        "01_overview.png",
        "02_users.png",
        "03_merchants.png",
        "04_delivery.png",
        "05_marketing.png",
        "06_ab_test.png",
    ):
        path = args.output / name
        print(f"{name}: {path.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
