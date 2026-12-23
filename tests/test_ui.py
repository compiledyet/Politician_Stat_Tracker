import csv
import time

import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QColor, QMouseEvent, QPixmap
from PySide6.QtWidgets import QApplication

from conftest import load
from politician_stat_tracker.keys import KeyRing, TestResult
from politician_stat_tracker.net import SyncError
from politician_stat_tracker.sync import sync_members
from politician_stat_tracker import votes
from politician_stat_tracker.ui import bills, donors, main_window, photo, setup_dialog, theme
from politician_stat_tracker.ui import finances as finances_ui
from politician_stat_tracker.ui.finances import StatementDialog
from politician_stat_tracker.ui.main_window import MainWindow
from politician_stat_tracker.ui.setup_dialog import SetupDialog
from politician_stat_tracker.store import Store
from test_votes import house_xml, parse_house


@pytest.fixture(scope="session")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(app, tmp_path, serve, monkeypatch):
    monkeypatch.setattr(photo, "fetch_photo", lambda folder, member_id: None)
    db = tmp_path / "tracker.db"
    sync_members(db, serve())
    win = MainWindow(db, KeyRing(None))
    yield win
    win.close()


def wait_for(app, condition):
    deadline = time.monotonic() + 5
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        app.processEvents()
        time.sleep(0.005)


def names(window):
    return [m.sort_name.split(",")[0] for m in window.table.records.records]


def choose(box, value):
    box.setCurrentIndex(box.findData(value))


def test_list_is_sorted_by_last_name(window):
    assert names(window) == sorted(names(window))
    assert window.count.text() == "11 members"


@pytest.mark.parametrize("text, expected", [
    ("velazquez", ["Velázquez"]), ("TX-07", ["Fletcher"]), ("washing", ["Cantwell"]),
    ("maria cant", ["Cantwell"]), ("zzz", []),
])
def test_search(window, text, expected):
    window.search.setText(text)
    assert names(window) == expected


def test_filters_combine(window):
    choose(window.chamber, "Senate")
    choose(window.committee, "SSFI")
    assert names(window) == ["Cantwell", "Sanders"]
    choose(window.party, "Independent")
    assert names(window) == ["Sanders"]
    choose(window.status, False)
    assert names(window) == []


def test_selection_survives_filtering_sorting_and_reload(window):
    window.search.setText("cantwell")
    window.table.selectRow(0)
    assert window.name_label.text() == "Maria Cantwell"
    window.search.clear()
    window.table.sortByColumn(2, Qt.SortOrder.DescendingOrder)
    window.reload()
    assert window.selected.id == "C000127"
    row = window.table.selectionModel().currentIndex().row()
    assert window.table.records.records[row].id == "C000127"


def test_selected_member_stays_in_view_when_search_is_cleared(window):
    window.resize(1000, 420)  # too short to show all 11 rows
    window.show()
    window.search.setText("velazquez")
    window.table.selectRow(0)
    window.search.clear()
    index = window.table.selectionModel().currentIndex()
    assert index.row() == 10
    assert window.table.viewport().rect().contains(window.table.visualRect(index).center())


def test_csv_export(window, tmp_path):
    path = tmp_path / "out.csv"
    window.table.write_csv(path)
    rows = list(csv.reader(path.open(encoding="utf-8-sig", newline="")))
    assert rows[0] == ["Name", "Party", "Seat"]
    assert len(rows) == 12
    assert any("Velázquez" in r[0] for r in rows)


def test_refresh_updates_the_list(app, window, serve, monkeypatch):
    fewer = [r for r in load("legislators-current") if r["id"]["bioguide"] != "F000468"]
    monkeypatch.setattr(
        main_window, "sync_members", lambda db: sync_members(db, serve(legislators_current=fewer))
    )
    window.refresh()
    assert not window.refresh_button.isEnabled()
    wait_for(app, lambda: not window.syncing)
    assert window.count.text() == "10 members"
    choose(window.status, False)
    assert names(window) == ["Fletcher"]


