"""Stock trades of House members, from the periodic transaction reports (PTRs) that
the House Clerk publishes as PDF files. No API key is needed."""

from __future__ import annotations

import csv
import io
import re
import unicodedata
import zipfile
from dataclasses import dataclass, field
from datetime import date

from pypdf import PdfReader

from .member import Member

FIRST_YEAR = 2025
BASE_URL = "https://disclosures-clerk.house.gov/public_disc"

ACTIONS = {"P": "Purchase", "S": "Sale", "S (partial)": "Sale (partial)", "E": "Exchange"}
OWNERS = {"": "Self", "SP": "Spouse", "JT": "Joint", "DC": "Dependent child"}
DATE = re.compile(r"^\d{2}/\d{2}/\d{4}$")
TICKER = re.compile(r"\(([A-Z][A-Z0-9.\-/]{0,9})\)")

# The form's fixed typography, in points. Trades, and the notes under each trade,
# can only be told apart by size.
TRADE_SIZE, NOTE_SIZE, TABLE_HEAD_SIZE, SECTION_SIZE = 9.0, 8.5, 9.4, 12.0


class UnreadableFiling(Exception):
    """The PDF is not laid out like the standard form."""


class ScannedFiling(UnreadableFiling):
    """The PDF holds only a picture of a paper form."""


@dataclass(frozen=True)
class Filing:
    id: str
    kind: str  # P = trades, O/A/T = annual, amended and final reports
    year: int
    filed: str  # ISO date

    @property
    def url(self) -> str:
        folder = "ptr-pdfs" if self.kind == "P" else "financial-pdfs"
        return f"{BASE_URL}/{folder}/{self.year}/{self.id}.pdf"


@dataclass
class _Row:
    cells: dict[str, list[str]] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def text(self, column: str) -> str:
        return " ".join(" ".join(self.cells.get(column, [])).split())


def iso_date(text: str) -> str:
    month, day, year = (int(part) for part in text.split("/"))
    return date(year, month, day).isoformat()


# Reading a report


def parse_report(pdf: bytes) -> list[dict]:
    """The trades in one report, in the order listed."""
    try:
        pages = [_chunks(page) for page in PdfReader(io.BytesIO(pdf)).pages]
    except Exception as error:  # a damaged PDF can make the library fail in many ways
        raise UnreadableFiling("not a readable PDF") from error
    if not any(pages):
        raise ScannedFiling("a scan without text")
    rows: list[_Row] = []
    for chunks in pages:
        if _read_page(chunks, rows):
            break
    trades = [_trade(row) for row in rows]
    if not trades:
        raise UnreadableFiling("no trades found")
    return trades


def _chunks(page) -> list[tuple[float, float, float, str]]:
    """(x, y, font size, text) for every piece of text on a page."""
    found = []

    def visit(text, matrix, text_matrix, _font, size):
        if text.strip():
            x = text_matrix[4] * matrix[0] + matrix[4]
            y = text_matrix[5] * matrix[3] + matrix[5]
            found.append((x, y, round(size * abs(text_matrix[0] * matrix[0]), 1), text.strip("\n")))

    page.extract_text(visitor_text=visit)
    return found


