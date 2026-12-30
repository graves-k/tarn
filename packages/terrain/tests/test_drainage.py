import numpy as np
from tarn_terrain.drainage import drain


def test_water_runs_down_a_valley_to_the_edge() -> None:
    rows, columns = np.mgrid[0:20, 0:11]
    drainage = drain(20.0 - rows + np.abs(columns - 5))
    # Everything leaves at the bottom of the valley, apart from cells already on an edge.
    assert drainage.downstream[19, 5] == -1
    assert drainage.cells[18, 5] > 100
    roots = drainage.downstream == -1
    assert drainage.cells[roots].sum() == 220


def test_hollows_fill_to_where_they_spill() -> None:
    ground = np.full((9, 9), 10.0)
    ground[3:6, 3:6] = 7
    ground[4, 6:] = 9
    drainage = drain(ground)
    assert (drainage.filled_m[3:6, 3:6] == 9).all()
    assert drainage.cells[4, 8] >= 9


def test_ranks_group_everything_upstream() -> None:
    ground = np.random.default_rng(1).random((30, 30))
    ground[5, 5] = np.nan
    drainage = drain(ground)
    downstream = drainage.downstream.ravel()
    for cell in (200, 455, 640):
        upstream: set[int] = set()
        for start in np.flatnonzero(~np.isnan(ground)).tolist():
            at = start
            while at not in (-1, cell):
                at = int(downstream[at])
            if at == cell:
                upstream.add(start)
        first, count = drainage.rank.ravel()[cell], drainage.cells.ravel()[cell]
        rank = np.where(np.isnan(ground), -1, drainage.rank).ravel()
        assert set(np.flatnonzero((rank >= first) & (rank < first + count)).tolist()) == upstream
