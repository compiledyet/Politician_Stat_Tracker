"""The Android app's Finances tab, CSV files and licenses."""

import csv
import json
import os
import time
from pathlib import Path

import pytest

import bridge
from politician_stat_tracker import finances
from politician_stat_tracker.member import Member
from politician_stat_tracker.net import SyncError
from test_android_bridge import Progress
from test_android_tabs import LEGISLATOR, MEMBER, SENATOR, bill, cache, phone, tab  # noqa: F401
from test_map import HOUSTON


@pytest.fixture(autouse=True)
def not_agreed(monkeypatch):
    monkeypatch.setattr(bridge, "_agreed", None)
    monkeypatch.setattr(bridge, "_offered", None)


class Site:
    """Stands in for one visit to the Senate's site."""
    statement, agreement = "You must agree", "I understand"

    def __init__(self, problem=None):
        self.accepted, self.problem = 0, problem

    def accept(self):
        if self.problem:
            raise SyncError(self.problem)
        self.accepted += 1


def trade(asset, day, amount, **more):
    return {"day": day, "action": "Sale", "asset": asset, "ticker": "", "amount": amount,
            "owner": "Self", "status": "New", "note": "", **more}


def report(state, trades=(), kind="Trade report", filed="2026-06-03", id="1"):
    return {"id": id, "kind": kind, "filed": filed, "url": f"https://example.gov/{id}",
            "state": state, "trades": list(trades)}


REPORTS = [
    report("read", [trade("B", "2026-05-05", "$1,001 - $15,000", note="From a trust"),
                    trade("A", "2026-05-04", "$15,001 - $50,000")]),
    report("read", [trade("C", "2026-01-02", "$1,001 - $15,000")], filed="2026-05-30", id="2"),
    report("scanned", filed="2026-07-01", id="3"),
    report("link", kind="Annual report", filed="2026-05-15", id="4")]


def headings(data):
    return [e["heading"] for e in data["groups"][0]["entries"]]


# Trades

def test_trades_can_be_sorted_and_reports_listed(phone):  # noqa: F811
    assert tab("finances")["text"] == ""  # no claim that there are none
    cache(f"finances:House:{MEMBER}", REPORTS)
    data = tab("finances")
    assert headings(data) == ["B", "A", "C"]
    assert "Not included: 1 more trade report the app cannot read, listed under Reports" \
        in data["text"]
    first = data["groups"][0]["entries"][0]
    assert first["more"] == ["Filed 2026-06-03, 29 days after the trade", "From a trust"]
    assert headings(tab("finances", order="old")) == ["C", "A", "B"]
    assert headings(tab("finances", order="amount")) == ["A", "B", "C"]
    assert headings(tab("finances", order="days")) == ["C", "A", "B"]
    reports = tab("finances", show="reports", order="days")  # a sort only trades have
    assert [e["side"] for e in reports["groups"][0]["entries"]] == [
        "2026-07-01", "2026-06-03", "2026-05-30", "2026-05-15"]
    assert reports["groups"][0]["entries"][1]["detail"] == "2 trades, listed under Trades"
    assert not data["senate"] and data["status"]["canUpdate"]


def test_unreadable_reports_say_where_to_look():
    for place in ("below", "under Reports"):
        text = finances.summary_text([report("scanned")], place)
        assert f"Open the originals {place} to see their trades." in text


# The Senate's statement

def test_nothing_is_asked_of_the_senate_before_the_user_agrees(phone, monkeypatch):  # noqa: F811
    asked, site = [], Site()
    monkeypatch.setattr(finances, "sync_senate", lambda *a: asked.append((a[1].id, a[2])))
    monkeypatch.setattr(bridge, "SenateSite", lambda: site)
    before = tab("finances", SENATOR)
    assert before["senate"] and before["text"] == ""
    assert not before["status"]["stale"] and not before["status"]["canUpdate"]
    bridge.update_section("finances", SENATOR, "", True, Progress())
    assert asked == []
    assert "Open the statement" in bridge.agree_to_senate()
    assert json.loads(bridge.senate_statement()) == {
        "statement": "You must agree", "agreement": "I understand"}
    assert not site.accepted  # reading it is not agreeing to it
    bridge.update_section("finances", SENATOR, "", True, Progress())
    assert asked == []
    assert bridge.agree_to_senate() is None and site.accepted == 1
    after = tab("finances", SENATOR)
    assert not after["senate"] and after["status"]["stale"]
    assert bridge.update_section("finances", SENATOR, "", False, Progress()) is None
    assert asked == [(SENATOR, site)]


def test_an_expired_visit_asks_for_agreement_again(phone, monkeypatch):  # noqa: F811
    def refuse(*_args):
        raise SyncError("The Senate disclosure site is refusing requests for now.")

    monkeypatch.setattr(finances, "sync_senate", refuse)
    monkeypatch.setattr(bridge, "_agreed", Site())
    assert "refusing" in bridge.update_section("finances", SENATOR, "", True, Progress())
    assert tab("finances", SENATOR)["senate"]


