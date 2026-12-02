"""Browser end-to-end checks of the advisor workflow (synthetic data only).

Skipped when Playwright or a Chromium-family browser is not installed. The
version history lives in a temporary directory (see ``conftest.py``).
"""

import functools
import json
import shutil
import threading
from contextlib import contextmanager
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from orarium_engine.studio_server import StudioHandler
from orarium_engine.xlsx import read_workbook, write_workbook

playwright_api = pytest.importorskip("playwright.sync_api")
ROOT = Path(__file__).resolve().parents[1]
KEY = "orarium.studio.v1"


def dataset():
    slots = [{"slot_id": i, "start": f"{8 + i:02d}:00", "end": f"{9 + i:02d}:00"} for i in range(6)]
    return {
        "schema": "orarium.dataset.v1",
        "meta": {"name": "Browser check", "term": "Fall", "institution": "Synthetic"},
        "timeGrid": {"days": ["Mon", "Tue", "Wed"], "slots": slots, "labWindows": [[0, 1, 2], [3, 4, 5]],
                     "blocked": []},
        "teachers": [
            {"id": "T1", "name": "Teacher One", "maxWeeklyHours": 15, "maxDailyHours": 5},
            {"id": "T2", "name": "Teacher Two", "maxWeeklyHours": 15, "maxDailyHours": 5},
            # Only available on Monday, so a Monday absence cannot be repaired.
            {"id": "T3", "name": "Visitor", "role": "visiting", "maxWeeklyHours": 6, "maxDailyHours": 5,
             "availableWindows": [{"day": "Mon", "slots": [0, 1, 2, 3, 4, 5]}]},
        ],
        "rooms": [
            {"id": "R1", "name": "Room 1", "type": "lecture", "capacity": 80},
            {"id": "R2", "name": "Room 2", "type": "lecture", "capacity": 80},
            {"id": "L1", "name": "Lab 1", "type": "lab", "capacity": 40, "features": ["computing"]},
        ],
        "courses": [
            {"id": "C1", "code": "CS 1", "contactHours": 3, "type": "lecture"},
            {"id": "C2", "code": "CS 2", "contactHours": 2, "type": "lecture"},
            {"id": "C3", "code": "CS 3L", "contactHours": 3, "type": "lab", "requiredFeatures": ["computing"]},
            {"id": "C4", "code": "CS 4", "contactHours": 2, "type": "lecture"},
        ],
        "sections": [
            {"id": "S1", "label": "A", "program": "CS", "strength": 30, "targetDays": 3},
            {"id": "S2", "label": "B", "program": "CS", "strength": 30, "targetDays": 3},
        ],
        "assignments": [
            {"id": "A1", "courseId": "C1", "teacherId": "T1", "sectionIds": ["S1", "S2"]},
            {"id": "A2", "courseId": "C2", "teacherId": "T2", "sectionIds": ["S1"]},
            {"id": "A3", "courseId": "C3", "teacherId": "T2", "sectionIds": ["S2"]},
            {"id": "A4", "courseId": "C4", "teacherId": "T3", "sectionIds": ["S2"]},
        ],
        "constraints": {"maxDaysPerSection": 3, "minDaysPerSection": 1, "maxDailyHours": 6,
                        "maxTeacherDailyHours": 5, "gapTarget": 1},
    }


@contextmanager
def studio():
    handler = functools.partial(StudioHandler, directory=str(ROOT))
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{httpd.server_port}/frontend/"
    finally:
        httpd.shutdown()
        thread.join()
        httpd.server_close()


@pytest.fixture(scope="module")
def browser():
    with playwright_api.sync_playwright() as p:
        executable = shutil.which("google-chrome") or shutil.which("chromium-browser")
        try:
            instance = p.chromium.launch(executable_path=executable) if executable else p.chromium.launch()
        except playwright_api.Error as exc:
            pytest.skip(f"no browser available: {exc}")
        yield instance
        instance.close()


