"""Optional, isolated end-to-end frontend validation using Playwright."""

import argparse
import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen

from playwright.sync_api import expect, sync_playwright


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server-python", default=sys.executable)
    parser.add_argument(
        "--chromium-path", help="Optional installed Chromium executable"
    )
    parser.add_argument(
        "--screenshots", type=Path, help="Optional screenshot output folder"
    )
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    if args.screenshots:
        args.screenshots.mkdir(parents=True, exist_ok=True)

    def screenshot(page, filename):
        if args.screenshots:
            page.screenshot(path=str(args.screenshots / filename), full_page=True)

    with tempfile.TemporaryDirectory() as d:
        key = secrets.token_hex(32)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        env = {
            **os.environ,
            "MEDGUARD_MODE": "demo",
            "MEDGUARD_API_KEY": key,
            "MEDGUARD_DB_PATH": str(Path(d) / "browser.sqlite3"),
            "NEO4J_URI": "",
            "MEDGUARD_WORKER_ENABLED": "true",
        }
        base = f"http://127.0.0.1:{port}"
        with open(Path(d) / "server.log", "w+") as log:
            proc = subprocess.Popen(
                [
                    args.server_python,
                    "-m",
                    "uvicorn",
                    "app.main:app",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(port),
                ],
                cwd=root,
                env=env,
                stdout=log,
                stderr=log,
            )
            try:
                for _ in range(80):
                    try:
                        with urlopen(base + "/ready", timeout=1) as response:
                            if response.status == 200:
                                break
                    except Exception:
                        time.sleep(0.2)
                else:
                    raise RuntimeError("API did not start")
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(executable_path=args.chromium_path)
                    page = browser.new_page(
                        viewport={"width": 1440, "height": 1000}, accept_downloads=True
                    )
                    faults = []
                    page.on("pageerror", lambda e: faults.append(str(e)))
                    page.goto(base + "/workspace")
                    expect(page.locator("#health-label")).to_have_text("API online")
                    screenshot(page, "frontend-connect.png")
                    page.locator("#key").fill("invalid-key")
                    page.get_by_role("button", name="Connect", exact=True).click()
                    expect(page.locator("#feedback")).to_contain_text(
                        "Invalid workspace API key"
                    )
                    page.locator("#key").fill(key)
                    page.get_by_role("button", name="Connect", exact=True).click()
                    expect(page.locator("#mode")).to_have_text("Synthetic demo")
                    page.locator('a[data-view="new"]').click()
                    page.locator("#demo").click()
                    page.locator("#consent").check()
                    page.locator("#submit").click()
                    page.get_by_role(
                        "button", name="Evidence library", exact=True
                    ).wait_for(timeout=15000)
                    page.get_by_role(
                        "button", name="Evidence library", exact=True
                    ).click()
                    page.locator("[aria-label='Search evidence metadata']").fill(
                        "synthetic"
                    )
                    page.get_by_role("button", name="Rank results").click()
                    page.wait_for_selector(".reference-title")
                    page.locator(".reference select").first.select_option("include")
                    expect(page.locator("#feedback")).to_have_text(
                        "Reference selection saved."
                    )
                    page.get_by_role("button", name="Reset", exact=True).click()
                    page.locator("[aria-label='Filter by review']").select_option(
                        "include"
                    )
                    assert page.locator(".reference").count() == 1
                    screenshot(page, "frontend-evidence.png")
                    page.get_by_role(
                        "button", name="Knowledge graph", exact=True
                    ).click()
                    page.get_by_role("button", name="Load graph").click()
                    page.wait_for_selector(".graph-canvas")
                    selector = page.locator("[aria-label='Focus graph node']")
                    selector.select_option(index=1)
                    selector.select_option("")
                    screenshot(page, "frontend-graph.png")
                    with page.expect_download() as download:
                        page.get_by_role("button", name="Export JSON").click()
                    with open(download.value.path()) as f:
                        exported = json.load(f)
                    assert exported["status"] == "completed"
                    assert any(
                        x["decision"] == "include" for x in exported["reviews"].values()
                    )
                    with page.expect_download() as download:
                        page.get_by_role("button", name="Export CSV").click()
                    assert "metadata_sha256" in Path(download.value.path()).read_text()
                    page.get_by_role("button", name="Audit trail", exact=True).click()
                    assert (
                        page.locator(".session-tab-panel")
                        .inner_text()
                        .find("completed")
                        >= 0
                    )
                    page.locator('a[data-view="history"]').click()
                    page.locator("#status-filter").select_option("completed")
                    assert page.locator("#history .history-item").count() == 1
                    page.locator("#history-search").fill("nonmatching")
                    assert page.locator("#history .history-item").count() == 0
                    page.locator("#history-search").fill("")
                    page.locator('a[data-view="overview"]').click()
                    expect(page.locator("#breadcrumb")).to_have_text("Overview")
                    screenshot(page, "frontend-dashboard.png")
                    page.set_viewport_size({"width": 390, "height": 844})
                    screenshot(page, "frontend-mobile.png")
                    assert page.evaluate(
                        "document.documentElement.scrollWidth <= window.innerWidth"
                    )
                    page.locator('a[data-view="settings"]').click()
                    page.get_by_role("button", name="Check API").click()
                    expect(page.locator("#settings-ready")).to_have_text("Ready")
                    page.locator("#disconnect").click()
                    expect(page.locator("#mode")).to_have_text("Not connected")
                    assert not faults, faults
                    browser.close()
                print(
                    "PASS: browser authentication, navigation, job, evidence search, "
                    "review, filters, graph, JSON/CSV downloads, history, "
                    "mobile and disconnect."
                )
            finally:
                # Windows venv launchers may own a separate Uvicorn child.
                if os.name == "nt" and proc.poll() is None:
                    subprocess.run(
                        ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                        check=True,
                        timeout=10,
                    )
                else:
                    proc.terminate()
                proc.wait(timeout=10)


if __name__ == "__main__":
    main()
