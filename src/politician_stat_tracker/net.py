"""Shared HTTP behaviour: one client setup, one error type, polite parallel downloads."""

from __future__ import annotations

import time
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from itertools import islice

import httpx

from . import __version__

USER_AGENT = f"PoliticianStatTracker/{__version__}"
PARALLEL = 4
CHUNK = 16
MAX_WAIT = 60  # seconds to wait when a service asks for a pause


class SyncError(Exception):
    """A download failure with a message suitable for showing to the user."""


class MissingError(SyncError):
    """The page does not exist (404)."""


def http_client(timeout: float = 30, **kwargs) -> httpx.Client:
    return httpx.Client(
        headers={"User-Agent": USER_AGENT}, timeout=timeout, follow_redirects=True,
        transport=httpx.HTTPTransport(retries=2), **kwargs,
    )


def get(
    http: httpx.Client, url: str, source: str, retry: bool = False, method: str = "GET", **kwargs
) -> httpx.Response:
    """`retry` allows one more attempt after a timeout or server fault, or after a short
    wait the service itself asked for. A refusal is never repeated."""
    try:
        response = http.request(method, url, **kwargs)
        if retry and response.status_code >= 500:
            return get(http, url, source, method=method, **kwargs)
        wait = response.headers.get("Retry-After", "")
        if retry and response.status_code == 429 and wait.isdigit() and int(wait) <= MAX_WAIT:
            time.sleep(int(wait))
            return get(http, url, source, method=method, **kwargs)
    except httpx.HTTPError as error:
        if retry:
            return get(http, url, source, method=method, **kwargs)
        raise SyncError(f"Could not reach {source[0].lower() + source[1:] if source.startswith('The ') else source}.") from error
    if response.status_code == 429:
        raise SyncError(f"{source} is limiting requests right now. Try again later.")
    if response.status_code in (401, 403) and {"X-Api-Key", "Authorization"} & set(kwargs.get("headers", {})):
        raise SyncError(f"{source} rejected your API key. Check it in Settings.")
    if response.status_code == 403:
        # A site's own protection. Respect it: stop, and let the user try later.
        raise SyncError(f"{source} is refusing requests for now. Try again in a few hours.")
    if response.status_code == 404:
        raise MissingError(f"{source} does not have a page the app asked for.")
    if response.is_error:
        raise SyncError(f"{source} returned an error ({response.status_code}).")
    return response


def in_chunks(
    function: Callable, items: Iterable, parallel: int = PARALLEL
) -> Iterator[list]:
    """Run `function` over items a few at a time, yielding results chunk by chunk.

    Chunks let callers save progress as they go, and keep little work queued if
    the app closes part-way.
    """
    iterator = iter(items)
    with ThreadPoolExecutor(parallel) as pool:
        while chunk := list(islice(iterator, CHUNK)):
            yield list(pool.map(function, chunk))
