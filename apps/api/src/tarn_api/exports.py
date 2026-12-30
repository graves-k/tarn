from typing import Annotated, LiteralString
from uuid import UUID

import numpy as np
from fastapi import APIRouter, HTTPException, Response
from pydantic import AfterValidator, BaseModel, Field
from shapely.geometry import Polygon
from tarn_stac.export import to_geotiff, to_preview
from tarn_stac.mosaic import MAX_PIXELS, AreaTooLargeError, AreaTooSmallError, build_mosaic
from tarn_stac.search import parse_wkt
from tarn_terrain.datasets import DatasetId, VerticalDatum, get_dataset
from tarn_terrain.render import COLORS

from tarn_api.database import Pool
from tarn_api.terrain_data import PROBLEMS, Problem, explain_problems, load_in_background

router = APIRouter()


def parse_area(wkt: str) -> Polygon:
    geometry = parse_wkt(wkt)
    if not isinstance(geometry, Polygon):
        raise ValueError("expected a POLYGON")
    return geometry


def check_area(wkt: str) -> str:
    parse_area(wkt)
    return wkt


class ExportRequest(BaseModel):
    wkt: Annotated[str, Field(max_length=200_000), AfterValidator(check_area)]
    """A POLYGON in WGS 84 degrees, longitude first."""
    dataset: DatasetId


class Preview(BaseModel):
    url: str
    west: float
    south: float
    east: float
    north: float
    colors: list[str]
    """The colors from the lowest to the highest elevation, evenly spaced."""


class Export(BaseModel):
    dataset: DatasetId
    vertical_datum: VerticalDatum
    crs: str
    width: int
    height: int
    min_elevation_m: float
    max_elevation_m: float
    coverage_percent: float
    """Share of the area that has an elevation."""
    sources: list[str]
    """The STAC items the elevations came from, newest first."""
    tiff_url: str
    """Works for about a day."""
    tiff_bytes: int
    preview: Preview


@router.post("/api/exports", responses=PROBLEMS)
def create_export(request: ExportRequest, pool: Pool) -> Export:
    """Join a dataset's rasters over an area, and clip them to it.

    Rasters that weren't in the database yet are loaded into it in the background.
    """
    dataset = get_dataset(request.dataset)
    with explain_problems():
        try:
            mosaic = build_mosaic(pool, dataset, parse_area(request.wkt))
        except AreaTooLargeError as error:
            limit = MAX_PIXELS / 1e6
            raise HTTPException(
                400,
                f"This area needs {error.pixels / 1e6:,.0f} million pixels, and the limit is "
                f"{limit:.0f} million. Draw a smaller area or use coarser data",
            ) from error
        except AreaTooSmallError as error:
            raise HTTPException(
                400, "This area is smaller than a pixel. Draw a larger area or use finer data"
            ) from error
        if mosaic is None or not mosaic.item_ids:
            raise HTTPException(404, f"{dataset.title} has no data in this area")

        tiff = to_geotiff(mosaic, dataset)
        preview, (west, south, east, north) = to_preview(mosaic)
        with pool.connection() as connection:
            connection.execute("DELETE FROM exports WHERE created_at < now() - interval '1 day'")
            row = connection.execute(
                "INSERT INTO exports (tiff, preview) VALUES (%b, %b) RETURNING id", (tiff, preview)
            ).fetchone()
        assert row is not None
        load_in_background(dataset.id, mosaic.remote_item_ids)

    url = f"/api/exports/{row[0]}"
    return Export(
        dataset=dataset.id,
        vertical_datum=dataset.vertical_datum,
        crs=mosaic.crs_name,
        width=mosaic.grid.width,
        height=mosaic.grid.height,
        min_elevation_m=float(np.nanmin(mosaic.values_m)),
        max_elevation_m=float(np.nanmax(mosaic.values_m)),
        coverage_percent=float((~np.isnan(mosaic.values_m)).sum() / mosaic.inside.sum() * 100),
        sources=mosaic.item_ids,
        tiff_url=f"{url}/terrain.tif",
        tiff_bytes=len(tiff),
        preview=Preview(
            url=f"{url}/preview.png",
            west=west,
            south=south,
            east=east,
            north=north,
            colors=list(COLORS),
        ),
    )


EXPIRED = {404: {"model": Problem, "description": "The export doesn't exist or has expired"}}


@router.get(
    "/api/exports/{export_id}/terrain.tif",
    response_class=Response,
    responses={200: {"content": {"image/tiff": {}}}, **EXPIRED},
)
def download_export(export_id: UUID, pool: Pool) -> Response:
    """Download an export as a GeoTIFF."""
    return Response(
        read_file(pool, "SELECT tiff FROM exports WHERE id = %s", export_id),
        media_type="image/tiff",
        headers={"Content-Disposition": 'attachment; filename="terrain.tif"'},
    )


@router.get(
    "/api/exports/{export_id}/preview.png",
    response_class=Response,
    responses={200: {"content": {"image/png": {}}}, **EXPIRED},
)
def get_export_preview(export_id: UUID, pool: Pool) -> Response:
    """Get a picture of an export, to lay over a map."""
    content = read_file(pool, "SELECT preview FROM exports WHERE id = %s", export_id)
    return Response(content, media_type="image/png")


def read_file(
    pool: Pool,
    query: LiteralString,
    row_id: UUID,
    missing: str = "This export has expired. Create it again",
) -> bytes:
    with explain_problems(), pool.connection() as connection:
        row = connection.cursor(binary=True).execute(query, (row_id,)).fetchone()
    if row is None or row[0] is None:
        raise HTTPException(404, missing)
    return bytes(row[0])
