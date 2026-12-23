"""Reads the Census Bureau's boundary files (zipped shapefiles).

An outline is a list of rings. A ring is a flat list of whole numbers, longitude then latitude
in units of 1/10,000 degree, each stored as the difference from the point before it, which
compresses well.
"""

from __future__ import annotations

import io
import struct
import zipfile
from collections.abc import Iterator

UNIT = 10_000
POLYGON = 5

Points = list[tuple[float, float]]


def read_shapefile(content: bytes) -> Iterator[tuple[dict[str, str], list[Points]]]:
    """Every record's attributes and rings. ValueError if the file is not as expected."""
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            files = {name[-4:].lower(): name for name in archive.namelist()}
            shapes, table = archive.read(files[".shp"]), archive.read(files[".dbf"])
        yield from zip(_attributes(table), _polygons(shapes), strict=True)
    except (KeyError, IndexError, struct.error, zipfile.BadZipFile) as error:
        raise ValueError("not a readable shapefile") from error


def _attributes(data: bytes) -> Iterator[dict[str, str]]:
    count, header, length = struct.unpack_from("<IHH", data, 4)
    fields, at = [], 32
    while data[at] != 0x0D:
        fields.append((data[at:at + 11].split(b"\0")[0].decode("ascii"), data[at + 16]))
        at += 32
    for row in range(count):
        at = header + row * length + 1
        record = {}
        for name, width in fields:
            record[name] = data[at:at + width].decode("utf-8", "replace").strip()
            at += width
        yield record


def _polygons(data: bytes) -> Iterator[list[Points]]:
    at = 100
    while at < len(data):
        size = struct.unpack_from(">i", data, at + 4)[0] * 2
        at += 8
        kind = struct.unpack_from("<i", data, at)[0]
        if kind == 0:  # a record without a shape
            yield []
        elif kind != POLYGON:
            raise ValueError(f"unexpected shape type {kind}")
        else:
            parts, points = struct.unpack_from("<ii", data, at + 36)
            starts = [*struct.unpack_from(f"<{parts}i", data, at + 44), points]
            flat = struct.unpack_from(f"<{points * 2}d", data, at + 44 + parts * 4)
            pairs = list(zip(flat[::2], flat[1::2]))
            yield [pairs[a:b] for a, b in zip(starts, starts[1:])]
        at += size


def pack(rings: list[Points]) -> list[list[int]]:
    packed = []
    for ring in rings:
        flat: list[int] = []
        x = y = 0
        for lon, lat in ring:
            new_x, new_y = round(lon * UNIT), round(lat * UNIT)
            if not flat or (new_x, new_y) != (x, y):
                flat += (new_x - x, new_y - y)
                x, y = new_x, new_y
        if len(flat) >= 6:
            packed.append(flat)
    return packed


def unpack(outline: list[list[int]]) -> list[Points]:
    rings = []
    for flat in outline:
        x = y = 0
        ring = []
        for dx, dy in zip(flat[::2], flat[1::2]):
            x, y = x + dx, y + dy
            ring.append((x / UNIT, y / UNIT))
        rings.append(ring)
    return rings
