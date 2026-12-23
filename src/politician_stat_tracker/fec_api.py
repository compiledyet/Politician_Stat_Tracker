"""Campaign donors from the OpenFEC API (needs a key).

Only totals are kept: per PAC or party committee, and per employer of individual
donors. Individual donors' names are never requested for display or stored.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from datetime import date
from itertools import product
from pathlib import Path

import httpx

from .member import Member
from .net import SyncError, get, http_client
from .store import Store

BASE_URL = "https://api.open.fec.gov/v1"
PAGE = 100
EMPLOYER_PAGES = 3
KEEP_EMPLOYERS = 100  # enough to count ties with fifth place

# Form 3 lines 11(b) and 11(c): contributions from party committees and from PACs
# and other committees. Joint fundraising transfers (line 12) are left out: they
# are the campaign's own fundraising, passed on.
COMMITTEE_LINES = ("F3-11B", "F3-11C")
KINDS = {"PAC": "PAC", "PTY": "Party committee", "CCM": "Candidate committee"}

# Answers donors give instead of an employer, compared without spaces or punctuation.
NOT_AN_EMPLOYER = re.compile(
    r"^(|NULL|NA|NONE|NO|NOTAPPLICABLE|NOTEMPLOYED|NOTCURRENTLYEMPLOYED|NOEMPLOYER|UNEMPLOYED"
    r"|RETIRED.*|SELF|SELFEMPLOYED?|SELF(EMPLOY|OWNED).*|ENTREPRENEUR|HOMEMAKER|HOUSEWIFE|STUDENT"
    r"|DISABLED|OWNER|BUSINESSOWNER|SMALLBUSINESSOWNER|INVESTOR|VOLUNTEER|REFUSED|UNKNOWN|OTHER"
    r"|(INFORMATION|INFO)?REQUESTED.*|INFORMATIONPENDING|INFORMATIONNOTPROVIDED|NOTPROVIDED"
    r"|.*BESTEFFORTS?.*)$"
)
COMPANY_ENDING = re.compile(r"( (INC|INCORPORATED|LLC|LLP|LP|PLLC|PC|CORP|CORPORATION|CO|LTD))+$")


EMPLOYER_NOTE = (
    "These are personal gifts added up by the employer each donor wrote down, not gifts "
    "from the companies, which cannot give to candidates. Employers written in different "
    "ways may be listed separately. Retired, self-employed and blank answers are left out."
)

TOP = 5
EMPTY = {"election": None, "committees": [], "employers": []}


def money(amount: float) -> str:
    return f"${amount:,.0f}"


def tie_note(ranked: list[dict]) -> str:
    """Contribution limits make ties common, so say when the cut-off is arbitrary."""
    if len(ranked) <= TOP:
        return ""
    last = ranked[TOP - 1]["total"]
    tied = sum(g["total"] == last for g in ranked[TOP:])
    if not tied:
        return ""
    return f"{tied} more gave the same amount as fifth place ({money(last)})."


def campaign_text(data: dict, chamber: str) -> str:
    if not data["election"]:
        return f"The FEC lists no {chamber} campaign for this member yet."
    first, last = data["periods"][0] - 1, data["periods"][-1]
    return (f"{data['election']} {chamber} campaign, money received {first}–{last}. "
            + "; ".join(data["campaigns"]))


def latest_election(years: Iterable[int], today: date) -> int | None:
    return max((y for y in years if y <= today.year), default=None)


def periods(member: Member, election: int, years: Iterable[int]) -> list[int]:
    """The two-year FEC reporting periods that make up one campaign.

    A Senate campaign normally spans three, fewer when the previous election for
    the seat was more recent, as with special elections.
    """
    last = election + election % 2
    if member.chamber == "House":
        return [last]
    previous = max((y for y in years if y < election), default=0)
    return [p for p in (last - 4, last - 2, last) if p > previous]


def employer_key(name: str | None) -> str:
    """A spelling-tolerant form of an employer's name; empty if it is not one."""
    words = " ".join(re.sub(r"[^A-Z0-9& ]", " ", re.sub(r"[.']", "", (name or "").upper())).split())
    if NOT_AN_EMPLOYER.match(re.sub(r"[^A-Z0-9]", "", words)):
        return ""
    return COMPANY_ENDING.sub("", words.removeprefix("THE ")) or words


def total_employers(rows: Iterable[dict]) -> list[dict]:
    groups: dict[str, dict] = {}
    for row in rows:
        if key := employer_key(row["employer"]):
            # Rows arrive largest first, so the commonest spelling names the group.
            group = groups.setdefault(key, {"name": row["employer"], "total": 0.0, "count": 0})
            group["total"] += row["total"] or 0
            group["count"] += row["count"] or 0
    return ranked(groups.values())


