import json
from datetime import date

import httpx
import pytest

from politician_stat_tracker import net
from politician_stat_tracker.fec_api import (
    employer_key, latest_election, periods, sync_donors, total_committees, total_employers,
)
from politician_stat_tracker.net import SyncError
from politician_stat_tracker.store import Store

TODAY = date(2026, 12, 21)


@pytest.fixture
def db(tmp_path):
    return tmp_path / "tracker.db"


@pytest.mark.parametrize("name", [
    None, "", "NULL", "N/A", "None", "RETIRED", "SELF", "SELF-EMPLOYED", "SELF EMPLOYED",
    "NOT EMPLOYED", "UNEMPLOYED", "HOMEMAKER", "ENTREPRENEUR", "INFORMATION REQUESTED",
    "INFORMATION REQUESTED PER BEST EFFORTS", "REQUESTED",
])
def test_answers_that_are_not_employers(name):
    assert employer_key(name) == ""


def test_real_employers_are_kept_and_clear_variants_merged():
    assert employer_key("The Ohio State University") == employer_key("OHIO STATE UNIVERSITY")
    assert employer_key("AMERICAN AIRLINES, INC.") == employer_key("American Airlines")
    assert employer_key("AT&T INC") == "AT&T"
    for name in ("NONESUCH RECORDS", "SELFRIDGES", "NATIONAL GRID", "STUDENT LOAN CORP", "THE CO"):
        assert employer_key(name)


def test_employer_totals():
    rows = [
        {"employer": "RETIRED", "total": 9e6, "count": 9},
        {"employer": "MICROSOFT CORPORATION", "total": 75413.79, "count": 66},
        {"employer": "AMAZON", "total": 80000.0, "count": 38},
        {"employer": "MICROSOFT", "total": 14994.77, "count": 20},
    ]
    assert total_employers(rows) == [
        {"name": "MICROSOFT CORPORATION", "total": 90408.56, "count": 86},
        {"name": "AMAZON", "total": 80000.0, "count": 38}]


def gift(committee, amount, kind="PAC", memo=False, name=None):
    return {"contributor_id": committee, "contributor_name": name or f"{committee} PAC",
            "contribution_receipt_amount": amount, "entity_type": kind, "memoed_subtotal": memo}


def test_committee_totals_skip_memos_and_break_ties_by_name():
    result = total_committees([
        gift("C2", 5000), gift("C2", 5000), gift("C1", 10000), gift("C3", 5000, memo=True),
        gift("C4", 62000, "PTY"), gift("C5", 1000), gift("C5", -1000), gift(None, 200, name="X")])
    assert [(g["id"], g["total"], g["kind"]) for g in result] == [
        ("C4", 62000, "Party committee"), ("C1", 10000, "PAC"), ("C2", 10000, "PAC"),
        ("", 200, "PAC")]


def test_campaign_choice(members):
    assert latest_election([2018, 2024, 2030], TODAY) == 2024
    assert latest_election([2030], TODAY) is None
    assert periods(members["WA"], 2024, [2018, 2024, 2030]) == [2020, 2022, 2024]
    assert periods(members["OH"], 2026, [2018, 2024, 2026]) == [2026]  # special election
    assert periods(members["TX"], 2026, [2024, 2026]) == [2026]


class Fec:
    """Imitates OpenFEC, including that only the first line number of a list is used."""

    def __init__(self):
        self.asked = []
        self.gifts = {}  # (period, line) -> rows

    def client(self):
        def handle(request):
            params = request.url.params
            assert request.headers["X-Api-Key"] == "k" and "api_key" not in params
            self.asked.append(request.url.path)
            return httpx.Response(200, json=self.answer(request.url.path, params))

        return httpx.Client(transport=httpx.MockTransport(handle))

    def answer(self, path, params):
        if path.endswith("/candidates/"):
            assert params.get_list("candidate_id") == ["S8WA00194"]  # not the House ID
            return {"results": [{"candidate_id": "S8WA00194", "election_years": [2018, 2024, 2030],
                                 "cycles": [2018, 2020, 2022, 2024, 2026]}]}
        if path.endswith("/committees/"):
            return {"results": [{"committee_id": "C1", "name": "FRIENDS"}]}
        if path.endswith("/by_employer/"):
            total = {"2020": 10, "2022": 20, "2024": 500}[params["cycle"]]
            return {"results": [{"employer": "ACME", "total": total, "count": 1}],
                    "pagination": {"pages": 1}}
        rows = self.gifts.get((params["two_year_transaction_period"], params["line_number"]), [])
        start = int(params.get("last_index", 0))
        page = rows[start:start + 100]
        return {"results": page, "pagination": {
            "last_indexes": {"last_index": start + 100} if page else None}}


def test_sync_adds_up_all_periods_lines_and_pages(db, members):
    fec = Fec()
    fec.gifts["2020", "F3-11C"] = [gift("C9", 10)] * 150
    fec.gifts["2024", "F3-11C"] = [gift("C9", 1000)] * 100  # exactly one full page
    fec.gifts["2024", "F3-11B"] = [gift("C8", 700, "PTY")]
    sync_donors(db, members["WA"], "k", client=fec.client(), today=TODAY)
    with Store(db) as store:
        _, data = store.get_cache("donors:C000127")
    assert (data["election"], data["periods"]) == (2024, [2020, 2022, 2024])
    assert [(g["id"], g["total"]) for g in data["committees"]] == [("C9", 101500), ("C8", 700)]
    assert data["employers"] == [{"name": "ACME", "total": 530, "count": 3}]


def test_no_individual_names_are_stored(db, members):
    fec = Fec()
    sync_donors(db, members["WA"], "k", client=fec.client(), today=TODAY)
    with Store(db) as store:
        text = json.dumps(store.get_cache("donors:C000127")[1])
    assert "contributor" not in text


def test_member_without_fec_id_asks_nothing(db, members):
    fec = Fec()
    sync_donors(db, members["SC"], "k", client=fec.client(), today=TODAY)
    assert fec.asked == []
    with Store(db) as store:
        assert store.get_cache("donors:G000608")[1]["election"] is None


@pytest.mark.parametrize("wait, attempts, slept", [("5", 2, [5]), ("3600", 1, []), (None, 1, [])])
def test_short_waits_requested_by_the_service_are_honoured(
        db, members, monkeypatch, wait, attempts, slept):
    asked, sleeps = [], []
    monkeypatch.setattr(net.time, "sleep", sleeps.append)

    def handle(request):
        asked.append(request)
        return httpx.Response(429, headers={"Retry-After": wait} if wait else {})

    with pytest.raises(SyncError, match="limiting"):
        sync_donors(db, members["WA"], "k",
                    client=httpx.Client(transport=httpx.MockTransport(handle)), today=TODAY)
    assert (len(asked), sleeps) == (attempts, slept)
