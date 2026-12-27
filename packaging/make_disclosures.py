"""Makes data/disclosures.json.gz: what the justices' latest financial reports say.

    python packaging/make_disclosures.py FOLDER YEAR

The judiciary's own database makes every visitor register, and Fix the Court, a nonprofit that
posts copies, turns automated visitors away. So get the files by hand, once a year. Open
https://fixthecourt.com/2025disclosures/ (with the YEAR the reports cover) in a browser, save the
page into FOLDER as page.html, and save each sitting justice's report next to it under its own
name. Most come out in June, and some in August.
"""

from __future__ import annotations

import gzip
import html
import io
import json
import re
import sys
from pathlib import Path

from pypdf import PdfReader
from pypdf.errors import PyPdfError

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "src"))

from politician_stat_tracker.disclosures import PAGE, SECTIONS  # noqa: E402

TARGET = ROOT / "src/politician_stat_tracker/data/disclosures.json.gz"

_HEADING = re.compile(
    r"^(I|II|III A|III B|IV|V|VI|VII|VIII)\. (?:Positions|Agreements|Filer Non-Investment Income|"
    r"Spouse Non-Investment Income|Reimbursements|Gifts|Liabilities|Investments and Trusts|"
    r"Additional Information or Explanations)$")
# The headings of the form's tables, which are repeated on every page.
_COLUMNS = re.compile(
    r"^(?:Page \d+/\d+|ORGANIZATION/ENTITY NAME.*|EMPLOYER OR PARTY NAME.*|SOURCE INCOME TYPE.*|"
    r"SOURCE DESCRIPTION HONORARIUM.*|SOURCE OF|REIMBURSEMENT|FROM|"
    r"(?:SOURCE OF )?(?:REIMBURSEMENT )?(?:FROM )?DATE TO DATE LOCATION.*|SOURCE OF GIFT.*|"
    r"CREDITOR NAME.*|DESCRIPTION INCOME AMOUNT.*|Transactions Transaction Type.*|"
    r"No entries in this section|I do not have any .* to report|Produced by Administrative.*)$")
_ENTRY = re.compile(r"^(\d+(?:-[A-Z]+)?)\.(?: (.*))?$")
_TRADE = re.compile(r"^\(\d+\)\. (.*)$")
_MORE = "Additional Explanation: "

_DAY = r"[A-Z][a-z]{2} \d{1,2}, \d{4}"
_RANGE = r"(?:\$[\d,]+ - \$[\d,]+|\$[\d,]+ or less|(?:Over |More than )?\$[\d,]+(?: or more| \+)?)"
_MONEY = re.compile(r"^(.*?) ?(\$[\d,]+\.\d\d)((?: .*)?)$")
_METHOD = r"(?:Cash/Market|Estimated|Assessment|Appraisal|Book Value|Cost.*|Other.*)"


class UnreadableReport(ValueError):
    """The PDF is not laid out like the standard form."""


def parse_report(pdf: bytes) -> list[dict]:
    """The entries of a report: {"section", "name", "detail", "value", "notes"}."""
    try:
        text = "\n".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(pdf)).pages)
    except (PyPdfError, ValueError, KeyError, TypeError, IndexError, AttributeError) as error:
        raise UnreadableReport(str(error)) from error
    return parse_text(text)


def parse_text(text: str) -> list[dict]:
    section, seen, raw = "", [], []
    for line in (" ".join(line.split()) for line in text.splitlines()):
        if found := _HEADING.match(line):
            section = found[1]
            seen.append(section)
        elif not section or not line or _COLUMNS.match(line):
            continue
        elif line.startswith(_MORE) and raw and raw[-1]["section"] == section:
            raw[-1]["notes"].append(line.removeprefix(_MORE))
        elif section == "VIII":
            if line == "ADDITIONAL INFORMATION OR EXPLANATION":
                continue
            raw.append({"section": section, "number": "", "text": [line], "notes": [],
                        "trades": []})
        elif (found := _ENTRY.match(line)) and _follows(found[1], section, raw):
            raw.append({"section": section, "number": found[1], "text": [found[2] or ""],
                        "notes": [], "trades": []})
        elif section == "VII" and raw and (found := _TRADE.match(line)):
            raw[-1]["trades"].append(found[1])
        elif raw and raw[-1]["section"] == section:
            last = raw[-1]
            into = last["trades"] or last["notes"] or last["text"]
            into[-1] = f"{into[-1]} {line}".strip()
    if seen != list(SECTIONS):
        raise UnreadableReport("not the standard form")
    entries, account = [], ""
    for item in raw:
        words = " ".join(filter(None, item["text"]))
        words = re.sub(r"(\w)- (?=\w)", r"\1-", words)  # a word broken at the end of a line
        if item["section"] == "VII":
            if "-" not in item["number"]:
                account = ""
            if "(H)" in words:  # a heading: the account that holds the entries under it
                account = " ".join(words.replace("(H)", " ").split())
                if not re.search(r"\$", words):
                    continue
        entries.append(_entry(item, words, account))
    if any(section == "VIII" for section in (e["section"] for e in entries)):
        # Free text: one entry, however many lines it takes.
        told = [e for e in entries if e["section"] == "VIII"]
        entries = [e for e in entries if e["section"] != "VIII"] + [
            {**told[0], "name": " ".join(e["name"] for e in told)}]
    return entries


