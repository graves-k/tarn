"""Read the terrain around an area, search it for pond sites, and keep the results."""

# Rasterio has no type information.
# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false
# pyright: reportUnknownVariableType=false, reportUnknownArgumentType=false
# pyright: reportUnknownParameterType=false

import logging
from dataclasses import asdict, dataclass
from uuid import UUID

import numpy as np
import rasterio.features
from psycopg import Connection
from psycopg.types.json import Jsonb
from rasterio import Affine
from shapely.geometry import Polygon, shape
from tarn_data.elevation.areas import Point, Terrain, crop_to_area, pack, to_degrees, unpack
from tarn_data.elevation.export import to_ratings_preview
from tarn_data.elevation.sampling import Grid
from tarn_data.remote import SourceUnavailableError
from tarn_data.soil.survey import Rating, read_soil
from tarn_terrain.render import UNRATED

from tarn_ponds.siting import Pond, PondCriteria, PondKind, find_ponds
from tarn_ponds.soil import SoilMap, SoilReport

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class SoilRating:
    suitability: float
    """From 0 for poor to 1 for good."""
    limits: list[str]
    """What is wrong with the soil, in the USDA's words, worst first."""


@dataclass(frozen=True, slots=True)
class PondSoil:
    names: list[str]
    """The USDA's map units under the pond, largest share first."""
    holding: SoilRating | None
    """How well the ground would hold water. None if it isn't rated."""
    dam: SoilRating | None
    """How good a dam the soil would make. None if it isn't rated, or there is no dam."""


@dataclass(frozen=True, slots=True)
class PondSite:
    """A pond, in WGS 84 degrees."""

    # The API returns these as they are, so changes here change its schema.

    kind: PondKind
    score: float
    """From 0 to 100."""
    outline: list[Point]
    """Closed: the last point repeats the first."""
    dams: list[list[Point]]
    """Center lines of dams and levees."""
    water_level_m: float
    area_m2: float
    volume_m3: float
    max_depth_m: float
    mean_depth_m: float
    share_in_depth_range: float
    """From 0 to 1."""
    dam_height_m: float
    dam_length_m: float
    fill_m3: float
    """Earth in the dam."""
    cut_m3: float
    """Earth dug out."""
    drains: bool
    """Whether it can empty without a pump."""
    held_already: float
    """Share of the volume, from 0 to 1, that the ground would hold with no work. A high share can
    mean a pond is there already, or a road whose culvert the terrain data doesn't show."""
    catchment_m2: float
    """The land that drains into it."""
    catchment_is_partial: bool
    """Whether more land may drain in from beyond the terrain that was read."""
    fills_per_year: float
    """How many times over a year's runoff would fill it."""
    soil: PondSoil | None
    """None if the search had no soil map."""


def draw_soil(terrain: Terrain, soil: SoilMap) -> bytes:
    """Draw how well the soil holds water, over the same area as ``draw_terrain``."""
    holding = soil.holding[soil.unit_at].reshape(terrain.inside.shape)
    ratings = np.nan_to_num(holding, nan=UNRATED).astype(np.float32)
    return to_ratings_preview(crop_to_area(terrain, ratings))


def search_terrain(
    terrain: Terrain, criteria: PondCriteria, soil: SoilMap | None = None
) -> list[PondSite]:
    ponds = find_ponds(
        terrain.elevations_m.astype(np.float64), terrain.inside, terrain.cell_m, criteria, soil
    )
    return [locate(terrain.grid, pond) for pond in ponds]


def locate(grid: Grid, pond: Pond) -> PondSite:
    transform = Affine(*grid.transform)
    mask = np.zeros((grid.height, grid.width), dtype=np.uint8)
    mask.ravel()[pond.cells] = 1
    shapes = rasterio.features.shapes(mask, mask=mask == 1, connectivity=8, transform=transform)
    largest = max((shape(geometry) for geometry, _ in shapes), key=lambda polygon: polygon.area)
    # Round off the corners of the cells.
    outline = largest.simplify(transform.a * 0.75)
    assert isinstance(outline, Polygon)
    return PondSite(
        kind=pond.kind,
        score=pond.score,
        outline=to_degrees(grid.crs, np.array(outline.exterior.coords)),
        dams=[
            to_degrees(
                grid.crs,
                # Rows and columns count from the center of the first cell.
                np.stack(
                    (
                        transform.c + (dam[:, 1] + 0.5) * transform.a,
                        transform.f + (dam[:, 0] + 0.5) * transform.e,
                    ),
                    axis=1,
                ),
            )
            for dam in pond.dams
        ],
        water_level_m=pond.water_level_m,
        area_m2=pond.area_m2,
        volume_m3=pond.volume_m3,
        max_depth_m=pond.max_depth_m,
        mean_depth_m=pond.mean_depth_m,
        share_in_depth_range=pond.share_in_depth_range,
        dam_height_m=pond.dam_height_m,
        dam_length_m=pond.dam_length_m,
        fill_m3=pond.fill_m3,
        cut_m3=pond.cut_m3,
        drains=pond.drains,
        held_already=pond.held_already,
        catchment_m2=pond.catchment_m2,
        catchment_is_partial=pond.catchment_is_partial,
        fills_per_year=pond.fills_per_year,
        soil=pond.soil and describe_soil(pond.soil),
    )


def describe_soil(report: SoilReport) -> PondSoil:
    def describe(rating: Rating | None) -> SoilRating | None:
        return rating and SoilRating(rating.suitability, list(rating.limits))

    return PondSoil(report.names, describe(report.holding), describe(report.dam))


# Storage


def save_search(
    connection: Connection, terrain: Terrain, criteria: PondCriteria, preview: bytes
) -> UUID:
    """Keep what the worker needs, and delete searches over a day old."""
    connection.execute("DELETE FROM pond_searches WHERE created_at < now() - interval '1 day'")
    row = connection.execute(
        "INSERT INTO pond_searches (criteria, terrain, preview) VALUES (%s, %b, %b) RETURNING id",
        (Jsonb(asdict(criteria)), pack(terrain), preview),
    ).fetchone()
    assert row is not None
    return row[0]


def run_search(connection: Connection, search_id: UUID) -> None:
    """Search saved terrain, and save the ponds or that it failed.

    Soil maps are read here, and not with the terrain, since a search can do without them.
    """
    row = (
        connection.cursor(binary=True)
        .execute("SELECT criteria, terrain FROM pond_searches WHERE id = %s", (search_id,))
        .fetchone()
    )
    if row is None or row[1] is None:
        return  # Expired, or already over.
    soil_status, soil_sources, soil_preview = None, list[str](), None
    try:
        terrain = unpack(row[1])
        soil = None
        try:
            survey = read_soil(terrain.grid, terrain.inside)
            soil_status = "used" if survey else "missing"
            if survey:
                soil, soil_sources = SoilMap(survey.unit_at, survey.units), survey.item_ids
                soil_preview = draw_soil(terrain, soil)
        except SourceUnavailableError:
            logger.warning("No soil for pond search %s", search_id, exc_info=True)
            soil_status = "unavailable"
        ponds = search_terrain(terrain, PondCriteria(**row[0]), soil)
        status, found = "done", [asdict(pond) for pond in ponds]
    except Exception:
        logger.exception("Pond search %s failed", search_id)
        status, found = "failed", []
    connection.execute(
        "UPDATE pond_searches SET status = %s, ponds = %s, soil_status = %s, soil_sources = %s,"
        " soil_preview = %b, terrain = NULL WHERE id = %s",
        (status, Jsonb(found), soil_status, soil_sources, soil_preview, search_id),
    )
