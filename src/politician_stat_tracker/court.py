"""The sitting Supreme Court justices and the Court's rulings of the past year, all from
supremecourt.gov. No API key is needed."""

from __future__ import annotations

import html
import io
import re
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import httpx
from pypdf import PdfReader
from pypdf.errors import PyPdfError

from .member import format_date, format_duration, years_months
from .net import MissingError, SyncError, get, http_client
from .opinions import ABSENT, SHORT, VOTES, read_lineup, read_unsigned, tally
from .photos import JPEG, save_photo
from .store import Store
from .text import fold

SITE = "https://www.supremecourt.gov"
ABOUT = f"{SITE}/about/biographies.aspx"
MEMBERS = f"{SITE}/about/members_text.aspx"
SOURCE = "The Supreme Court"
WINDOW = timedelta(days=365)
PAUSE = 1.0  # seconds between opinions; the site asks automated visitors for this
SAVE_EVERY = 8
JOB = "court"
NOTE = ("Rulings with an opinion of the Court. Orders without one, such as most emergency orders and "
        "refusals to hear a case, are not listed, as the Court rarely says how each justice voted.")
UNSIGNED_NOTE = ("Unsigned opinion: justices who disagreed without saying so publicly are not "
                 "identified.")

SIGNED, UNSIGNED, DECREE = "signed", "unsigned", "decree"
KINDS = {SIGNED: "Signed opinion", UNSIGNED: "Unsigned opinion", DECREE: "Decree"}
_KIND_CODES = {"PC": UNSIGNED, "D": DECREE}

PRESIDENTS = {"Bush, G. W.": "George W. Bush", "Bush, G. H. W.": "George H. W. Bush",
              "Clinton": "Bill Clinton", "Obama": "Barack Obama", "Trump": "Donald Trump",
              "Biden": "Joe Biden", "Reagan": "Ronald Reagan"}


@dataclass(frozen=True)
class Justice:
    last: str  # how opinions name them
    name: str
    chief: bool
    since: str  # ISO date of the judicial oath for the current position
    president: str
    state: str
    born: str = ""  # ISO date
    birthplace: str = ""
    photo: str = ""
    ended: str = ""  # ISO date, for those who have left

    @property
    def id(self) -> str:
        return re.sub(r"[^a-z]", "", self.last.lower())

    @property
    def title(self) -> str:
        return "Chief Justice of the United States" if self.chief else "Associate Justice"

    @property
    def headline(self) -> str:
        return f"{self.title}  ·  since {self.since[:4]}"

    def served(self, today: date) -> str:
        return format_duration(*years_months(date.fromisoformat(self.since), today))


def describe_justice(justice: Justice, today: date) -> list[tuple[str, str]]:
    rows = [
        ("Position", justice.title),
        ("Time in position", f"{justice.served(today)} "
                             f"(since {format_date(date.fromisoformat(justice.since))})"),
        ("Appointed by", f"President {justice.president}"),
        ("Appointed from", justice.state),
        ("Term", "For life, or until they retire"),
    ]
    if justice.born:
        born = date.fromisoformat(justice.born)
        rows.insert(2, ("Age", f"{years_months(born, today)[0]} (born {format_date(born)}, in "
                               f"{justice.birthplace})"))
    return rows


# The pages

