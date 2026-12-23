"""Bills, committee meetings and referrals from the Congress.gov API (needs a key)."""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterator
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import httpx

from .net import SyncError, get, http_client, in_chunks
from .store import Store, is_stale

BASE_URL = "https://api.congress.gov/v3"
PAGE = 250
FIRST_CONGRESS = 119
RECENT = timedelta(days=90)
MAX_REFERRALS = 25
TIMEOUT = 90  # pages the service has not prepared yet can take over 20 seconds
PARALLEL = 8  # answers take seconds each, and a key allows thousands of requests an hour

BILL_TYPES = {
    "HR": ("H.R.", "house-bill"), "S": ("S.", "senate-bill"),
    "HRES": ("H.Res.", "house-resolution"), "SRES": ("S.Res.", "senate-resolution"),
    "HJRES": ("H.J.Res.", "house-joint-resolution"),
    "SJRES": ("S.J.Res.", "senate-joint-resolution"),
    "HCONRES": ("H.Con.Res.", "house-concurrent-resolution"),
    "SCONRES": ("S.Con.Res.", "senate-concurrent-resolution"),
}

# Two profiles opened together share most committee data; the second waits, then
# finds it already fresh.
_committee_lock = threading.Lock()


def congress_on(day: date) -> int:
    """The Congress in session; a new one starts on January 3 of odd years."""
    year = day.year - (day < date(day.year, 1, 3))
    return (year - 1787) // 2


def ordinal(n: int) -> str:
    suffix = "th" if n % 100 in (11, 12, 13) else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def bill_label(kind: str, number: str) -> str:
    return f"{BILL_TYPES[kind][0] if kind in BILL_TYPES else kind} {number}"


def bill_url(congress: int, kind: str, number: str) -> str:
    if kind not in BILL_TYPES:
        return ""
    return (f"https://www.congress.gov/bill/{ordinal(congress)}-congress/"
            f"{BILL_TYPES[kind][1]}/{number}")


def bill_order(bill: dict) -> tuple:
    return bill["type"], int(bill["number"]) if bill["number"].isdigit() else 0


def bill_link(bill: dict) -> str:
    return bill_url(bill["congress"], bill["type"], bill["number"])


def when(meeting: dict) -> str:
    return f"{datetime.fromisoformat(meeting['starts']).astimezone():%Y-%m-%d %H:%M}"


def timing(meeting: dict) -> str:
    """'Upcoming' or 'Past', or the official status when it was called off."""
    status = meeting["status"]
    if status.lower() in ("canceled", "cancelled", "postponed"):
        return status
    future = datetime.fromisoformat(meeting["starts"]) > datetime.now(timezone.utc)
    return "Upcoming" if future else "Past"


def bills_synced_at(store: Store, bioguide: str) -> datetime | None:
    cached = store.get_cache(f"bills:{bioguide}")
    return cached[0] if cached and cached[1].get("complete", True) else None


def committee_codes(store: Store, bioguide: str) -> list[str]:
    """The member's full committees."""
    return [a["code"] for a in store.assignments(bioguide) if not a["parent"]]


def committees_synced_at(store: Store, codes: list[str]) -> datetime | None:
    cached = [store.get_cache(key) for key in ("meetings", *(f"referrals:{c}" for c in codes))]
    return min(c[0] for c in cached) if all(cached) else None


class CongressApi:
    def __init__(self, http: httpx.Client, key: str):
        self.http, self.key = http, key

    def get(self, path: str, **params) -> dict:
        response = get(
            self.http, f"{BASE_URL}/{path}", "Congress.gov", retry=True,
            params={"format": "json", **params}, headers={"X-Api-Key": self.key},
        )
        try:
            return response.json()
        except ValueError as error:
            raise SyncError("Congress.gov sent unreadable data.") from error

    def get_all(self, path: str, read: Callable[[dict], list], **params) -> list[dict]:
        return [item for items in self.get_pages(path, read, **params) for item in items]

    def get_pages(self, path: str, read: Callable[[dict], list], **params) -> Iterator[list]:
        """Every page of a list, in batches, the first page alone so it can be shown early.

        The API promises no useful order, so callers must not stop part-way.
        """
        first = self.get(path, limit=PAGE, **params)
        yield read(first)
        offsets = range(PAGE, first["pagination"]["count"], PAGE)

        def fetch(offset: int) -> list:
            return read(self.get(path, limit=PAGE, offset=offset, **params))

        for chunk in in_chunks(fetch, offsets, PARALLEL):
            yield [item for page in chunk for item in page]


def sync_bills(
    db_path: Path, bioguide: str, key: str,
    report: Callable[[str], None] = lambda text: None, client: httpx.Client | None = None,
) -> None:
    """Replace a member's bill lists. On a first download, partial lists are saved as they
    arrive with "complete" unset."""
    cache_key = f"bills:{bioguide}"
    data = {"sponsored": [], "cosponsored": [], "complete": False}
    with client or http_client(TIMEOUT) as http, Store(db_path) as store:
        api = CongressApi(http, key)
        cached = store.get_cache(cache_key)
        show_partial = cached is None or not cached[1].get("complete", True)
        try:
            for name in ("sponsored", "cosponsored"):
                report(f"Downloading {name} bills, which can take a few minutes")
                for items in api.get_pages(
                    f"member/{bioguide}/{name}-legislation", lambda d: d[f"{name}Legislation"]
                ):
                    # Amendments share this list but carry no bill type.
                    data[name] += [
                        _slim_bill(b) for b in items
                        if b.get("type") and b["congress"] >= FIRST_CONGRESS
                    ]
                    if show_partial:
                        store.put_cache(cache_key, data)
                        report(f"Downloading {name} bills, which can take a few minutes")
        except (KeyError, TypeError) as error:
            raise SyncError("Congress.gov sent bill data in an unexpected format.") from error
        store.put_cache(cache_key, {**data, "complete": True})


