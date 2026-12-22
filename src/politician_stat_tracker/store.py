"""Local SQLite database. Each thread opens its own Store."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import astuple
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import TYPE_CHECKING

from .member import Member

if TYPE_CHECKING:
    from .votes import Vote

MAX_AGE = timedelta(hours=24)

# Each entry upgrades the database by one version. Released entries never change.
MIGRATIONS = ["""
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE members (
    bioguide TEXT PRIMARY KEY,
    record TEXT NOT NULL,          -- congress-legislators JSON
    former_since TEXT              -- date we first saw them missing; NULL = current
);
CREATE TABLE committees (code TEXT PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE committee_members (
    code TEXT NOT NULL REFERENCES committees(code) ON DELETE CASCADE,
    bioguide TEXT NOT NULL,
    title TEXT,
    PRIMARY KEY (code, bioguide)
);
""", """
ALTER TABLE committees ADD COLUMN parent TEXT;        -- set for subcommittees
ALTER TABLE committees ADD COLUMN jurisdiction TEXT;
DELETE FROM meta WHERE key = 'members_synced_at';     -- fetch the new columns
CREATE TABLE cache (key TEXT PRIMARY KEY, synced_at TEXT NOT NULL, data TEXT NOT NULL);
CREATE TABLE votes (
    id TEXT PRIMARY KEY, chamber TEXT NOT NULL, year INTEGER NOT NULL, number INTEGER NOT NULL,
    day TEXT NOT NULL, issue TEXT NOT NULL, question TEXT NOT NULL, title TEXT NOT NULL,
    result TEXT NOT NULL, kind TEXT NOT NULL, url TEXT NOT NULL
);
CREATE TABLE vote_casts (
    member TEXT NOT NULL,          -- Bioguide ID in the House, LIS ID in the Senate
    vote_id TEXT NOT NULL REFERENCES votes(id),
    choice TEXT NOT NULL,
    PRIMARY KEY (member, vote_id)
) WITHOUT ROWID;
CREATE TABLE meetings (
    id TEXT PRIMARY KEY, updated TEXT NOT NULL, starts TEXT NOT NULL, data TEXT NOT NULL
);
"""]
SCHEMA_VERSION = len(MIGRATIONS)


def is_stale(synced: datetime | None, now: datetime) -> bool:
    # A timestamp in the future means the clock changed; refresh to be safe.
    return synced is None or not timedelta(0) <= now - synced <= MAX_AGE


class Store:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, timeout=10)
        try:
            self.db.execute("PRAGMA foreign_keys = ON")
            version = self.db.execute("PRAGMA user_version").fetchone()[0]
            if version > SCHEMA_VERSION:
                raise sqlite3.DatabaseError(
                    f"The database was made by a newer version of this app (format {version})."
                )
            # Lets the window keep reading while a download is being saved.
            self.db.execute("PRAGMA journal_mode = WAL")
            for number, script in enumerate(MIGRATIONS[version:], version + 1):
                self.db.executescript(
                    f"BEGIN; {script} PRAGMA user_version = {number}; COMMIT;"
                )
        except BaseException:
            self.db.close()
            raise

    def __enter__(self) -> Store:
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def close(self) -> None:
        self.db.close()

    def get_meta(self, key: str) -> str | None:
        row = self.db.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return row[0] if row else None

    def set_meta(self, key: str, value: str) -> None:
        with self.db:
            self._put_meta(key, value)

    def _put_meta(self, key: str, value: str) -> None:
        self.db.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (key, value))

    def replace_members(
        self,
        records: list[dict],
        committees: list[tuple[str, str, str | None, str | None]],
        memberships: list[tuple[str, str, str | None]],
        now: datetime,
    ) -> None:
        """Store a full sync in one transaction. Missing members become 'former'."""
        with self.db:
            self.db.execute(
                "UPDATE members SET former_since = ? WHERE former_since IS NULL",
                (now.astimezone().date().isoformat(),),
            )
            self.db.executemany(
                "INSERT INTO members VALUES (?, ?, NULL) ON CONFLICT (bioguide) "
                "DO UPDATE SET record = excluded.record, former_since = NULL",
                [(r["id"]["bioguide"], json.dumps(r)) for r in records],
            )
            self.db.execute("DELETE FROM committees")
            self.db.executemany(
                "INSERT INTO committees (code, name, parent, jurisdiction) VALUES (?, ?, ?, ?)",
                committees,
            )
            self.db.executemany(
                "INSERT OR IGNORE INTO committee_members VALUES (?, ?, ?)", memberships
            )
            self._put_meta("members_synced_at", now.astimezone(timezone.utc).isoformat())

    def members(self) -> list[Member]:
        rows = self.db.execute("SELECT record, former_since FROM members")
        return [
            Member(json.loads(r), datetime.fromisoformat(f).date() if f else None)
            for r, f in rows
        ]

    def committees(self) -> list[tuple[str, str]]:
        """Full committees only, not subcommittees."""
        return self.db.execute(
            "SELECT code, name FROM committees WHERE parent IS NULL ORDER BY name"
        ).fetchall()

    def assignments(self, bioguide: str) -> list[dict]:
        """A member's committees and subcommittees, with their role on each."""
        rows = self.db.execute(
            "SELECT code, name, parent, jurisdiction, title FROM committees "
            "JOIN committee_members USING (code) WHERE bioguide = ? ORDER BY name", (bioguide,)
        )
        names = ("code", "name", "parent", "jurisdiction", "title")
        return [dict(zip(names, row)) for row in rows]

    def committee_members(self) -> dict[str, set[str]]:
        result: dict[str, set[str]] = {}
        for code, bioguide in self.db.execute("SELECT code, bioguide FROM committee_members"):
            result.setdefault(code, set()).add(bioguide)
        return result

    def members_synced_at(self) -> datetime | None:
        value = self.get_meta("members_synced_at")
        return datetime.fromisoformat(value) if value else None

    def members_stale(self, now: datetime) -> bool:
        return is_stale(self.members_synced_at(), now)

    # Cached lists: bills per member, referrals per committee

    def put_cache(self, key: str, data) -> None:
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO cache VALUES (?, ?, ?)",
                (key, datetime.now(timezone.utc).isoformat(), json.dumps(data)),
            )

    def get_cache(self, key: str) -> tuple[datetime, object] | None:
        row = self.db.execute("SELECT synced_at, data FROM cache WHERE key = ?", (key,)).fetchone()
        return (datetime.fromisoformat(row[0]), json.loads(row[1])) if row else None

    # Votes

    def save_votes(self, votes: list[tuple[Vote, dict[str, str]]]) -> None:
        with self.db:
            for vote, choices in votes:
                if self.db.execute("SELECT 1 FROM votes WHERE id = ?", (vote.id,)).fetchone():
                    self.db.execute("DELETE FROM vote_casts WHERE vote_id = ?", (vote.id,))
                    self.db.execute("DELETE FROM votes WHERE id = ?", (vote.id,))
                self.db.execute(
                    "INSERT INTO votes VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", astuple(vote)
                )
                self.db.executemany(
                    "INSERT INTO vote_casts VALUES (?, ?, ?)",
                    [(member, vote.id, choice) for member, choice in choices.items()],
                )

    def vote_days(self, chamber: str, year: int) -> dict[int, str]:
        return dict(self.db.execute(
            "SELECT number, day FROM votes WHERE chamber = ? AND year = ?", (chamber, year)
        ))

    def votes_by(self, member: Member) -> list[tuple[Vote, str]]:
        from .votes import Vote

        ids = (member.id, member.record["id"].get("lis"))
        rows = self.db.execute(
            "SELECT votes.*, choice FROM vote_casts JOIN votes ON votes.id = vote_id "
            "WHERE member IN (?, ?)", ids
        )
        return [(Vote(*row[:-1]), row[-1]) for row in rows]

    def votes_synced_at(self, chamber: str) -> datetime | None:
        value = self.get_meta(f"votes_synced_at:{chamber}")
        return datetime.fromisoformat(value) if value else None

    # Committee meetings

    def save_meetings(self, meetings: list[dict]) -> None:
        with self.db:
            self.db.executemany(
                "INSERT OR REPLACE INTO meetings VALUES (?, ?, ?, ?)",
                [(m["id"], m["updated"], m["starts"], json.dumps(m)) for m in meetings],
            )

    def meeting_updates(self) -> dict[str, str]:
        return dict(self.db.execute("SELECT id, updated FROM meetings"))

    def meetings_of(self, committee: str, since: datetime) -> list[dict]:
        """Meetings of a full committee or any of its subcommittees."""
        rows = self.db.execute(
            "SELECT data FROM meetings WHERE starts >= ?",
            (since.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),),
        )
        meetings = (json.loads(row[0]) for row in rows)
        prefix = committee.lower()
        return [m for m in meetings if any(c.startswith(prefix) for c in m["codes"])]