def open_page(browser, url, seed=None):
    context = browser.new_context(accept_downloads=True, viewport={"width": 1400, "height": 900})
    if seed is not None:
        state = {"dataset": seed, "schedule": None,
                 "settings": {"mode": "api", "endpoint": "/api/solve", "timeLimitSec": 5, "seed": 3,
                              "fallbackMock": False, "token": ""}}
        context.add_init_script(
            f"if (!localStorage.getItem('{KEY}')) localStorage.setItem('{KEY}', {json.dumps(json.dumps(state))});")
    page = context.new_page()
    page.set_default_timeout(20000)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(url + "#/overview")
    page.wait_for_selector(".page-head h1")
    return context, page, errors


def saved(page):
    page.wait_for_timeout(350)  # persistence is debounced
    return json.loads(page.evaluate(f"localStorage.getItem('{KEY}')"))


def protected_state(page):
    state = saved(page)
    return state["dataset"]["teachers"], state["dataset"]["rooms"], state["schedule"]


def placements(schedule):
    return {s["id"]: (s["day"], s["startSlot"], s["roomId"]) for s in schedule["sessions"]}


def toast(page, text):
    page.locator(".toast", has_text=text).first.wait_for()


def goto(page, route):
    page.evaluate(f"location.hash = '#/{route}'")
    page.wait_for_function(f"document.querySelector('#crumbCurrent').textContent.toLowerCase() === '{route}'")


def generate(page):
    goto(page, "generate")
    before = (saved(page)["schedule"] or {}).get("generatedAt")
    page.locator("button[data-action=run-generate]").first.click()
    page.wait_for_function(
        f"((JSON.parse(localStorage.getItem('{KEY}')).schedule || {{}}).generatedAt || null) !== {json.dumps(before)}",
        timeout=40000)
    return saved(page)["schedule"]


def open_dialog(page, action):
    goto(page, "timetable")
    page.click(f"button[data-action={action}]")
    page.wait_for_selector("#overlay.is-open .overlay-body")
    page.wait_for_timeout(100)


def close(page):
    page.keyboard.press("Escape")
    page.wait_for_selector("#overlay:not(.is-open)", state="attached")


def row_index(schedule, assignment):
    return next(i for i, s in enumerate(schedule["sessions"]) if s["assignmentId"] == assignment)


def repair(page, kind, entity, day):
    open_dialog(page, "repair")
    page.click(f"[data-repair-type={kind}]")
    page.select_option("#repairEntity", entity)
    page.select_option("#repairDay", day)
    page.click("[data-repair-all]")
    page.click("[data-run-repair]")


