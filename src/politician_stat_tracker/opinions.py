"""How each justice voted, read from the text of a Supreme Court opinion.

A signed opinion states the lineup in one paragraph ("Kagan, J., delivered the opinion of the
Court, in which ..."). An unsigned one ("per curiam") names only those who disagreed or wrote
separately, so for the others all that can be said is that no dissent was noted.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

MAJORITY, JUDGMENT, SPLIT, DISSENT = "majority", "judgment", "split", "dissent"
SILENT, ABSENT = "silent", "absent"
VOTES = {
    MAJORITY: "Majority",
    JUDGMENT: "Agreed with result only",
    SPLIT: "Partly dissented",
    DISSENT: "Dissented",
    SILENT: "No dissent noted",
    ABSENT: "Did not take part",
}

SHORT = VOTES | {JUDGMENT: "Result only", SPLIT: "Partly", SILENT: "None noted", ABSENT: "Absent"}

# Page headings that land in the middle of sentences.
_PAGE_FURNITURE = re.compile(
    r"Page Proof Pending Publication|Cite as: \d+ U\. ?S\. [\d_–]+ \(\d{4}\)(?: \d+)?|"
    r"^\s*\d+\s+[A-Z][A-Z .,&’']+ v\. [A-Z .,&’']+$|^\s*(?:Opinion of the Court|Syllabus|Per Curiam)\s*$",
    re.MULTILINE)
_START = re.compile(r"([A-Z][\w’']+), (?:CJ|J), (?:delivered|announced) ")
_SENTENCE_END = re.compile(r"\. +(?=\S)|\.$")
_VERB = re.compile(r"delivered|announced|fi?led|joined|took no part")


@dataclass
class Lineup:
    votes: dict[str, str]  # last name -> one of VOTES
    wrote: dict[str, str] = field(default_factory=dict)  # last name -> what they wrote
    text: str = ""  # the Court's own words, if it gives any


def _clean(text: str) -> str:
    text = _PAGE_FURNITURE.sub(" ", text)
    text = re.sub(r"(\w)-\s*\n\s*(?=[a-z])", r"\1", text)
    return " ".join(text.split())


def _short(text: str) -> str:
    """Drops the full stops that do not end a sentence."""
    text = re.sub(r"\bC\. ?J\.", "CJ", text)
    text = re.sub(r"\bJJ\.", "JJ", text)
    text = re.sub(r"\bJ\.", "J", text)
    return re.sub(r"\b(pp?|nn?|Jr)\. ", r"\1 ", text)


def read_lineup(text: str, justices: list[str]) -> Lineup | None:
    """`justices` are the last names of those sitting. None if the text states no lineup."""
    flat = _short(_clean(text))
    # In slip opinions the names are in capitals.
    for name in justices:
        flat = re.sub(rf"\b{re.escape(name.upper())}\b", name, flat)
    start = next((m for m in _START.finditer(flat) if m[1] in justices), None)
    if start is None:
        return None
    sentences = []
    for sentence in _SENTENCE_END.split(flat[start.start():start.start() + 4000]):
        names = [n for n in justices if re.search(rf"\b{re.escape(n)}\b", sentence)]
        if not (names and _VERB.search(sentence)) or not re.match(
                "|".join(map(re.escape, justices)), sentence):
            break
        sentences.append(sentence)
    joined, separate, wrote, absent = set(), {}, {}, set()
    unanimous = False
    for number, sentence in enumerate(sentences):
        def named(part: str) -> list[str]:
            return [n for n in justices if re.search(rf"\b{re.escape(n)}\b", part)]

        head, *joins = re.split(r",? (?:and )?in which ", sentence)
        if "took no part" in sentence:
            absent.update(named(sentence))
        elif number == 0:
            joined.add(named(head)[0])
            wrote[named(head)[0]] = "Wrote the opinion of the Court"
            unanimous = "unanimous Court" in sentence
            joined.update(n for part in joins for n in named(part))
        elif re.search(r"joined (that|the) opinion|joined except", sentence) and \
                not re.search(r"fi?led", sentence):
            joined.update(named(sentence))
        else:
            kind = _kind(head)
            for name in named(head):
                separate.setdefault(name, set()).add(kind)
                said = _WROTE[kind]
                if said not in wrote.get(name, ""):
                    wrote[name] = "; ".join(filter(None, (wrote.get(name), said)))
            for name in (n for part in joins for n in named(part)):
                separate.setdefault(name, set()).add(kind)
    votes = {}
    for name in justices:
        kinds = separate.get(name, set())
        agreed = name in joined or unanimous
        if name in absent:
            votes[name] = ABSENT
        elif SPLIT in kinds or DISSENT in kinds and (agreed or JUDGMENT in kinds):
            votes[name] = SPLIT
        elif agreed:
            votes[name] = MAJORITY
        elif DISSENT in kinds:
            votes[name] = DISSENT
        elif JUDGMENT in kinds:
            votes[name] = JUDGMENT
    if "with respect to Part" in sentences[0]:
        # Such a sentence names only who joined the rest. The others joined the Court's parts.
        for name in justices:
            votes.setdefault(name, MAJORITY)
    said = ". ".join(sentences) + "."
    said = re.sub(r", post, pp? \d+|post, pp? \d+, ", "", said)
    said = re.sub(r"\bfled\b", "filed", said)
    said = re.sub(r"\bCJ\b", "C. J.", re.sub(r"\bJJ\b", "JJ.", re.sub(r"\bJ\b", "J.", said)))
    return Lineup(votes, wrote, re.sub(r"\.\.", ".", said))


_WROTE = {
    MAJORITY: "Wrote a concurrence", JUDGMENT: "Wrote a concurrence in the judgment",
    SPLIT: "Wrote a partial dissent", DISSENT: "Wrote a dissent",
}


def _kind(words: str) -> str:
    dissents = "dissent" in words
    if dissents and "concurring" in words or "dissenting in part" in words:
        return SPLIT
    if dissents:
        return DISSENT
    return JUDGMENT if re.search(r"concurring in (?:the )?judgment", words) else MAJORITY


# "Justice Sotomayor, with whom Justice Kagan joins, dissenting."
_NAME = r"(?:The Chief Justice|(?:Chief )?Justice [A-Z][\w’']+)"
_SEPARATE = re.compile(
    rf"({_NAME})(?:, with whom ([^.]{{0,220}}?) joins?(?: [^.]{{0,80}}?)?)?, "
    r"((?:concurring|dissenting|statement)[^.]{0,90})\. ")
_WOULD = re.compile(rf"((?:{_NAME}(?:, and |, | and )?)+) (would|dissents?|took no part)\b([^.]*)\.")


def read_unsigned(text: str, justices: list[str], chief: str) -> Lineup:
    flat = _clean(text) + " "
    flat = re.sub(r"T(?:HE|he) C(?:HIEF|hief) J(?:USTICE|ustice)", "The Chief Justice", flat)
    flat = re.sub(r"\bJUSTICE\b", "Justice", flat)
    for name in justices:
        flat = re.sub(rf"\bJustice {re.escape(name.upper())}\b", f"Justice {name}", flat)

    def named(part: str) -> list[str]:
        part = part.replace("The Chief Justice", f"Justice {chief}")
        return [n for n in justices if re.search(rf"\bJustice {re.escape(n)}\b", part)]

    votes, wrote = dict.fromkeys(justices, SILENT), {}

    def settle(name: str, vote: str) -> None:
        # A justice who both joins a dissent and writes one still has one vote.
        if votes[name] in (SILENT, MAJORITY) or vote == SPLIT:
            votes[name] = vote

    said = []
    for writer, others, words in _SEPARATE.findall(flat):
        kind = _kind(words) if not words.startswith("statement") else SILENT
        for name in named(writer):
            settle(name, kind)
            wrote[name] = _WROTE.get(kind, "Wrote a statement")
        for name in named(others):
            settle(name, kind)
    for people, verb, rest in _WOULD.findall(flat):
        if named(people):
            said.append(f"{people} {verb}{rest}.")
        vote = ABSENT if verb == "took no part" else SPLIT if "in full" in rest \
            and "grant" in rest else DISSENT
        for name in named(people):
            settle(name, vote)
    return Lineup(votes, wrote, " ".join(dict.fromkeys(said)))


def tally(votes: dict[str, str]) -> str:
    """For example "6–3". Someone who partly dissented is on neither side. An unsigned opinion
    has no such count, as only the dissents someone chose to note are known."""
    cast = list(votes.values())
    against, split = cast.count(DISSENT), cast.count(SPLIT)
    if SILENT in cast:
        noted = against + split
        return f"{noted} noted dissent{'' if noted == 1 else 's'}" if noted else VOTES[SILENT]
    agreed = len(cast) - against - split - cast.count(ABSENT)
    return f"{agreed}–{against}" + (f", {split} split" if split else "")