def _read_page(chunks: list, rows: list[_Row]) -> bool:
    """Add a page's trades to `rows`. True once the section after the trades is reached."""
    # Headings wrap, and "Notification Date" would repeat "Date", so use their first line.
    headings = [c for c in chunks if c[2] == TABLE_HEAD_SIZE]
    top = max((y for _, y, _, _ in headings), default=0)
    heads = {t.split()[0]: x for x, y, _, t in headings if y > top - 2}
    if not {"Asset", "Transaction", "Date", "Notification", "Amount"} <= heads.keys():
        return False
    # Row text starts at the same x as its column heading.
    columns = sorted((x, name) for name, x in heads.items()
                     if name in ("ID", "Owner", "Asset", "Transaction", "Date", "Notification",
                                 "Amount", "Cap."))
    sections = [y for _, y, size, _ in chunks if size == SECTION_SIZE and y < top]
    bottom = max(sections, default=float("-inf"))
    body = [c for c in chunks if bottom < c[1] < top - 2]

    def column(x: float) -> str:
        return max(((cx, name) for cx, name in columns if cx <= x + 4), default=columns[0])[1]

    # Every trade has its date on its first line, so dates mark where rows start.
    starts = sorted((y for x, y, size, t in body if size == TRADE_SIZE
                     and column(x) == "Date" and DATE.match(t.strip())), reverse=True)
    here = [_Row() for _ in starts]
    for x, y, size, text in body:
        above = [i for i, start in enumerate(starts) if start >= y - 2]
        # Text above the first date continues the last trade of the page before.
        row = here[above[-1]] if above else rows[-1] if rows else None
        if row is None:
            continue
        if size == TRADE_SIZE:
            row.cells.setdefault(column(x), []).append(text)
        elif size == NOTE_SIZE:
            row.notes.append(text)
    rows += here
    return bool(sections)


def _trade(row: _Row) -> dict:
    action, amount = row.text("Transaction"), row.text("Amount")
    asset, owner = row.text("Asset"), row.text("Owner")
    if action not in ACTIONS or owner not in OWNERS or not asset or "$" not in amount:
        # Better to send the reader to the original than to show a misread trade.
        raise UnreadableFiling("an entry could not be read")
    notes = _notes(row.notes)
    tickers = TICKER.findall(asset)
    try:
        day = iso_date(row.text("Date"))
    except ValueError as error:
        raise UnreadableFiling("an entry has an impossible date") from error
    return {
        "day": day, "action": ACTIONS[action], "asset": asset,
        "ticker": tickers[-1] if tickers else "", "amount": amount, "owner": OWNERS[owner],
        "status": notes.get("FS", ""), "note": notes.get("D", ""),
    }


def _notes(pieces: list[str]) -> dict[str, str]:
    """Labelled notes by initials. The form's label font drops all but the capitals, so
    'Filing Status' arrives as F and S, 'Description' as D."""
    notes: dict[str, str] = {}
    label = ""
    for piece in pieces:
        if "\x00" in piece and piece.rstrip().endswith(":"):
            label = re.sub(r"[^A-Z]", "", piece)
        elif label:
            notes[label] = f"{notes.get(label, '')} {piece.strip()}".strip()
    return notes


# Finding a member's reports


def fold(name: str) -> str:
    plain = unicodedata.normalize("NFKD", name)
    return re.sub(r"[^a-z]", "", "".join(c for c in plain if not unicodedata.combining(c)).lower())


def parse_index(archive: bytes) -> list[dict]:
    with zipfile.ZipFile(io.BytesIO(archive)) as files:
        name = next(n for n in files.namelist() if n.lower().endswith(".txt"))
        text = files.read(name).decode("utf-8-sig", errors="replace")
    return list(csv.DictReader(io.StringIO(text), delimiter="\t", quoting=csv.QUOTE_NONE))


def belongs_to(row: dict, member: Member) -> bool:
    """Whether an index row is this member's. Needs the last name plus the same seat, or the
    same state and first name for members whose district number has changed."""
    seats = {f"{t['state']}{max(t.get('district') or 0, 0):02d}"
             for t in member.record["terms"] if t["type"] == "rep"}
    name = member.record["name"]
    last, filed_last = fold(name["last"]), fold(row["Last"])
    if not filed_last or not (last in filed_last or filed_last in last):
        return False
    if row["StateDst"] in seats:
        return True
    firsts = {fold(name.get(k) or "") for k in ("first", "nickname")} - {""}
    first = fold(row["First"])
    return row["StateDst"][:2] in {s[:2] for s in seats} and any(first.startswith(f) for f in firsts)
