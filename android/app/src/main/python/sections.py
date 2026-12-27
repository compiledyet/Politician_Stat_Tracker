"""The profile tabs that are lists: what each shows, as data the one Android tab screen draws.

A tab is {"status", "choices", "text", "groups"}. A choice is a drop-down list. A group has a
title, notes and entries, and an entry is one card. "tables" is what can be shared as CSV files:
the name of each, its file name, its columns and its records.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime, timezone
from pathlib import Path

from politician_stat_tracker import (
    congress_api, court, disclosures, fec_api, finances, officials, state_bills, tables,
)
from politician_stat_tracker.congress_api import bill_label, bill_link, bill_order
from politician_stat_tracker.fec_api import TOP, money, tie_note
from politician_stat_tracker.keys import CONGRESS, FEC, OPEN_STATES, KeyRing, Service
from politician_stat_tracker.opinions import VOTES
from politician_stat_tracker.senate_trades import SenateSite
from politician_stat_tracker.store import Store, is_stale
from politician_stat_tracker.tables import with_link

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
        "canUpdate": True,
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
        "tables": [("Bills", f"{member.name} {which['chosen']} bills",
                    with_link(tables.BILLS, bill_link), shown)],
    }


def committees(store: Store, keys: KeyRing, member, chosen: dict) -> dict:
    codes = congress_api.committee_codes(store, member.id)
    found = {"status": status(f"committees:{'+'.join(codes)}",
                              congress_api.committees_synced_at(store, codes), keys, CONGRESS),
             "choices": [], "text": "", "groups": [], "tables": []}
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
    found["tables"] = [
        ("Meetings", f"{code} meetings", with_link(tables.MEETINGS, lambda m: m["url"]), meetings)
        if show["chosen"] == "meetings" else
        ("Referred bills", f"{code} referred bills", with_link(tables.REFERRALS, bill_link),
         referred)]
    return found


def donors(store: Store, keys: KeyRing, member, chosen: dict) -> dict:
    cached = store.get_cache(f"donors:{member.id}")
    data = cached[1] if cached else fec_api.EMPTY
    found = {
        "status": status(f"donors:{member.id}", cached[0] if cached else None, keys, FEC),
        "choices": [], "groups": [], "tables": [],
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

    def link(g: dict) -> str:
        return f"https://www.fec.gov/data/committee/{g['id']}/" if g["id"] else ""

    shown = given if everyone else given[:TOP]
    found["tables"] = [
        ("PACs and committees", f"{member.name} PACs", with_link(tables.DONOR_COMMITTEES, link),
         shown),
        ("Employers", f"{member.name} donor employers", tables.EMPLOYERS, employers[:TOP])]
    found["groups"] = [
        group([entry(g["name"], money(g["total"]), "", dots(g["kind"], gifts(g)), (), link(g),
                     "Open on FEC.gov") for g in shown],
              f"{'All' if everyone else f'Top {TOP}'} PACs and committees",
              [tie_note(given) if not everyone else "", "" if given else "None are listed."]),
        group([entry(g["name"], money(g["total"]), "", gifts(g)) for g in employers[:TOP]],
              f"Top {TOP} employers of individual donors",
              [tie_note(employers), fec_api.EMPLOYER_NOTE]),
    ]
    return found


def chambers_now(member, site: SenateSite | None) -> list[str]:
    """Where the member's financial reports can be downloaded from right now. The Senate's site
    needs the user's agreement first."""
    return [c for c in member.chambers_since(finances.START) if c == "House" or site]


def trades(store: Store, member, chosen: dict, site: SenateSite | None) -> dict:
    chambers = member.chambers_since(finances.START)
    cached = {c: store.get_cache(finances.cache_key(c, member)) for c in chambers}
    ready = chambers_now(member, site)
    times = [cached[c] and cached[c][0] for c in ready or chambers]
    found = {
        "status": status(f"finances:{member.id}", min(times) if times and all(times) else None),
        "choices": [], "groups": [], "tables": [], "text": "",
        "senate": "Senate" in chambers and not site,
    }
    if not ready:
        found["status"] |= {"stale": False, "canUpdate": False}
    if not any(cached.values()):  # say nothing, rather than that there are no trades
        return found
    reports = [r for c in cached.values() if c for r in c[1]]
    every = finances.all_trades(reports)
    found["text"] = finances.summary_text(reports, "under Reports")
    show = choice("show", "Show", [("trades", f"Trades ({len(every):,})"),
                                   ("reports", f"Reports ({len(reports):,})")], chosen, front=True)
    orders = [("new", "Newest first"), ("old", "Oldest first")]
    if show["chosen"] == "trades":
        orders += [("amount", "Largest amount range"), ("days", "Longest to disclose")]
    order = choice("order", "Sort by", orders, chosen)
    found["choices"] = [show, order]
    newest = order["chosen"] != "old"
    if show["chosen"] == "trades":
        by = {"amount": lambda t: finances.lowest_amount(t["amount"]), "days": lambda t: t["days"]}
        shown = sorted(sorted(every, key=lambda t: t["day"], reverse=True) if newest else every,
                       key=by.get(order["chosen"], lambda t: t["day"]), reverse=newest)
        entries = [
            entry(t["asset"], t["action"], "", dots(t["day"], t["amount"], t["owner"]),
                  [f"Filed {t['filed']}, {t['days']:,} day{'' if t['days'] == 1 else 's'} after "
                   "the trade", finances.trade_note(t)], t["url"], "Open original report")
            for t in shown]
        found["tables"] = [("Trades", f"{member.name} trades",
                            with_link(tables.TRADES, lambda t: t["url"]), shown)]
    else:
        shown = sorted(reports, key=lambda r: r["filed"], reverse=newest)
        entries = [entry(r["kind"], r["filed"], "",
                         finances.describe_report(r, "listed under Trades"), (), r["url"],
                         "Open original") for r in shown]
        found["tables"] = [("Reports", f"{member.name} reports",
                            with_link(tables.REPORTS, lambda r: r["url"]), shown)]
    found["groups"] = [group(entries)]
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
        "tables": [("Bills", f"{person.name} bills",
                    with_link(tables.STATE_BILLS, lambda b: b["url"]), shown)],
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
        "tables": [("Committees", f"{person.name} committees",
                    with_link(tables.STATE_COMMITTEES, lambda c: c["url"]), found)],
    }


