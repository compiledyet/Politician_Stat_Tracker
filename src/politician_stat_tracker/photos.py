"""Official portraits of members, downloaded one at a time and kept as local files."""

from __future__ import annotations

import re
from pathlib import Path

import httpx

from .net import MissingError, SyncError, get, http_client

# Tried in order. New members reach the first, public-domain collection last.
SOURCES = (
    ("The photo collection", "https://unitedstates.github.io/images/congress/225x275/{}.jpg"),
    ("The House Clerk", "https://clerk.house.gov/images/members/{}.jpg"),
    ("The Biographical Directory", "https://bioguide.congress.gov/photo/{}.jpg"),
)
JPEG = b"\xff\xd8\xff"


def photo_path(folder: Path, member_id: str) -> Path:
    if not re.fullmatch(r"[A-Z]\d{6}", member_id):  # it becomes a file name
        raise ValueError(f"unexpected member ID: {member_id!r}")
    return folder / f"{member_id}.jpg"


def fetch_photo(folder: Path, member_id: str, client: httpx.Client | None = None) -> Path | None:
    """Download a member's photo. None if no source has one; SyncError if that is unknown
    because a source could not be reached."""
    target = photo_path(folder, member_id)
    problem = None
    with client or http_client() as http:
        for source, url in SOURCES:
            try:
                image = get(http, url.format(member_id), source).content
            except MissingError:
                continue
            except SyncError as error:
                problem = error
                continue
            if image.startswith(JPEG):
                folder.mkdir(parents=True, exist_ok=True)
                partial = target.with_suffix(".part")
                partial.write_bytes(image)
                partial.replace(target)  # never leaves half a photo behind
                return target
    if problem:
        raise problem
    return None
