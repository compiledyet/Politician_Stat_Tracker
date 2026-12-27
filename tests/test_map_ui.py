import csv

import httpx
import pytest
from PySide6.QtCore import QPointF, Qt
from PySide6.QtTest import QTest

from politician_stat_tracker import mapdata, officials
from politician_stat_tracker.election import COLOURS
from politician_stat_tracker.keys import CIVICGRID, OPEN_STATES
from politician_stat_tracker.mapdata import atlas
from politician_stat_tracker.net import SyncError
from politician_stat_tracker.store import Store
from politician_stat_tracker.ui import map_page, official_profile
from test_map import HOUSTON, IDS, PEOPLE, SQUARE, answering, archive, shapefile
from test_ui import app, no_download, wait_for, window  # noqa: F401


MINNEAPOLIS = "2743000"


@pytest.fixture
def page(app, window, monkeypatch):  # noqa: F811
    """The Map tab with Texas data stored and outlines for Houston."""
    monkeypatch.setattr(officials, "MIN_LEGISLATORS", 4)
    officials.sync_people(window.db_path, client=answering(
        lambda r: httpx.Response(200, content=archive(PEOPLE))))
    mapdata.sync_outlines(window.db_path, "TX", answering(
        lambda r: httpx.Response(200, content=shapefile([(HOUSTON, [SQUARE])]))))
    for name in ("sync_people", "sync_outlines", "sync_leader"):
        monkeypatch.setattr(map_page, name, no_download)
    monkeypatch.setattr(official_profile, "sync_state_bills", no_download)
    window.show()
    window.sections.setCurrentIndex(1)
    return window.map_page


def go(page, *codes):
    for code in codes:
        page.go_to(atlas().places[code])


def trail(page):
    widgets = [page.trail.itemAt(i).widget() for i in range(page.trail.count())]
    return [w.text() for w in widgets if w.text() != "›"]


def officials_shown(page):
    return [o.name for o in page.table.records.records]


def open_official(page, name):
    page.table.selectRow(officials_shown(page).index(name))
    page._open_official()


def click_area(page, code):
    area = page.map.areas[code]
    path = area.path()
    point = next(p for p in (path.pointAtPercent(0.0), path.boundingRect().center())
                 if path.contains(p) and p != path.pointAtPercent(0.0))
    spot = page.map.mapFromScene(area.mapToScene(point))
    QTest.mouseClick(page.map.viewport(), Qt.MouseButton.LeftButton, pos=spot)


def test_the_map_is_only_built_when_opened(window):  # noqa: F811
    assert window.map_page is None


def test_clicking_drills_down_and_the_trail_leads_back(page):
    assert len(page.map.areas) == 51  # the states and D.C.
    click_area(page, "TX")
    assert page.place.id == "TX" and len(page.map.areas) == 254
    click_area(page, "48201")
    assert trail(page) == ["United States", "Texas", "Harris County"]
    go(page, HOUSTON)
    assert page.map.areas[HOUSTON].chosen
    assert trail(page)[-1] == "Houston"
    page.trail.itemAt(2).widget().click()
    assert page.place.id == "TX"


def test_each_state_is_hit_only_inside_its_own_outline(page):
    for code, area in page.map.areas.items():
        box = area.path().boundingRect()
        inside = next(p for x in range(1, 20) for y in range(1, 20)
                      if area.path().contains(p := QPointF(box.x() + box.width() * x / 20,
                                                           box.y() + box.height() * y / 20)))
        assert page.map.scene().items(inside)[0].code == code


def test_every_state_and_territory_can_be_drawn(page):
    for place in atlas().inside(None):
        page.go_to(place)
        assert page.map.areas, place.name


def test_a_drag_is_not_a_click(page):
    view, spot = page.map.viewport(), page.map.viewport().rect().center()
    QTest.mousePress(view, Qt.MouseButton.LeftButton, pos=spot)
    spot.setX(spot.x() + 60)
    QTest.mouseMove(view, spot)
    QTest.mouseRelease(view, Qt.MouseButton.LeftButton, pos=spot)
    assert page.place is None


def test_zoom_stays_within_limits(page):
    page.map.zoom_by(1e9)
    assert page.map._zoom == 40
    page.map.zoom_by(1e-9)
    assert page.map._zoom == 1


def test_the_map_can_be_used_from_the_keyboard(page):
    page.search.setText("houston tx")
    QTest.keyClick(page.search, Qt.Key.Key_Return)
    assert page.place.id == HOUSTON
    assert page.county.name == "Harris County"
    page.go_to(None)
    page.places.selectRow(0)
    QTest.keyClick(page.places, Qt.Key.Key_Return)
    assert page.place.name == "Alabama"


def test_the_second_half_of_a_double_click_opens_nothing(page):
    page.places.selectRow(0)
    page.places._mouse(None)  # right after the list appeared
    assert page.place is None


def test_a_search_without_matches_does_nothing(page):
    page.search.setText("zzzz")
    QTest.keyClick(page.search, Qt.Key.Key_Return)
    assert page.place is None and page.places.records.rowCount() == 0


def test_officials_are_grouped_by_level(page):
    go(page, HOUSTON)
    levels = [o.level for o in page.table.records.records]
    assert levels == sorted(levels, key=["Federal", "State", "Local"].index)
    assert officials_shown(page)[-1] == "Houston Mayor"
    assert "Council members" in page.notes.text()


