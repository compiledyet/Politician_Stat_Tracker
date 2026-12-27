"""The Supreme Court: justices, rulings, votes and financial reports, on made-up cases."""

import csv
import json
import sys
from datetime import date
from pathlib import Path

import httpx
import pytest
from PySide6.QtWidgets import QApplication

import bridge
from politician_stat_tracker import court, disclosures
from politician_stat_tracker.net import SyncError
from politician_stat_tracker.opinions import (
    ABSENT, DISSENT, JUDGMENT, MAJORITY, SILENT, SPLIT, read_lineup, read_unsigned, tally,
)
from politician_stat_tracker.store import Store
from politician_stat_tracker.ui.court_page import CourtPage

sys.path.insert(0, str(Path(__file__).parent.parent / "packaging"))
from make_disclosures import find_reports  # noqa: E402

TODAY = date(2026, 12, 26)
NAMES = ["Able", "Birch", "Cole", "Drew", "Eads"]


def votes(text):
    return read_lineup(text, NAMES).votes


# Votes in signed opinions

def test_each_kind_of_vote_is_read():
    lineup = read_lineup(
        "Syllabus text. BIRCH, J., delivered the opinion of the Court, in which ABLE, C. J., joined. "
        "COLE, J., filed an opinion concurring in the judgment. DREW, J., filed a dissenting opinion. "
        "EADS, J., took no part in the consideration or decision of the case. Next page.", NAMES)
    assert lineup.votes == dict(zip(NAMES, [MAJORITY, MAJORITY, JUDGMENT, DISSENT, ABSENT]))
    assert lineup.wrote == {
        "Birch": "Wrote the opinion of the Court", "Cole": "Wrote a concurrence in the judgment",
        "Drew": "Wrote a dissent"}
    assert lineup.text.startswith("Birch, J., delivered") and "Next page" not in lineup.text
    assert tally(lineup.votes) == "3–1"


def test_unanimous_and_split_votes():
    assert set(votes("Able, C. J., delivered the opinion for a unanimous Court.").values()) == {MAJORITY}
    split = votes(
        "Able, C. J., delivered the opinion of the Court, in which Birch and Cole, JJ., joined. Drew, J., "
        "filed an opinion concurring in part and dissenting in part, in which Eads, J., joined.")
    assert split["Drew"] == split["Eads"] == SPLIT
    assert tally(split) == "3–0, 2 split"


def test_a_concurrence_does_not_hide_joining_the_majority():
    found = votes(
        "Able, C. J., delivered the opinion of the Court, in which Birch, Cole, Drew, and Eads, JJ., joined. "
        "Cole, J., filed a concurring opinion, in which Drew, J., joined.")
    assert set(found.values()) == {MAJORITY}


def test_text_without_a_lineup_is_not_guessed():
    assert read_lineup("The judgment is affirmed. It is so ordered.", NAMES) is None


# Votes in unsigned opinions

def test_unsigned_opinions_claim_only_what_they_say():
    lineup = read_unsigned(
        "The application is granted. Justice Drew would deny the application. "
        "JUSTICE BIRCH, with whom JUSTICE COLE joins, dissenting. I would not. ", NAMES, "Able")
    assert lineup.votes == {
        "Able": SILENT, "Birch": DISSENT, "Cole": DISSENT, "Drew": DISSENT, "Eads": SILENT}
    assert lineup.wrote == {"Birch": "Wrote a dissent"}
    assert tally(lineup.votes) == "3 noted dissents"
    assert tally(dict.fromkeys(NAMES, SILENT)) == "No dissent noted"


# The Court's pages

def member_row(name, oath, ended=""):
    cells = "".join(f"<td>{c}</td>" for c in (name, "Ohio", "Obama", oath, ended))
    return f"<tr><th>1</th>{cells}</tr>"


MEMBERS = (
    "<span>Chief Justices</span><table>"
    + member_row("Old, Olga", "May 1, 1990", "June 2, 2005")
    + member_row("Able, Ada", "September 29, 2005")
    + "</table><span>Associate Justices</span><table>"
    + member_row("Birch, Ben, Jr.", "August 7, 2010")
    + member_row("Gone, Gus", "August 7, 2000", "June 30, 2026") + "</table>")
