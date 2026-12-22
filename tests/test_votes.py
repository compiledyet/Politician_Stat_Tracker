from datetime import date

import httpx
import pytest

from politician_stat_tracker.member import Member
from politician_stat_tracker.net import SyncError
from politician_stat_tracker.store import Store
from politician_stat_tracker.votes import (
    classify, parse_house, parse_senate, senate_session, summarize, sync_votes,
)

NO_SUCH_ROLL = b'<xml>Error sanitizing file "roll999.xml". Please try again.</xml>'


def house_xml(day="14-Jan-2025", issue="H R 153", question="On Passage", desc="A Bill",
              casts=(("F000468", "Yea"),), extra=""):
    votes = "".join(
        f'<recorded-vote><legislator name-id="{m}">X</legislator><vote>{c}</vote></recorded-vote>'
        for m, c in casts)
    return (f"<rollcall-vote><vote-metadata><legis-num>{issue}</legis-num>"
            f"<vote-question>{question}</vote-question><vote-result>Passed</vote-result>{extra}"
            f"<action-date>{day}</action-date><vote-desc>{desc}</vote-desc></vote-metadata>"
            f"<vote-data>{votes}</vote-data></rollcall-vote>").encode()


def senate_xml(day="January 21, 2025,  06:46 PM", cast="Nay"):
    return (f"<roll_call_vote><vote_date>{day}</vote_date><question>On Passage of the Bill"
            f"</question><vote_title>S. 5, As Amended</vote_title><vote_result>Bill Passed"
            f"</vote_result><document><document_name>S. 5</document_name></document><members>"
            f"<member><vote_cast>{cast}</vote_cast><lis_member_id>S275</lis_member_id></member>"
            f"</members></roll_call_vote>").encode()


def menu_xml(year, numbers):
    votes = "".join(f"<vote><vote_number>{n:05d}</vote_number></vote>" for n in numbers)
    return (f"<vote_summary><congress_year>{year}</congress_year><votes>{votes}</votes>"
            f"</vote_summary>").encode()


class Site:
    """Serves pages by URL ending and remembers what was asked for."""

    def __init__(self, pages, default=httpx.Response(200, content=NO_SUCH_ROLL)):
        self.pages, self.default, self.asked = pages, default, []

    def client(self):
        def handle(request):
            path = request.url.path
            self.asked.append(path)
            body = next((b for end, b in self.pages.items() if path.endswith(end)), None)
            if body is None:
                return self.default
            return body if isinstance(body, httpx.Response) else httpx.Response(200, content=body)

        return httpx.Client(transport=httpx.MockTransport(handle))


@pytest.fixture
def db(tmp_path):
    return tmp_path / "tracker.db"


def test_parse_house_vote():
    vote, casts = parse_house(house_xml(), 2025, 10)
    assert (vote.id, vote.day, vote.issue, vote.kind) == (
        "H2025-10", "2025-01-14", "H.R. 153", "passage")
    assert vote.url == "https://clerk.house.gov/Votes/202510"
    assert casts == {"F000468": "Yea"}
    assert parse_house(NO_SUCH_ROLL, 2025, 999) is None


def test_parse_senate_vote():
    vote, casts = parse_senate(senate_xml(), 2025, 10)
    assert (vote.day, vote.issue, vote.kind) == ("2025-01-21", "S. 5", "passage")
    assert vote.url.endswith("/vote1191/vote_119_1_00010.htm")
    assert casts == {"S275": "Nay"}


@pytest.mark.parametrize("issue, question, title, kind", [
    ("H.R. 1", "On Motion to Suspend the Rules and Pass, as Amended", "", "passage"),
    ("H.J.Res. 2", "Passage, Objections of the President To The Contrary Notwithstanding", "",
     "passage"),
    ("S.J.Res. 3", "On the Joint Resolution", "S.J.Res. 3", "passage"),
    ("S. 1353", "On the Motion", "Motion to Concur in the House Amendment to S. 1353", "passage"),
    ("S. 1071", "On the Cloture Motion",
     "Motion to Invoke Cloture: Motion to Concur in the House Amendment to S. 1071", "other"),
    ("H.Res. 5", "On Agreeing to the Resolution", "", "other"),
    ("H.Con.Res. 14", "On Motion to Concur in the Senate Amendment", "", "other"),
    ("H.R. 1", "On Agreeing to the Amendment", "", "other"),
    ("PN11-7", "On the Nomination", "", "other"),
    ("QUORUM", "Call by States", "", "quorum"),
])
def test_classify(issue, question, title, kind):
    assert classify(issue, question, title) == kind


