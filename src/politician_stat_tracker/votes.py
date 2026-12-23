"""Roll-call votes, from the House Clerk and the Senate. Neither needs an API key."""

from __future__ import annotations

import re
import time
import xml.etree.ElementTree as ET
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from itertools import count
from pathlib import Path

import httpx

from .member import NON_VOTING, Member
from .net import SyncError, get, http_client, in_chunks
from .store import Store

FIRST_YEAR = 2025  # start of the 119th Congress
START = date(FIRST_YEAR, 1, 3)
RECHECK = timedelta(days=7)  # recent votes are sometimes corrected
# The Senate site blocks visitors who download quickly, so go one at a time.
SENATE_PAUSE = 0.75  # seconds
MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()

HOUSE = "https://clerk.house.gov"
SENATE = "https://www.senate.gov/legislative/LIS"

BILL_STYLE = {
    "H R": "H.R.", "H RES": "H.Res.", "H J RES": "H.J.Res.", "H CON RES": "H.Con.Res.",
    "S": "S.", "S RES": "S.Res.", "S J RES": "S.J.Res.", "S CON RES": "S.Con.Res.",
}
CAN_BECOME_LAW = re.compile(r"^(H\.R\.|S\.|H\.J\.Res\.|S\.J\.Res\.) ?\d")
PASSAGE_QUESTION = re.compile(
    r"^on (passage|motion to suspend the rules and (pass|concur)|motion to concur in the|"
    r"(agreeing to )?the conference report|the joint resolution|overriding the veto)"
    r"|^passage, objections of the president",
    re.IGNORECASE,
)
CONCUR = re.compile(r"^motion to concur in the (house|senate) amendments? to", re.IGNORECASE)

PRESENT = "Present"
NOT_VOTING = "Not Voting"


@dataclass(frozen=True)
class Vote:
    id: str
    chamber: str
    year: int
    number: int
    day: str  # ISO date
    issue: str
    question: str
    title: str
    result: str
    kind: str  # passage, quorum, or other
    url: str


@dataclass(frozen=True)
class Summary:
    total: int
    present: int
    not_voting: int


def summarize(votes: list[tuple[Vote, str]]) -> Summary:
    """Counts exclude quorum calls, where 'Present' is attendance, not abstention."""
    casts = [cast for vote, cast in votes if vote.kind != "quorum"]
    return Summary(
        len(casts), sum(c.startswith(PRESENT) for c in casts), casts.count(NOT_VOTING)
    )


def describe_votes(votes: list[tuple[Vote, str]], complete: bool, member: Member) -> str:
    """The line above a member's votes. `complete` is false until every vote is downloaded."""
    text = ""
    if complete or votes:
        s = summarize(votes)
        text = "No recorded votes." if not s.total else (
            f"{s.total:,} roll-call votes: Present (abstained) {s.present} "
            f"({s.present / s.total:.1%})"
            f"  ·  Not voting {s.not_voting} ({s.not_voting / s.total:.1%})"
        )
        if not complete:
            text = f"Incomplete, counting only votes downloaded so far. {text}"
    if member.state in NON_VOTING:
        text += " Delegates cannot vote on the final passage of bills."
    return text.strip()


def vote_chambers(member: Member) -> list[str]:
    """The chambers whose votes this member can appear in."""
    return member.chambers_since(START)


def votes_synced_at(store: Store, member: Member) -> datetime | None:
    times = [store.votes_synced_at(chamber) for chamber in vote_chambers(member)]
    return min(times) if times and all(times) else None


def sync_member_votes(
    db_path: Path, member: Member, report: Callable[[str], None] = lambda text: None
) -> None:
    for chamber in vote_chambers(member):
        sync_votes(db_path, chamber, report)


def classify(issue: str, question: str, title: str) -> str:
    if issue.upper() == "QUORUM" or question.lower().startswith(("call by states", "quorum")):
        return "quorum"
    if CAN_BECOME_LAW.match(issue) and (PASSAGE_QUESTION.match(question) or CONCUR.match(title)):
        return "passage"
    return "other"


def _text(node: ET.Element, path: str) -> str:
    return " ".join((node.findtext(path) or "").split())


def _month(name: str) -> int:
    # Not strptime: its month names depend on the user's language settings.
    return MONTHS.index(name[:3].lower()) + 1