def test_generate_lock_regenerate_edit_and_repair(browser):
    with studio() as url:
        context, page, errors = open_page(browser, url, dataset())

        goto(page, "generate")
        page.click("button[data-action=preflight]")
        page.get_by_text("No obstacle found").wait_for()
        schedule = generate(page)
        assert len(schedule["sessions"]) == 5 and not schedule["violations"]
        assert schedule["verification"]["hard_violations"] == 0

        # Lock the first block of the shared class, then regenerate everything else.
        shared = row_index(schedule, "A1")
        locked_id = schedule["sessions"][shared]["id"]
        open_dialog(page, "selective-regenerate")
        page.check(f"[data-lock-session='{shared}']")
        page.select_option("#scopeSections", ["S1", "S2"])
        page.click("[data-select-scope]")
        assert "4 of 5 sessions may move" in page.inner_text("#scopePreview")
        page.click("[data-save-locks]")
        toast(page, "Session locks saved")
        assert saved(page)["schedule"]["lockedSessions"] == [locked_id]

        regenerated = generate(page)
        assert regenerated["lockedSessions"] == [locked_id]
        assert placements(regenerated)[locked_id] == placements(schedule)[locked_id]
        schedule = regenerated

        # A locked session is not offered for manual editing.
        open_dialog(page, "manual-edit")
        assert page.locator("#editSession option").count() == 4
        unlocked = [s for s in schedule["sessions"] if s["id"] != locked_id]
        lab = next(i for i, s in enumerate(unlocked) if s["assignmentId"] == "A3")
        page.select_option("#editSession", str(lab))
        page.select_option("#editStart", "1")  # not an approved lab window
        before = protected_state(page)
        page.click("[data-check-edit]")
        page.get_by_text("Change rejected").wait_for()
        assert protected_state(page) == before
        close(page)

        # Manual edit of a shared class: a clash for either section is rejected;
        # a free time is previewed and saved, leaving every other block fixed.
        open_dialog(page, "manual-edit")
        moving = next(s for s in unlocked if s["assignmentId"] == "A1")
        other = next(s for s in unlocked if s["assignmentId"] == "A3")  # section B only
        page.select_option("#editSession", str(unlocked.index(moving)))
        page.select_option("#editDay", other["day"])
        page.select_option("#editStart", str(other["startSlot"]))
        page.click("[data-check-edit]")
        page.get_by_text("Change rejected").wait_for()
        busy = {(s["day"], slot) for s in schedule["sessions"] for slot in s["slots"] if s["id"] != moving["id"]}
        day, start = next((d, a) for d in ("Mon", "Tue", "Wed") for a in range(6)
                          if d not in {s["day"] for s in schedule["sessions"]
                                       if s["assignmentId"] == "A1" and s["id"] != moving["id"]}
                          and (d, a) != (moving["day"], moving["startSlot"])
                          and all((d, a + k) not in busy and a + k < 6 for k in range(moving["duration"])))
        page.select_option("#editDay", day)
        page.select_option("#editStart", str(start))
        page.click("[data-check-edit]")
        page.click("[data-save-edit]")
        toast(page, "Session updated")
        edited = saved(page)["schedule"]
        for session_id, place in placements(schedule).items():
            assert (placements(edited)[session_id] != place) == (session_id == moving["id"])
        assert edited["lockedSessions"] == [locked_id]
        schedule = edited

        # A room closure moves only the affected sessions and keeps the lock.
        victim = next(s for s in schedule["sessions"] if s["id"] != locked_id and s["roomId"] in ("R1", "R2"))
        locked_session = next(s for s in schedule["sessions"] if s["id"] == locked_id)
        if (victim["roomId"], victim["day"]) != (locked_session["roomId"], locked_session["day"]):
            repair(page, "room", victim["roomId"], victim["day"])
            page.click("[data-accept-proposal]")
            toast(page, "Timetable saved")
            repaired = saved(page)["schedule"]
            affected = {s["id"] for s in schedule["sessions"]
                        if (s["roomId"], s["day"]) == (victim["roomId"], victim["day"])}
            for session_id, place in placements(schedule).items():
                assert (placements(repaired)[session_id] != place) == (session_id in affected)
            assert repaired["lockedSessions"] == [locked_id]
            schedule = repaired

        # A disruption that touches a lock is refused.
        before = protected_state(page)
        repair(page, "room", locked_session["roomId"], locked_session["day"])
        page.get_by_text("locked session(s) conflict").wait_for()
        assert protected_state(page) == before
        close(page)

        # An impossible repair explains why and changes nothing.
        visitor = next(s for s in schedule["sessions"] if s["teacherId"] == "T3")
        before = protected_state(page)
        repair(page, "teacher", "T3", visitor["day"])
        page.get_by_text("Proven infeasible").wait_for()
        assert protected_state(page) == before
        close(page)

        # Impossible generation is explained and keeps the previous timetable.
        goto(page, "teachers")
        page.click("button[data-action=edit-teacher][data-id=T1]")
        page.fill("#tWeekly", "1")
        page.click("#overlayPanel button[type=submit]")
        goto(page, "generate")
        page.locator("button[data-action=run-generate]").first.click()
        page.get_by_text("Proven infeasible").wait_for()
        assert "weekly cap is 1" in page.inner_text("#view")
        assert saved(page)["schedule"]["sessions"] == schedule["sessions"]

        # Selective regeneration on out-of-date data refuses to leave a now
        # illegal block protected, and changes nothing.
        before = protected_state(page)
        open_dialog(page, "selective-regenerate")
        page.click("[data-select-none]")
        page.check(f"[data-select-session='{row_index(schedule, 'A4')}']")
        page.click("[data-run-selection]")
        page.locator("#formError.is-visible").wait_for()
        assert "Nothing was changed" in page.inner_text("#formError")
        assert protected_state(page) == before
        close(page)
        assert not errors
        context.close()


