"""Read soil maps from Planetary Computer, and how the USDA rates each soil for ponds.

The map (gNATSGO, 10 m) only holds keys. Their ratings come from the USDA's Soil Data Access.
Both cover the United States only.
"""

# Rasterio has no type information.
# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false
# pyright: reportUnknownVariableType=false, reportUnknownArgumentType=false
# pyright: reportUnknownParameterType=false

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

import numpy as np
import rasterio
import rasterio.warp
import requests
from numpy.typing import NDArray
from pystac_client.exceptions import APIError
from rasterio import Affine
from rasterio.enums import Resampling
from rasterio.errors import RasterioError
from rasterio.vrt import WarpedVRT
from shapely.geometry import box

from tarn_data.elevation.mosaic import grid_bounds
from tarn_data.elevation.sampling import Grid
from tarn_data.remote import GDAL_OPTIONS, SourceUnavailableError
from tarn_data.stac.api import PLANETARY_COMPUTER

COLLECTION = "gnatsgo-rasters"
RATINGS_URL = "https://sdmdataaccess.sc.egov.usda.gov/Tabular/post.rest"
TIMEOUT_S = (10, 60)
NO_KEY = 0
"""Real keys are positive."""

HOLDING_RULE = "WMS - Pond Reservoir Area"
DAM_RULE = "WMS - Embankments, Dikes, and Levees"
IGNORED_LIMITS = frozenset({"Slope", "Dusty"})
"""The terrain shows the slope better, and dust only bothers the people building the dam."""


@dataclass(frozen=True, slots=True)
class Rating:
    suitability: float
    """From 0 for poor to 1 for good."""
    limits: Mapping[str, float] = field(default_factory=dict[str, float])
    """What is wrong with the soil, in the survey's words, each from 0 to 1 for severe."""


@dataclass(frozen=True, slots=True)
class SoilUnit:
    """A kind of soil on the survey's map. Ratings are None for water, cities, and the like."""

    name: str
    holding: Rating | None
    """How well the ground would hold a pond's water."""
    dam: Rating | None
    """How good a dam the soil would make."""


@dataclass(frozen=True, slots=True)
class SoilSurvey:
    unit_at: NDArray[np.intp]
    """Each cell's index in ``units``, or -1 where it isn't known."""
    units: list[SoilUnit]
    item_ids: list[str]
    """The STAC items it came from."""


@dataclass(slots=True)
class Component:
    """One of the soils in a map unit. The survey doesn't say where in the unit it is."""

    percent: float
    limits: dict[str, dict[str, float]] = field(default_factory=dict[str, dict[str, float]])
    """By rule. Rules that don't rate this soil are left out."""


def read_soil(grid: Grid, inside: NDArray[np.bool_]) -> SoilSurvey | None:
    """Read the soil under a grid.

    Return None if no soil there is rated. Raise SourceUnavailableError if it can't be read.
    """
    try:
        keys, item_ids = read_keys(grid)
        keys[~inside] = NO_KEY
        present = [int(key) for key in np.unique(keys) if key != NO_KEY]
        units = fetch_units(present) if present else {}
    except (APIError, requests.RequestException, RasterioError) as error:
        raise SourceUnavailableError(str(error)) from error
    if not any(unit.holding or unit.dam for unit in units.values()):
        return None
    known = np.array(sorted(units))
    position = np.clip(np.searchsorted(known, keys), 0, known.size - 1)
    unit_at = np.where(known[position] == keys, position, -1)
    return SoilSurvey(unit_at, [units[int(key)] for key in known], item_ids)


def read_keys(grid: Grid) -> tuple[NDArray[np.int32], list[str]]:
    """Read the key of each cell's map unit."""
    west, south, east, north = rasterio.warp.transform_bounds(
        grid.crs, "EPSG:4326", *grid_bounds(grid)
    )
    items = PLANETARY_COMPUTER.search(COLLECTION, box(west, south, east, north))
    keys = np.full((grid.height, grid.width), NO_KEY, dtype=np.int32)
    used: list[str] = []
    for item in sorted(items, key=lambda item: item.id):
        with (
            rasterio.Env(**GDAL_OPTIONS),
            rasterio.open(item.assets["mukey"].href) as source,
            # Keys are names, not amounts, so they can't be interpolated.
            WarpedVRT(
                source,
                crs=grid.crs,
                transform=Affine(*grid.transform),
                width=grid.width,
                height=grid.height,
                resampling=Resampling.nearest,
            ) as warped,
        ):
            values = warped.read(1, masked=True).filled(NO_KEY)
        new = (keys == NO_KEY) & (values != NO_KEY)
        if new.any():
            keys[new] = values[new]
            used.append(item.id)
    return keys, used


def fetch_units(keys: Iterable[int]) -> dict[int, SoilUnit]:
    """Ask the USDA about map units. Keys it no longer uses are left out."""
    # Depth 0 is a rule's result, and depth 1 is each problem that led to it.
    query = f"""
        SELECT m.mukey, m.muname, c.cokey, c.comppct_r,
               i.mrulename, i.ruledepth, i.interphr, i.interphrc
        FROM mapunit m
        JOIN component c ON c.mukey = m.mukey
        LEFT JOIN cointerp i ON i.cokey = c.cokey AND i.ruledepth IN (0, 1)
             AND i.mrulename IN ('{HOLDING_RULE}', '{DAM_RULE}')
        WHERE m.mukey IN ({", ".join(str(int(key)) for key in keys)})
    """
    response = requests.post(
        RATINGS_URL, json={"query": query, "format": "JSON"}, timeout=TIMEOUT_S
    )
    response.raise_for_status()
    return parse_units(response.json().get("Table", []))


def parse_units(rows: Iterable[list[str | None]]) -> dict[int, SoilUnit]:
    names: dict[int, str] = {}
    components: defaultdict[int, dict[str, Component]] = defaultdict(dict)
    problems: list[tuple[Component, str, str, float]] = []
    for mukey, name, cokey, percent, rule, depth, severity, label in rows:
        assert mukey is not None and cokey is not None
        names[int(mukey)] = name or "Unnamed soil"
        component = components[int(mukey)].setdefault(cokey, Component(float(percent or 0)))
        if rule is None or severity is None:
            continue  # Not rated.
        if depth == "0":
            component.limits.setdefault(rule, {})
        elif label is not None and label not in IGNORED_LIMITS:
            problems.append((component, rule, label, float(severity)))
    for component, rule, label, severity in problems:
        if rule in component.limits:
            limits = component.limits[rule]
            limits[label] = max(severity, limits.get(label, 0.0))
    return {
        mukey: SoilUnit(
            name=name,
            holding=combine(components[mukey], HOLDING_RULE),
            dam=combine(components[mukey], DAM_RULE),
        )
        for mukey, name in names.items()
    }


def combine(components: Mapping[str, Component], rule: str) -> Rating | None:
    """Average the ratings of a unit's soils by their share of it.

    As in the USDA's rules, a soil is only as good as its worst problem lets it be.
    """
    rated = [part for part in components.values() if rule in part.limits and part.percent > 0]
    total = sum(part.percent for part in rated)
    # Mostly water, rock, or pavement.
    if total == 0 or total < sum(part.percent for part in components.values()) / 2:
        return None
    limits: dict[str, float] = {}
    suitability = 0.0
    for part in rated:
        share = part.percent / total
        suitability += share * (1 - max(part.limits[rule].values(), default=0.0))
        for label, severity in part.limits[rule].items():
            limits[label] = limits.get(label, 0.0) + share * severity
    return Rating(suitability, limits)