def test_failed_refresh_keeps_data_and_explains(app, window, monkeypatch):
    def fail(db):
        raise SyncError("Could not reach the member data source.")

    monkeypatch.setattr(main_window, "sync_members", fail)
    window.refresh()
    wait_for(app, lambda: not window.syncing)
    assert "Could not reach" in window.sync_label.text()
    assert "as of" in window.sync_label.text()
    assert window.count.text() == "11 members"


def test_one_key_is_tested_on_both_sites_and_saved_once(app, monkeypatch):
    tried = []

    def fake(service, key):
        tried.append((service.id, key))
        return TestResult.OK if service.id == "congress" else TestResult.REJECTED

    monkeypatch.setattr(setup_dialog, "test_key", fake)
    ring = KeyRing(None)
    dialog = SetupDialog(ring)
    dialog.show()
    dialog.input.setText(" abc ")
    dialog.test()
    wait_for(app, lambda: "OpenFEC" in dialog.status.text())
    assert dialog.status.text() == "Congress.gov: key works.\nOpenFEC: key was rejected."
    assert dialog.status.height() >= dialog.status.heightForWidth(dialog.status.width())
    assert tried == [("congress", "abc"), ("fec", "abc")]
    dialog.save()
    assert ring.get()[0] == "abc"


def test_saving_an_empty_box_keeps_the_key(app):
    ring = KeyRing(None)
    ring.save("abc")
    SetupDialog(ring).save()
    assert ring.get()[0] == "abc"


def open_tab(window, title, search):
    window.search.setText(search)
    window.table.selectRow(0)
    index = next(i for i in range(window.tabs.count()) if window.tabs.tabText(i) == title)
    window.tabs.setCurrentIndex(index)
    return window.tabs.widget(index)


def no_download(*args, **kwargs):
    raise AssertionError("nothing should be downloaded")


def test_bills_tab_without_a_key_offers_setup(window, monkeypatch):
    monkeypatch.setattr(bills, "sync_bills", no_download)
    tab = open_tab(window, "Bills", "cantwell")
    tab._update_if_stale()
    assert "need a free API key" in tab.status.text()
    assert not tab.key_button.isHidden()


def test_bills_tab_loads_for_the_member_and_links(app, window, monkeypatch):
    def fake(db, bioguide, key, report):
        assert key == "k"
        row = {"congress": 119, "type": "S", "title": "T", "introduced": "2025-02-01",
               "action_date": "", "action": ""}
        with Store(db) as store:
            store.put_cache(f"bills:{bioguide}", {
                "sponsored": [{**row, "number": "9"}, {**row, "number": "10"}], "cosponsored": []})

    monkeypatch.setattr(bills, "sync_bills", fake)
    window.keys.save("k")
    tab = open_tab(window, "Bills", "cantwell")
    wait_for(app, lambda: tab.table.records.rowCount() == 2)
    assert "(2)" in tab.which.itemText(0)
    tab.table.sortByColumn(1, Qt.SortOrder.AscendingOrder)
    assert [b["number"] for b in tab.table.records.records] == ["9", "10"]  # by number, not text
    tab.table.selectRow(0)
    assert tab.table.current_link().endswith("/119th-congress/senate-bill/9")
    assert tab.table.open_button.isEnabled()


def test_partial_bills_are_marked_and_keep_the_users_place(window):
    row = {"congress": 119, "type": "S", "title": "T", "introduced": "2025-02-01",
           "action_date": "", "action": ""}
    rows = [{**row, "number": str(n)} for n in range(3)]
    tab = open_tab(window, "Bills", "cantwell")
    window.store.put_cache("bills:C000127", {
        "sponsored": rows[:2], "cosponsored": [], "complete": False})
    tab.display(window.selected)
    assert "(2 so far)" in tab.which.itemText(0)
    assert tab.synced_at(window.selected) is None
    tab.table.selectRow(1)
    chosen = tab.table.current_record()
    window.store.put_cache("bills:C000127", {
        "sponsored": rows, "cosponsored": [], "complete": True})
    tab.display(window.selected)
    assert "(3)" in tab.which.itemText(0)
    assert tab.table.current_record() == chosen