def parse_house(xml: bytes, year: int, number: int) -> tuple[Vote, dict[str, str]] | None:
    """None when the Clerk has no such roll call (it answers with a small error document)."""
    root = ET.fromstring(xml)
    meta = root.find("vote-metadata")
    if meta is None:
        return None
    day, month, vote_year = _text(meta, "action-date").split("-")
    prefix, _, digits = _text(meta, "legis-num").rpartition(" ")
    issue = f"{BILL_STYLE[prefix]} {digits}" if prefix in BILL_STYLE else _text(meta, "legis-num")
    question, title = _text(meta, "vote-question"), _text(meta, "vote-desc")
    if not title and (author := _text(meta, "amendment-author")):
        title = author  # e.g. "Roy of Texas Amendment No. 1"
    vote = Vote(
        f"H{year}-{number}", "House", year, number,
        date(int(vote_year), _month(month), int(day)).isoformat(),
        issue, question, title, _text(meta, "vote-result"), classify(issue, question, title),
        f"{HOUSE}/Votes/{year}{number}",
    )
    casts = {
        entry.find("legislator").get("name-id"): _text(entry, "vote")
        for entry in root.iter("recorded-vote")
    }
    return vote, casts


def parse_senate(xml: bytes, year: int, number: int) -> tuple[Vote, dict[str, str]]:
    root = ET.fromstring(xml)
    month, day, vote_year = re.match(
        r"(\w+) (\d+), (\d{4})", _text(root, "vote_date")
    ).groups()
    issue = _text(root, "document/document_name") or _text(root, "amendment/amendment_number")
    question, title = _text(root, "question"), _text(root, "vote_title")
    congress, session = senate_session(year)
    vote = Vote(
        f"S{year}-{number}", "Senate", year, number,
        date(int(vote_year), _month(month), int(day)).isoformat(),
        issue, question, title or _text(root, "vote_document_text"), _text(root, "vote_result"),
        classify(issue, question, title), f"{_senate_vote(congress, session, number)}.htm",
    )
    casts = {
        _text(member, "lis_member_id"): _text(member, "vote_cast")
        for member in root.iter("member")
    }
    return vote, casts


def senate_session(year: int) -> tuple[int, int]:
    return (year - 1787) // 2, 1 if year % 2 else 2


def _senate_vote(congress: int, session: int, number: int) -> str:
    folder = f"vote{congress}{session}"
    return f"{SENATE}/roll_call_votes/{folder}/vote_{congress}_{session}_{number:05d}"


def sync_votes(
    db_path: Path,
    chamber: str,
    report: Callable[[str], None] = lambda text: None,
    client: httpx.Client | None = None,
    today: date | None = None,
) -> None:
    """Download votes we lack. Progress is saved as it goes, so a stopped sync resumes."""
    today = today or date.today()
    download = _sync_house if chamber == "House" else _sync_senate
    with client or http_client() as http, Store(db_path) as store:
        try:
            # Newest first, so a stopped download still has the most useful part.
            for year in range(today.year, FIRST_YEAR - 1, -1):
                download(http, store, year, today, report)
        except (ET.ParseError, AttributeError, KeyError, ValueError) as error:
            raise SyncError(f"The {chamber} vote data has an unexpected format.") from error
        store.set_meta(f"votes_synced_at:{chamber}", datetime.now(timezone.utc).isoformat())


def _settled(store: Store, chamber: str, year: int, today: date) -> set[int]:
    """Votes already stored and old enough not to need rechecking."""
    cutoff = (today - RECHECK).isoformat()
    return {n for n, day in store.vote_days(chamber, year).items() if day < cutoff}


def _sync_house(http, store: Store, year: int, today: date, report) -> None:
    settled = _settled(store, "House", year, today)

    def fetch(number: int):
        url = f"{HOUSE}/evs/{year}/roll{number:03d}.xml"
        return parse_house(get(http, url, "The House Clerk").content, year, number)

    # The Clerk publishes no list, so read on until a whole chunk is missing.
    numbers = (n for n in count(1) if n not in settled)
    saved = 0
    for chunk in in_chunks(fetch, numbers):
        found = [item for item in chunk if item]
        store.save_votes(found)
        saved += len(found)
        report(f"Downloading {year} House votes: {saved}")
        if not chunk[-1]:
            break


def _sync_senate(http, store: Store, year: int, today: date, report) -> None:
    congress, session = senate_session(year)
    menu = ET.fromstring(get(
        http, f"{SENATE}/roll_call_lists/vote_menu_{congress}_{session}.xml", "The Senate site"
    ).content)
    # Before a session's first vote the site answers with a different session's list.
    if _text(menu, "congress_year") != str(year):
        if year == today.year:
            return
        raise SyncError(f"The Senate site did not return its {year} vote list.")
    settled = _settled(store, "Senate", year, today)
    numbers = (int(_text(v, "vote_number")) for v in menu.iter("vote"))
    wanted = sorted((n for n in numbers if n not in settled), reverse=True)

    for done, number in enumerate(wanted, 1):
        time.sleep(SENATE_PAUSE)
        url = f"{_senate_vote(congress, session, number)}.xml"
        page = get(http, url, "The Senate site").content
        store.save_votes([parse_senate(page, year, number)])
        report(f"Downloading {year} Senate votes slowly, as the site requires: "
               f"{done} of {len(wanted)}")