def test_quorum_calls_do_not_count_as_abstaining():
    quorum, _ = parse_house(house_xml(issue="QUORUM", question="Call by States"), 2025, 1)
    speaker, _ = parse_house(house_xml(issue="", question="Election of the Speaker"), 2025, 2)
    bill, _ = parse_house(house_xml(), 2025, 3)
    result = summarize([(quorum, "Present"), (speaker, "Jeffries"), (bill, "Present"),
                        (bill, "Not Voting"), (bill, "Present, Giving Live Pair")])
    assert (result.total, result.present, result.not_voting) == (4, 2, 1)


def test_senate_sessions():
    assert [senate_session(y) for y in (2025, 2026, 2027)] == [(119, 1), (119, 2), (120, 1)]


def test_house_sync_fetches_only_new_and_recent_votes(db, members):
    today = date(2025, 3, 10)
    pages = {f"2025/roll{n:03d}.xml": house_xml(day="14-Jan-2025") for n in range(1, 20)}
    pages["2025/roll020.xml"] = house_xml(day="7-Mar-2025", casts=[("F000468", "Present")])
    sync_votes(db, "House", client=Site(pages).client(), today=today)
    with Store(db) as store:
        assert len(store.votes_by(members["TX"])) == 20
        assert store.votes_by(members["AK"]) == []

    # Roll 20 is corrected and roll 21 appears; older ones are not requested again.
    pages["2025/roll020.xml"] = house_xml(day="7-Mar-2025", casts=[("F000468", "Nay")])
    pages["2025/roll021.xml"] = house_xml(day="10-Mar-2025")
    site = Site(pages)
    sync_votes(db, "House", client=site.client(), today=today)
    assert not any(path.endswith("roll019.xml") for path in site.asked)
    with Store(db) as store:
        votes = {v.number: cast for v, cast in store.votes_by(members["TX"])}
    assert len(votes) == 21 and votes[20] == "Nay"


def test_interrupted_sync_keeps_progress_and_resumes(db):
    pages = {f"roll{n:03d}.xml": house_xml() for n in range(1, 31)}
    broken = {**pages, "roll020.xml": httpx.Response(500)}
    with pytest.raises(SyncError, match="House Clerk"):
        sync_votes(db, "House", client=Site(broken).client(), today=date(2025, 6, 1))
    with Store(db) as store:
        assert len(store.vote_days("House", 2025)) == 16  # the first chunk
        assert store.votes_synced_at("House") is None
    sync_votes(db, "House", client=Site(pages).client(), today=date(2025, 6, 1))
    with Store(db) as store:
        assert len(store.vote_days("House", 2025)) == 30


def test_senate_sync_uses_lis_ids(db, members):
    site = Site({"vote_menu_119_1.xml": menu_xml(2025, [1, 2]),
                 "00001.xml": senate_xml(), "00002.xml": senate_xml(cast="Not Voting")})
    sync_votes(db, "Senate", client=site.client(), today=date(2025, 6, 1))
    with Store(db) as store:
        casts = sorted(cast for _, cast in store.votes_by(members["WA"]))
    assert casts == ["Nay", "Not Voting"]


def test_senate_refusal_stops_at_once_and_keeps_newest(db):
    site = Site({"vote_menu_119_1.xml": menu_xml(2025, [1, 2, 3, 4]), "00004.xml": senate_xml()},
                default=httpx.Response(403))
    with pytest.raises(SyncError, match="refusing requests"):
        sync_votes(db, "Senate", client=site.client(), today=date(2025, 6, 1))
    assert [p[-9:] for p in site.asked[1:]] == ["00004.xml", "00003.xml"]  # no retries
    with Store(db) as store:
        assert list(store.vote_days("Senate", 2025)) == [4]


def test_senate_site_answering_with_another_year(db):
    # In early January the new session's list does not exist yet.
    pages = {"vote_menu_119_1.xml": menu_xml(2025, []), "vote_menu_119_2.xml": menu_xml(2026, []),
             "vote_menu_120_1.xml": menu_xml(2026, [7])}
    site = Site(pages)
    sync_votes(db, "Senate", client=site.client(), today=date(2027, 1, 4))
    assert not any("00007" in path for path in site.asked)
    # For a finished year it means something is wrong.
    pages["vote_menu_119_1.xml"] = menu_xml(2026, [7])
    with pytest.raises(SyncError, match="2025"):
        sync_votes(db, "Senate", client=Site(pages).client(), today=date(2027, 1, 4))


def test_chambers_since(members):
    start = date(2025, 1, 3)
    assert members["OK"].chambers_since(start) == ["Senate", "House"]
    assert members["WA"].chambers_since(start) == ["Senate"]
    assert members["OH"].chambers_since(start) == ["Senate"]


def test_senator_without_lis_id_has_no_votes(db, members):
    record = {**members["WA"].record, "id": {"bioguide": "C000127"}}
    with Store(db) as store:
        assert store.votes_by(Member(record)) == []
