"""The elevation datasets Tarn knows how to use."""

from dataclasses import dataclass
from enum import StrEnum


class DatasetId(StrEnum):
    """Dataset ids. Values match the Planetary Computer collection ids, for data that is there."""

    LIDAR_1M = "3dep-1m"
    LIDAR_DTM = "3dep-lidar-dtm-native"
    SEAMLESS_3DEP = "3dep-seamless"
    NASADEM = "nasadem"


class Catalog(StrEnum):
    """Where to search for a dataset's files."""

    PLANETARY_COMPUTER = "planetary-computer"
    USGS_1M = "usgs-1m"
    """A GeoParquet index, since no STAC API has these files."""


class VerticalDatum(StrEnum):
    """What an elevation of zero means. Convert before mixing datasets or drawing on the globe."""

    NAVD88 = "NAVD88"
    EGM96 = "EGM96"


@dataclass(frozen=True, slots=True)
class Dataset:
    id: DatasetId
    title: str
    resolution_m: float
    """Nominal pixel size. Individual items can differ."""
    vertical_datum: VerticalDatum
    asset_key: str
    """Name of the STAC asset that holds the elevation raster."""
    supports_pond_siting: bool
    """Whether the data is detailed enough to resolve a pond."""
    supports_road_planning: bool
    """Whether it is detailed enough, and in the United States, where there are maps of roads."""
    coverage: str
    """Where the data exists, for people to read."""
    catalog: Catalog = Catalog.PLANETARY_COMPUTER
    catalog_gsd: int | None = None
    """The ``gsd`` to filter by, for collections that mix resolutions."""


DATASETS: tuple[Dataset, ...] = (
    Dataset(
        id=DatasetId.LIDAR_1M,
        title="USGS 3DEP lidar DEM",
        resolution_m=1,
        vertical_datum=VerticalDatum.NAVD88,
        asset_key="elevation",
        supports_pond_siting=True,
        supports_road_planning=True,
        coverage="Most of the United States",
        catalog=Catalog.USGS_1M,
    ),
    Dataset(
        id=DatasetId.LIDAR_DTM,
        title="USGS 3DEP lidar bare earth",
        resolution_m=2,
        vertical_datum=VerticalDatum.NAVD88,
        asset_key="data",
        supports_pond_siting=True,
        supports_road_planning=True,
        coverage="Parts of the United States",
    ),
    Dataset(
        id=DatasetId.SEAMLESS_3DEP,
        title="USGS 3DEP seamless",
        resolution_m=10,
        vertical_datum=VerticalDatum.NAVD88,
        asset_key="data",
        supports_pond_siting=True,
        supports_road_planning=True,
        coverage="United States",
        catalog_gsd=10,
    ),
    Dataset(
        id=DatasetId.NASADEM,
        title="NASADEM",
        resolution_m=30,
        vertical_datum=VerticalDatum.EGM96,
        asset_key="elevation",
        supports_pond_siting=False,
        supports_road_planning=False,
        coverage="Land between 60°N and 56°S",
    ),
)
"""Every dataset, most detailed first."""


def get_dataset(dataset_id: DatasetId) -> Dataset:
    return next(dataset for dataset in DATASETS if dataset.id == dataset_id)