def test_failed_section_update_is_shown_and_can_be_retried(app, window, monkeypatch):
    def fail(db, bioguide, key, report):
        raise SyncError("Congress.gov is limiting requests right now.")

    monkeypatch.setattr(bills, "sync_bills", fail)
    window.keys.save("k")
    tab = open_tab(window, "Bills", "cantwell")
    wait_for(app, lambda: "limiting requests" in tab.status.text())
    assert tab.update_button.isEnabled()

    monkeypatch.setattr(bills, "sync_bills", no_download)
    tab.show_member(window.selected)
    tab._update_if_stale()  # too soon after a failure to try again by itself
    assert not tab._running


def test_votes_tab_filters_and_summary(window, monkeypatch):
    monkeypatch.setattr(votes, "sync_votes", no_download)
    made = [
        parse_house(house_xml(casts=[("F000468", cast)], question=question), 2025, n)
        for n, (cast, question) in enumerate([
            ("Yea", "On Passage"), ("Present", "On Passage"), ("Not Voting", "On Passage"),
            ("No", "On Agreeing to the Amendment")], 1)
    ]
    window.store.save_votes(made)
    tab = open_tab(window, "Votes", "TX-07")
    assert "Incomplete" in tab.summary.text()
    assert "4 roll-call votes: Present (abstained) 1 (25.0%)" in tab.summary.text()
    assert "Not voting 1 (25.0%)" in tab.summary.text()
    tab.kind.setCurrentIndex(1)
    assert tab.table.records.rowCount() == 3
    tab.choice.setCurrentIndex(tab.choice.findText("Not Voting"))
    assert [cast for _, cast in tab.table.records.records] == ["Not Voting"]


def test_committees_tab_shows_roles_without_a_key(window):
    tab = open_tab(window, "Committees", "cantwell")
    roles = {c["code"]: c["title"] for c in tab.committees.records.records}
    assert roles == {"SSCM": "Ranking Member", "SSFI": None}
    assert "Subcommittees:" in tab.about.text()
    assert tab.details.tabText(1) == "Recently referred bills"  # not "(0)" before a download
    window.store.put_cache("referrals:SSCM", [])
    tab.show_member(window.selected)
    tab.committees.selectRow([c["code"] for c in tab.committees.records.records].index("SSCM"))
    assert tab.details.tabText(1) == "Recently referred bills (0)"
    tab = open_tab(window, "Committees", "TX-07")
    assert "No committee assignments" in tab.about.text()


def test_donors_tab_shows_five_and_explains_ties(window, monkeypatch):
    monkeypatch.setattr(donors, "sync_donors", no_download)
    groups = [{"id": f"C{n}", "name": f"PAC {n}", "kind": "PAC", "total": 10000.0, "count": 2}
              for n in range(8)]
    window.store.put_cache("donors:F000468", {
        "election": 2026, "periods": [2026], "campaigns": ["FLETCHER FOR CONGRESS"],
        "committees": groups, "employers": [{"name": "RICE", "total": 8300.0, "count": 5}]})
    tab = open_tab(window, "Donors", "TX-07")
    assert "2026 House campaign, money received 2025–2026" in tab.campaign.text()
    assert tab.committees.records.rowCount() == 5
    assert tab.ties.text() == "3 more gave the same amount as fifth place ($10,000)."
    assert tab.employer_ties.isHidden()
    tab.show_all.setChecked(True)
    assert tab.committees.records.rowCount() == 8
    tab.committees.selectRow(0)
    assert tab.committees.current_link().startswith("https://www.fec.gov/data/committee/C")


def test_donors_tab_for_a_member_without_a_campaign(window, monkeypatch):
    monkeypatch.setattr(donors, "sync_donors", no_download)
    window.store.put_cache("donors:G000608", donors.EMPTY)
    choose(window.state, "SC")
    tab = open_tab(window, "Donors", "")
    assert "no Senate campaign" in tab.campaign.text()


