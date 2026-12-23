"""The profile tabs that are lists: what each shows, as data the one Android tab screen draws.

A tab is {"status", "choices", "text", "groups"}. A choice is a drop-down list. A group has a
title, notes and entries, and an entry is one card.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

from politician_stat_tracker import congress_api, fec_api, officials, state_bills
from politician_stat_tracker.congress_api import bill_label, bill_link, bill_order
from politician_stat_tracker.fec_api import TOP, money, tie_note
from politician_stat_tracker.keys import CONGRESS, FEC, OPEN_STATES, KeyRing, Service
from politician_stat_tracker.store import Store, is_stale

ORDERS = (("new", "Newest first"), ("old", "Oldest first"), ("bill", "Bill number"),
          ("action", "Latest action"))


def as_of(synced: datetime | None) -> str | None:
    return f"{synced.astimezone():%Y-%m-%d %H:%M}" if synced else None


def status(
    job: str, synced: datetime | None, keys: KeyRing | None = None, service: Service | None = None,
) -> dict:
    missing = service is not None and keys.get(service.slot) is None
    return {
        "asOf": as_of(synced), "stale": is_stale(synced, datetime.now(timezone.utc)), "job": job,
        "needsKey": f"{service.unlocks} need a free API key." if missing else None,
    }


def choice(name: str, label: str, options, chosen: dict, front: bool = False) -> dict:
    """`front` choices are always in view. The others are behind the filter button."""
    options = [{"id": key, "name": text} for key, text in options]
    picked = chosen.get(name)
    if picked not in [o["id"] for o in options]:
        picked = options[0]["id"]
    return {"id": name, "label": label, "options": options, "chosen": picked, "front": front}


def group(entries: list[dict], title: str = "", notes=()) -> dict:
    # A bill can be listed twice, but the screen needs every ID to be different.
    for number, entry in enumerate(entries):
        entry["id"] = f"{title}:{number}"
    return {"title": title, "notes": [n for n in notes if n], "entries": entries}


def entry(heading: str, side: str = "", title: str = "", detail: str = "", more=(), url: str = "",
          link: str = "") -> dict:
    return {"heading": heading, "side": side, "title": title, "detail": detail,
            "more": [m for m in more if m], "url": url, "link": link}


def dots(*parts: str) -> str:
    return "  ·  ".join(p for p in parts if p)


# Members of Congress

def bills(store: Store, keys: KeyRing, member, chosen: dict) -> dict:
    cached = store.get_cache(f"bills:{member.id}")
    data = cached[1] if cached else {"sponsored": [], "cosponsored": []}
    so_far = "" if data.get("complete", True) else " so far"
    which = choice("list", "List", [
        (name, f"{name.capitalize()}{f' ({len(data[name])}{so_far})' if cached else ''}")
        for name in ("sponsored", "cosponsored")], chosen, front=True)
    order = choice("order", "Sort by", ORDERS, chosen)
    by = {"bill": bill_order, "action": lambda b: b["action_date"]}.get(
        order["chosen"], lambda b: b["introduced"])
    shown = sorted(data[which["chosen"]], key=by, reverse=order["chosen"] in ("new", "action"))
    return {
        "status": status(f"bills:{member.id}", congress_api.bills_synced_at(store, member.id),
                         keys, CONGRESS),
        "choices": [which, order],
        "text": "Bills since January 2025." if cached else "",
        "groups": [group([
            entry(bill_label(b["type"], b["number"]), "", b["title"],
                  f"Introduced {b['introduced']}",
                  [f"Latest action {b['action_date']}: {b['action']}" if b["action"] else ""],
                  bill_link(b), "Open on Congress.gov")
            for b in shown])],
    }


def committees(store: Store, keys: KeyRing, member, chosen: dict) -> dict:
    codes = congress_api.committee_codes(store, member.id)
    found = {"status": status(f"committees:{'+'.join(codes)}",
                              congress_api.committees_synced_at(store, codes), keys, CONGRESS),
             "choices": [], "text": "", "groups": []}
    if not codes:
        # Nothing to download, so ask for neither a key nor an update.
        found["status"] |= {"stale": False, "needsKey": None}
        found["text"] = "No committee assignments are listed for this member."
        return found
    assigned = store.assignments(member.id)
    which = choice("committee", "Committee", [
        (a["code"], f"{a['name']}{' (' + a['title'] + ')' if a['title'] else ''}")
        for a in assigned if not a["parent"]], chosen, front=True)
    code = which["chosen"]
    about = next(a["jurisdiction"] for a in assigned if a["code"] == code)
    subs = "; ".join(a["name"] + (f" ({a['title']})" if a["title"] else "")
                     for a in assigned if a["parent"] == code)
    found["text"] = "\n\n".join(filter(None, (about, subs and f"Subcommittees: {subs}"))) \
        or "No description is available for this committee."

    meetings = sorted(store.meetings_of(code, datetime.now(timezone.utc) - congress_api.RECENT),
                      key=lambda m: m["starts"], reverse=True)
    cached = store.get_cache(f"referrals:{code}")
    referred = cached[1] if cached else []
    upcoming = sum(congress_api.timing(m) == "Upcoming" for m in meetings)
    # No counts until the lists are downloaded: "0" would claim there are none.
    counts = f" ({upcoming} upcoming, {len(meetings) - upcoming} other)" \
        if store.get_cache("meetings") else ""
    limit = f" ({'latest ' * (len(referred) == congress_api.MAX_REFERRALS)}{len(referred)})" \
        if cached else ""
    show = choice("show", "Show", [("meetings", f"Meetings{counts}"),
                                   ("bills", f"Referred bills{limit}")], chosen, front=True)
    found["choices"] = [which, show]
    found["groups"] = [group([
        entry(congress_api.when(m), congress_api.timing(m), m["title"], m["type"], (), m["url"],
              "Open on Congress.gov") for m in meetings
    ] if show["chosen"] == "meetings" else [
        entry(bill_label(b["type"], b["number"]), "", b["title"], f"Referred {b['referred']}", (),
              bill_link(b), "Open on Congress.gov") for b in referred])]
    return found


def donors(store: Store, keys: KeyRing, member, chosen: dict) -> dict:
    cached = store.get_cache(f"donors:{member.id}")
    data = cached[1] if cached else fec_api.EMPTY
    found = {
        "status": status(f"donors:{member.id}", cached[0] if cached else None, keys, FEC),
        "choices": [], "groups": [],
        "text": fec_api.campaign_text(data, member.chamber) if cached else "",
    }
    if not data["election"]:
        return found
    given, employers = data["committees"], data["employers"]
    everyone = False
    if len(given) > TOP:
        show = choice("show", "PACs and committees",
                      [("top", f"Top {TOP}"), ("all", f"All {len(given)}")], chosen, front=True)
        found["choices"] = [show]
        everyone = show["chosen"] == "all"

    def gifts(g: dict) -> str:
        return f"{g['count']:,} gift{'' if g['count'] == 1 else 's'}"

    found["groups"] = [
        group([entry(g["name"], money(g["total"]), "", dots(g["kind"], gifts(g)), (),
                     f"https://www.fec.gov/data/committee/{g['id']}/" if g["id"] else "",
                     "Open on FEC.gov") for g in (given if everyone else given[:TOP])],
              f"{'All' if everyone else f'Top {TOP}'} PACs and committees",
              [tie_note(given) if not everyone else "", "" if given else "None are listed."]),
        group([entry(g["name"], money(g["total"]), "", gifts(g)) for g in employers[:TOP]],
              f"Top {TOP} employers of individual donors",
              [tie_note(employers), fec_api.EMPLOYER_NOTE]),
    ]
    return found


# State legislators

def bills_of_state(store: Store, keys: KeyRing, person, chosen: dict) -> dict:
    cached = store.get_cache(state_bills.cache_key(person.id))
    data = cached[1] if cached else {"bills": [], "total": 0}
    text = f"{len(data['bills'])} bills since January 2025." if cached else ""
    if data["total"] > len(data["bills"]):
        text = f"The latest {len(data['bills'])} of {data['total']} bills since January 2025."
    role = choice("role", "Role", [("", "Sponsor or cosponsor"), ("Sponsor", "Sponsor"),
                                   ("Cosponsor", "Cosponsor")], chosen)
    order = choice("order", "Sort by", [("new", "Latest action first"),
                                        ("old", "Oldest action first")], chosen)
    shown = sorted((b for b in data["bills"] if role["chosen"] in ("", b["role"])),
                   key=lambda b: b["action_date"], reverse=order["chosen"] == "new")
    return {
        "status": status(f"state-bills:{person.id}", cached[0] if cached else None, keys,
                         OPEN_STATES),
        "choices": [role, order], "text": text,
        "groups": [group([
            entry(b["number"], b["role"], b["title"],
                  dots(f"Latest action {b['action_date']}" if b["action_date"] else "",
                       f"session {b['session']}"),
                  [b["action"], f"Introduced {b['introduced']}" if b["introduced"] else ""],
                  b["url"], "Open on Open States") for b in shown])],
    }


def committees_of_state(store: Store, keys: KeyRing, person, chosen: dict, state: str) -> dict:
    found = officials.committees_of(store, state, person.id)
    return {
        # They come with the officials themselves, so there is nothing more to download.
        "status": status("people", officials.people_synced_at(store)), "choices": [],
        "text": "" if found else "Open States lists no committees for this legislator.",
        "groups": [group([
            entry(c["name"], c["role"].capitalize(), "",
                  "Subcommittee" if c["subcommittee"] else "Committee", (), c["url"],
                  "Open the committee's page") for c in found])],
    }


def job(db: Path, keys: KeyRing, kind: str, person, state: str, force: bool) -> Callable | None:
    """The download behind a tab, or None while its key is missing."""
    if kind == "state-committees":
        return lambda report: officials.sync_people(db, report)
    service = {"bills": CONGRESS, "committees": CONGRESS, "donors": FEC,
               "state-bills": OPEN_STATES}[kind]
    saved = keys.get(service.slot)
    if saved is None:
        return None
    key = saved[0]
    if kind == "bills":
        return lambda report: congress_api.sync_bills(db, person.id, key, report)
    if kind == "donors":
        return lambda report: fec_api.sync_donors(db, person, key, report)
    if kind == "state-bills":
        return lambda report: state_bills.sync_state_bills(db, state, person.id, key, report)
    with Store(db) as store:
        codes = congress_api.committee_codes(store, person.id)
    return lambda report: congress_api.sync_committees(db, codes, key, force, report)