ABOUT = (
    '<div class="media"><img src="justice_pictures/Able 1.jpg"><p>Ada Able, Chief Justice, was born in '
    'Dayton, Ohio, January 27, 1955. She went to school.</p></div>'
    '<div class="media"><img src="b.jpg"><p>Ben Birch, Jr., Associate Justice, was born in Reno, Nevada, '
    'on April 28, 1960.</p></div>')


def ruling_row(number, day, name, code="AB", file=None):
    link = (f"<a href='/opinions/{file or number}.pdf' target='_blank' title='A holding about "
            f"{name}.'>{name}</a>")
    cells = "".join(f"<td>{c}</td>" for c in (number, day, f"25-{number}", link, code, "607/2"))
    return f"<tr>{cells}</tr>"


RULINGS = (ruling_row(3, "12/09/26", "Farm v. River") + ruling_row(2, "9/25/26", "Town v. Bridge", "PC")
           + ruling_row(1, "3/2/20", "Too v. Old"))


def test_people_who_left_count_only_for_rulings_they_took_part_in():
    people = court.parse_justices(MEMBERS, ABOUT, date(2025, 12, 26))
    assert [(j.name, j.chief, j.since, j.ended) for j in people] == [
        ("Ada Able", True, "2005-09-29", ""), ("Gus Gone", False, "2000-08-07", "2026-06-30"),
        ("Ben Birch, Jr.", False, "2010-08-07", "")]
    able = people[0]
    assert (able.born, able.birthplace) == ("1955-01-27", "Dayton, Ohio")
    assert able.photo == "https://www.supremecourt.gov/about/justice_pictures/Able%201.jpg"
    facts = dict(court.describe_justice(able, TODAY))
    assert facts["Time in position"] == "21 years, 2 months (since September 29, 2005)"
    assert facts["Age"].startswith("71 (born January 27, 1955")
    seen = []

    def lineup(_document, _kind, names, _chief):
        seen.append(names)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(court, "_lineup", lineup)
        patch.setattr(court, "PdfReader", lambda file: None)
        for day in ("2026-06-30", "2026-07-01"):
            court.read_ruling(b"", {"day": day, "kind": court.SIGNED}, people)
    assert seen == [["Able", "Gone", "Birch"], ["Able", "Birch"]]


def test_a_changed_page_is_an_error():
    with pytest.raises(ValueError):
        court.parse_justices("<p>New design</p>", ABOUT, TODAY)


def test_the_court_year_starts_on_the_first_monday_of_october():
    assert [court.term_of(date(2026, 10, d)) for d in (4, 5)] == [2025, 2026]


# Downloading

@pytest.fixture
def site(monkeypatch):
    """The Court's site. `asked` collects the opinions that were downloaded."""
    asked, pages = [], {"rulings": RULINGS}

    def handle(request):
        path = request.url.path
        if path.endswith(".pdf"):
            asked.append(path.rsplit("/", 1)[-1])
            return pages.get("pdf") or httpx.Response(200, content=b"pdf")
        if path.endswith("slipopinion/26"):
            return httpx.Response(404)
        text = pages["rulings"] if "slipopinion" in path else \
            MEMBERS if "members" in path else ABOUT
        return httpx.Response(200, text=text)

    def lineup(_document, kind, names, chief):
        if kind == court.UNSIGNED:
            return read_unsigned("Justice Birch would deny the application. ", names, chief)
        return read_lineup("Able, C. J., delivered the opinion of the Court, in which Birch, J., joined.",
                           names)

    monkeypatch.setattr(court, "PdfReader", lambda file: None)
    monkeypatch.setattr(court, "_lineup", lineup)

    def sync(db):
        client = httpx.Client(transport=httpx.MockTransport(handle))
        court.sync_court(db, client=client, today=TODAY, pause=lambda seconds: None)

    sync.asked, sync.pages = asked, pages
    return sync