def test_export_includes_source_and_date(page, tmp_path):
    go(page, "TX")
    page.table.write_csv(tmp_path / "out.csv")
    rows = list(csv.DictReader((tmp_path / "out.csv").open(encoding="utf-8-sig", newline="")))
    auditor = next(r for r in rows if r["Name"] == "Auditor Old")
    assert auditor["Source"] == "Open States" and auditor["Checked"]
    assert "ended" in auditor["Note"]


def test_a_member_of_congress_opens_in_the_congress_tab(window, page):  # noqa: F811
    window.search.setText("cantwell")
    go(page, "TX")
    open_official(page, next(m.name for m in window.members if m.seat == "TX-07"))
    assert window.sections.currentIndex() == 0
    assert window.selected.seat == "TX-07"
    assert window.table.current_record() is window.selected


def test_profiles_hide_tabs_without_data(page):
    go(page, HOUSTON)
    open_official(page, "Overlaps")
    tabs = page.profile.tabs
    assert [tabs.tabText(i) for i in range(3) if tabs.isTabVisible(i)] == [
        "Overview", "Bills", "Committees"]
    tabs.setCurrentWidget(page.profile.committees)
    assert page.profile.committees.table.records.rowCount() == 1
    page.profile.back_button.click()
    open_official(page, "Houston Mayor")
    assert [i for i in range(3) if tabs.isTabVisible(i)] == [0]
    assert "no free national source" in page.profile.note.text()


def test_state_bills_need_their_own_key(app, window, page, monkeypatch):  # noqa: F811
    window.keys.save("main")
    go(page, HOUSTON)
    open_official(page, "Overlaps")
    bills = page.profile.bills
    page.profile.tabs.setCurrentWidget(bills)
    bills._update_if_stale()
    assert "need a free API key" in bills.status.text()

    def fake(db, state, person_id, key, report):
        assert (state, person_id, key) == ("TX", IDS[3], "k")
        with Store(db) as store:
            store.put_cache(f"state-bills:{person_id}", {"total": 1, "bills": [{
                "session": "89R", "number": "SB 1", "title": "T", "introduced": "",
                "action_date": "", "action": "", "role": "Sponsor", "url": "https://x"}]})

    monkeypatch.setattr(official_profile, "sync_state_bills", fake)
    window.keys.save("k", OPEN_STATES.slot)
    bills._update_if_stale()
    wait_for(app, lambda: bills.table.records.rowCount() == 1)


def test_civicgrid_is_asked_only_about_towns_without_a_known_mayor(
        app, window, page, monkeypatch):  # noqa: F811
    asked = []

    def fake(db, place, key):
        asked.append(place.name)
        with Store(db) as store:
            store.put_cache(f"civicgrid:{place.id}", {
                "name": "New Mayor", "title": "Mayor", "verified": "2026-12-01", "url": ""})

    monkeypatch.setattr(map_page, "sync_leader", fake)
    austin = atlas().named("TX", "austin")
    page.go_to(austin)
    page._look_up_leader()
    assert not asked and page.key_button.isVisibleTo(page)
    assert "⚠ Austin Mayor" in [page._name(o) for o in page.table.records.records]
    window.keys.save("k", CIVICGRID.slot)
    page.keys_changed()
    wait_for(app, lambda: "New Mayor" in officials_shown(page))
    assert "Austin Mayor" not in officials_shown(page)
    assert not page.key_button.isVisibleTo(page)
    go(page, HOUSTON)
    page._look_up_leader()
    assert asked == ["Austin"]


def test_failed_downloads_are_explained(app, page, monkeypatch):  # noqa: F811
    def fail(*args):
        raise SyncError("Could not reach the Census Bureau.")

    monkeypatch.setattr(map_page, "sync_outlines", fail)
    go(page, "42091")
    wait_for(app, lambda: "Could not reach" in page.status.text())
    assert "list below already works" in page.map_note.text()
    assert page.places.records.rowCount() > 50


def test_states_and_counties_have_the_colour_of_the_party_that_won(page):
    go(page, "TX")
    page.go_to(None)
    assert page.map.areas["TX"].brush().color().name() == COLOURS["D"]
    assert page.map.areas["WY"].brush().color().name() == COLOURS["R"]
    assert "U.S. Senate, 2026" in page.map.areas["TX"].toolTip()
    assert "governor" in page.legend.text() and "Democratic" in page.legend.text()
    go(page, "TX")
    assert page.map.areas["48201"].brush().color().name() == COLOURS["D"]  # Harris
    assert page.map.areas["48269"].brush().color().name() == COLOURS["R"]  # King
    assert "in each county, November 2026" in page.legend.text()
    go(page, "48201")
    assert "no color" in page.legend.text()  # Texas has no results by town


def test_a_chosen_town_keeps_its_party_colour(page):
    mapdata.sync_outlines(page.db_path, "MN", answering(
        lambda r: httpx.Response(200, content=shapefile([(MINNEAPOLIS, [SQUARE])]))))
    go(page, "27053", MINNEAPOLIS)
    area = page.map.areas[MINNEAPOLIS]
    assert area.brush().color().name() == COLOURS["D"]
    assert area.pen().color().name() == "#ffffff" and area.pen().width() == 3
    assert "in each town" in page.legend.text() and "88.9%" in area.toolTip()
    go(page, "27053")
    assert area.pen().width() == 1


def test_pointing_at_a_coloured_area_keeps_its_colour_afterwards(page):
    area = page.map.areas["TX"]
    area.hoverEnterEvent(None)
    assert area.brush().color().name() != COLOURS["D"]
    area.hoverLeaveEvent(None)
    assert area.brush().color().name() == COLOURS["D"]
