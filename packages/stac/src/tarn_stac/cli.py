"""The ``tarn`` command line tool."""

from typing import Annotated

import typer
from tarn_terrain.datasets import DatasetId, get_dataset

from tarn_stac.search import parse_bbox, search_items

app = typer.Typer(no_args_is_help=True, help="Find and load terrain data.")


@app.callback()
def main() -> None:
    """Keep subcommand names, even while there is only one command."""


@app.command()
def search(
    dataset: Annotated[DatasetId, typer.Argument(help="Dataset to search.")],
    bbox: Annotated[str, typer.Option(help="west,south,east,north in degrees.")],
    limit: Annotated[int, typer.Option(min=1, help="Most items to list.")] = 10,
) -> None:
    """List the source rasters that cover an area."""
    try:
        area = parse_bbox(bbox)
    except ValueError as error:
        raise typer.BadParameter(str(error), param_hint="--bbox") from error

    items = search_items(dataset, area, limit)
    asset_key = get_dataset(dataset).asset_key
    for item in items:
        # Drop the query string: it holds a temporary access token.
        typer.echo(f"{item.id}\t{item.assets[asset_key].href.split('?')[0]}")
    typer.echo(f"{len(items)} item(s)", err=True)