def test_only_new_or_corrected_opinions_are_read_again(site, tmp_path):
    db = tmp_path / "tracker.db"
    site(db)
    assert site.asked == ["3.pdf", "2.pdf"]  # not the one from 2020
    with Store(db) as store:
        assert [j.last for j in court.justices(store)] == ["Able", "Birch"]
        found = court.rulings(store, TODAY)
        assert [court.outcome(r) for r in found] == ["2–0", "1 noted dissent"]
        assert found[0]["holding"] == "A holding about Farm v. River."
        assert court.UNSIGNED_NOTE in court.explain(found[1])
        assert court.rulings(store, date(2027, 10, 1)) == found[:1]  # the window moves
    site.pages["rulings"] = RULINGS.replace("/opinions/2.pdf", "/opinions/2_new.pdf")
    site(db)
    assert site.asked == ["3.pdf", "2.pdf", "2_new.pdf"]


def test_a_stopped_download_keeps_what_it_read(site, tmp_path, monkeypatch):
    monkeypatch.setattr(court, "SAVE_EVERY", 1)
    db = tmp_path / "tracker.db"
    client_calls = site.asked
    real = court.read_ruling

    def stop_at_second(*arguments):
        if len(client_calls) == 2:
            raise SyncError("Could not reach the Supreme Court.")
        return real(*arguments)

    monkeypatch.setattr(court, "read_ruling", stop_at_second)
    with pytest.raises(SyncError):
        site(db)
    with Store(db) as store:
        assert court.court_synced_at(store) is None
        assert court.rulings_text(court.rulings(store, TODAY), None).startswith("1 ruling ")
    monkeypatch.setattr(court, "read_ruling", real)
    site(db)
    assert site.asked == ["3.pdf", "2.pdf", "2.pdf"]


def test_an_unreadable_opinion_says_so(tmp_path):
    justices = court.parse_justices(MEMBERS, ABOUT, TODAY)
    ruling = {**court.parse_rulings(RULINGS, 2025)[0]}
    read = court.read_ruling(b"not a pdf", ruling, justices)
    assert read["votes"] == {} and court.outcome(read) == "Not read"
    assert "could not read" in court.explain(read)
    assert court.vote_of(read, justices[0]) == "Not stated"


# Financial reports

def test_every_shipped_report_names_its_source():
    data = disclosures._data()
    assert len(data) == 9
    for found in data.values():
        assert found["url"].startswith("https://") and found["entries"]
        assert all(e["section"] in disclosures.SECTIONS and e["name"] for e in found["entries"])


def test_a_justice_without_a_report_is_explained():
    justice = court.parse_justices(MEMBERS, ABOUT, TODAY)[0]
    assert disclosures.disclosure(justice) is None
    assert "no financial report" in disclosures.describe_disclosure(None)


def test_ranges_sort_by_their_lower_end():
    values = ["$15,001 - $50,000", "", "$15,000 or less", "$1,181,250.00"]
    assert sorted(values, key=disclosures.lowest_value) == [
        "", "$15,000 or less", "$15,001 - $50,000", "$1,181,250.00"]


def test_only_sitting_justices_reports_are_taken():
    page = ('<a href="https://x.org/A-Annual-2025.pdf">Justice Ada <b>Able</b></a>'
            '<a href="https://x.org/K-Annual-2025.pdf">Justice Kay Kept (ret.)</a>'
            '<a href="https://x.org/A-Annual-2024.pdf">Justice Ada Able</a>')
    assert find_reports(page, 2025) == {
        "able": ("Justice Ada Able", "https://x.org/A-Annual-2025.pdf")}


# Both apps

@pytest.fixture
def saved(site, tmp_path, monkeypatch):
    site(tmp_path / "tracker.db")

    class Today(date):
        @classmethod
        def today(cls):
            return TODAY

    import sections
    from politician_stat_tracker.ui import court_page
    for module in (sections, bridge, court_page):
        monkeypatch.setattr(module, "date", Today)
    monkeypatch.setattr(disclosures, "_data", lambda: {"birch": {
        "year": 2025, "url": "https://example.org/report.pdf", "entries": [
            {"section": "IV", "name": "A law school", "detail": "Speech", "value": "", "notes": []},
            {"section": "VII", "name": "A fund", "detail": "", "value": "$15,000 or less",
             "notes": ["Sold"]}]}})
    monkeypatch.setattr(court, "sync_court", lambda *_: None)
    return tmp_path / "tracker.db"