# The Supreme Court

def _ruling(ruling: dict, side: str, *details: str) -> dict:
    return entry(ruling["name"], side, ruling["holding"],
                 dots(ruling["day"], f"No. {ruling['docket']}", *details),
                 [*court.sides(ruling), court.explain(ruling)], ruling["url"], "Open the opinion")


def _newest(chosen: dict) -> tuple[dict, bool]:
    order = choice("order", "Sort by", [("new", "Newest first"), ("old", "Oldest first")], chosen)
    return order, order["chosen"] == "new"


def rulings(store: Store, chosen: dict) -> dict:
    synced = court.court_synced_at(store)
    every = court.rulings(store, date.today())
    order, newest = _newest(chosen)
    kind = choice("kind", "Type", [("", "Every type"), *court.KINDS.items()], chosen)
    shown = [r for r in every if kind["chosen"] in ("", r["kind"])
             and court.matches(r, chosen.get("search", ""))]
    shown = shown if newest else shown[::-1]
    text = court.rulings_text(every, synced)
    if chosen.get("search") and every:
        text = f"{len(shown)} of {text}"
    people = court.justices(store)
    return {
        "status": status(court.JOB, synced), "choices": [kind, order], "text": text,
        "groups": [group([_ruling(r, court.outcome(r)) for r in shown], "", [court.NOTE])],
        "tables": [("Rulings", "supreme court rulings",
                    with_link(tables.rulings_by(people, in_file=True), lambda r: r["url"]), shown)],
    }


def justice_votes(store: Store, justice: court.Justice, chosen: dict) -> dict:
    synced = court.court_synced_at(store)
    every = court.rulings(store, date.today())
    order, newest = _newest(chosen)
    vote = choice("vote", "How they voted", [("", "Any vote"), *VOTES.items()], chosen)
    shown = [r for r in every
             if vote["chosen"] in ("", r["votes"].get(justice.last))]
    shown = shown if newest else shown[::-1]
    return {
        "status": status(court.JOB, synced), "choices": [vote, order],
        "text": court.record_text(every, justice, synced),
        "groups": [group([
            _ruling(r, court.vote_of(r, justice), court.outcome(r), court.wrote(r, justice))
            for r in shown], "", [court.NOTE])],
        "tables": [("Votes", f"{justice.name} votes",
                    with_link(tables.votes_of(justice, in_file=True), lambda r: r["url"]), shown)],
    }


def justice_finances(justice: court.Justice, chosen: dict) -> dict:
    found = disclosures.disclosure(justice)
    entries = found["entries"] if found else []
    counts = {key: sum(e["section"] == key for e in entries) for key in disclosures.SECTIONS}
    section = choice("section", "Section", [("", f"Everything ({len(entries)})")] + [
        (key, f"{title} ({counts[key]})") for key, title in disclosures.SECTIONS.items()
        if counts[key]], chosen, front=True)
    links = [entry("Official database", url=disclosures.OFFICIAL, link="Open the database")]
    if found:
        links.insert(0, entry(f"Original report for {found['year']}", url=found["url"],
                              link="Open the report"))
    shown = [e for e in entries if section["chosen"] in ("", e["section"])]
    return {
        # It comes with the app, so there is nothing to download.
        "status": {"asOf": "this version of the app", "stale": False, "job": "disclosures",
                   "canUpdate": False, "needsKey": None},
        "choices": [section] if entries else [], "text": disclosures.describe_disclosure(found),
        "groups": [
            *(group([entry(e["name"], e["value"], "", e["detail"], e["notes"])
                     for e in shown if e["section"] == key], title)
              for key, title in disclosures.SECTIONS.items()
              if any(e["section"] == key for e in shown)),
            group(links, "Sources", [disclosures.SOURCE_NOTE, disclosures.USE_NOTE])],
        "tables": [("Financial report", f"{justice.name} financial report", tables.DISCLOSED,
                    shown)],
    }


def job(
    db: Path, keys: KeyRing, site: SenateSite | None, kind: str, person, state: str, force: bool,
) -> Callable | None:
    """The download behind a tab, or None while its key or the user's agreement is missing."""
    if kind == "finances":
        return _trades_job(db, person, site)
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


def _trades_job(db: Path, member, site: SenateSite | None) -> Callable | None:
    chambers = chambers_now(member, site)

    def run(report) -> None:
        if "House" in chambers:
            finances.sync_house(db, member, report)
        if "Senate" in chambers:
            finances.sync_senate(db, member, site, report)

    return run if chambers else None
