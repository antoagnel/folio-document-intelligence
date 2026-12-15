"""Run with python -m frontend.smoke after building the Next.js app."""

import os
import socket
import subprocess
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.request import urlopen

import uvicorn
from playwright.sync_api import sync_playwright, expect

from backend.config import Settings
from backend.main import create_app

ROOT = Path(__file__).resolve().parents[1]


@contextmanager
def _servers(folder: Path):
    settings = Settings(storage_dir=folder, database_url=None, llm_provider="mock",
                        embedding_model=os.environ.get("SMOKE_MODEL", "BAAI/bge-m3"))
    with socket.socket() as backend, socket.socket() as ui:
        backend.bind(("127.0.0.1", 0))
        ui.bind(("127.0.0.1", 0))
        port = str(ui.getsockname()[1])
        ui.close()
        url = "http://127.0.0.1:" + port
        config = uvicorn.Config(create_app(settings), log_level="warning")
        server = uvicorn.Server(config)
        thread = threading.Thread(target=server.run, kwargs={"sockets": [backend]}, daemon=True)
        thread.start()
        env = dict(os.environ, NEXT_TELEMETRY_DISABLED="1",
                   API_URL=f"http://127.0.0.1:{backend.getsockname()[1]}")
        process = subprocess.Popen(
            ["node", "node_modules/next/dist/bin/next", "start", "-H", "127.0.0.1", "-p", port],
            cwd=ROOT / "frontend", env=env)
        try:
            for _ in range(60):
                try:
                    with urlopen(url + "/api/documents", timeout=2) as response:
                        if response.status == 200:
                            break
                except OSError:
                    time.sleep(0.25)
            else:
                raise RuntimeError("Dashboard did not start")
            yield url
        finally:
            process.terminate()
            process.wait(timeout=10)
            server.should_exit = True
            thread.join(timeout=10)


