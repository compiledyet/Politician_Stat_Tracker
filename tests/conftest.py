import json
import os
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from politician_stat_tracker import court, sync, votes
from politician_stat_tracker.keys import CIVICGRID_KEY, ENV_VAR, OPEN_STATES_KEY
from politician_stat_tracker.member import Member

FIXTURES = Path(__file__).parent / "fixtures"


def load(name):
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    """No test sees a real key, and the small fixtures pass the size check."""
    for name in (ENV_VAR, OPEN_STATES_KEY.env_var, CIVICGRID_KEY.env_var):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(sync, "MIN_MEMBERS", 5)
    monkeypatch.setattr(votes, "SENATE_PAUSE", 0)
    monkeypatch.setattr(court, "PAUSE", 0)


@pytest.fixture
def members():
    """Fixture members by state; every state appears once."""
    return {r["terms"][-1]["state"]: Member(r) for r in load("legislators-current")}


@pytest.fixture
def serve():
    """Builds an HTTP client that answers from fixtures, with optional overrides."""

    def build(**overrides):
        def handle(request):
            name = request.url.path.rsplit("/", 1)[-1].removesuffix(".json")
            body = overrides.get(name.replace("-", "_"))
            if isinstance(body, httpx.Response):
                return body
            return httpx.Response(200, json=load(name) if body is None else body)

        return httpx.Client(transport=httpx.MockTransport(handle))

    return build


@pytest.fixture
def now():
    return datetime(2026, 12, 21, 12, tzinfo=timezone.utc)
