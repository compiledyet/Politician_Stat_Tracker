import httpx
import pytest

from politician_stat_tracker.net import SyncError
from politician_stat_tracker.photos import fetch_photo, photo_path

JPEG = b"\xff\xd8\xff\xe0picture"


def client(answers, asked):
    def handle(request):
        asked.append(request.url.host)
        return answers.get(request.url.host, httpx.Response(404))

    return httpx.Client(transport=httpx.MockTransport(handle))


def test_later_sources_are_used_only_when_needed(tmp_path):
    asked = []
    path = fetch_photo(tmp_path / "photos", "F000468", client(
        {"unitedstates.github.io": httpx.Response(200, content=b"<html>not a photo"),
         "clerk.house.gov": httpx.Response(200, content=JPEG)}, asked))
    assert path.read_bytes() == JPEG
    assert asked == ["unitedstates.github.io", "clerk.house.gov"]
    assert [p.name for p in path.parent.iterdir()] == ["F000468.jpg"]


def test_missing_photo_differs_from_unreachable_source(tmp_path):
    assert fetch_photo(tmp_path, "F000468", client({}, [])) is None
    with pytest.raises(SyncError):
        fetch_photo(tmp_path, "F000468", client({"clerk.house.gov": httpx.Response(503)}, []))


def test_member_id_cannot_leave_the_folder(tmp_path):
    with pytest.raises(ValueError):
        photo_path(tmp_path, "../../evil")
