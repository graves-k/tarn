import numpy as np
import pytest
from tarn_terrain.profile import Path, climb, summarize


def test_samples_are_even_and_include_both_ends() -> None:
    path = Path([(-105.3, 39.9), (-105.25, 39.95), (-105.2, 39.9)])
    samples = path.sample(100)
    assert samples.longitudes[[0, -1]] == pytest.approx([-105.3, -105.2])
    assert samples.latitudes[[0, -1]] == pytest.approx([39.9, 39.9])
    assert samples.latitudes.max() == pytest.approx(39.95, abs=0.001)
    assert np.diff(samples.distances_m) == pytest.approx(samples.spacing_m)
    assert 99 < samples.spacing_m <= 100


def test_one_degree_of_latitude_is_about_111_km() -> None:
    assert Path([(0, 0), (0, 1)]).length_m == pytest.approx(110_574, abs=1)


def test_path_rejects_the_180_degree_meridian() -> None:
    with pytest.raises(ValueError, match="180°"):
        Path([(179, 0), (-179, 0)])


@pytest.mark.parametrize(
    ("elevations", "min_climb_m", "expected"),
    [
        ([0, 10, 5, 20], 0, (25, 5)),
        ([0, 10, 9, 20], 3, (20, 0)),
        ([20, 10, 11, 0], 3, (0, 20)),
        ([0, 1, 0, 1, 0], 3, (0, 0)),
        ([0, 1, 2, 3, 4], 3, (4, 0)),
        ([5, 5, 5], 0, (0, 0)),
        ([7], 0, (0, 0)),
    ],
)
def test_climb(elevations: list[float], min_climb_m: float, expected: tuple[float, float]) -> None:
    assert climb(np.array(elevations, dtype=np.float64), min_climb_m) == expected


def test_summarize_with_a_gap() -> None:
    distances = np.array([0.0, 100, 200, 300, 400])
    elevations = np.array([10.0, 20, np.nan, 100, 95])
    stats = summarize(distances, elevations, 0)
    assert stats.coverage_percent == 80
    assert (stats.min_elevation_m, stats.min_elevation_distance_m) == (10, 0)
    assert (stats.max_elevation_m, stats.max_elevation_distance_m) == (100, 300)
    assert stats.net_change_m == 85
    # The 80 m rise across the gap counts as ascent, but not as a grade.
    assert (stats.ascent_m, stats.descent_m) == (90, 5)
    assert (stats.steepest_climb_percent, stats.steepest_descent_percent) == (10, 5)
