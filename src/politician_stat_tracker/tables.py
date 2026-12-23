"""The columns of every list, and how one is written to a CSV file, in both apps."""

from __future__ import annotations

import csv
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

from .congress_api import bill_label, bill_order, timing, when
from .fec_api import money
from .finances import describe_report, lowest_amount, trade_note
from .text import fold


@dataclass(frozen=True)
class Column:
    title: str
    text: Callable[[object], str]
    sort: Callable[[object], object] | None = None  # defaults to the text
    width: int | None = None
    stretch: bool = False  # shares the space the other columns leave


def write_csv(path: Path, columns: list[Column], records: Iterable) -> None:
    # The byte-order mark makes Excel read accented names correctly.
    with open(path, "w", newline="", encoding="utf-8-sig") as file:
        writer = csv.writer(file)
        writer.writerow(c.title for c in columns)
        for record in records:
            writer.writerow(c.text(record) for c in columns)


def with_link(columns: list[Column], link: Callable[[object], str]) -> list[Column]:
    return [*columns, Column("Link", link)]


MEMBERS = [
    Column("Name", lambda m: m.name, lambda m: fold(m.sort_name), stretch=True),
    Column("Party", lambda m: m.party, width=105),
    Column("Seat", lambda m: m.seat, width=115),
]

# Records are pairs of a vote and what the member answered.
VOTES = [
    Column("Date", lambda r: r[0].day, lambda r: (r[0].day, r[0].chamber, r[0].number), 95),
    Column("Voted", lambda r: r[1], width=80),
    Column("Bill", lambda r: r[0].issue, width=105),
    Column("Question", lambda r: r[0].question, width=150),
    Column("About", lambda r: r[0].title, stretch=True),
    Column("Result", lambda r: r[0].result, width=85),
]

BILLS = [
    Column("Introduced", lambda b: b["introduced"], width=95),
    Column("Bill", lambda b: bill_label(b["type"], b["number"]), bill_order, 105),
    Column("Title", lambda b: b["title"], stretch=True),
    Column("Latest action", lambda b: f"{b['action_date']}  {b['action']}", width=230),
]

MEETINGS = [
    Column("When", when, lambda m: m["starts"], 125),
    Column("Status", timing, width=90),
    Column("Type", lambda m: m["type"], width=90),
    Column("Topic", lambda m: m["title"], stretch=True),
]

REFERRALS = [
    Column("Referred", lambda b: b["referred"], width=95),
    Column("Bill", lambda b: bill_label(b["type"], b["number"]), bill_order, 105),
    Column("Title", lambda b: b["title"], stretch=True),
]

_AMOUNTS = [
    Column("Total", lambda g: money(g["total"]), lambda g: g["total"], 100),
    Column("Gifts", lambda g: f"{g['count']:,}", lambda g: g["count"], 70),
]
DONOR_COMMITTEES = [
    Column("Name", lambda g: g["name"], stretch=True),
    Column("Kind", lambda g: g["kind"], width=150), *_AMOUNTS,
]
EMPLOYERS = [Column("Employer", lambda g: g["name"], stretch=True), *_AMOUNTS]

TRADES = [
    Column("Traded", lambda t: t["day"], width=85),
    Column("Action", lambda t: t["action"], width=95),
    Column("Asset", lambda t: t["asset"], stretch=True),
    Column("Amount range", lambda t: t["amount"], lambda t: lowest_amount(t["amount"]), 155),
    Column("Owner", lambda t: t["owner"], width=105),
    Column("Days to disclose", lambda t: str(t["days"]), lambda t: t["days"], 110),
    Column("Notes", trade_note, width=75),
]

REPORTS = [
    Column("Filed", lambda r: r["filed"], width=95),
    Column("Report", lambda r: r["kind"], width=230),
    Column("Contents", describe_report, stretch=True),
]

STATE_BILLS = [
    Column("Latest", lambda b: b["action_date"], width=95),
    Column("Bill", lambda b: b["number"], width=90),
    Column("Role", lambda b: b["role"], width=90),
    Column("Title", lambda b: b["title"], stretch=True),
    Column("Latest action", lambda b: b["action"], width=170),
    Column("Session", lambda b: b["session"], width=80),
]

STATE_COMMITTEES = [
    Column("Committee", lambda c: c["name"], stretch=True),
    Column("Role", lambda c: c["role"].capitalize(), width=120),
    Column("Type", lambda c: "Subcommittee" if c["subcommittee"] else "Committee", width=115),
]

# Only for CSV files: the desktop shows officials in fewer columns.
OFFICIALS = [
    Column("Name", lambda o: o.name), Column("Office", lambda o: o.office),
    Column("District", lambda o: o.district), Column("Party", lambda o: o.party),
    Column("Level", lambda o: o.level), Column("Source", lambda o: o.source),
    Column("Checked", lambda o: o.checked), Column("Note", lambda o: o.warning),
    Column("Link", lambda o: o.url),
]