@pytest.fixture
def page(saved, monkeypatch):
    app = QApplication.instance() or QApplication([])
    from politician_stat_tracker.ui import court_page
    monkeypatch.setattr(court_page.court, "fetch_justice_photo", lambda *_: None)
    page = CourtPage(Store(saved), saved)
    page.reload()
    yield page
    page.close()
    app.processEvents()


def cells(table):
    model = table.records
    return [[model.index(r, c).data() for c in range(model.columnCount())]
            for r in range(model.rowCount())]


def test_desktop_shows_a_justice_and_their_votes(page):
    assert [row[0] for row in cells(page.table)] == ["Ada Able", "Ben Birch, Jr."]
    page.table.selectRow(1)
    assert page.name_label.text() == "Ben Birch, Jr."
    page.tabs.setCurrentWidget(page.votes)
    assert [row[3] for row in cells(page.votes.table)] == ["Majority", "Dissented"]
    assert "Dissented 1" in page.votes.summary.text()
    page.vote.setCurrentIndex(page.vote.findData(DISSENT))
    assert [row[1] for row in cells(page.votes.table)] == ["Town v. Bridge"]
    page.votes.table.selectRow(0)
    assert "Dissented: Birch" in page.votes.about.text()


def test_desktop_finances_filter_by_section(page):
    page.tabs.setCurrentWidget(page.finances)
    assert "no financial report" in page.finances.summary.text()  # Able
    assert not page.finances.report_button.isEnabled()
    page.table.selectRow(1)
    assert len(cells(page.finances.table)) == 2
    page.finances.section.setCurrentIndex(page.finances.section.findData("IV"))
    assert [row[1] for row in cells(page.finances.table)] == ["A law school"]


def test_desktop_search_finds_rulings(page):
    page.search.setText("bridge")
    assert [row[1] for row in cells(page.all.table)] == ["Town v. Bridge"]
    page.search.setText("25-3")
    assert [row[1] for row in cells(page.all.table)] == ["Farm v. River"]


def section(kind, person="", **chosen):
    return json.loads(bridge.section(kind, person, "", json.dumps(chosen)))


def test_android_gets_the_same(saved, tmp_path):
    assert bridge.start(str(tmp_path)) is None
    members = json.loads(bridge.court_members())
    assert [j["id"] for j in members["justices"]] == ["able", "birch"]
    assert members["justices"][1]["detail"] == "Associate Justice  ·  16 years, 4 months"
    profile = json.loads(bridge.justice("birch"))
    assert profile["name"] == "Ben Birch, Jr." and bridge.justice("nobody") is None

    every = section("court-rulings")
    assert [e["heading"] for e in every["groups"][0]["entries"]] == ["Farm v. River", "Town v. Bridge"]
    found = section("court-rulings", search="bridge")
    assert found["text"].startswith("1 of 2") and len(found["groups"][0]["entries"]) == 1
    votes = section("court-votes", "birch", vote=DISSENT)
    assert [(e["heading"], e["side"]) for e in votes["groups"][0]["entries"]] == [
        ("Town v. Bridge", "Dissented")]
    money = section("court-finances", "birch", section="IV")
    assert [g["title"] for g in money["groups"]] == ["Travel paid by others", "Sources"]
    assert section("court-finances", "able")["groups"][0]["title"] == "Sources"
    assert bridge.section("court-votes", "nobody", "", "{}") is None


def test_the_file_has_every_justice_in_words(saved, tmp_path):
    bridge.start(str(tmp_path))
    file = Path(bridge.share_section("court-rulings", "", "", "{}", "Rulings"))
    with file.open(encoding="utf-8-sig", newline="") as lines:
        rows = list(csv.DictReader(lines))
    assert rows[1]["Birch"] == "Dissented" and rows[1]["Able"] == "No dissent noted"
    assert rows[1]["Docket"] == "25-2"
