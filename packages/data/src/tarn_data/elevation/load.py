"""Load rasters from the STAC catalog into PostGIS."""

from pathlib import Path
from tempfile import TemporaryDirectory

import requests
from psycopg import Connection

from tarn_data.elevation.datasets import DatasetId, get_dataset
from tarn_data.elevation.search import get_item
from tarn_data.elevation.store import is_stored, store_raster
from tarn_data.remote import TIMEOUT_S
from tarn_data.stac.api import acquired


def load_item(connection: Connection, dataset_id: DatasetId, item_id: str) -> None:
    """Download an item's elevation raster and store it, unless it is already stored."""
    with connection.transaction():
        if is_stored(connection, dataset_id, item_id):
            return
    item = get_item(dataset_id, item_id)
    with TemporaryDirectory() as folder:
        path = Path(folder) / "raster.tif"
        download(item.assets[get_dataset(dataset_id).asset_key].href, path)
        store_raster(connection, dataset_id, item_id, acquired(item), str(path))


def download(url: str, path: Path) -> None:
    with requests.get(url, stream=True, timeout=TIMEOUT_S) as response, path.open("wb") as file:
        response.raise_for_status()
        for chunk in response.iter_content(1024 * 1024):
            file.write(chunk)
