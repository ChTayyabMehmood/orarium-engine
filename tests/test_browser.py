"""Browser end-to-end checks of the advisor workflow (synthetic data only).

Skipped when Playwright or a Chromium-family browser is not installed. The
version history lives in a temporary directory (see ``conftest.py``).
"""

import functools
import json
import os
import shutil
import threading
from contextlib import contextmanager
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from orarium_engine.studio_server import StudioHandler
from orarium_engine.xlsx import read_workbook

if os.environ.get("ORARIUM_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright_api
else:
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
            message = f"no browser available: {exc}"
            if os.environ.get("ORARIUM_REQUIRE_BROWSER") == "1":
                pytest.fail(message)
            pytest.skip(message)
        yield instance
        instance.close()


def session(offering, block, day, start, duration, room):
    return {"id": f"{offering}::{block}", "offeringId": offering, "assignmentId": offering, "blockIndex": block,
            "day": day, "startSlot": start, "slots": list(range(start, start + duration)), "duration": duration,
            "roomId": room}


def timetable():
    """A valid week for ``dataset()``."""
    return {"schema": "orarium.schedule.v1", "generatedAt": "2027-01-01T00:00:00.000Z", "lockedSessions": [],
            "sessions": [session("A1", 0, "Mon", 0, 2, "R1"), session("A1", 1, "Tue", 0, 1, "R1"),
                         session("A2", 0, "Mon", 2, 2, "R1"), session("A3", 0, "Tue", 3, 3, "L1"),
                         session("A4", 0, "Mon", 4, 2, "R2")]}


def clashing():
    schedule = timetable()
    schedule["sessions"][2] = session("A2", 0, "Mon", 0, 2, "R1")  # on top of A1 for section A
    return schedule


def test_quick_json_input_updates_sections_and_availability(browser):
    with studio() as url:
        context, page, errors = open_page(browser, url, dataset(), timetable(), route="availability")
        page.get_by_role("button", name="Quick JSON input").click()
        page.locator("#quickText").fill(json.dumps({
            "sections": [{"id": "S1", "strength": 25}],
            "teachers": [{"id": "T1", "hardUnavailable": [{"day": "Mon", "slots": [0]}]}],
        }))
        page.get_by_role("button", name="Check JSON").click()
        page.get_by_role("button", name="Apply changes").click()
        page.get_by_text("JSON data applied").wait_for()
        result = saved(page)
        assert next(s for s in result["dataset"]["sections"] if s["id"] == "S1")["strength"] == 25
        assert next(t for t in result["dataset"]["teachers"] if t["id"] == "T1")["hardUnavailable"][0]["slots"] == [0]
        assert len(result["dataset"]["assignments"]) == 4
        assert result["schedule"] is not None
        assert not errors
        context.close()


def open_page(browser, url, seed=None, schedule=None, route="home", viewport=(1400, 900)):
    context = browser.new_context(accept_downloads=True, viewport={"width": viewport[0], "height": viewport[1]})
    if seed is not None:
        state = {"dataset": seed, "schedule": schedule, "settings": {"speed": "quick", "quickSec": 5, "seed": 3}}
        context.add_init_script(
            f"if (!localStorage.getItem('{KEY}')) localStorage.setItem('{KEY}', {json.dumps(json.dumps(state))});")
    page = context.new_page()
    page.set_default_timeout(20000)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(url + "#/" + route)
    page.wait_for_selector(".page-head h1")
    return context, page, errors


def saved(page):
    page.wait_for_timeout(300)  # persistence is debounced
    return json.loads(page.evaluate(f"localStorage.getItem('{KEY}')"))


def placements(schedule):
    return {s["id"]: (s["day"], s["startSlot"], s["roomId"]) for s in schedule["sessions"]}


def toast(page, text):
    page.locator(".toast", has_text=text).first.wait_for()


def goto(page, route):
    page.evaluate(f"location.hash = '#/{route}'")
    title = route.split("/")[0].capitalize()
    page.wait_for_function(f"document.querySelector('#crumbCurrent').textContent === '{title}'")


def status(page, expected):
    page.locator(f"[data-status={expected}]").first.wait_for()


def close(page):
    page.keyboard.press("Escape")
    page.wait_for_selector("#overlay:not(.is-open)", state="attached")


def accept(page):
    page.locator("#overlayPanel [data-accept]:not([disabled])").click(timeout=40000)
    page.wait_for_selector("#overlay:not(.is-open)", state="attached")


def select_class(page, session_id):
    card = page.locator(f"button[data-session='{session_id}']")
    if card.get_attribute("aria-pressed") != "true":
        card.click()
    page.locator(".side [data-do=lock]").wait_for()


def submit(page):
    page.click("#overlayPanel button[type=submit]")


def test_generate_from_home_then_lock_move_undo_and_rearrange(browser):
    with studio() as url:
        context, page, errors = open_page(browser, url, dataset())

        # Three clicks from Home: Generate timetable, then Generate.
        page.click("[data-next=generate]")
        page.get_by_text("no reason why a timetable would be impossible").wait_for()
        page.click("#overlayPanel [data-run]")
        page.wait_for_selector(".week-grid", timeout=40000)
        status(page, "draft")
        schedule = saved(page)["schedule"]
        assert len(schedule["sessions"]) == 5
        context.close()

        context, page, errors = open_page(browser, url, dataset(), timetable(), "timetable")
        status(page, "draft")
        before = placements(saved(page)["schedule"])

        select_class(page, "A1::0")
        page.click("[data-do=lock]")
        assert "is-locked" in page.locator("button[data-session='A1::0']").get_attribute("class")
        assert page.locator("[data-do=move]").is_disabled()

        # Illegal places are red and explained; a legal one moves only that class.
        select_class(page, "A2::0")
        page.click("[data-do=move]")
        page.locator(".week-target.is-ok").first.wait_for()
        blocked = page.locator("[data-target='Mon|0']")
        assert "is-no" in blocked.get_attribute("class")
        assert "two classes" in blocked.get_attribute("title")
        blocked.click(force=True)
        assert placements(saved(page)["schedule"]) == before
        page.click("[data-target='Wed|0']")
        toast(page, "Move class")
        moved = placements(saved(page)["schedule"])
        assert moved["A2::0"][:2] == ("Wed", 0)
        assert {k: v for k, v in moved.items() if k != "A2::0"} == {k: v for k, v in before.items() if k != "A2::0"}
        page.keyboard.press("Control+z")
        page.wait_for_function(f"JSON.parse(localStorage.getItem('{KEY}')).schedule.sessions"
                               ".find(s => s.id === 'A2::0').day === 'Mon'")

        # "Find another time" really changes the time and respects the lock.
        select_class(page, "A2::0")
        page.click("[data-do=rearrange]")
        accept(page)
        after = placements(saved(page)["schedule"])
        assert after["A2::0"][:2] != ("Mon", 2)
        assert after["A1::0"] == before["A1::0"]
        status(page, "draft")

        # A whole day or the whole view can be selected.
        page.click("[data-do=clear]")
        page.click("[data-day-select=Mon]")
        assert page.locator("button.class-card[aria-pressed=true]").count() >= 1
        page.click("button.class-card[aria-pressed=false] >> nth=0", modifiers=["Control"])
        page.locator(".side", has_text="classes selected").wait_for()
        page.click("[data-do=clear]")
        page.click("[data-do=select-all]")
        page.click("[data-do=lock-all]")
        assert len(saved(page)["schedule"]["lockedSessions"]) >= 1

        # Generation keeps the locked classes and saves a safety copy first.
        locked = saved(page)["schedule"]["lockedSessions"]
        kept = placements(saved(page)["schedule"])
        stamp = saved(page)["schedule"]["generatedAt"]
        page.click("[data-do=generate]")
        if page.locator("#keepVisiting").count():
            page.uncheck("#keepVisiting")
        page.click("#overlayPanel [data-run]")
        page.wait_for_function(f"JSON.parse(localStorage.getItem('{KEY}')).schedule.generatedAt !== '{stamp}'",
                               timeout=40000)
        generated = saved(page)["schedule"]
        assert sorted(generated["lockedSessions"]) == sorted(locked)
        assert all(placements(generated)[key] == kept[key] for key in locked)
        goto(page, "history")
        page.locator(".row b", has_text="Before generate").first.wait_for()
        assert not errors
        context.close()


def draft_dataset():
    """No complete week exists (one teacher's consecutive cap), yet pre-flight
    cannot prove it, so the engine must offer a conflict-free partial draft."""
    return {
        "schema": "orarium.dataset.v1",
        "meta": {"name": "Draft check", "term": "Fall", "institution": "Synthetic"},
        "timeGrid": {"days": ["Mon"], "slots": [
            {"slot_id": i, "start": f"{8 + i:02d}:00", "end": f"{9 + i:02d}:00"} for i in range(4)],
            "labWindows": [[0, 1, 2]], "blocked": []},
        "teachers": [{"id": "T1", "name": "Teacher One", "maxWeeklyHours": 10,
                      "maxDailyHours": 5, "maxConsecutiveHours": 2}],
        "rooms": [{"id": "R1", "name": "Room 1", "type": "lecture", "capacity": 80}],
        "courses": [
            {"id": "C1", "code": "CS 1", "contactHours": 2, "type": "lecture"},
            {"id": "C2", "code": "CS 2", "contactHours": 2, "type": "lecture"}],
        "sections": [{"id": "S1", "label": "A", "program": "CS", "strength": 30, "targetDays": 1}],
        "assignments": [
            {"id": "A1", "courseId": "C1", "teacherId": "T1", "sectionIds": ["S1"]},
            {"id": "A2", "courseId": "C2", "teacherId": "T1", "sectionIds": ["S1"]}],
        "constraints": {"maxDaysPerSection": 1, "minDaysPerSection": 1,
                        "maxDailyHours": 4, "maxTeacherDailyHours": 5, "gapTarget": 1},
    }


def test_incomplete_draft_is_offered_but_never_publishable(browser):
    with studio() as url:
        context, page, errors = open_page(browser, url, draft_dataset())
        page.click("[data-next=generate]")
        page.get_by_text("no reason why a timetable would be impossible").wait_for()
        page.click("#overlayPanel [data-run]")
        page.get_by_text("An incomplete timetable was found.").wait_for(timeout=60000)
        page.click("[data-use-draft]")
        page.wait_for_selector(".week-grid", timeout=40000)
        status(page, "problems")
        # The unplaced class is listed and publishing is impossible.
        assert page.locator("[data-do=publish]").count() == 0
        goto(page, "timetable/problems")
        page.get_by_text("not placed").first.wait_for()
        assert not errors
        context.close()


def test_incomplete_draft_evidence_survives_reload_and_blocks_export(browser):
    with studio() as url:
        context, page, errors = open_page(browser, url, draft_dataset())
        page.click("[data-next=generate]")
        page.get_by_text("no reason why a timetable would be impossible").wait_for()
        page.click("#overlayPanel [data-run]")
        page.get_by_text("An incomplete timetable was found.").wait_for(timeout=60000)
        page.click("[data-use-draft]")
        page.wait_for_selector(".week-grid", timeout=40000)

        draft = saved(page)["schedule"]["draft"]
        assert len(draft["unresolved"]) == 1
        assert draft["coverage"]["placed_blocks"] < draft["coverage"]["total_blocks"]

        goto(page, "timetable/problems")
        evidence = page.locator(".draft-block").first
        evidence.wait_for()
        evidence.locator("summary").click()
        assert "possible placement" in evidence.inner_text()
        assert "consecutive" in evidence.inner_text()

        page.reload()
        page.wait_for_selector(".page-head h1")
        goto(page, "timetable/problems")
        page.locator(".draft-block").first.wait_for()
        assert saved(page)["schedule"]["draft"]["unresolved"][0]["offering"] == draft["unresolved"][0]["offering"]

        page.click("[data-do=export]")
        page.get_by_text("Some classes are not placed yet").wait_for()
        assert page.locator("#overlayPanel [data-excel]").is_disabled()
        close(page)
        assert page.locator("[data-do=publish]").count() == 0
        assert not errors
        context.close()


def test_generation_choices_are_staged_until_a_timetable_is_used(browser):
    with studio() as url:
        context, page, errors = open_page(browser, url, dataset())
        page.click("[data-next=generate]")
        page.wait_for_function(
            "document.querySelector('#genEngine')?.textContent.startsWith('Solver:')")
        assert "Solver:" in page.locator("#genEngine").inner_text()
        page.locator("summary", has_text="Scheduling priorities").click()
        page.check("input[name=preset][value=students]")
        page.check("input[name=speed][value=thorough]")
        close(page)
        page.click("[data-next=generate]")
        assert page.is_checked("input[name=speed][value=quick]")
        page.locator("summary", has_text="Scheduling priorities").click()
        assert page.is_checked("input[name=preset][value=balanced]")
        # Accepting a timetable persists the policy that produced it.
        page.check("input[name=preset][value=students]")
        page.check("input[name=speed][value=first]")
        page.click("#overlayPanel [data-run]")
        page.wait_for_selector(".week-grid", timeout=60000)
        state = saved(page)
        assert state["settings"]["speed"] == "first"
        assert state["dataset"]["constraints"]["priorities"]["gaps"] == 3
        assert not errors
        context.close()


def visiting_dataset():
    data = dataset()
    data["teachers"][2]["role"] = "visiting"
    return data


def test_generation_keeps_visiting_teachers_in_place(browser):
    with studio() as url:
        context, page, errors = open_page(browser, url, visiting_dataset(), timetable(), "timetable")
        before = placements(saved(page)["schedule"])["A4::0"]
        stamp = saved(page)["schedule"]["generatedAt"]
        page.click("[data-do=generate]")
        page.check("#keepVisiting")
        page.click("#overlayPanel [data-run]")
        page.wait_for_function(f"JSON.parse(localStorage.getItem('{KEY}')).schedule.generatedAt !== '{stamp}'",
                               timeout=60000)
        after = saved(page)["schedule"]
        assert "A4::0" in after["lockedSessions"]
        assert placements(after)["A4::0"] == before
        assert not errors
        context.close()


def test_invalid_timetable_can_be_corrected_but_never_published(browser):
    with studio() as url:
        context, page, errors = open_page(browser, url, dataset(), clashing(), "timetable")
        status(page, "problems")
        assert page.locator("[data-do=publish]").count() == 0
        page.click("[data-do=export]")
        page.get_by_text("Correct them before exporting").wait_for()
        assert page.locator("#overlayPanel [data-excel]").is_disabled()
        close(page)

        goto(page, "timetable/problems")
        page.get_by_text("has two classes").first.wait_for()
        page.click("[data-do=fix]")
        accept(page)
        status(page, "draft")

        page.click("[data-do=publish]")
        page.fill("#publishName", "Approved week")
        page.click("#overlayPanel [data-publish]")
        toast(page, "Timetable published")
        status(page, "published")

        goto(page, "timetable")
        first = saved(page)["schedule"]["sessions"][0]["id"]
        page.click(f"button[data-session='{first}']")
        page.click("[data-do=move]")
        page.locator(".week-target.is-ok").first.click()
        status(page, "changed")
        goto(page, "history")
        page.locator(".row", has_text="Approved week").get_by_text("published").wait_for()
        assert not errors
        context.close()


def test_missing_class_is_placed_without_moving_the_rest(browser):
    with studio() as url:
        partial = timetable()
        partial["sessions"] = [s for s in partial["sessions"] if s["id"] != "A4::0"]
        context, page, errors = open_page(browser, url, dataset(), partial, "timetable")
        goto(page, "timetable/problems")
        page.get_by_text("1 missing class").wait_for()
        before = placements(saved(page)["schedule"])
        page.click("[data-do=place]")
        page.get_by_text("Place missing classes").wait_for()
        accept(page)
        after_state = saved(page)
        after = placements(after_state["schedule"])
        assert "A4::0" in after
        for key in before:
            assert after[key] == before[key], key
        status(page, "draft")
        assert page.locator("[data-do=publish]").count() == 1
        assert not errors
        context.close()


def test_absence_and_closure_move_only_affected_classes(browser):
    with studio() as url:
        context, page, errors = open_page(browser, url, dataset(), timetable(), "timetable")
        status(page, "draft")
        original = saved(page)

        # The visitor only comes on Monday: no repair exists and nothing changes.
        page.click("[data-do=absence]")
        page.select_option("#absEntity", "T3")
        page.click("[data-absday=Mon]")
        page.click("#overlayPanel [data-run]")
        page.get_by_text("Nothing was changed").wait_for(timeout=40000)
        close(page)
        assert saved(page)["schedule"] == original["schedule"]
        assert saved(page)["dataset"]["teachers"] == original["dataset"]["teachers"]

        # A locked class blocks the closure until it is unlocked.
        select_class(page, "A2::0")
        page.click("[data-do=lock]")
        page.click("[data-do=clear]")
        page.click("[data-do=absence]")
        page.select_option("#absType", "room")
        page.select_option("#absEntity", "R1")
        page.click("[data-absday=Mon]")
        page.click("#overlayPanel [data-run]")
        page.get_by_text("Unlock first").wait_for()
        close(page)
        select_class(page, "A2::0")
        page.click("[data-do=lock]")
        page.click("[data-do=clear]")

        before = placements(saved(page)["schedule"])
        page.click("[data-do=absence]")
        page.select_option("#absType", "room")
        page.select_option("#absEntity", "R1")
        page.click("[data-absday=Mon]")
        page.get_by_text("2 classes affected").wait_for()
        page.click("#overlayPanel [data-run]")
        accept(page)
        state = saved(page)
        after = placements(state["schedule"])
        for key in before:
            assert (after[key] != before[key]) == (key in {"A1::0", "A2::0"}), key
        assert state["dataset"]["rooms"][0]["unavailable"][0]["day"] == "Mon"
        status(page, "draft")
        # One undo reverses the closure and the moves together.
        page.click("#undoButton")
        state = saved(page)
        assert placements(state["schedule"]) == before and not state["dataset"]["rooms"][0]["unavailable"]
        assert not errors
        context.close()


def test_data_editing_and_placing_new_classes(browser):
    with studio() as url:
        context, page, errors = open_page(browser, url, dataset(), timetable(), "data/teachers")
        page.fill("input[data-inline=maxWeeklyHours][data-id=T1]", "12")
        page.press("input[data-inline=maxWeeklyHours][data-id=T1]", "Tab")
        page.check("[data-select=T1]")
        page.check("[data-select=T2]")
        page.select_option("#bulkField", "maxDailyHours")
        page.fill("#bulkValue", "4")
        page.click("[data-bulk]")
        teachers = saved(page)["dataset"]["teachers"]
        assert teachers[0]["maxWeeklyHours"] == 12
        assert [t["maxDailyHours"] for t in teachers] == [4, 4, 5]

        page.click("[data-row=delete][data-id=T3]")
        page.click("#overlayPanel [data-confirm]")
        assert len(saved(page)["dataset"]["assignments"]) == 3
        page.click("#undoButton")
        assert len(saved(page)["dataset"]["assignments"]) == 4

        goto(page, "data/allocations")
        page.click("[data-row=edit][data-id=A1]")
        page.fill("#aPattern", "2+2")
        submit(page)
        page.get_by_text("must add up to 3 contact hours").wait_for()
        close(page)
        page.click("[data-add]")
        page.select_option("#aCourse", "C4")
        page.select_option("#aTeacher", "T1")
        page.check("#overlayPanel input[name=sections][value=S2]")
        submit(page)
        page.get_by_text("already allocated").wait_for()
        page.uncheck("#overlayPanel input[name=sections][value=S2]")
        page.check("#overlayPanel input[name=sections][value=S1]")
        submit(page)
        toast(page, "Allocation saved")
        page.select_option("#groupBy", "section")
        page.get_by_text("hours a week").first.wait_for()

        before = placements(saved(page)["schedule"])
        goto(page, "timetable")
        page.get_by_text("1 class is not placed").wait_for()
        page.click(".alert [data-do=place]")
        accept(page)
        after = placements(saved(page)["schedule"])
        assert len(after) == len(before) + 1
        assert all(after[key] == value for key, value in before.items())
        status(page, "draft")
        assert not errors
        context.close()


def test_record_forms_and_choosing_between_options(browser):
    with studio() as url:
        context, page, errors = open_page(browser, url, dataset(), route="data/teachers")
        page.click("[data-add]")
        page.fill("#tName", "Teacher Four")
        submit(page)
        goto(page, "data/rooms")
        page.click("[data-add]")
        page.fill("#rName", "Room 3")
        page.fill("#rCapacity", "40")
        submit(page)
        goto(page, "data/courses")
        page.click("[data-add]")
        page.fill("#cCode", "CS 5")
        page.fill("#cTitle", "Seminar")
        page.fill("#cHours", "1")
        submit(page)
        goto(page, "data/sections")
        page.click("[data-add]")
        page.fill("#sLabel", "CS C")
        page.fill("#sStrength", "25")
        submit(page)
        data = saved(page)["dataset"]
        assert [len(data[k]) for k in ("teachers", "rooms", "courses", "sections")] == [4, 4, 5, 3]
        assert data["courses"][-1]["contactHours"] == 1

        goto(page, "timetable")
        page.click("[data-do=generate]")
        page.get_by_text("Scheduling priorities", exact=True).click()
        page.check("#overlayPanel input[value=students]")
        page.get_by_text("More options", exact=True).click()
        page.check("#threeOptions")
        page.click("#overlayPanel [data-run]")
        page.locator("[data-use='2']").click(timeout=60000)
        toast(page, "Timetable generated")
        state = saved(page)
        assert len(state["schedule"]["sessions"]) == 5
        assert state["dataset"]["constraints"]["priorities"]["gaps"] == 3
        status(page, "draft")
        assert not errors
        context.close()


def test_availability_painting_settings_and_priorities(browser):
    with studio() as url:
        context, page, errors = open_page(browser, url, dataset(), route="availability/teachers/T1")
        first = page.locator("[data-cell='Mon|0']").bounding_box()
        last = page.locator("[data-cell='Mon|2']").bounding_box()
        page.mouse.move(first["x"] + 5, first["y"] + 5)
        page.mouse.down()
        page.mouse.move(last["x"] + 5, last["y"] + 5, steps=12)
        page.mouse.up()
        assert saved(page)["dataset"]["teachers"][0]["hardUnavailable"] == [
            {"day": "Mon", "slots": [0, 1, 2], "reason": ""}]
        page.click("[data-brush=prefer]")
        page.click("[data-cell='Tue|0']")
        assert saved(page)["dataset"]["teachers"][0]["soft"]["preferredSlots"][0]["day"] == "Tue"
        page.focus("[data-cell='Tue|1']")
        page.keyboard.press("Enter")  # painting also works from the keyboard
        assert saved(page)["dataset"]["teachers"][0]["soft"]["preferredSlots"][0]["slots"] == [0, 1]
        page.select_option("#scope", "lab")
        page.click("[data-brush=cannot]")
        page.click("[data-line=day][data-value=Wed]")
        assert saved(page)["dataset"]["teachers"][0]["typeUnavailable"]["lab"][0]["slots"] == list(range(6))

        goto(page, "availability/rooms/R1")
        page.click("[data-cell='Mon|1']")
        assert saved(page)["dataset"]["rooms"][0]["unavailable"][0]["slots"] == [1]
        goto(page, "availability/department")
        page.fill("#reason", "Meeting")
        page.click("[data-cell='Wed|5']")
        assert saved(page)["dataset"]["timeGrid"]["blocked"] == [{"day": "Wed", "slots": [5], "reason": "Meeting"}]

        goto(page, "settings")
        page.check("input[name=day][value=Thu]")
        page.get_by_text("Advanced scheduling settings", exact=True).click()
        page.select_option("#s-early", "2")
        page.click("[data-preset=students]")
        page.locator("#settingsForm button[type=submit]").click()
        page.click("#overlayPanel [data-confirm]")
        toast(page, "Settings saved")
        data = saved(page)["dataset"]
        assert data["timeGrid"]["days"] == ["Mon", "Tue", "Wed", "Thu"]
        assert data["constraints"]["earlyStartSlot"] == 2
        assert data["constraints"]["priorities"]["earlyStart"] == 3
        assert not errors
        context.close()


def test_scheduling_engine_toggles_select_and_persist_a_mode(browser):
    with studio() as url:
        context, page, errors = open_page(browser, url, dataset(), route="settings")
        page.locator("#solverSummary").wait_for()
        # Default: both engines on -> Hybrid.
        assert page.is_checked("input[name=cpsatEnabled]")
        assert page.is_checked("input[name=customEnabled]")
        assert "Hybrid" in page.text_content("#solverModeName")
        # CP-SAT off, custom on -> Orarium custom engine only.
        page.uncheck("input[name=cpsatEnabled]")
        page.wait_for_function(
            "document.querySelector('#solverModeName').textContent.includes('custom engine only')")
        page.locator("#settingsForm button[type=submit]").click()
        toast(page, "Settings saved")
        settings = saved(page)["settings"]
        assert settings["mode"] == "custom"
        assert settings["cpsatEnabled"] is False and settings["customEnabled"] is True
        # Switching both engines off is refused and nothing new is saved.
        page.uncheck("input[name=customEnabled]")
        page.wait_for_function(
            "document.querySelector('#solverModeName').textContent === 'Invalid selection'")
        page.locator("#settingsForm button[type=submit]").click()
        page.wait_for_function("document.querySelector('#formError').textContent.length > 0")
        assert "at least one scheduling engine" in page.text_content("#formError")
        assert saved(page)["settings"]["customEnabled"] is True
        # CP-SAT on, custom off -> CP-SAT only, when OR-Tools is installed.
        health = page.evaluate("fetch('/api/health').then((r) => r.json())")
        if health["ortools"]:
            page.check("input[name=cpsatEnabled]")
            page.uncheck("input[name=customEnabled]")
            page.locator("#settingsForm button[type=submit]").click()
            toast(page, "Settings saved")
            assert saved(page)["settings"]["mode"] == "cpsat"
        assert not errors
        context.close()


def test_dialogs_respond_before_the_next_frame(browser, tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text('{"teachers": [{"id": "T1", "hardUnavailable": [{"day": "Bad", "slots": [0]}]}]}')
    with studio() as url:
        context, page, errors = open_page(browser, url, dataset())
        # Slow animation frames, as on a loaded machine.
        page.evaluate("window.requestAnimationFrame = (f) => setTimeout(() => f(performance.now()), 400)")
        page.locator("[data-import], [data-next=import]").click()
        page.get_by_role("button", name="JSON dataset or updates").click()
        page.set_input_files("#quickFile", str(bad))
        page.locator("#quickText").wait_for()
        page.get_by_role("button", name="Check JSON").click()
        page.get_by_text("Nothing was changed.", exact=False).wait_for(timeout=5000)
        assert errors == []
        context.close()


def test_json_import_excel_export_and_print(browser, tmp_path):
    with studio() as url:
        context, page, errors = open_page(browser, url, dataset(), timetable(), "data/rooms")
        page.locator("[data-import], [data-next=import]").click()
        page.get_by_role("button", name="JSON dataset or updates").click()
        assert page.locator('#quickFile').get_attribute('accept') == '.json,application/json'
        page.get_by_text('JSON schema and field guide').click()
        assert page.get_by_text('Build your JSON').is_visible()
        page.locator('#quickText').fill(json.dumps({"rooms": [{"id": "R1", "capacity": 90}]}))
        page.get_by_role('button', name='Check JSON').click()
        page.get_by_role('button', name='Apply changes').click()
        toast(page, 'JSON data applied')
        assert saved(page)['dataset']['rooms'][0]['capacity'] == 90

        goto(page, "timetable")
        status(page, "draft")
        page.click("[data-do=export]")
        with page.expect_download() as download:
            page.click("#overlayPanel [data-excel]:not([disabled])")
        target = tmp_path / "timetable.xlsx"
        download.value.save_as(target)
        exported = {s["name"]: s["rows"] for s in read_workbook(target.read_bytes())}
        assert list(exported) == ["Department", "Sections", "Teachers", "Rooms", "Class list", "Summary"]
        assert len(exported["Class list"]) == 1 + 7  # one row per section of each class

        page.evaluate("window.print = () => { window.printed = true; }")
        page.select_option("#printView", "section")
        page.select_option("#printEntity", "")
        page.click("#overlayPanel [data-print]")
        page.wait_for_function("window.printed === true")
        assert page.locator("#printRoot .print-page").count() == 2
        assert "Draft" in page.locator("#printRoot").inner_html()
        page.emulate_media(media="print")
        assert page.locator("#printRoot table").first.is_visible()
        assert not page.locator("#view").is_visible()
        page.pdf(path=str(tmp_path / "print.pdf"), prefer_css_page_size=True)
        assert (tmp_path / "print.pdf").stat().st_size > 1000
        assert not errors
        context.close()


def test_versions_compare_restore_backup_semester_and_recovery(browser, tmp_path):
    with studio() as url:
        context, page, errors = open_page(browser, url, dataset(), timetable(), "history")
        page.fill("#versionName", "Approved")
        page.click("[data-save]")
        toast(page, "Version saved")

        goto(page, "data/teachers")
        page.click("[data-row=edit][data-id=T1]")
        page.fill("#tWeekly", "12")
        submit(page)

        goto(page, "history")
        approved = page.locator("#compareA option", has_text="Approved").get_attribute("value")
        page.select_option("#compareA", approved)
        page.click("[data-compare]")
        page.get_by_text("1 changed (T1)").wait_for()
        page.locator(".row", has_text="Approved").locator("[data-restore]").click()
        page.click("#overlayPanel [data-confirm]")
        toast(page, "Version restored")
        state = saved(page)
        assert state["dataset"]["teachers"][0]["maxWeeklyHours"] == 15
        assert state["schedule"]["sessions"] == timetable()["sessions"]

        with page.expect_download() as download:
            page.click("[data-backup]")
        backup = tmp_path / "backup.json"
        download.value.save_as(backup)
        assert any(v["name"] == "Approved" for v in json.loads(backup.read_text())["versions"])
        page.set_input_files("[data-upload]", str(backup))
        toast(page, "Backup restored")

        page.click("[data-new-semester]")
        page.fill("#semesterName", "Spring")
        page.uncheck("#keepAllocations")
        page.click("#overlayPanel [data-create]")
        toast(page, "New semester started")
        state = saved(page)
        assert state["dataset"]["meta"]["term"] == "Spring"
        assert state["dataset"]["assignments"] == [] and state["schedule"] is None
        page.locator(".row b", has_text="Fall · final").first.wait_for()
        page.wait_for_timeout(3200)  # automatic snapshot
        assert not errors
        context.close()

    # A restarted server and a browser with no storage recover the latest work.
    with studio() as url:
        context, page, errors = open_page(browser, url)
        toast(page, "Work restored from the latest saved version")
        assert saved(page)["dataset"]["meta"]["term"] == "Spring"
        assert not errors
        context.close()


def test_sample_department_and_phone_layout(browser):
    with studio() as url:
        context, page, errors = open_page(browser, url, viewport=(390, 800))
        for route in ("home", "data/teachers", "data/allocations", "availability/teachers", "timetable",
                      "timetable/quality", "history", "settings"):
            goto(page, route)
            page.wait_for_timeout(100)
            assert page.evaluate("document.documentElement.scrollWidth") <= 391, route
        goto(page, "timetable")
        assert page.locator(".agenda").is_visible()
        assert not page.locator(".timetable-main .week-shell").is_visible()
        assert not errors
        context.close()


def test_university_workbook_import_previews_and_keeps_source_exceptions(browser, tmp_path):
    from orarium_engine.xlsx import write_workbook

    header = ["Course Code", "Course Title", "Status", "Cr. Hrs", "Resource Person",
              "", "Mon", "Tue", "Wed", "Thu", "Fri"]
    source = write_workbook([
        {"name": "BSAI", "rows": [header,
            ["Course Code", "Semester 1 A", "", "", "", "Course/Lab"],
            ["CSL 114", "Computing Lab", "R", 1, "Teacher One", "Lab", "8:30-11:25(NW-L)"],
            ["FYP 400", "Final Year Project", "R", 3, "Teacher One", "Project"]]},
        {"name": "MSAI", "rows": [header,
            ["Course Code", "Semester 1 A", "", "", "", "Course/Lab"],
            ["CSC 701", "Research Methods", "V", 3, "Teacher Two", "Course", "6:00-9:00(F4)"]]},
    ])
    path = tmp_path / "university.xlsx"
    path.write_bytes(source)
    with studio() as url:
        context, page, errors = open_page(browser, url, dataset(), timetable())
        page.locator("[data-import], [data-next=import]").click()
        page.get_by_role("button", name="University timetable workbook").click()
        page.set_input_files("#departmentWorkbook", str(path))
        page.get_by_role("button", name="Check workbook").click()
        page.get_by_text("1 sections · 1 faculty · 1 courses · 1 rooms · 1 allocations").wait_for()
        assert saved(page)["dataset"]["meta"]["term"] == "Fall"
        page.get_by_role("button", name="Import workbook").click()
        toast(page, "University workbook imported")
        result = saved(page)
        assert result["dataset"]["sections"][0]["program"] == "BSAI"
        assert result["dataset"]["courses"][0]["type"] == "lab"
        assert result["schedule"]["sessions"][0]["duration"] == 3
        review = result["dataset"]["meta"]["importReview"]
        assert review["skippedSheets"] == ["MSAI"]
        assert any("FYP 400" in issue for issue in review["issues"])
        assert not errors
        context.close()


def test_faculty_requests_review_preserves_locks_and_other_classes(browser, tmp_path):
    with studio() as url:
        context, page, errors = open_page(browser, url, dataset(), timetable(), "faculty/teacher/T1")
        page.get_by_text("3 of 3 teaching hours placed").wait_for()
        goto(page, "timetable")
        select_class(page, "A1::0")
        page.click("[data-do=lock]")
        goto(page, "faculty/teacher/T1")
        before = saved(page)
        page.click("[data-class-request='A1::0']")
        page.fill("#facultyReason", "Class change requested by the instructor")
        page.get_by_role("button", name="Submit request").click()
        toast(page, "Request submitted")
        assert placements(saved(page)["schedule"]) == placements(before["schedule"])
        page.get_by_role("link", name="Requests").click()
        page.get_by_role("button", name="Review").click()
        toast(page, "This class is locked")
        page.get_by_role("button", name="Decline", exact=True).click()
        page.get_by_role("button", name="Decline request", exact=True).click()
        page.get_by_text("Declined", exact=True).wait_for()

        goto(page, "faculty/teacher/T1")
        page.click("[data-class-request='A1::1']")
        page.fill("#facultyReason", "Please find another time")
        page.get_by_role("button", name="Submit request").click()
        page.get_by_role("link", name="Requests").click()
        page.get_by_role("button", name="Review").click()
        page.get_by_role("button", name="Approve and move class").click()
        page.get_by_text("Approved", exact=True).wait_for()
        updated = saved(page)
        assert updated["schedule"]["lockedSessions"] == ["A1::0"]
        old, new = placements(before["schedule"]), placements(updated["schedule"])
        assert {key for key in old if old[key] != new[key]} == {"A1::1"}
        page.reload()
        page.get_by_text("Approved", exact=True).wait_for()
        goto(page, "faculty/teacher/T1")
        page.get_by_role("button", name="Export timetable").click()
        with page.expect_download() as download:
            page.locator("#overlayPanel [data-excel]:not([disabled])").click()
        path = tmp_path / "teacher.xlsx"
        download.value.save_as(path)
        rows = next(sheet["rows"] for sheet in read_workbook(path.read_bytes()) if sheet["name"] == "Class list")
        assert {row[4] for row in rows[1:]} == {"Teacher One"}
        assert not errors
        context.close()


def test_faculty_availability_approval_with_hard_period_repairs_only_affected_class(browser):
    with studio() as url:
        context, page, errors = open_page(browser, url, dataset(), timetable(), "faculty/teacher/T2")
        page.get_by_text("5 of 5 teaching hours placed").wait_for()
        page.get_by_role("button", name="Request availability changes").click()
        page.select_option("#facultyScope", "lab")
        page.click("#overlayPanel [data-cell='Tue|3']")
        page.fill("#facultyReason", "Visiting lab supervision")
        page.get_by_role("button", name="Submit request").click()
        toast(page, "Request submitted")
        before = saved(page)
        assert "typeUnavailable" not in before["dataset"]["teachers"][1]
        page.get_by_role("link", name="Requests").click()
        page.get_by_role("button", name="Review").click()
        page.get_by_role("heading", name="Approve availability with repair").wait_for()
        accept(page)
        updated = saved(page)
        assert updated["dataset"]["teachers"][1]["typeUnavailable"] == {"lab": [{"day": "Tue", "slots": [3], "reason": ""}]}
        old, new = placements(before["schedule"]), placements(updated["schedule"])
        assert {key for key in old if old[key] != new[key]} == {"A3::0"}
        assert updated["dataset"]["teacherRequests"][0]["status"] == "approved"
        assert not errors
        context.close()


def test_teacher_form_saves_and_clears_availability_and_preferences(browser):
    with studio() as url:
        context, page, errors = open_page(browser, url, dataset(), timetable(), "data/teachers")
        page.click("[data-add]")
        page.fill("#tName", "Teacher Five")
        page.click("#teacherGrid [data-cell='Mon|0']")
        page.click("#overlayPanel [data-brush=avoid]")
        page.click("#teacherGrid [data-cell='Tue|1']")
        page.select_option("#teacherScope", "lab")
        page.click("#overlayPanel [data-brush=prefer]")
        page.click("#teacherGrid [data-cell='Wed|2']")
        submit(page)
        toast(page, "Teacher saved")
        teacher = next(t for t in saved(page)["dataset"]["teachers"] if t["name"] == "Teacher Five")
        assert teacher["hardUnavailable"][0]["slots"] == [0]
        assert teacher["soft"]["avoidSlots"][0]["slots"] == [1]
        assert teacher["soft"]["typePrefer"]["lab"][0]["slots"] == [2]
        page.locator(f"[data-row=edit][data-id='{teacher['id']}']").click()
        page.click("#overlayPanel [data-brush=clear]")
        page.click("#teacherGrid [data-cell='Tue|1']")
        submit(page)
        teacher = next(t for t in saved(page)["dataset"]["teachers"] if t["name"] == "Teacher Five")
        assert teacher["soft"]["avoidSlots"] == []
        assert teacher["hardUnavailable"][0]["slots"] == [0]
        assert teacher["soft"]["typePrefer"]["lab"][0]["slots"] == [2]
        page.locator(f"[data-row=delete][data-id='{teacher['id']}']").click()
        page.click("#overlayPanel [data-confirm]")
        assert all(t["name"] != "Teacher Five" for t in saved(page)["dataset"]["teachers"])
        assert not errors
        context.close()


def test_quick_add_schema_and_allocation_navigation(browser, tmp_path):
    with studio() as url:
        context, page, errors = open_page(browser, url, dataset(), timetable(), "data/teachers")
        page.get_by_role("button", name="Quick add JSON").click()
        with page.expect_download() as download:
            page.get_by_role("button", name="Download JSON schema").click()
        path = tmp_path / "schema.json"
        download.value.save_as(path)
        schema = json.loads(path.read_text())
        assert set(schema["properties"]) == {"teachers", "sections", "courses", "rooms", "assignments"}
        assert schema["properties"]["teachers"]["items"]["required"] == ["id"]
        page.get_by_role("button", name="Insert example").click()
        page.get_by_role("button", name="Check JSON").click()
        page.get_by_text("Ready to import.").wait_for()
        close(page)
        page.locator("a[data-route=allocations]").click()
        page.get_by_role("heading", name="Academic data").wait_for()
        page.wait_for_selector('a[data-route=allocations][aria-current="page"]')
        assert not errors
        context.close()


def test_dataset_menu_copy_and_fresh_start_backup(browser):
    with studio() as url:
        context, page, errors = open_page(browser, url, dataset(), timetable())
        page.evaluate("Object.defineProperty(navigator, 'clipboard', {value: {writeText: async text => { window.copiedExample = text; }}, configurable: true})")
        page.click('#termSwitch')
        page.get_by_role('button', name='Copy example JSON').click()
        example = json.loads(page.evaluate('window.copiedExample'))
        assert set(example) == {'teachers', 'sections', 'courses', 'rooms', 'assignments'}
        page.get_by_role('button', name='Start fresh with empty data').click()
        page.route('**/api/versions', lambda route: route.fulfill(status=500, body='Backup failed'))
        page.locator('#overlayPanel [data-confirm]').click()
        toast(page, 'Could not replace the data')
        assert len(saved(page)['dataset']['teachers']) == 3
        assert saved(page)['schedule'] is not None
        page.unroute('**/api/versions')
        page.click('#termSwitch')
        page.get_by_role('button', name='Start fresh with empty data').click()
        page.locator('#overlayPanel [data-confirm]').click()
        toast(page, 'Records emptied')
        result = saved(page)
        assert all(result['dataset'][key] == [] for key in ('teachers', 'sections', 'courses', 'rooms', 'assignments'))
        assert result['schedule'] is None
        versions = page.request.get(url.removesuffix('/frontend/') + '/api/versions').json()['versions']
        assert any(v['name'].startswith('Before emptying') for v in versions)
        assert not errors
        context.close()
