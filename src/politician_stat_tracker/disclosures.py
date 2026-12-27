"""Financial disclosure reports of the Supreme Court justices.

They come with the app, made by packaging/make_disclosures.py, because no source lets an app
download them. New ones come out once a year.
"""

from __future__ import annotations

import gzip
import json
import re
from functools import cache
from pathlib import Path

from .court import Justice

PAGE = "https://fixthecourt.com/{}disclosures/"
OFFICIAL = "https://pub.jefs.uscourts.gov/"
SOURCE_NOTE = (
    "From copies posted by Fix the Court, a nonprofit. The report comes with the app, so a newer one "
    "may be out: check the official database, which asks each visitor to register. Values are "
    "ranges, and what a spouse earns need not be stated.")
USE_NOTE = (
    "Federal law forbids using these reports for any unlawful purpose, for commercial purposes "
    "other than news, to set anyone's credit rating, or to solicit money (5 U.S.C. § 13107).")

SECTIONS = {
    "I": "Positions outside the Court", "II": "Agreements", "III A": "Outside income",
    "III B": "Spouse's income", "IV": "Travel paid by others", "V": "Gifts", "VI": "Debts",
    "VII": "Investments and trusts", "VIII": "Additional information",
}


@cache
def _data() -> dict[str, dict]:
    file = Path(__file__).parent / "data/disclosures.json.gz"
    return json.loads(gzip.decompress(file.read_bytes()))


def disclosure(justice: Justice) -> dict | None:
    """{"year", "url", "entries"}. An entry has a section, name, detail, value and notes."""
    return _data().get(justice.id)


def describe_disclosure(found: dict | None) -> str:
    if found is None:
        return "This version of the app has no financial report for this justice."
    empty = [title[0].lower() + title[1:] for key, title in SECTIONS.items()
             if key != "VIII" and not any(e["section"] == key for e in found["entries"])]
    text = f"Report for {found['year']}."
    return f"{text} Nothing reported under: {', '.join(empty)}." if empty else text


def lowest_value(text: str) -> float:
    """For sorting only: the lower end of a reported range."""
    found = re.search(r"\$([\d,.]+)( or less)?", text)
    return -1.0 if not found else 0.0 if found[2] else float(found[1].replace(",", ""))
