# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false
# pyright: reportUnknownVariableType=false, reportUnknownArgumentType=false
import numpy as np
import pytest
import requests
from rasterio.crs import CRS
from tarn_data.elevation.sampling import Grid
from tarn_data.remote import SourceUnavailableError
from tarn_data.soil import survey
from tarn_data.soil.survey import DAM_RULE, HOLDING_RULE, SoilUnit, parse_units

type Row = list[str | None]
GRID = Grid(CRS.from_epsg(32615), (10.0, 0.0, 500_000.0, 0.0, -10.0, 4_400_000.0), 3, 1)


def row(key: str, soil: str, percent: str, *rating: str | None) -> Row:
    return [key, f"Unit {key}", soil, percent, *(rating or (None, None, None, None))]


def test_averages_soils_by_share_and_ignores_slope() -> None:
    units = parse_units(
        [
            row("1", "a", "60", HOLDING_RULE, "1", "1", "Slope"),
            row("1", "a", "60", HOLDING_RULE, "1", "0.5", "Seepage"),
            row("1", "a", "60", HOLDING_RULE, "1", "0.2", "Depth to bedrock"),
            row("1", "a", "60", HOLDING_RULE, "0", "1", "Very limited"),
            row("1", "b", "20", HOLDING_RULE, "0", "0", "Not limited"),
            row("1", "c", "20", HOLDING_RULE, "0", None, "Not rated"),
        ]
    )
    holding = units[1].holding
    assert holding is not None
    # Three quarters of the rated soil is only as good as its worst problem, seepage.
    assert holding.suitability == pytest.approx(0.75 * 0.5 + 0.25)
    assert holding.limits == pytest.approx({"Seepage": 0.375, "Depth to bedrock": 0.15})
    assert units[1].dam is None


def test_mostly_unrated_units_have_no_rating() -> None:
    units = parse_units(
        [row("1", "a", "90"), row("1", "b", "10", DAM_RULE, "0", "0", "Not limited")]
    )
    assert units == {1: SoilUnit("Unit 1", None, None)}


def test_reads_only_the_area(monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[int] = []

    def read_keys(_: Grid) -> tuple[np.ndarray, list[str]]:
        return np.array([[7, 5, 9]], dtype=np.int32), ["item"]

    def fetch_units(keys: list[int]) -> dict[int, SoilUnit]:
        asked.extend(keys)
        # The USDA no longer uses key 5.
        return parse_units([row("7", "a", "100", HOLDING_RULE, "0", "0", "Not limited")])

    monkeypatch.setattr(survey, "read_keys", read_keys)
    monkeypatch.setattr(survey, "fetch_units", fetch_units)
    result = survey.read_soil(GRID, np.array([[True, True, False]]))
    assert asked == [5, 7]
    assert result is not None
    assert result.unit_at.tolist() == [[0, -1, -1]]
    assert result.item_ids == ["item"]
    assert survey.read_soil(GRID, np.zeros((1, 3), dtype=np.bool_)) is None


def test_outages_are_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    def read_keys(_: Grid) -> tuple[np.ndarray, list[str]]:
        raise requests.ConnectionError

    monkeypatch.setattr(survey, "read_keys", read_keys)
    with pytest.raises(SourceUnavailableError):
        survey.read_soil(GRID, np.ones((1, 3), dtype=np.bool_))
