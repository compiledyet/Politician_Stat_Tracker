"""Stock trades of senators, from the Senate's electronic disclosure site (eFD).

The site lets visitors search only after they agree to a statement about prohibited
uses. This module never agrees by itself: `accept` must follow the user's own
agreement to the text from `read_statement`. If the site refuses the app, it stops.
"""

from __future__ import annotations

import re
import time
from datetime import date
from html.parser import HTMLParser

import httpx

from .net import SyncError, get, http_client

SITE = "https://efdsearch.senate.gov"
HOME = f"{SITE}/search/home/"
SEARCH = f"{SITE}/search/"
SOURCE = "The Senate disclosure site"
PAUSE = 1.0  # seconds between requests
FIRST_DAY = "01/01/2025 00:00:00"
PAGE = 100

SENATOR = "[1]"
TRADE_REPORT, ANNUAL_REPORT = "[11]", "[7]"
OWNERS = {"self": "Self", "spouse": "Spouse", "joint": "Joint", "child": "Dependent child",
          "dependent": "Dependent child"}
ACTIONS = {"purchase": "Purchase", "sale (full)": "Sale", "sale": "Sale",
           "sale (partial)": "Sale (partial)", "exchange": "Exchange"}


class _Page(HTMLParser):
    """Collects the visible text, hidden form fields and table rows of a page."""

    def __init__(self, html: str):
        super().__init__()
        self.lines: list[str] = []
        self.fields: dict[str, str] = {}
        self.rows: list[list[str]] = []
        self.heads: list[str] = []
        self.links: list[str] = []
        self._skip = 0
        self._cell: list[str] | None = None
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag in ("script", "style"):
            self._skip += 1
        elif tag == "input" and values.get("name"):
            self.fields[values["name"]] = values.get("value") or ""
        elif tag == "tr":
            self.rows.append([])
        elif tag in ("td", "th"):
            self._cell = []
        elif tag == "a" and values.get("href"):
            self.links.append(values["href"])

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self._skip = max(self._skip - 1, 0)
        elif tag in ("td", "th") and self._cell is not None:
            text = " ".join(" ".join(self._cell).split())
            if tag == "th":
                self.heads.append(text)
            elif self.rows:
                self.rows[-1].append(text)
            self._cell = None

    def handle_data(self, data):
        text = " ".join(data.split())
        if text and not self._skip:
            self.lines.append(text)
            if self._cell is not None:
                self._cell.append(text)


def _us_date(text: str) -> str:
    month, day, year = (int(part) for part in text.split("/"))
    return date(year, month, day).isoformat()


class SenateSite:
    """One visit to the site. Create it, show `statement`, then call `accept`."""

    def __init__(self, http: httpx.Client | None = None):
        self.http = http or http_client(60)
        self.accepted = False
        page = _Page(self._get(HOME).text)
        self._token = page.fields.get("csrfmiddlewaretoken", "")
        try:
            start = next(i for i, t in enumerate(page.lines) if t.startswith("You must agree"))
            end = next(i for i, t in enumerate(page.lines) if t.startswith("I understand the"))
        except StopIteration as error:
            raise SyncError(f"{SOURCE} has changed, so its statement could not be shown.") from error
        self.statement = "\n\n".join(page.lines[start:end])
        self.agreement = page.lines[end]  # the wording beside the site's own checkbox
        if not self._token:
            raise SyncError(f"{SOURCE} has changed and could not be used.")

    def _get(self, url: str) -> httpx.Response:
        return get(self.http, url, SOURCE)

    def _post(self, url: str, data: dict, referer: str) -> httpx.Response:
        headers = {"Referer": referer, "X-CSRFToken": self.http.cookies.get("csrftoken", "")}
        return get(self.http, url, SOURCE, method="POST", data=data, headers=headers)

    def accept(self) -> None:
        """Send the agreement. Call only after the user has agreed to `statement`."""
        answer = self._post(
            HOME, {"prohibition_agreement": "1", "csrfmiddlewaretoken": self._token}, HOME)
        if "id=\"agreement_form\"" in answer.text:
            raise SyncError(f"{SOURCE} did not accept the agreement.")
        self.accepted = True

    def find_reports(self, last_name: str, state: str, kind: str) -> list[dict]:
        """A senator's reports of one kind, newest first."""
        found: list[dict] = []
        while True:
            time.sleep(PAUSE)
            answer = self._post(f"{SITE}/search/report/data/", {
                "start": str(len(found)), "length": str(PAGE), "report_types": kind,
                "filer_types": SENATOR, "submitted_start_date": FIRST_DAY,
                "submitted_end_date": "", "candidate_state": "", "senator_state": state,
                "office_id": "", "first_name": "", "last_name": last_name,
                "csrfmiddlewaretoken": self.http.cookies.get("csrftoken", ""),
            }, SEARCH)
            try:
                body = answer.json()
                rows = [self._report(row) for row in body["data"]]
                total = int(body["recordsFiltered"])
            except (ValueError, KeyError, IndexError, TypeError) as error:
                raise SyncError(f"{SOURCE} sent search results the app cannot read. "
                                "You may need to agree to its statement again.") from error
            found += rows
            if not rows or len(found) >= total:
                return sorted(found, key=lambda r: r["filed"], reverse=True)

    @staticmethod
    def _report(row: list) -> dict:
        page = _Page(row[3])
        link = page.links[0]
        if not link.startswith("/search/view/"):
            raise ValueError("unexpected link")
        return {"first": row[0], "last": row[1], "title": " ".join(page.lines),
                "filed": _us_date(row[4]), "url": SITE + link,
                "id": link.rstrip("/").rsplit("/", 1)[-1], "scanned": "/paper/" in link}

    def read_trades(self, url: str) -> list[dict]:
        time.sleep(PAUSE)
        return parse_report(self._get(url).text)


def parse_report(html: str) -> list[dict]:
    """The trades on one electronic report page. Raises ValueError if it looks different."""
    page = _Page(html)
    heads = [h.lower() for h in page.heads]
    try:
        at = {name: heads.index(name) for name in (
            "transaction date", "owner", "ticker", "asset name", "type", "amount")}
        trades = []
        for row in (r for r in page.rows if len(r) == len(heads)):
            action = ACTIONS[row[at["type"]].lower()]
            owner = OWNERS[row[at["owner"]].lower()]
            ticker = row[at["ticker"]]
            amount = row[at["amount"]]
            if "$" not in amount:
                raise ValueError("no amount")
            trades.append({
                "day": _us_date(row[at["transaction date"]]), "action": action,
                "asset": row[at["asset name"]], "ticker": "" if ticker == "--" else ticker,
                "amount": amount, "owner": owner, "status": "",
                "note": _comment(row, heads),
            })
    except (KeyError, IndexError) as error:
        raise ValueError(f"unexpected value: {error}") from error
    if not trades:
        raise ValueError("no trades found")
    return trades


def _comment(row: list[str], heads: list[str]) -> str:
    text = row[heads.index("comment")] if "comment" in heads else ""
    return "" if re.fullmatch(r"-*", text) else text
