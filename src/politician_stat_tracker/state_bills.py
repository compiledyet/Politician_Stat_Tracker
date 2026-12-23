"""Bills of state legislators from the Open States API (needs its own free key)."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import httpx

from .keys import OPEN_STATES
from .net import SyncError, get, http_client
from .store import Store

URL = "https://v3.openstates.org/bills"
SINCE = "2025-01-01"
PAGE = 20  # the most the API allows
MAX_PAGES = 10  # free keys allow few requests, so only the latest bills are read


def cache_key(person_id: str) -> str:
    return f"state-bills:{person_id}"


def sync_state_bills(
    db_path: Path, state: str, person_id: str, key: str,
    report: Callable[[str], None] = lambda text: None, client: httpx.Client | None = None,
) -> None:
    """Replace a legislator's bill list with their most recently active bills."""
    bills, page, pages = [], 1, 1
    with client or http_client(60) as http:
        while page <= min(pages, MAX_PAGES):
            report(f"Downloading bills: page {page} of {min(pages, MAX_PAGES)}")
            response = get(
                http, URL, "Open States", retry=True, headers=OPEN_STATES.headers(key),
                params={
                    "jurisdiction": _jurisdiction(state), "sponsor": f"ocd-person/{person_id}",
                    "created_since": SINCE, "sort": "latest_action_desc", "include": "sponsorships",
                    "page": page, "per_page": PAGE,
                },
            )
            try:
                data = response.json()
                bills += [_slim(bill, person_id) for bill in data["results"]]
                pages, total = data["pagination"]["max_page"], data["pagination"]["total_items"]
            except (ValueError, KeyError, TypeError) as error:
                raise SyncError("Open States sent bill data in an unexpected format.") from error
            page += 1
    with Store(db_path) as store:
        store.put_cache(cache_key(person_id), {"bills": bills, "total": total})


def _jurisdiction(state: str) -> str:
    kind = {"DC": "district", "PR": "territory"}.get(state, "state")
    return f"ocd-jurisdiction/country:us/{kind}:{state.lower()}/government"


def _slim(bill: dict, person_id: str) -> dict:
    primary = any(
        s.get("primary") and (s.get("person") or {}).get("id") == f"ocd-person/{person_id}"
        for s in bill.get("sponsorships") or []
    )
    return {
        "session": bill["session"], "number": bill["identifier"], "title": bill["title"],
        "introduced": (bill.get("first_action_date") or "")[:10],
        "action_date": (bill.get("latest_action_date") or "")[:10],
        "action": bill.get("latest_action_description") or "",
        "role": "Sponsor" if primary else "Cosponsor", "url": bill.get("openstates_url") or "",
    }