def test_dialogs_respond_before_the_next_frame(browser, tmp_path):
    bad = tmp_path / "bad.csv"
    bad.write_text("id,courseId,teacherId,sectionIds,studentCount\nA2,C2,T2,S1,0\nA2,C2,T2,,5\n")
    with studio() as url:
        context, page, errors = open_page(browser, url, dataset())
        # Slow animation frames, as on a loaded machine.
        page.evaluate("window.requestAnimationFrame = (f) => setTimeout(() => f(performance.now()), 400)")
        page.click("#quickImportTop")
        page.set_input_files("#importFile", str(bad))
        page.get_by_text("Row 3: duplicate assignment ID A2.").wait_for(timeout=5000)
        assert errors == []
        context.close()


def test_preferences_patterns_import_export_and_print(browser, tmp_path):
    with studio() as url:
        context, page, errors = open_page(browser, url, dataset())

        goto(page, "teachers")
        page.click("button[data-action=edit-teacher][data-id=T1]")
        page.click("[data-day-toggle=theory-block][data-day=Wed]")
        page.locator(".type-windows summary").nth(1).click()
        page.click("[data-slot-prefix=lab-pref][data-day=Mon][data-slot='0']")
        page.click("#overlayPanel button[type=submit]")
        teacher = saved(page)["dataset"]["teachers"][0]
        assert teacher["theoryUnavailableDays"] == ["Wed"]
        assert teacher["soft"]["typeAvoid"]["lab"][0]["slots"] == [0]

        page.evaluate("location.hash = '#/rooms'")  # its breadcrumb reads "Rooms & labs"
        page.click("button[data-action=edit-room][data-id=R1]")
        page.click("[data-slot-prefix=room-off][data-day=Mon][data-slot='1']")
        page.click("#overlayPanel button[type=submit]")
        assert saved(page)["dataset"]["rooms"][0]["unavailable"] == [{"day": "Mon", "slots": [1]}]

        goto(page, "generate")
        page.click("button[data-action=priority-preset][data-preset=students]")
        assert saved(page)["dataset"]["constraints"]["priorities"]["gaps"] == 3

        goto(page, "assignments")
        page.click("button[data-action=edit-assignment][data-id=A1]")
        page.fill("#aPattern", "2+2")
        page.click("#overlayPanel button[type=submit]")
        page.get_by_text("must add up to 3 contact hours").wait_for()
        page.fill("#aPattern", "1+2")
        page.click("#overlayPanel button[type=submit]")
        assert saved(page)["dataset"]["assignments"][0]["blockPattern"] == [1, 2]

        bad = tmp_path / "bad.csv"
        bad.write_text("id,courseId,teacherId,sectionIds,studentCount\nA2,C2,T2,S1,0\nA2,C2,T2,,5\n")
        page.click("#quickImportTop")
        page.set_input_files("#importFile", str(bad))
        page.get_by_text("Row 3: duplicate assignment ID A2.").wait_for()
        close(page)

        sheet = tmp_path / "availability.xlsx"
        sheet.write_bytes(write_workbook([{"name": "Availability", "rows": [
            ["teacherId", "kind", "appliesTo", "day", "periods", "reason"],
            ["T2", "unavailable", "all", "Tue", "1|2", "Committee"],
            ["Teacher Two", "unavailable", "lab", "Wed", "all", ""]]}]))
        page.click("#quickImportTop")
        page.set_input_files("#importFile", str(sheet))
        page.get_by_text("Shape looks valid").wait_for()
        page.click("#applyImport")
        toast(page, "Data imported")
        teacher = saved(page)["dataset"]["teachers"][1]
        assert teacher["hardUnavailable"] == [{"day": "Tue", "slots": [0, 1], "reason": "Committee"}]
        assert teacher["typeUnavailable"]["lab"][0]["day"] == "Wed"

        schedule = generate(page)
        assert not schedule["violations"]
        for s in schedule["sessions"]:
            assert not (s["roomId"] == "R1" and s["day"] == "Mon" and 1 in s["slots"])
            assert not (s["teacherId"] == "T1" and s["day"] == "Wed")
            assert not (s["assignmentId"] == "A3" and s["day"] == "Wed")
        assert len([s for s in schedule["sessions"] if s["assignmentId"] == "A1"]) == 2

        goto(page, "timetable")
        with page.expect_download() as download:
            page.click("button[data-action=export-xlsx]")
        target = tmp_path / "export.xlsx"
        download.value.save_as(target)
        sheets = {s["name"]: s["rows"] for s in read_workbook(target.read_bytes())}
        assert {"Sessions", "By section", "By teacher", "By room", "Summary"} <= set(sheets)
        assert len(sheets["Sessions"]) == 1 + sum(len(s["sectionIds"]) for s in schedule["sessions"])

        page.evaluate("window.print = () => { window.printed = true; }")
        page.click("button[data-action=print]")
        page.click("[data-print=section]")
        assert page.evaluate("window.printed") is True
        assert page.locator("#printRoot .print-page").count() == 2
        page.emulate_media(media="print")
        assert page.locator("#printRoot table").first.is_visible()
        assert not page.locator("#view").is_visible()
        page.pdf(path=str(tmp_path / "print.pdf"), prefer_css_page_size=True)
        assert (tmp_path / "print.pdf").stat().st_size > 1000
        assert not errors
        context.close()


