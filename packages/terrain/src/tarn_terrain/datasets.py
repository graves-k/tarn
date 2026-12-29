"""The elevation datasets Tarn knows how to use."""

from dataclasses import dataclass
from enum import StrEnum


class DatasetId(StrEnum):
    """Dataset ids. Values match the Planetary Computer collection ids."""

    LIDAR_DTM = "3dep-lidar-dtm"
    SEAMLESS_3DEP = "3dep-seamless"
    NASADEM = "nasadem"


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


DATASETS: tuple[Dataset, ...] = (
    Dataset(
        id=DatasetId.LIDAR_DTM,
        title="USGS 3DEP lidar bare earth",
        resolution_m=2,
        vertical_datum=VerticalDatum.NAVD88,
        asset_key="data",
        supports_pond_siting=True,
    ),
    Dataset(
        id=DatasetId.SEAMLESS_3DEP,
        title="USGS 3DEP seamless",
        resolution_m=10,
        vertical_datum=VerticalDatum.NAVD88,
        asset_key="data",
        supports_pond_siting=True,
    ),
    Dataset(
        id=DatasetId.NASADEM,
        title="NASADEM",
        resolution_m=30,
        vertical_datum=VerticalDatum.EGM96,
        asset_key="elevation",
        supports_pond_siting=False,
    ),
)
"""Every dataset, most detailed first."""


def get_dataset(dataset_id: DatasetId) -> Dataset:
    return next(dataset for dataset in DATASETS if dataset.id == dataset_id)