def finance_report(state, trades=(), kind="Trade report", id="1"):
    return {"id": id, "kind": kind, "filed": "2026-06-03", "url": "https://example.gov/" + id,
            "state": state, "trades": list(trades)}


def test_finances_tab_says_when_reports_are_missing(window, monkeypatch):
    monkeypatch.setattr(finances_ui, "sync_house", no_download)
    base = {"action": "Sale", "ticker": "", "owner": "Self", "status": "New", "note": ""}
    trades = [{**base, "day": "2026-05-04", "asset": "A", "amount": "$15,001 - $50,000"},
              {**base, "day": "2026-05-05", "asset": "B", "amount": "$1,001 - $15,000"}]
    window.store.put_cache("finances:House:F000468", [
        finance_report("read", trades), finance_report("scanned", id="2"),
        finance_report("link", kind="Annual report", id="3")])
    tab = open_tab(window, "Finances", "TX-07")
    assert "2 trades in 1 trade report " in tab.summary.text()
    assert "Not included: 1 more trade report the app cannot read" in tab.summary.text()
    assert tab.senate_bar.isHidden()
    tab.trades.sortByColumn(3, Qt.SortOrder.AscendingOrder)
    assert [t["asset"] for t in tab.trades.records.records] == ["B", "A"]  # by amount, not text
    assert tab.trades.records.records[0]["days"] == 29


def test_finances_tab_for_a_senator_waits_for_agreement(window, monkeypatch):
    monkeypatch.setattr(finances_ui, "sync_senate", no_download)
    tab = open_tab(window, "Finances", "cantwell")
    tab._update_if_stale()
    assert not tab._running
    assert not tab.senate_bar.isHidden()
    assert not tab.update_button.isEnabled()
    assert tab.summary.text() == ""  # no claim that there are no trades


class FakeSite:
    statement, agreement = "You must agree", "I understand"
    accepted = False

    def accept(self):
        self.accepted = True


def test_statement_starts_unticked(app):
    dialog = StatementDialog(FakeSite())
    assert not dialog.agree.isChecked() and not dialog.go.isEnabled()
    dialog.agree.setChecked(True)
    assert dialog.go.isEnabled()


@pytest.mark.parametrize("agrees", [True, False])
def test_senate_agreement_is_sent_only_after_the_user_agrees(app, window, monkeypatch, agrees):
    site, synced = FakeSite(), []
    monkeypatch.setattr(finances_ui, "SenateSite", lambda: site)
    monkeypatch.setattr(finances_ui.StatementDialog, "exec", lambda self: int(agrees))
    monkeypatch.setattr(finances_ui, "sync_senate", lambda *args: synced.append(args[1].id))
    tab = open_tab(window, "Finances", "cantwell")
    tab._open_site()
    if agrees:
        wait_for(app, lambda: synced and not tab._running)
        assert site.accepted and synced == ["C000127"]
    else:
        wait_for(app, lambda: "not agreed to" in tab.senate_note.text())
        assert not site.accepted and tab.site is None


def test_finances_summary_when_every_report_is_scanned():
    text = finances_ui.summary_text([finance_report("scanned")])
    assert text.startswith("1 trade report since January 2025, which the app cannot read.")


def save_photo(folder, member_id):
    folder.mkdir(parents=True, exist_ok=True)
    image = QPixmap(225, 275)
    image.fill(QColor("red"))
    path = folder / f"{member_id}.jpg"
    assert image.save(str(path))
    return path


def test_photo_is_downloaded_once_and_belongs_to_the_shown_member(app, window, monkeypatch):
    asked = []

    def fetch(folder, member_id):
        asked.append(member_id)
        return None if member_id == "C000127" else save_photo(folder, member_id)

    monkeypatch.setattr(photo, "fetch_photo", fetch)
    label = window.overview.photo
    open_tab(window, "Overview", "TX-07")
    wait_for(app, lambda: not label.pixmap().isNull())
    open_tab(window, "Overview", "cantwell")
    assert label.pixmap().isNull()  # never the previous person's photo
    wait_for(app, lambda: label.text() == "No photo available")
    open_tab(window, "Overview", "TX-07")
    assert not label.pixmap().isNull()
    assert asked == ["F000468", "C000127"]