def test_versions_compare_restore_backup_and_restart_recovery(browser, tmp_path):
    with studio() as url:
        context, page, errors = open_page(browser, url, dataset())
        original = generate(page)
        open_dialog(page, "version-history")
        page.fill("#versionName", "Approved")
        page.click("[data-save-version]")
        toast(page, "Version saved")

        goto(page, "teachers")
        page.click("button[data-action=edit-teacher][data-id=T1]")
        page.fill("#tWeekly", "12")
        page.click("#overlayPanel button[type=submit]")

        open_dialog(page, "version-history")
        approved = page.locator("#compareA option", has_text="Approved").get_attribute("value")
        page.select_option("#compareA", approved)
        page.click("[data-compare]")
        page.get_by_text("1 changed (T1)").wait_for()
        page.locator(".panel-list-row", has_text="Approved").locator("[data-restore-version]").click()
        page.click("[data-confirm]")
        toast(page, "Version restored")
        state = saved(page)
        assert state["dataset"]["teachers"][0]["maxWeeklyHours"] == 15
        assert state["schedule"]["sessions"] == original["sessions"]

        open_dialog(page, "version-history")
        with page.expect_download() as download:
            page.click("[data-download-backup]")
        backup = tmp_path / "backup.json"
        download.value.save_as(backup)
        assert any(v["name"] == "Approved" for v in json.loads(backup.read_text())["versions"])
        page.set_input_files("[data-upload-backup]", str(backup))
        toast(page, "0 versions added")
        close(page)
        page.wait_for_timeout(3200)  # automatic snapshot
        assert not errors
        context.close()

    # A restarted server and a browser with no storage recover the latest work.
    with studio() as url:
        context, page, errors = open_page(browser, url)
        toast(page, "Restored your latest saved work")
        state = saved(page)
        assert state["dataset"]["meta"]["name"] == "Browser check"
        assert state["schedule"]["sessions"] == original["sessions"]
        assert not errors
        context.close()
