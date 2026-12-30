from dataclasses import replace

import numpy as np
import pytest
from tarn_terrain.drainage import FloatArray
from tarn_terrain.ponds import Pond, PondCriteria, PondKind, find_ponds, runoff_mm

CELL = 2.0
DEEP = PondCriteria(
    min_area_m2=800,
    max_area_m2=8000,
    min_depth_m=1,
    max_depth_m=4,
    min_share_in_depth_range=0.25,
    max_dam_height_m=4,
    max_dam_length_m=120,
    max_dig_depth_m=0,
    must_drain=False,
    rainfall_mm=800,
)


def valley(grade: float, sides: float) -> FloatArray:
    """A V-shaped valley, 600 m long and 300 m wide, that runs south."""
    rows, columns = np.mgrid[0:300, 0:151]
    return 100 - rows * CELL * grade + np.abs(columns - 75) * CELL * sides


def search(ground: FloatArray, criteria: PondCriteria) -> list[Pond]:
    return find_ponds(ground, np.ones(ground.shape, dtype=np.bool_), CELL, criteria)


def test_dams_a_valley() -> None:
    ponds = search(valley(0.02, 0.1), DEEP)
    assert ponds
    best = ponds[0]
    assert best.kind == PondKind.DAM
    assert 0 < best.dam_height_m <= 4
    # A dam as high as h reaches h / 10% to both sides.
    assert best.dam_length_m == pytest.approx(2 * best.dam_height_m / 0.1, abs=5)
    assert best.drains
    # The pond is a pyramid lying on its side, less what the dam's bank takes up.
    depth = best.max_depth_m
    assert best.volume_m3 < (depth / 0.1) * depth * (depth / 0.02) / 3 * 1.3
    assert best.volume_m3 > (depth / 0.1) * depth * (depth / 0.02) / 3 * 0.6
    assert [pond.score for pond in ponds] == sorted((pond.score for pond in ponds), reverse=True)


def test_ponds_do_not_overlap_and_stay_in_the_area() -> None:
    ground = valley(0.02, 0.1)
    allowed = np.zeros(ground.shape, dtype=np.bool_)
    allowed[100:220] = True
    ponds = find_ponds(ground, allowed, CELL, DEEP)
    assert ponds
    cells = np.concatenate([pond.cells for pond in ponds])
    assert cells.size == np.unique(cells).size
    assert allowed.ravel()[cells].all()


def test_steep_valleys_and_low_limits_leave_nothing() -> None:
    assert search(valley(0.3, 0.6), DEEP) == []
    assert search(valley(0.02, 0.1), replace(DEEP, max_dam_height_m=0)) == []
    assert search(valley(0.02, 0.1), replace(DEEP, rainfall_mm=0)) == []


def test_levees_hold_shallow_water_on_gentle_ground() -> None:
    shallow = replace(
        DEEP,
        min_area_m2=2000,
        max_area_m2=6000,
        min_depth_m=0.15,
        max_depth_m=0.6,
        min_share_in_depth_range=0.6,
        max_dam_height_m=1.2,
        max_dam_length_m=300,
        must_drain=True,
    )
    ponds = search(valley(0.004, 0.002), shallow)
    assert ponds
    assert all(pond.share_in_depth_range >= 0.6 and pond.drains for pond in ponds)
    assert all(pond.dam_height_m <= 1.2 for pond in ponds)
    assert any(pond.kind == PondKind.LEVEE for pond in ponds)


def test_digs_where_dams_are_not_allowed() -> None:
    small = replace(
        DEEP,
        min_area_m2=100,
        max_area_m2=500,
        min_depth_m=0.5,
        max_depth_m=1.5,
        max_dam_height_m=0,
        max_dig_depth_m=2,
    )
    ponds = search(valley(0.01, 0.01), small)
    assert ponds
    assert all(pond.kind == PondKind.DUG and pond.fill_m3 == 0 for pond in ponds)
    assert all(pond.cut_m3 >= pond.volume_m3 * 0.95 for pond in ponds)
    # Dug below ground that falls 1%, a pond this deep can't empty by itself.
    assert search(valley(0.001, 0.001), replace(small, must_drain=True)) == []


def test_natural_hollows_need_little_work() -> None:
    ground = valley(0.02, 0.05)
    rows, columns = np.mgrid[0:300, 0:151]
    ground -= 2.5 * np.exp(-((rows - 150) ** 2 + (columns - 75) ** 2) / (2 * 9**2))
    ponds = search(ground, replace(DEEP, max_dam_height_m=0, min_area_m2=300, min_depth_m=0.7))
    assert [pond.kind for pond in ponds] == [PondKind.HOLLOW]
    assert ponds[0].earth_m3 == 0
    assert ponds[0].held_already > 0.9


def test_skips_existing_lakes() -> None:
    ground = valley(0.02, 0.1)
    level = ground[200, 75] + 3
    lake = np.maximum(ground, level)
    lake[200:] = ground[200:]
    ponds = search(lake, DEEP)
    flat = np.flatnonzero(lake == level)
    assert all(np.isin(pond.cells, flat).mean() < 0.15 for pond in ponds)


def test_runoff_rises_faster_than_rain() -> None:
    assert runoff_mm(0) == 0
    assert runoff_mm(400) / 400 == pytest.approx(0.07, abs=0.01)
    assert runoff_mm(1000) / 1000 == pytest.approx(0.31, abs=0.01)