def _plain(markup: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", markup)).split())


def _day(text: str) -> date:
    month, day, year = re.search(r"([A-Z][a-z]+) (\d+), (\d{4})", text).groups()
    # Not strptime: its month names depend on the user's language settings.
    months = "January February March April May June July August September October November December"
    return date(int(year), months.split().index(month) + 1, int(day))


def _rows(page: str) -> list[list[str]]:
    return [re.findall(r"<td.*?</td>", row, re.S)
            for row in re.findall(r"<tr.*?</tr>", page, re.S)]


def parse_justices(members: str, about: str, since: date) -> list[Justice]:
    """Those sitting on or after `since`, as someone who left may have voted in a recent ruling.
    In the Court's own order: the Chief Justice, then by seniority."""
    chiefs, _, associates = members.partition("Associate Justices</span>")
    found = []
    for chief, table in ((True, chiefs), (False, associates)):
        for cells in _rows(table):
            if len(cells) != 5:
                continue
            name, state, president, oath, ended = map(_plain, cells)
            left = _day(ended).isoformat() if ended else ""
            if left and left < since.isoformat():
                continue
            last, first, *rest = [part.strip() for part in name.split(",")]
            found.append(_with_biography(Justice(
                last, " ".join([first, last]) + "".join(f", {r}" for r in rest), chief,
                _day(oath).isoformat(), PRESIDENTS.get(president, president), state,
                ended=left), about))
    sitting = [j for j in found if not j.ended]
    if not sitting or sum(j.chief for j in sitting) > 1 or \
            len({j.id for j in sitting}) < len(sitting):
        raise ValueError("the list of justices has changed")
    return sorted(found, key=lambda j: (not j.chief, j.since))


def _with_biography(justice: Justice, about: str) -> Justice:
    for part in re.split(r'(?=<div class="media">)', about):
        text = _plain(part)
        if not re.match(rf"[^,]*\b{re.escape(justice.last)}\b,", text) or "(Retired)" in text[:80]:
            continue
        photo = re.search(r'<img[^>]+src="([^"]+)"', part)
        born = re.search(r"was born (?:in|on) (.+? \d{1,2}, \d{4})", text)
        details = {"photo": f"{SITE}/about/{photo[1].replace(' ', '%20')}" if photo else ""}
        if born:
            day = _day(born[1])
            place = re.sub(r",?(?: on)? [A-Z][a-z]+ \d+, \d{4}$", "", born[1])
            details |= {"born": day.isoformat(), "birthplace": place}
        return replace(justice, **details)
    return justice


def parse_rulings(page: str, term: int) -> list[dict]:
    found = []
    for cells in _rows(page):
        if len(cells) != 6 or not re.fullmatch(r"\d+/\d+/\d+", _plain(cells[1])):
            continue
        month, day, year = map(int, _plain(cells[1]).split("/"))
        link = re.search(r"""<a\s+href=(['"])(.+?)\1.*?>(.*?)</a>""", cells[3], re.S)
        holding = re.search(r"""\btitle=(['"])(.*?)\1""", cells[3], re.S)
        code = _plain(cells[4])
        cite = _plain(cells[5])
        found.append({
            "id": f"{term}-{_plain(cells[0])}", "day": date(2000 + year, month, day).isoformat(),
            "docket": _plain(cells[2]), "name": _plain(link[3]),
            "holding": _plain(holding[2]) if holding else "",
            "kind": _KIND_CODES.get(code, SIGNED),
            "cite": cite if "U.S." in cite else "", "url": SITE + link[2],
        })
    return found


def term_of(day: date) -> int:
    """The Court's year starts on the first Monday in October."""
    first = date(day.year, 10, 1)
    first += timedelta(days=-first.weekday() % 7)
    return day.year if day >= first else day.year - 1


def read_ruling(pdf: bytes, ruling: dict, justices: list[Justice]) -> dict:
    """The ruling with its votes. They stay empty if the opinion cannot be read."""
    sitting = [j for j in justices
               if j.since <= ruling["day"] and (not j.ended or ruling["day"] <= j.ended)]
    names = [j.last for j in sitting]
    chief = next((j.last for j in sitting if j.chief), "")
    result = {**ruling, "votes": {}, "wrote": {}, "lineup": ""}
    if ruling["kind"] == DECREE:  # a formal order that carries out an earlier ruling
        return result
    try:
        lineup = _lineup(PdfReader(io.BytesIO(pdf)), ruling["kind"], names, chief)
    except (PyPdfError, ValueError, KeyError, TypeError, IndexError, AttributeError):
        lineup = None
    if lineup:
        result |= {"votes": lineup.votes, "wrote": lineup.wrote, "lineup": lineup.text}
    return result


def _lineup(document: PdfReader, kind: str, names: list[str], chief: str):
    if kind == UNSIGNED:
        text = "\n".join(page.extract_text() or "" for page in document.pages)
        return read_unsigned(text, names, chief) if len(text) > 500 else None
    text, found = "", False
    for page in document.pages:
        text += "\n" + (page.extract_text() or "")
        if found:  # the paragraph can run on to the next page
            break
        found = read_lineup(text, names) is not None
    return read_lineup(text, names)


# Saved data

def justices(store: Store) -> list[Justice]:
    """The sitting justices."""
    cached = store.get_cache("court:justices")
    return [Justice(**j) for j in cached[1] if not j["ended"]] if cached else []


def rulings(store: Store, today: date) -> list[dict]:
    """Newest first."""
    cached = store.get_cache("court:rulings")
    since = (today - WINDOW).isoformat()
    return [r for r in cached[1] if r["day"] >= since] if cached else []


def court_synced_at(store: Store) -> datetime | None:
    value = store.get_meta("court_synced_at")
    return datetime.fromisoformat(value) if value else None


def sync_court(
    db_path: Path, report: Callable[[str], None] = lambda text: None,
    client: httpx.Client | None = None, today: date | None = None,
    pause: Callable[[float], None] = time.sleep,
) -> None:
    """Opinions already read are kept, so a stopped download resumes."""
    today = today or date.today()
    with client or http_client(60) as http, Store(db_path) as store:
        report("Downloading the list of justices")
        try:
            people = parse_justices(get(http, MEMBERS, SOURCE, retry=True).text,
                                    get(http, ABOUT, SOURCE, retry=True).text, today - WINDOW)
            store.put_cache("court:justices", [asdict(j) for j in people])
            listed = []
            for term in range(term_of(today), term_of(today - WINDOW) - 1, -1):
                url = f"{SITE}/opinions/slipopinion/{term % 100:02}"
                try:
                    listed += parse_rulings(get(http, url, SOURCE, retry=True).text, term)
                except MissingError:
                    if term != term_of(today):  # a new term may have no page yet
                        raise
        except (ValueError, TypeError, AttributeError) as error:
            raise SyncError(f"{SOURCE}'s website has an unexpected format.") from error
        if not listed:
            raise SyncError(f"{SOURCE}'s website lists no opinions right now.")
        since = (today - WINDOW).isoformat()
        listed = sorted((r for r in listed if r["day"] >= since),
                        key=lambda r: (r["day"], r["id"].zfill(9)), reverse=True)
        cached = store.get_cache("court:rulings")
        # The Court replaces a file, under a new name, when it corrects an opinion.
        known = {r["url"]: r for r in cached[1]} if cached else {}
        done: list[dict] = []
        for number, ruling in enumerate(listed, 1):
            if ruling["url"] in known:
                done.append({**known[ruling["url"]], **ruling})
                continue
            report(f"Reading opinions: {number} of {len(listed)}")
            pdf = get(http, ruling["url"], SOURCE, retry=True).content
            done.append(read_ruling(pdf, ruling, people))
            if number % SAVE_EVERY == 0:
                _save(store, done, known)
            pause(PAUSE)
        store.put_cache("court:rulings", done)
        store.set_meta("court_synced_at", datetime.now(timezone.utc).isoformat())


def _save(store: Store, done: list[dict], known: dict[str, dict]) -> None:
    urls = {r["url"] for r in done}
    store.put_cache("court:rulings", done + [r for u, r in known.items() if u not in urls])


# What the screens say

def outcome(ruling: dict) -> str:
    """For example "6–3"."""
    votes = ruling["votes"]
    return tally(votes) if votes else "Decree" if ruling["kind"] == DECREE else "Not read"


def vote_of(ruling: dict, justice: Justice, words: dict[str, str] = VOTES) -> str:
    if vote := ruling["votes"].get(justice.last):
        return words[vote]
    if justice.since > ruling["day"]:
        return "Not yet on the Court"
    return "No votes listed" if ruling["kind"] == DECREE else "Not stated"


def wrote(ruling: dict, justice: Justice) -> str:
    return ruling["wrote"].get(justice.last, "")


def short_vote(ruling: dict, justice: Justice) -> str:
    return vote_of(ruling, justice, SHORT)


def sides(ruling: dict) -> list[str]:
    """For example "Dissented: Thomas, Alito (wrote a dissent)"."""
    lines = []
    for vote, label in VOTES.items():
        names = [f"{name} ({said[0].lower()}{said[1:]})"
                 if (said := ruling["wrote"].get(name)) else name
                 for name, cast in ruling["votes"].items() if cast == vote]
        if names:
            lines.append(f"{label}: {', '.join(names)}")
    return lines


def explain(ruling: dict) -> str:
    """The Court's own statement of the lineup, or what is known without one."""
    if ruling["lineup"] and ruling["kind"] == SIGNED:
        return ruling["lineup"]
    if ruling["kind"] == DECREE:
        return "A formal order that carries out an earlier ruling. It lists no votes."
    if not ruling["votes"]:
        return "The app could not read the votes. Open the opinion to see them."
    return " ".join(filter(None, (ruling["lineup"], UNSIGNED_NOTE)))


def matches(ruling: dict, search: str) -> bool:
    text = fold(" ".join((ruling["name"], ruling["docket"], ruling["holding"])))
    return all(word in text for word in fold(search).split())


def _count(number: int) -> str:
    return f"{number} ruling{'' if number == 1 else 's'}"


def rulings_text(found: list[dict], synced: datetime | None) -> str:
    if not found and not synced:
        return ""
    unread = sum(not r["votes"] and r["kind"] != DECREE for r in found)
    text = f"{_count(len(found))} in the past 365 days{'' if synced else ', so far'}."
    if unread:
        text += f" The app could not read the votes in {unread}."
    return text


def record_text(found: list[dict], justice: Justice, synced: datetime | None) -> str:
    """The line above a justice's votes."""
    if not found and not synced:
        return ""
    cast = Counter(r["votes"].get(justice.last) for r in found)
    counted = sum(n for vote, n in cast.items() if vote)
    parts = [f"{VOTES[v]} {cast[v]}" for v in VOTES if cast[v]]
    took_part = counted - cast[ABSENT]
    text = f"{_count(took_part)} in the past 365 days{'' if synced else ', so far'}"
    return f"{text}: {'  ·  '.join(parts)}." if parts else f"{text}."


# Photos

def justice_photo_path(folder: Path, justice: Justice) -> Path:
    return folder / f"justice-{justice.id}.jpg"


def fetch_justice_photo(
    folder: Path, justice: Justice, client: httpx.Client | None = None,
) -> Path | None:
    if not justice.photo.startswith(SITE):
        return None
    with client or http_client() as http:
        try:
            image = get(http, justice.photo, SOURCE).content
        except MissingError:
            return None
    return save_photo(image, justice_photo_path(folder, justice)) \
        if image.startswith(JPEG) else None
