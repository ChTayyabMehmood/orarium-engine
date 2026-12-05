"""Record a reproducible browser demonstration with the anonymized coursework data."""

from __future__ import annotations

import argparse
import functools
import json
import os
import shutil
import subprocess
from contextlib import contextmanager
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from playwright.sync_api import sync_playwright

from orarium_engine.studio_server import StudioHandler
from orarium_engine.xlsx import read_workbook

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "extra/datasets/assignment-3.json"
KEY = "orarium.studio.v1"


@contextmanager
def studio():
    handler = functools.partial(StudioHandler, directory=str(ROOT))
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/frontend/"
        finally:
            server.shutdown()
            thread.join()


def caption(page, title, body):
    page.evaluate("""([title, body]) => {
        let cue = document.getElementById('demoCaptureCue');
        if (!cue) {
          cue = document.createElement('aside');
          cue.id = 'demoCaptureCue';
          cue.style.cssText = 'position:fixed;bottom:16px;left:24px;right:24px;max-width:780px;' +
            'z-index:2147483647;padding:12px 17px;border-radius:8px;background:#151a2a;color:#fff;' +
            'font:16px/1.4 system-ui;box-shadow:0 6px 18px #0004;pointer-events:none;';
          document.body.append(cue);
        }
        const label = document.createElement('strong');
        label.textContent = title + '  ';
        label.style.color = '#b9f2e2';
        cue.replaceChildren(label, document.createTextNode(body));
    }""", [title, body])


def shot(page, out, name):
    page.evaluate("document.getElementById('demoCaptureCue')?.remove()")
    page.screenshot(path=out / name)


def state(page):
    page.wait_for_timeout(350)
    return page.evaluate(f"JSON.parse(localStorage.getItem('{KEY}'))")


def stable_placements(snapshot):
    return {s["id"]: (s["day"], s["startSlot"], s["roomId"]) for s in snapshot["schedule"]["sessions"]}


def record(out, url):
    size = {"width": 1440, "height": 900}
    with sync_playwright() as playwright:
        chrome = shutil.which("google-chrome")
        browser = playwright.chromium.launch(executable_path=chrome or None)
        ctx = browser.new_context(viewport=size, record_video_dir=str(out / "raw"),
                                  record_video_size=size, accept_downloads=True)
        page = ctx.new_page()
        page.set_default_timeout(25000)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(url)
        page.wait_for_selector(".page-head h1")
        caption(page, "Orarium · Assignment 3", "This recording uses anonymized faculty, courses, and rooms.")
        page.wait_for_timeout(4700)
        page.click("[data-next=import]")
        page.get_by_role("button", name="JSON dataset or updates").click()
        page.set_input_files("#quickFile", str(DATA))
        page.wait_for_function("document.querySelector('#quickText').value.includes('Assignment 3 benchmark')")
        page.get_by_role("button", name="Check JSON").click()
        caption(page, "Load the department", "Import the Assignment 3 dataset and validate its linked records.")
        page.wait_for_timeout(4500)
        page.get_by_role("button", name="Apply changes").click()
        page.locator(".toast", has_text="JSON data applied").first.wait_for()
        page.wait_for_timeout(700)
        page.evaluate("""() => {
          const item = JSON.parse(localStorage.getItem('orarium.studio.v1'));
          item.settings.quickSec = 90;
          localStorage.setItem('orarium.studio.v1', JSON.stringify(item));
        }""")
        page.reload()
        page.wait_for_selector(".page-head h1")
        page.click("[data-next=generate]")
        page.get_by_text("no reason why a timetable would be impossible").wait_for()
        caption(page, "Generate the week", "Preflight checks for impossible inputs. The solver then searches the shared weekly timetable.")
        page.wait_for_timeout(3300)
        page.click("#overlayPanel [data-run]")
        page.locator(".toast", has_text="Timetable generated").first.wait_for(timeout=110000)
        page.locator("[data-status=draft]").first.wait_for()
        page.wait_for_timeout(900)
        shot(page, out, "studio-week.png")
        caption(page, "View the verified draft", "Use the section, teacher, or room view. The verifier found zero hard violations.")
        page.wait_for_timeout(5300)
        page.click("[data-mode=teacher]")
        page.wait_for_timeout(2500)
        page.click("[data-mode=section]")

        before = state(page)
        week = stable_placements(before)
        target = next(s for s in before["schedule"]["sessions"] if s["roomId"] and s["duration"] == 1)
        other = next(s for s in before["schedule"]["sessions"] if s["id"] != target["id"]
                     and s["sectionIds"] == target["sectionIds"])
        page.select_option("#entity", target["sectionIds"][0])
        page.locator(f"[data-session='{other['id']}']").first.click()
        page.click("[data-do=lock]")
        page.click("[data-do=clear]")
        page.click("[data-do=absence]")
        page.select_option("#absType", "room")
        page.select_option("#absEntity", target["roomId"])
        page.click(f"[data-abs='{target['day']}|{target['startSlot']}']")
        page.click("#overlayPanel [data-run]")
        ready = page.locator("#overlayPanel [data-accept]:not([disabled])")
        ready.wait_for(timeout=110000)
        shot(page, out, "studio-repair.png")
        caption(page, "Repair a room closure", "The preview shows the affected class. The locked class and all unrelated placements are protected.")
        page.wait_for_timeout(6300)
        ready.click()
        page.locator("[data-status=draft]").first.wait_for()
        updated = state(page)
        changes = {key for key, placement in stable_placements(updated).items() if week[key] != placement}
        assert changes == {target["id"]}, changes
        assert other["id"] in updated["schedule"]["lockedSessions"]
        (out / "demo-before.json").write_text(json.dumps(before, ensure_ascii=False), encoding="utf-8")
        (out / "demo-after.json").write_text(json.dumps(updated, ensure_ascii=False), encoding="utf-8")
        (out / "demo-repair-case.json").write_text(json.dumps({"target": target["id"], "locked": other["id"]}), encoding="utf-8")

        page.click("[data-do=export]")
        button = page.locator("#overlayPanel [data-excel]:not([disabled])")
        button.wait_for()
        caption(page, "Export the timetable", "Download the department master and the section, faculty, and room views.")
        page.wait_for_timeout(3300)
        with page.expect_download() as download:
            button.click()
        download.value.save_as(out / "Demo timetable.xlsx")
        sheets = read_workbook((out / "Demo timetable.xlsx").read_bytes())
        assert {"Department", "Sections", "Teachers", "Rooms"} <= {s["name"] for s in sheets}
        page.keyboard.press("Escape")
        page.get_by_role("link", name="Quality", exact=True).click()
        page.wait_for_selector(".quality")
        shot(page, out, "studio-quality.png")
        caption(page, "Review quality before publication", "Student gaps, late theory, faculty preferences, and room use remain visible to the coordinator.")
        page.wait_for_timeout(5700)
        assert not errors, errors
        video = page.video
        ctx.close()
        source = video.path()
        browser.close()
    return source


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    os.environ["ORARIUM_DATA_DIR"] = str(out / "history")
    with studio() as url:
        source = record(out, url)
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(source), "-vf", "scale=1280:-2",
                    "-c:v", "libx264", "-crf", "22", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
                    str(out / "Orarium Demo.mp4")], check=True)


if __name__ == "__main__":
    main()
