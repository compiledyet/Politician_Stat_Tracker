"""The Android app's list tabs and API keys."""

import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest

import bridge
import sections
from politician_stat_tracker import civicgrid, congress_api, fec_api, officials, state_bills
from politician_stat_tracker.keys import KeyRing, TestResult
from politician_stat_tracker.net import SyncError
from politician_stat_tracker.store import Store
from politician_stat_tracker.sync import sync_members
from test_android_bridge import Progress
from test_map import HOUSTON, IDS, PEOPLE, answering, archive

MEMBER, LEGISLATOR = "F000468", IDS[3]
SENATOR = "C000127"  # the one here with committees
TOWN = "4805000"  # Austin, whose mayor's listed term is over


class Phone:
    """Stands in for the phone's encrypted store."""

    def __init__(self, broken=False):
        self.kept, self.broken = {}, broken

    def read(self, entry):
        return self.kept.get(entry)

    def write(self, entry, key):
        if self.broken:
            raise RuntimeError("no secure hardware")
        self.kept[entry] = key

    def delete(self, entry):
        self.kept.pop(entry, None)


@pytest.fixture
def phone(tmp_path, serve, monkeypatch):
    for name in ("PST_API_KEY", "PST_OPENSTATES_KEY", "PST_CIVICGRID_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(officials, "MIN_LEGISLATORS", 4)
    monkeypatch.setattr(bridge, "_keys", None)
    phone = Phone()
    assert bridge.start(str(tmp_path), phone) is None
    sync_members(tmp_path / "tracker.db", serve())
    officials.sync_people(tmp_path / "tracker.db", client=answering(
        lambda r: httpx.Response(200, content=archive(PEOPLE))))
    return phone


def cache(key, data):
    with bridge._store() as store:
        store.put_cache(key, data)


def tab(kind, person=MEMBER, place="", **chosen):
    return json.loads(bridge.section(kind, person, place, json.dumps(chosen)))


def headings(data, number=0):
    return [e["heading"] for e in data["groups"][number]["entries"]]


def bill(number, introduced, action="2026-01-01"):
    return {"congress": 119, "type": "HR", "number": str(number), "title": f"Bill {number}",
            "introduced": introduced, "action_date": action, "action": "Referred"}


# Keys

def test_a_key_is_kept_by_the_phone_and_never_sent_to_the_screen(phone):
    assert [k["saved"] for k in json.loads(bridge.keys())] == [False] * 3
    assert bridge.save_key("api-key", "  secret123\n") is None
    assert phone.kept == {"api-key": "secret123"}
    listed = json.loads(bridge.keys())
    assert "secret123" not in bridge.keys()
    assert [k["saved"] for k in listed] == [True, False, False] and listed[0]["lasting"]
    assert len(listed[0]["unlocks"]) == 2 and listed[1]["optional"]
    assert bridge.remove_key("api-key") is None and phone.kept == {}


@pytest.mark.parametrize("typed", ["", "  ", "two words", "clé", "a\nb"])
def test_text_that_cannot_be_a_key_is_refused(phone, typed):
    assert "does not look like a key" in bridge.save_key("api-key", typed)
    assert phone.kept == {}


def test_a_refused_key_lasts_until_the_app_closes(phone):
    phone.broken = True
    assert "forgotten" in bridge.save_key("openstates", "k")
    assert not json.loads(bridge.keys())[1]["lasting"]
    assert bridge._keys.get(sections.OPEN_STATES.slot)[0] == "k"


def test_starting_again_without_a_store_keeps_the_first(phone, tmp_path):
    bridge.save_key("api-key", "k")
    bridge.start(str(tmp_path))
    assert json.loads(bridge.keys())[0]["saved"]


def test_a_key_is_tried_on_each_of_its_sites(phone, monkeypatch):
    asked = []

    def answer(service, key):
        asked.append((service.id, key))
        return TestResult.OK if service.id == "congress" else TestResult.REJECTED

    monkeypatch.setattr(bridge, "test_key", answer)
    assert bridge.check_key("api-key", "") == "Paste a key first."
    bridge.save_key("api-key", "saved")
    assert bridge.check_key("api-key", "") == \
        "Congress.gov: key works.\nOpenFEC: key was rejected."
    bridge.check_key("api-key", " typed ")
    assert asked == [("congress", "saved"), ("fec", "saved"), ("congress", "typed"),
                     ("fec", "typed")]


# Tabs

@pytest.mark.parametrize("kind, person, place, entry", [
    ("bills", MEMBER, "", "api-key"), ("committees", SENATOR, "", "api-key"),
    ("donors", MEMBER, "", "api-key"), ("state-bills", LEGISLATOR, "TX", "openstates")])
def test_a_tab_asks_for_its_key_and_downloads_nothing_without_it(phone, kind, person, place, entry):
    assert "need a free API key" in tab(kind, person, place)["status"]["needsKey"]
    progress = Progress()
    assert bridge.update_section(kind, person, place, True, progress) is None
    assert progress.texts == []
    bridge.save_key(entry, "k")
    assert tab(kind, person, place)["status"]["needsKey"] is None


def test_unknown_people_have_no_tabs(phone):
    assert bridge.section("bills", "X000000", "", "{}") is None
    assert bridge.section("state-bills", "nobody", "TX", "{}") is None
    bridge.save_key("api-key", "k")
    assert bridge.update_section("bills", "X000000", "", True, Progress()) is None


def test_bills_can_be_chosen_and_sorted(phone):
    cache(f"bills:{MEMBER}", {
        "sponsored": [bill(9, "2025-02-01", "2026-03-01"), bill(10, "2025-03-01"),
                      bill(2, "2025-01-05")],
        "cosponsored": [bill(5, "2025-01-05")], "complete": True})
    data = tab("bills")
    assert headings(data) == ["H.R. 10", "H.R. 9", "H.R. 2"]
    assert data["choices"][0]["options"][0]["name"] == "Sponsored (3)"
    assert headings(tab("bills", order="old")) == ["H.R. 2", "H.R. 9", "H.R. 10"]
    assert headings(tab("bills", order="bill")) == ["H.R. 2", "H.R. 9", "H.R. 10"]
    assert headings(tab("bills", order="action"))[0] == "H.R. 9"
    assert headings(tab("bills", list="cosponsored", order="nonsense")) == ["H.R. 5"]
    entry = data["groups"][0]["entries"][0]
    assert entry["url"] == "https://www.congress.gov/bill/119th-congress/house-bill/10"


def test_partial_bills_are_marked_and_still_count_as_missing(phone):
    cache(f"bills:{MEMBER}", {"sponsored": [bill(1, "2025-02-01")] * 2, "cosponsored": [],
                              "complete": False})
    data = tab("bills")
    assert "(2 so far)" in data["choices"][0]["options"][0]["name"]
    assert data["status"]["asOf"] is None and data["status"]["stale"]
    ids = [e["id"] for e in data["groups"][0]["entries"]]
    assert len(set(ids)) == 2


def test_committees_show_meetings_then_referred_bills(phone):
    before = tab("committees", SENATOR)
    code = before["choices"][0]["chosen"]
    assert before["choices"][1]["options"][0]["name"] == "Meetings"  # no counts yet
    now = datetime.now(timezone.utc)

    def meeting(number, start, status="Scheduled"):
        return {"id": str(number), "updated": "x", "starts": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "title": f"Meeting {number}", "type": "Hearing", "status": status,
                "codes": [code.lower() + "00"], "url": ""}

    with bridge._store() as store:
        store.save_meetings([meeting(1, now - timedelta(days=3)), meeting(2, now + timedelta(days=3)),
                             meeting(3, now + timedelta(days=5), "Postponed")])
        store.put_cache("meetings", None)
        for each in congress_api.committee_codes(store, SENATOR):
            store.put_cache(f"referrals:{each}", [{**bill(7, ""), "referred": "2026-12-01"}])
    data = tab("committees", SENATOR)
    assert data["status"]["asOf"]
    assert [e["side"] for e in data["groups"][0]["entries"]] == ["Postponed", "Upcoming", "Past"]
    assert data["choices"][1]["options"][0]["name"].endswith("(1 upcoming, 2 other)")
    assert headings(tab("committees", SENATOR, show="bills")) == ["H.R. 7"]


def test_a_member_without_committees_is_not_asked_for_a_key(phone):
    with bridge._store() as store:
        store.db.execute("DELETE FROM committee_members WHERE bioguide = ?", (SENATOR,))
        store.db.commit()
    data = tab("committees", SENATOR)
    assert "No committee assignments" in data["text"]
    assert not data["status"]["stale"] and data["status"]["needsKey"] is None


def test_donors_show_five_until_asked_for_all(phone):
    cache(f"donors:{MEMBER}", {
        "election": 2026, "periods": [2026], "campaigns": ["FLETCHER FOR CONGRESS"],
        "committees": [{"id": f"C{n}", "name": f"PAC {n}", "kind": "PAC", "total": 10000.0,
                        "count": 2} for n in range(8)],
        "employers": [{"name": "RICE", "total": 8300.0, "count": 1}]})
    data = tab("donors")
    assert "2026 House campaign" in data["text"]
    assert len(headings(data)) == 5 and "3 more gave the same" in data["groups"][0]["notes"][0]
    assert data["groups"][0]["entries"][0]["detail"] == "PAC  ·  2 gifts"
    assert data["groups"][1]["entries"][0]["detail"] == "1 gift"
    everyone = tab("donors", show="all")
    assert len(headings(everyone)) == 8 and everyone["groups"][0]["notes"] == []


def test_a_member_without_a_campaign_has_no_donor_lists(phone):
    cache(f"donors:{MEMBER}", fec_api.EMPTY)
    data = tab("donors")
    assert "lists no House campaign" in data["text"] and data["groups"] == []


def test_state_legislator_tabs(phone):
    assert json.loads(bridge.official("TX", LEGISLATOR))["legislator"]
    assert not json.loads(bridge.official("TX", IDS[0]))["legislator"]
    committees = tab("state-committees", LEGISLATOR, "TX")
    assert headings(committees) == ["Finance"]
    assert committees["groups"][0]["entries"][0]["side"] == "Chair"
    row = {"session": "89R", "title": "A bill", "introduced": "2025-02-01", "action": "Read",
           "url": "https://openstates.org/x"}
    cache(state_bills.cache_key(LEGISLATOR), {"total": 500, "bills": [
        {**row, "number": "SB 1", "action_date": "2025-03-01", "role": "Sponsor"},
        {**row, "number": "SB 2", "action_date": "2025-04-01", "role": "Cosponsor"}]})
    data = tab("state-bills", LEGISLATOR, "TX")
    assert headings(data) == ["SB 2", "SB 1"] and "latest 2 of 500" in data["text"]
    assert headings(tab("state-bills", LEGISLATOR, "TX", role="Sponsor")) == ["SB 1"]


def test_each_tab_downloads_from_its_own_source_with_its_own_key(phone, monkeypatch):
    calls = []
    for module, name in ((congress_api, "sync_bills"), (congress_api, "sync_committees"),
                         (fec_api, "sync_donors"), (state_bills, "sync_state_bills"),
                         (officials, "sync_people")):
        monkeypatch.setattr(module, name, lambda *a, name=name: calls.append((name, *a[1:-1])))
    bridge.save_key("api-key", "main")
    bridge.save_key("openstates", "other")
    for kind in ("bills", "committees", "donors"):
        assert bridge.update_section(kind, MEMBER, "", True, Progress()) is None
    for kind in ("state-bills", "state-committees"):
        assert bridge.update_section(kind, LEGISLATOR, "TX", False, Progress()) is None
    assert calls[0] == ("sync_bills", MEMBER, "main")
    assert calls[1][0] == "sync_committees" and calls[1][2:] == ("main", True)
    assert calls[2][0] == "sync_donors" and calls[2][1].id == MEMBER and calls[2][2] == "main"
    assert calls[3] == ("sync_state_bills", "TX", LEGISLATOR, "other")
    assert calls[4] == ("sync_people",)


# CivicGrid

def place(place_id):
    return json.loads(bridge.place(place_id, ""))


def test_civicgrid_is_asked_once_and_only_where_no_mayor_is_known(phone, monkeypatch):
    assert not place(HOUSTON)["offerKey"] and place(TOWN)["offerKey"]
    assert not place(TOWN)["askLeader"] and bridge.update_leader(TOWN, Progress()) is None
    bridge.save_key("civicgrid", "k")
    assert place(TOWN)["askLeader"] and not place(TOWN)["offerKey"]
    assert not place(HOUSTON)["askLeader"] and not place("TX")["askLeader"]

    def answer(db, here, key):
        assert key == "k"
        with Store(db) as store:
            store.put_cache(civicgrid._cache_key(here), {
                "name": "New Mayor", "title": "Mayor", "verified": "2026-12-01", "url": ""})

    monkeypatch.setattr(bridge, "sync_leader", answer)
    assert bridge.update_leader(TOWN, Progress()) is None
    after = place(TOWN)
    assert not after["askLeader"]
    assert [o["name"] for o in after["officials"] if o["level"] == "Local"] == ["New Mayor"]


def test_a_rejected_civicgrid_key_is_explained(phone, monkeypatch):
    def refuse(*_args):
        raise SyncError("CivicGrid rejected your API key. Check it in Settings.")

    bridge.save_key("civicgrid", "k")
    monkeypatch.setattr(bridge, "sync_leader", refuse)
    assert "rejected" in bridge.update_leader(TOWN, Progress())
    assert place(TOWN)["askLeader"]  # still worth asking, once the key is right


def test_without_a_phone_store_keys_still_work_for_now(tmp_path, monkeypatch):
    monkeypatch.setattr(bridge, "_keys", None)
    bridge.start(str(tmp_path))
    assert isinstance(bridge._keys, KeyRing) and bridge._keys.vault is None