def test_photo_download_failure_is_explained(app, window, monkeypatch):
    def fail(folder, member_id):
        raise SyncError("offline")

    monkeypatch.setattr(photo, "fetch_photo", fail)
    open_tab(window, "Overview", "TX-07")
    wait_for(app, lambda: "could not be downloaded" in window.overview.photo.text())


def mouse(header, kind, x, button=Qt.MouseButton.NoButton, held=Qt.MouseButton.NoButton):
    point = QPointF(x, 8)
    QApplication.sendEvent(header.viewport(), QMouseEvent(
        kind, point, header.viewport().mapToGlobal(point), button, held,
        Qt.KeyboardModifier.NoModifier))


def drag(header, start, end):
    left = Qt.MouseButton.LeftButton
    mouse(header, QEvent.Type.MouseMove, start)
    aimed = header.target
    mouse(header, QEvent.Type.MouseButtonPress, start, left, left)
    mouse(header, QEvent.Type.MouseMove, end, held=left)
    mouse(header, QEvent.Type.MouseButtonRelease, end, left)
    return aimed


@pytest.fixture
def table(app, window):
    window.show()
    app.processEvents()
    return window.table


def widths(table):
    return [table.columnWidth(i) for i in range(3)]


@pytest.mark.parametrize("offset, move, column, change", [
    (-2, 30, 0, 30),   # left of the divider: the left column's right edge
    (-2, -30, 0, -30),
    (2, -30, 1, 30),   # right of it: the right column's left edge
    (2, 30, 1, -30),
])
def test_columns_resize_from_either_edge(table, offset, move, column, change):
    header, before = table.header, widths(table)
    order = table.records._order
    x = header.sectionViewportPosition(1) + offset
    assert drag(header, x, x + move) == column
    expected = list(before)
    expected[column] += change
    assert widths(table) == expected
    assert table.records._order == order  # dragging does not sort


def test_dragged_left_edge_follows_the_pointer(app, table):
    header = table.header
    x = header.sectionViewportPosition(2) + 1
    drag(header, x, x - 50)
    app.processEvents()
    assert header.sectionViewportPosition(2) + 1 == x - 50


def test_column_highlight_and_limits(table):
    header = table.header
    middle = header.sectionViewportPosition(1) + 50
    mouse(header, QEvent.Type.MouseMove, middle)
    assert header.target == -1
    edge = header.sectionViewportPosition(1) + 2
    plain = table.grab().toImage().pixelColor(edge + 40, table.height() - 40)
    mouse(header, QEvent.Type.MouseMove, edge)
    assert (header.target, header.from_left) == (1, True)
    assert table.grab().toImage().pixelColor(edge + 40, table.height() - 40) != plain
    QApplication.sendEvent(header.viewport(), QEvent(QEvent.Type.Leave))
    drag(header, edge, edge + 500)
    assert table.columnWidth(1) == 40


def test_clicking_a_heading_still_sorts(table):
    header, left = table.header, Qt.MouseButton.LeftButton
    x = header.sectionViewportPosition(1) + 50
    mouse(header, QEvent.Type.MouseButtonPress, x, left, left)
    mouse(header, QEvent.Type.MouseButtonRelease, x, left)
    assert table.records._order[0] == 1


def test_columns_fill_the_window_until_adjusted(app, table):
    assert sum(widths(table)) == table.viewport().width()
    x = table.header.sectionViewportPosition(1) - 2
    drag(table.header, x, x - 30)
    after = widths(table)
    table.resize(table.width() + 25, table.height())
    app.processEvents()
    assert widths(table) == [after[0] + 25, *after[1:]]


def test_app_icon_has_small_and_large_sizes(app):
    theme.apply(app)
    assert {16, 32, 256} <= {s.width() for s in app.windowIcon().availableSizes()}