def _slim_bill(bill: dict) -> dict:
    action = bill.get("latestAction") or {}
    return {
        "congress": bill["congress"], "type": bill["type"], "number": str(bill["number"]),
        "title": bill.get("title") or "", "introduced": bill.get("introducedDate") or "",
        "action_date": action.get("actionDate") or "", "action": action.get("text") or "",
    }


def sync_committees(
    db_path: Path, codes: list[str], key: str, force: bool = False,
    report: Callable[[str], None] = lambda text: None, client: httpx.Client | None = None,
    now: datetime | None = None,
) -> None:
    """Refresh meetings (all committees at once) and recent referrals for `codes`."""
    now = now or datetime.now(timezone.utc)
    with _committee_lock, client or http_client(TIMEOUT) as http, Store(db_path) as store:
        api = CongressApi(http, key)

        def due(cache_key: str) -> bool:
            cached = store.get_cache(cache_key)
            return force or cached is None or is_stale(cached[0], now)

        try:
            if due("meetings"):
                _sync_meetings(api, store, now, report)
            for code in codes:
                if due(f"referrals:{code}"):
                    report(f"Downloading recently referred bills: committee "
                           f"{codes.index(code) + 1} of {len(codes)}")
                    store.put_cache(f"referrals:{code}", _recent_referrals(api, store, code, now))
        except (KeyError, TypeError) as error:
            raise SyncError("Congress.gov sent committee data in an unexpected format.") from error


def _sync_meetings(api: CongressApi, store: Store, now: datetime, report) -> None:
    report("Downloading the list of committee meetings")
    # A meeting inside the window can only have been last edited before it if it
    # was scheduled over a month ahead and never touched since.
    cutoff = (now - RECENT - timedelta(days=30)).isoformat()
    congresses = {congress_on((now - RECENT).date()), congress_on(now.date())}
    known = store.meeting_updates()
    wanted = [
        f"committee-meeting/{congress}/{chamber}/{m['eventId']}"
        for congress in sorted(congresses)
        for chamber in ("house", "senate", "nochamber")
        for m in api.get_all(f"committee-meeting/{congress}/{chamber}",
                             lambda d: d["committeeMeetings"])
        if m["updateDate"] >= cutoff and known.get(str(m["eventId"])) != m["updateDate"]
    ]
    done = 0
    for chunk in in_chunks(
        lambda path: api.get(path)["committeeMeeting"], wanted, PARALLEL
    ):
        store.save_meetings([_slim_meeting(m) for m in chunk])
        done += len(chunk)
        report(f"Downloading committee meetings: {done} of {len(wanted)}")
    store.put_cache("meetings", None)


def _slim_meeting(meeting: dict) -> dict:
    chamber = meeting["chamber"].lower()
    link = (f"https://www.congress.gov/event/{ordinal(meeting['congress'])}-congress/"
            f"{chamber}-event/{meeting['eventId']}")
    return {
        "id": str(meeting["eventId"]), "updated": meeting["updateDate"],
        "starts": meeting.get("date") or "", "title": meeting.get("title") or "",
        "type": meeting.get("type") or "Meeting", "status": meeting.get("meetingStatus") or "",
        "codes": [c["systemCode"] for c in meeting.get("committees") or []],
        "url": link if chamber in ("house", "senate") else "",
    }


def _recent_referrals(api: CongressApi, store: Store, code: str, now: datetime) -> list[dict]:
    since = (now - RECENT).strftime("%Y-%m-%dT%H:%M:%SZ")
    chamber = {"H": "house", "S": "senate"}.get(code[0], "joint")
    bills = api.get_all(
        f"committee/{chamber}/{code.lower()}00/bills",
        lambda d: d["committee-bills"]["bills"], fromDateTime=since,
    )
    recent = sorted(
        (b for b in bills if b["relationshipType"] == "Referred To" and b["actionDate"] >= since),
        key=lambda b: b["actionDate"], reverse=True,
    )[:MAX_REFERRALS]

    def with_title(bill: dict) -> dict:
        path = f"bill/{bill['congress']}/{bill['type'].lower()}/{bill['number']}"
        return {
            "congress": bill["congress"], "type": bill["type"], "number": str(bill["number"]),
            "referred": bill["actionDate"][:10], "title": api.get(path)["bill"].get("title") or "",
        }

    # Titles are looked up one by one, so reuse the ones we already have.
    cached = store.get_cache(f"referrals:{code}")
    known = {(b["congress"], b["type"], b["number"]): b for b in (cached[1] if cached else [])}
    new = [b for b in recent if (b["congress"], b["type"], str(b["number"])) not in known]
    fetched = [b for chunk in in_chunks(with_title, new, PARALLEL) for b in chunk]
    current = {(b["congress"], b["type"], str(b["number"])) for b in recent}
    kept = [b for k, b in known.items() if k in current]
    return sorted(kept + fetched, key=lambda b: b["referred"], reverse=True)