def _follows(number: str, section: str, raw: list[dict]) -> bool:
    """Whether an entry number comes next, as text can also begin with a number."""
    before = [r["number"] for r in raw if r["section"] == section]
    main, _, letters = number.partition("-")
    if not before:
        return number == "1"
    last, _, _ = before[-1].partition("-")
    return int(main) == int(last) + 1 if not letters else main == last


def _entry(item: dict, words: str, account: str) -> dict:
    name, detail, value = words, "", ""
    section = item["section"]
    if section == "III A" and (found := _MONEY.match(words)):
        name, value = found[1], found[2]
        detail = found[3].strip()
    elif section == "III B":
        found = re.match(r"^(.*?)(?: (?:Yes|No))? \$([\d,.]+)( .*)?$", words)
        if found:
            name = found[1]
            value = f"${found[2]}" if found[2] != "0.00" else ""  # 0 means not stated
    elif section == "IV" and (found := re.match(rf"^(.*?) ({_DAY}) ({_DAY}) (.*)$", words)):
        name, detail = found[1], f"{found[2]} to {found[3]}: {found[4]}"
    elif section == "V" and (found := _MONEY.match(words)):
        name, value = found[1], found[2]
    elif section == "VI" and (found := re.match(rf"^(.*?) ({_RANGE})$", words)):
        name, value = found[1], found[2]
    elif section == "VII":
        name, detail, value = _holding(words, account)
    notes = item["notes"] + [f"Transaction: {t}" for t in item["trades"]]
    return {"section": section, "name": name.lstrip("- ") or words, "detail": detail,
            "value": value, "notes": notes}


def _holding(words: str, account: str) -> tuple[str, str, str]:
    """Name, details and value of an investment. What is not understood stays in the name."""
    value = ""
    if found := re.search(rf"({_RANGE}) {_METHOD}$", words):
        value, words = found[1], words[:found.start()].strip()
    income = ""
    kinds = r"(?:Dividend|Interest|Gain|Rent|Royalt(?:y|ies)|Distribution|Capital Gain|Other[^$]*|None|,| )+"
    if found := re.match(rf"^(.*?) ({_RANGE}) ({kinds})$", words):
        words, income = found[1], f"income {found[2]} ({found[3].strip().lower().replace(',', ', ')})"
    elif found := re.match(r"^(.*\S) +None$", words):
        words, income = found[1], "no income"
    return words, "; ".join(filter(None, (income, f"in {account}" if account else ""))), value


def find_reports(page: str, year: int) -> dict[str, tuple[str, str]]:
    """Each justice's ID, with their name and the address of their report."""
    found = {}
    for link, label in re.findall(r'<a[^>]+href="([^"]+\.pdf)"[^>]*>(.*?)</a>', page, re.S):
        name = " ".join(html.unescape(re.sub(r"<[^>]+>", "", label)).split())
        if "Justice" in name and "(ret" not in name and link.endswith(f"-Annual-{year}.pdf"):
            found[re.sub(r"[^a-z]", "", name.split()[-1].lower())] = name, link
    return found


def main(folder: Path, year: int) -> None:
    page = (folder / "page.html").read_text(encoding="utf-8")
    reports = {}
    for justice, (name, link) in find_reports(page, year).items():
        file = folder / link.rsplit("/", 1)[-1]
        if not file.exists():
            print(f"Left out, as there is no file: {name}")
            continue
        entries = parse_report(file.read_bytes())
        reports[justice] = {"year": year, "url": link, "entries": entries}
        print(f"{name}: {len(entries)} entries")
    text = json.dumps(reports, separators=(",", ":"), ensure_ascii=False)
    TARGET.write_bytes(gzip.compress(text.encode(), mtime=0))
    print(f"{TARGET.name}: {TARGET.stat().st_size:,} bytes, {PAGE.format(year)}")


if __name__ == "__main__":
    main(Path(sys.argv[1]), int(sys.argv[2]))
