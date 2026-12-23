"""Rebuilds src/politician_stat_tracker/data/map.json.gz, the map data shipped with the app.

    python -m pip install shapely
    python packaging/make_map_data.py path/to/a/download/folder

It holds state and county outlines, the name of every town, and the districts that overlap each
county and town. Run it when the Census Bureau publishes new boundary files, then
review REDRAWN in mapdata.py. About 120 MB is downloaded into the folder and reused.
"""

from __future__ import annotations

import gzip
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

import shapely
from shapely.geometry import Polygon

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from politician_stat_tracker.mapdata import YEAR, is_town  # noqa: E402
from politician_stat_tracker.net import http_client  # noqa: E402
from politician_stat_tracker.shapes import pack, read_shapefile  # noqa: E402

CONGRESS = 119
MIN_SHARE = 0.01  # smaller overlaps are only differences in how borders were drawn
SHAPES = f"https://www2.census.gov/geo/tiger/GENZ{YEAR}/shp/"
CODES = "https://www2.census.gov/geo/docs/reference/codes2020/national_cousub2020.txt"
# Cities merged with their county: "Indianapolis city (balance)"
BALANCE = re.compile(
    r"( city| \w+ government| County (metro|unified) government)? \(balance\)$")
OUTPUT = ROOT / "src" / "politician_stat_tracker" / "data" / "map.json.gz"


def download(folder: Path, url: str) -> bytes:
    path = folder / url.rsplit("/", 1)[-1]
    if not path.exists():
        print("Downloading", url)
        with http_client(600) as http:
            path.write_bytes(http.get(url).raise_for_status().content)
    return path.read_bytes()


def polygon(rings):
    # Even-odd filling handles holes and islands without caring about ring direction.
    shape = Polygon()
    for ring in rings:
        shape = shape.symmetric_difference(shapely.make_valid(Polygon(ring)))
    return shape


class Layer:
    def __init__(self, folder: Path, name: str):
        self.records, self.rings = zip(*read_shapefile(
            download(folder, f"{SHAPES}cb_{YEAR}_us_{name}.zip")))
        print(name, len(self.records))

    def shapes(self, wanted=lambda record: True):
        return [(r, polygon(rings)) for r, rings in zip(self.records, self.rings) if wanted(r)]


class Finder:
    """Which areas of a layer share at least MIN_SHARE of a shape, or of themselves, largest first.

    The second part matters: a city district can be a tiny part of a large county.
    """

    def __init__(self, shapes, code):
        self.by_state = {}
        groups = defaultdict(list)
        for record, shape in shapes:
            groups[record["STATEFP"]].append((record[code], shape))
        for state, items in groups.items():
            self.by_state[state] = ([c for c, _ in items], [s for _, s in items],
                                      shapely.STRtree([s for _, s in items]))

    def find(self, state: str, shape) -> list[str]:
        if state not in self.by_state:
            return []
        codes, shapes, tree = self.by_state[state]
        shared = [(shape.intersection(shapes[i]).area, i) for i in tree.query(shape)]
        return [codes[i] for area, i in sorted(shared, reverse=True)
                if area >= MIN_SHARE * min(shape.area, shapes[i].area)]


def main() -> None:
    folder = Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=True)

    counties = Layer(folder, "county_500k").shapes()
    in_county = Finder(counties, "GEOID")
    districts = [
        Finder(Layer(folder, f"cd{CONGRESS}_500k").shapes(), f"CD{CONGRESS}FP"),
        Finder(Layer(folder, "sldu_500k").shapes(), "NAME"),
        Finder(Layer(folder, "sldl_500k").shapes(), "NAME"),
    ]

    def covering(state, shape):
        return [finder.find(state, shape) for finder in districts]

    data = {"year": YEAR, "states": {}, "counties": {}, "towns": {}}
    states = Layer(folder, "state_20m")
    for record, rings in zip(states.records, states.rings):
        data["states"][record["STUSPS"]] = pack(rings)
    drawn = Layer(folder, "county_5m")
    outlines = {r["GEOID"]: pack(rings) for r, rings in zip(drawn.records, drawn.rings)}
    for record, shape in counties:
        data["counties"][record["GEOID"]] = [
            record["STUSPS"], record["NAMELSAD"], *covering(record["STATEFP"], shape),
            outlines[record["GEOID"]],
        ]

    # Townships that have a government of their own, from the 2020 code list.
    lines = download(folder, CODES).decode("utf-8-sig").splitlines()
    governed = {
        row["STATEFP"] + row["COUSUBFP"]
        for row in (dict(zip(lines[0].split("|"), line.split("|"))) for line in lines[1:])
        if row["FUNCSTAT"] == "A" and row["CLASSFP"].startswith("T")
    }
    towns = Layer(folder, "place_500k").shapes(is_town)
    by_name = defaultdict(list)
    for record, shape in towns:
        by_name[record["STATEFP"], record["NAME"]].append(shape)
    townships = Layer(folder, "cousub_500k").shapes(
        lambda r: r["STATEFP"] + r["COUSUBFP"] in governed)
    for record, shape in townships:
        same = by_name[record["STATEFP"], record["NAME"]]
        if not any(shape.intersection(s).area > 0.95 * shape.union(s).area for s in same):
            towns.append((record, shape))
    for record, shape in towns:
        name = record["NAME"]
        kind = record["NAMELSAD"].removeprefix(name).strip()
        if name.isdigit():  # "Township 10"
            name, kind = record["NAMELSAD"], "township"
        elif not kind:
            kind = "consolidated city" if BALANCE.search(name) else "municipality"
        elif kind == "UT":
            kind = "unorganized territory"
        data["towns"][record["GEOID"]] = [
            BALANCE.sub("", name), kind,
            in_county.find(record["STATEFP"], shape), *covering(record["STATEFP"], shape),
        ]

    OUTPUT.parent.mkdir(exist_ok=True)
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()
    OUTPUT.write_bytes(gzip.compress(text, 9, mtime=0))
    print(f"{len(data['counties'])} counties, {len(data['towns'])} towns, "
          f"{OUTPUT.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