def total_committees(rows: Iterable[dict]) -> list[dict]:
    groups: dict[str, dict] = {}
    for row in rows:
        # Memo entries repeat money already counted elsewhere in the report.
        if row.get("memoed_subtotal"):
            continue
        name = row.get("contributor_name") or "Name not given"
        committee = row.get("contributor_id") or ""
        group = groups.setdefault(committee or name, {
            "id": committee, "name": name, "total": 0.0, "count": 0,
            "kind": KINDS.get(row.get("entity_type"), "Committee"),
        })
        group["total"] += row["contribution_receipt_amount"] or 0
        group["count"] += 1
    return ranked(g for g in groups.values() if g["total"] > 0)


def ranked(groups: Iterable[dict]) -> list[dict]:
    result = [{**g, "total": round(g["total"], 2)} for g in groups]
    return sorted(result, key=lambda g: (-g["total"], g["name"]))


def sync_donors(
    db_path: Path, member: Member, key: str,
    report: Callable[[str], None] = lambda text: None, client: httpx.Client | None = None,
    today: date | None = None,
) -> None:
    with client or http_client(90) as http:
        try:
            data = _donors(http, member, key, report, today or date.today())
        except (KeyError, TypeError, AttributeError) as error:
            raise SyncError("OpenFEC sent data in an unexpected format.") from error
    with Store(db_path) as store:
        store.put_cache(f"donors:{member.id}", data)


def _donors(http: httpx.Client, member: Member, key: str, report, today: date) -> dict:
    def ask(path: str, **params) -> dict:
        response = get(http, f"{BASE_URL}/{path}/", "OpenFEC", retry=True,
                       params=params, headers={"X-Api-Key": key})
        try:
            return response.json()
        except ValueError as error:
            raise SyncError("OpenFEC sent unreadable data.") from error

    nothing = {"election": None, "committees": [], "employers": []}
    prefix = "S" if member.chamber == "Senate" else "H"
    ids = [i for i in member.record["id"].get("fec", []) if i.startswith(prefix)]
    if not ids:
        return nothing

    report("Finding the latest campaign")
    # Some members have an old, unused ID as well, so take the most recent campaign.
    campaigns = [
        (year, c["candidate_id"], c)
        for c in ask("candidates", candidate_id=ids, per_page=PAGE)["results"]
        if (year := latest_election(c["election_years"] or [], today))
    ]
    if not campaigns:
        return nothing
    election, candidate, details = max(campaigns, key=lambda c: c[:2])
    active = details["cycles"]  # a first-time candidate has no earlier periods
    cycles = [p for p in periods(member, election, details["election_years"]) if p in active]
    found = ask(f"candidate/{candidate}/committees", designation="P", cycle=cycles,
                per_page=PAGE)["results"]
    funds = sorted({c["committee_id"]: c["name"] for c in found}.items())
    result = {**nothing, "election": election, "periods": cycles, "candidate": candidate,
              "campaigns": [name for _, name in funds]}
    if not funds or not cycles:
        return {**result, "election": None}
    fund_ids = [fund for fund, _ in funds]

    report("Adding up employers of individual donors")
    rows: list[dict] = []
    for cycle in reversed(cycles):
        for page in range(1, EMPLOYER_PAGES + 1):
            answer = ask("schedules/schedule_a/by_employer", committee_id=fund_ids, cycle=cycle,
                         sort="-total", per_page=PAGE, page=page)
            rows += answer["results"]
            if page >= answer["pagination"]["pages"]:
                break
    rows.sort(key=lambda row: -(row["total"] or 0))
    result["employers"] = total_employers(rows)[:KEEP_EMPLOYERS]

    contributions: list[dict] = []
    # The service uses only the first line number of a list, so ask for each in turn.
    for cycle, line in product(cycles, COMMITTEE_LINES):
        position: dict = {}
        while True:
            report(f"Adding up PAC contributions: {len(contributions)} read")
            answer = ask(
                "schedules/schedule_a", committee_id=fund_ids, two_year_transaction_period=cycle,
                line_number=line, per_page=PAGE,
                sort="-contribution_receipt_amount", **position,
            )
            contributions += answer["results"]
            position = answer["pagination"].get("last_indexes") or {}
            if len(answer["results"]) < PAGE or not position:
                break
    result["committees"] = total_committees(contributions)
    return result