def test_problems_with_the_senate_site_are_explained(phone, monkeypatch):  # noqa: F811
    def broken():
        raise SyncError("Could not reach the Senate disclosure site.")

    monkeypatch.setattr(bridge, "SenateSite", broken)
    assert "still look up reports" in json.loads(bridge.senate_statement())["problem"]
    monkeypatch.setattr(bridge, "SenateSite", lambda: Site("It did not accept the agreement."))
    bridge.senate_statement()
    assert "did not accept" in bridge.agree_to_senate()
    assert bridge._agreed is None


def test_a_representative_needs_no_agreement(phone, monkeypatch):  # noqa: F811
    asked = []
    monkeypatch.setattr(finances, "sync_house", lambda *a: asked.append(a[1].id))
    assert tab("finances")["status"]["stale"]
    assert bridge.update_section("finances", MEMBER, "", False, Progress()) is None
    assert asked == [MEMBER]


# CSV files

def rows(path):
    assert Path(path).read_bytes().startswith(b"\xef\xbb\xbf")
    with open(path, encoding="utf-8-sig", newline="") as file:
        return list(csv.reader(file))


def share(kind, label, person=MEMBER, place="", **chosen):
    return bridge.share_section(kind, person, place, json.dumps(chosen), label)


def test_a_shared_tab_holds_what_is_shown(phone):  # noqa: F811
    cache(f"finances:House:{MEMBER}", REPORTS)
    assert tab("finances")["shares"] == ["Trades"]
    path = share("finances", "Trades", order="amount")
    assert Path(path).name == "Lizzie Fletcher trades.csv"
    table = rows(path)
    assert table[0] == ["Traded", "Action", "Asset", "Amount range", "Owner", "Days to disclose",
                        "Notes", "Link"]
    assert [r[2] for r in table[1:]] == ["A", "B", "C"] and table[1][-1] == "https://example.gov/1"
    assert len(rows(share("finances", "Reports", show="reports"))) == 5
    assert share("finances", "Reports") is None  # not what is on the screen


def test_empty_lists_are_not_offered_for_sharing(phone):  # noqa: F811
    assert tab("bills")["shares"] == [] and tab("donors")["shares"] == []
    cache(f"bills:{MEMBER}", {"sponsored": [bill(1, "2025-02-01")], "cosponsored": [],
                              "complete": True})
    assert tab("bills")["shares"] == ["Bills"]
    assert tab("bills", list="cosponsored")["shares"] == []
    assert rows(share("bills", "Bills"))[1][1] == "H.R. 1"


def test_donors_offer_two_files(phone):  # noqa: F811
    cache(f"donors:{MEMBER}", {
        "election": 2026, "periods": [2026], "campaigns": ["X"],
        "committees": [{"id": f"C{n}", "name": f"PAC {n}", "kind": "PAC", "total": 9.0, "count": 2}
                       for n in range(8)],
        "employers": [{"name": "RICE", "total": 8300.0, "count": 1}]})
    assert tab("donors")["shares"] == ["PACs and committees", "Employers"]
    assert len(rows(share("donors", "PACs and committees"))) == 6
    assert len(rows(share("donors", "PACs and committees", show="all"))) == 9
    assert rows(share("donors", "Employers"))[1] == ["RICE", "$8,300", "1"]


def test_state_committees_can_be_shared(phone):  # noqa: F811
    assert rows(share("state-committees", "Committees", LEGISLATOR, "TX"))[1][:2] == \
        ["Finance", "Chair"]


def test_members_votes_and_officials_can_be_shared(phone):  # noqa: F811
    path = bridge.share_members(json.dumps([SENATOR, "nobody", MEMBER]))
    assert [r[0] for r in rows(path)] == ["Name", "Maria Cantwell", "Lizzie Fletcher"]
    assert len(rows(bridge.share_votes(MEMBER, '["none"]'))) == 1
    assert bridge.share_votes("X000000", "[]") is None
    officials = rows(bridge.share_officials(HOUSTON))
    assert officials[0][0] == "Name" and {r[4] for r in officials[1:]} == {
        "Federal", "State", "Local"}
    assert bridge.share_officials("nowhere") is None


def test_file_names_are_safe_and_old_files_are_removed(phone, tmp_path, monkeypatch):  # noqa: F811
    cache(f"finances:House:{MEMBER}", REPORTS)
    monkeypatch.setattr(Member, "name", property(lambda _self: '../A/B: "C"'))
    old = Path(share("finances", "Trades"))
    assert old.parent == tmp_path / "shared" and old.name == "..-A-B- -C- trades.csv"
    day_ago = time.time() - bridge.KEEP_SHARED - 60
    os.utime(old, (day_ago, day_ago))
    bridge.share_members("[]")
    assert [p.name for p in old.parent.iterdir()] == ["members.csv"]


def test_licenses_of_the_libraries_are_listed():
    found = {x["name"]: x["text"] for x in json.loads(bridge.licenses())}
    assert {"httpx", "pypdf", "certifi"} <= set(found) and "Redistribution" in found["httpx"]