def main() -> None:
    """Test the actual API, model and dashboard in isolated storage."""
    with tempfile.TemporaryDirectory() as tmp, _servers(Path(tmp)) as url, sync_playwright() as pw:
        browser = pw.chromium.launch(channel=os.environ.get("CHROME_CHANNEL", "chrome"))
        page = browser.new_page(viewport={"width": 1440, "height": 960})
        page.set_default_timeout(15000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("response", lambda response: errors.append((response.status, response.url))
                if response.status >= 400 else None)
        page.on("console", lambda msg: errors.append(msg.text[:250]) if msg.type == "error" else None)

        def click(name):
            page.get_by_role("button", name=name, exact=True).click()

        def visit(name):
            page.get_by_role("link", name=name).first.click()
            expect(page.get_by_role("heading", name=name, exact=True)).to_be_visible()

        def screenshot(name):
            if os.environ.get("SMOKE_SCREENSHOTS"):
                page.screenshot(path=str(ROOT / "storage" / (name + ".png")), full_page=False)

        try:
            page.goto(url)
            expect(page.get_by_text("API connected")).to_be_visible()
            click("Load demo data")
            expect(page.locator(".file .green")).to_have_count(3, timeout=300000)
            screenshot("library")
            click("Collapse sidebar")
            expect(page.get_by_role("button", name="Expand sidebar")).to_be_visible()
            click("Expand sidebar")
            page.get_by_label("Sort documents").select_option(label="Name A-Z")
            expect(page.locator(".file").first).to_contain_text("V1.pdf")
            page.get_by_label("Sort documents").select_option(label="Newest first")
            for width in (1280, 1024, 768, 390, 320):
                page.set_viewport_size({"width":width,"height":820})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                assert page.locator(".file").first.evaluate("el=>el.scrollWidth <= el.clientWidth")
                screenshot("library-"+str(width))
            page.set_viewport_size({"width":1280,"height":800})
            click("Load demo data")
            expect(page.locator(".file")).to_have_count(3)
            page.get_by_label("Filter documents").fill("V2")
            expect(page.locator(".file")).to_have_count(1)
            click("Manage")
            expect(page.get_by_text("OCR confidence")).to_be_visible()
            page.keyboard.press("Control+k")
            expect(page.get_by_label("Search text")).to_be_focused()
            visit("Search")
            page.get_by_label("Search text").fill("late fee")
            click("Search")
            expect(page.locator(".cite").first).to_be_visible(timeout=60000)
            click("keyword")
            click("Search")
            expect(page.locator(".cite")).to_have_count(3)
            visit("Q&A")
            page.get_by_label("Document", exact=True).filter(visible=True).select_option(index=1)
            page.get_by_label("Question", exact=True).fill("What is the late fee?")
            click("Ask")
            expect(page.get_by_text("ANSWERED",exact=True)).to_be_visible(timeout=60000)
            page.locator(".cite:visible").first.click()
            expect(page.get_by_test_id("highlight")).to_be_visible()
            screenshot("evidence")
            mark = page.get_by_test_id("highlight")
            original = mark.bounding_box()["width"]
            click("Zoom in")
            expect(mark).to_be_visible()
            assert mark.bounding_box()["width"] > original
            click("Fit page")
            click("Next page")
            expect(page.get_by_text("Page 2 of 2", exact=True)).to_be_visible()
            click("Previous page")
            expect(mark).to_be_visible()
            visit("Comparison")
            expect(page.get_by_text("substantive", exact=True).first).to_be_visible()
            screenshot("comparison")
            click("Term table")
            screenshot("terms")
            expect(page.locator("table")).to_contain_text("Payment deadline")
            visit("Findings")
            click("Contradictions")
            expect(page.get_by_text("term conflict", exact=True)).to_be_visible()
            click("Missing info")
            expect(page.get_by_text("governing law", exact=True).first).to_be_visible()
            click("OCR warnings")
            expect(page.locator(".warning").first).to_be_visible()
            visit("Analytics")
            expect(page.locator(".bar")).to_have_count(3)
            screenshot("analytics")
            visit("Evaluation")
            expect(page.get_by_text("python -m eval.run")).to_be_visible()
            metric = {"Answer accuracy": {"numerator": 3, "denominator": 4, "value": 0.75}}
            fixture = {"run_id": "test", "count": 4, "changes": {
                "tp": 1, "fp": 0, "fn": 0, "f1": 1, "extra": [], "missed": []},
                "scores": {"baseline": metric, "pipeline": metric}, "failures": []}
            page.route("**/api/evaluations", lambda route: route.fulfill(
                json={"runs": ["test"], "report": fixture}))
            page.reload()
            expect(page.get_by_text("75.0%")).to_have_count(2)
            visit("Documents")
            page.set_viewport_size({"width":390,"height":844})
            page.reload()
            expect(page.locator(".file")).to_have_count(3)
            click("Open menu")
            page.keyboard.press("Escape")
            expect(page.get_by_role("button", name="Open menu")).to_be_focused()
            screenshot("phone")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.get_by_label("Select files").set_input_files(ROOT / "data/demo/service_agreement_V1.docx")
            expect(page.locator(".file .green")).to_have_count(4, timeout=60000)
            doc = page.locator(".file").filter(has_text="service_agreement_V1.docx")
            doc.get_by_role("button", name="Manage").click()
            expect(page.get_by_role("button", name="View pages")).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.once("dialog", lambda dialog: dialog.dismiss())
            doc.get_by_role("button", name="Delete").click()
            expect(doc).to_have_count(1)
            page.once("dialog", lambda dialog: dialog.accept())
            doc.get_by_role("button", name="Delete").click()
            expect(doc).to_have_count(0)
            page.reload()
            expect(page.locator(".file")).to_have_count(3)
            click("Open menu")
            visit("Analytics")
            expect(page.locator(".bar")).to_have_count(3)
            screenshot("analytics-phone")
            for view in ("Comparison","Findings","Evidence viewer","Search","Q&A","Evaluation"):
                click("Open menu")
                visit(view)
                expect(page.locator(".notice:visible")).to_have_count(0)
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), view
                screenshot("phone-"+view.replace(" ","-"))
            library = page.request.get(url+"/api/documents").json()
            records = [dict(library[0], id=str(i), filename=f"Test {i}.pdf") for i in range(12)]
            page.route("**/api/documents", lambda route: route.fulfill(json=records))
            page.goto(url+"/#documents")
            page.reload()
            expect(page.locator(".file")).to_have_count(10)
            click("Next documents")
            expect(page.locator(".file")).to_have_count(2)
            click("Previous documents")
            expect(page.locator(".file")).to_have_count(10)
            assert not errors, errors
            print("Playwright dashboard checks passed")
        except Exception:
            print(page.locator("body").inner_text()[:1100].encode("ascii","replace"))
            screenshot("failure")
            raise
        finally:
            browser.close()


if __name__ == "__main__":
    main()
