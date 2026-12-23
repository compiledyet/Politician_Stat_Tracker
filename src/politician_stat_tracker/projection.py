"""Where each point of an outline goes on a flat map."""

from __future__ import annotations

import math
from collections.abc import Callable

from .shapes import unpack

Project = Callable[[float, float], tuple[float, float]]  # longitude, latitude -> x, y

# Alaska and Hawaii are drawn in the empty corner below California: the centre each is
# projected around, its scale, and where that centre goes (in the main map's units).
INSETS = {"AK": ((-154, 63), 0.35, (-0.31, 0.205)), "HI": ((-157.5, 20.6), 1.0, (-0.165, 0.225))}


def projection(centre: tuple[float, float], south: float, north: float) -> Project:
    """Albers equal-area conic, the usual projection for maps of the U.S."""
    south, north = math.radians(south), math.radians(north)
    middle, lat0 = centre[0], math.radians(centre[1])
    n = (math.sin(south) + math.sin(north)) / 2
    if abs(n) < 0.01:  # at the equator the cone becomes a cylinder
        n = 0.01
    c = math.cos(south) ** 2 + 2 * n * math.sin(south)

    def radius(lat: float) -> float:
        return math.sqrt(max(c - 2 * n * math.sin(lat), 0)) / n

    start = radius(lat0)

    def project(lon: float, lat: float) -> tuple[float, float]:
        angle = n * math.radians((lon - middle + 180) % 360 - 180)
        r = radius(math.radians(lat))
        return r * math.sin(angle), r * math.cos(angle) - start

    return project


def country_projection(code: str) -> Project:
    """For one state on the map of the whole country."""
    if code not in INSETS:
        return projection((-96, 37.5), 29.5, 45.5)
    centre, scale, (left, top) = INSETS[code]
    project = projection(centre, centre[1] - 5, centre[1] + 5)

    def place(lon: float, lat: float) -> tuple[float, float]:
        x, y = project(lon, lat)
        return left + x * scale, top + y * scale

    return place


def local_projection(outlines: list[list]) -> Project | None:
    """For one state's or county's areas, around their own middle. None if there are none."""
    points = [p for outline in outlines for ring in unpack(outline) for p in ring]
    if not points:
        return None
    lons = [lon for lon, _ in points]
    if max(lons) - min(lons) > 180:  # Alaska's islands continue past the 180th meridian
        lons = [lon - 360 if lon > 0 else lon for lon in lons]
    lats = [lat for _, lat in points]
    south, north = min(lats), max(lats)
    return projection(((min(lons) + max(lons)) / 2, (south + north) / 2), south, north)
