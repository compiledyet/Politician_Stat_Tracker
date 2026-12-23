"""A member's disclosed trades and links to their financial reports, both chambers.

Stored per chamber as {"trades": [...], "reports": [...]}. Amounts are the ranges the
member reported; nothing here adds them up or estimates values.
"""

from __future__ import annotations

import zipfile
from collections.abc import Callable
from datetime import date
from pathlib import Path

import httpx

from . import house_trades, senate_trades
from .member import Member
from .net import MissingError, SyncError, get, http_client, in_chunks
from .store import Store

START = date(house_trades.FIRST_YEAR, 1, 3)
CLERK = "The House Clerk"

READ, SCANNED, UNREADABLE, LINK = "read", "scanned", "unreadable", "link"


def cache_key(chamber: str, member: Member) -> str:
    return f"finances:{chamber}:{member.id}"


def _report(id: str, kind: str, filed: str, url: str, state: str, trades=()) -> dict:
    return {"id": id, "kind": kind, "filed": filed, "url": url, "state": state,
            "trades": list(trades)}


def all_trades(reports: list[dict]) -> list[dict]:
    """Every trade with the details of the report it came from."""
    return [
        {**trade, "filed": report["filed"], "url": report["url"],
         "days": (date.fromisoformat(report["filed"]) - date.fromisoformat(trade["day"])).days}
        for report in reports for trade in report["trades"]
    ]


def describe_report(report: dict, place: str = "listed above") -> str:
    """`place` says where the screen lists the trades."""
    if report["state"] == READ:
        count = len(report["trades"])
        return f"{count} trade{'' if count == 1 else 's'}, {place}"
    return {
        SCANNED: "Scanned paper form: open the original to see its trades",
        UNREADABLE: "Could not be read reliably: open the original to see its trades",
        LINK: "Lists assets, income and debts: open the original",
    }[report["state"]]


def summary_text(reports: list[dict], place: str = "below") -> str:
    """`place` says where the screen lists the reports."""
    trades = sum(len(r["trades"]) for r in reports)
    read = sum(r["state"] == READ for r in reports)
    missing = sum(r["state"] in (SCANNED, UNREADABLE) for r in reports)
    if not read and not missing:
        return "No trade reports found since January 2025."
    if not read:
        return (f"{missing} trade report{'' if missing == 1 else 's'} since January 2025, which the app "
                f"cannot read. Open the originals {place} to see their trades.")
    text = f"{trades:,} trades in {read} trade report{'' if read == 1 else 's'} since January 2025."
    if missing:
        text += (f" Not included: {missing} more trade report{'' if missing == 1 else 's'} the app "
                 f"cannot read, listed {place}. Open them to see their trades.")
    return text


def trade_note(trade: dict) -> str:
    status = trade["status"] if trade["status"] not in ("", "New") else ""
    return "; ".join(part for part in (status, trade["note"]) if part)


def lowest_amount(text: str) -> float:
    """For sorting only: the lower end of a reported range."""
    digits = text.partition("$")[2].partition("-")[0].replace(",", "").strip()
    try:
        return float(digits)
    except ValueError:
        return 0.0


def _already_read(store: Store, key: str) -> dict[str, dict]:
    """Published reports never change, so ones we could read are not fetched again."""
    cached = store.get_cache(key)
    return {r["id"]: r for r in cached[1] if r["state"] in (READ, SCANNED)} if cached else {}


# House

ANNUAL = {"O": "Annual report", "A": "Amended annual report", "T": "Final report"}


def sync_house(
    db_path: Path, member: Member, report: Callable[[str], None] = lambda text: None,
    client: httpx.Client | None = None, today: date | None = None,
) -> None:
    key = cache_key("House", member)
    today = today or date.today()
    with client or http_client(60) as http, Store(db_path) as store:
        report("Finding financial reports")
        filings = []
        for year in range(house_trades.FIRST_YEAR, today.year + 1):
            filings += _house_filings(http, member, year, today)
        known = _already_read(store, key)

        def read(filing: house_trades.Filing) -> dict:
            if filing.kind != "P":
                return _report(filing.id, ANNUAL[filing.kind], filing.filed, filing.url, LINK)
            if filing.id in known:
                return known[filing.id]
            pdf = get(http, filing.url, CLERK, retry=True).content
            state, trades = READ, []
            try:
                trades = house_trades.parse_report(pdf)
            except house_trades.ScannedFiling:
                state = SCANNED
            except house_trades.UnreadableFiling:
                state = UNREADABLE
            return _report(filing.id, "Trade report", filing.filed, filing.url, state, trades)

        reports: list[dict] = []
        for chunk in in_chunks(read, filings):
            reports += chunk
            report(f"Reading financial reports: {len(reports)} of {len(filings)}")
        store.put_cache(key, reports)


def _house_filings(http, member: Member, year: int, today: date) -> list[house_trades.Filing]:
    try:
        archive = get(http, f"{house_trades.BASE_URL}/financial-pdfs/{year}FD.zip", CLERK,
                      retry=True).content
    except MissingError:
        if year == today.year:  # nothing filed yet this January
            return []
        raise
    try:
        return [
            house_trades.Filing(r["DocID"].strip(), r["FilingType"], year,
                                house_trades.iso_date(r["FilingDate"]))
            for r in house_trades.parse_index(archive)
            if (r["FilingType"] == "P" or r["FilingType"] in ANNUAL)
            and house_trades.belongs_to(r, member)
        ]
    except (zipfile.BadZipFile, KeyError, ValueError, StopIteration, AttributeError) as error:
        raise SyncError(f"{CLERK} sent a list of reports the app cannot read.") from error


# Senate


def sync_senate(
    db_path: Path, member: Member, site: senate_trades.SenateSite,
    report: Callable[[str], None] = lambda text: None,
) -> None:
    key = cache_key("Senate", member)
    last_name = member.record["name"]["last"]
    with Store(db_path) as store:
        known = _already_read(store, key)
        report("Searching the Senate disclosure site")
        reports = []
        found = _own(site.find_reports(last_name, member.state, senate_trades.TRADE_REPORT), member)
        for number, item in enumerate(found, 1):
            report(f"Reading Senate trade reports: {number} of {len(found)}")
            if item["id"] in known:
                reports.append(known[item["id"]])
                continue
            state, trades = SCANNED, []
            if not item["scanned"]:
                state = READ
                try:
                    trades = site.read_trades(item["url"])
                except ValueError:
                    state = UNREADABLE
            reports.append(_report(item["id"], "Trade report", item["filed"], item["url"], state,
                                   trades))
        annual = _own(site.find_reports(last_name, member.state, senate_trades.ANNUAL_REPORT),
                      member)
        reports += [_report(i["id"], i["title"] or "Annual report", i["filed"], i["url"], LINK)
                    for i in annual]
        store.put_cache(key, reports)


def _own(found: list[dict], member: Member) -> list[dict]:
    """The site matches part of a name, so check for the whole last name. Filed names may
    carry more words, such as "Jr."."""
    def words(name: str) -> str:
        return f" {' '.join(filter(None, map(house_trades.fold, name.split())))} "

    wanted = words(member.record["name"]["last"])
    return [r for r in found if wanted in words(r["last"])]
