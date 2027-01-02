import importlib.util
from pathlib import Path

import numpy as np
import pytest
from tarn_road_planner import tracks
from tarn_road_planner.tracks import (
    Points,
    align,
    drop_short_networks,
    drop_tangles,
    find_likeness,
    join_lines,
    model_name,
    to_center_lines,
    to_channels,
    trace_lines,
)


def test_the_model_finds_a_path_on_a_hillside() -> None:
    rows, columns = np.mgrid[:300, :300]
    hillside = rows * 0.4 + np.sin(columns / 40) * 2
    # A bench 4 m wide, cut across the slope.
    bench = np.abs(rows - 150) <= 2
    hillside[bench] = (150 * 0.4 + np.sin(columns / 40) * 2)[bench]
    noise = np.random.default_rng(1).normal(0, 0.03, hillside.shape)
    likeness = find_likeness((hillside + noise).astype(np.float32))
    assert model_name()
    assert (likeness[145:156, 50:250].max(axis=0) > 0.5).mean() > 0.9
    assert (likeness[20:130, 50:250] > 0.5).mean() < 0.01


def test_the_model_sees_terrain_as_it_did_in_training() -> None:
    # Loaded by its path, since `ml/roads` is a project of its own.
    path = Path(__file__).parents[3] / "ml/roads/tarn_roads/utils/terrain.py"
    spec = importlib.util.spec_from_file_location("training_terrain", path)
    assert spec and spec.loader
    training = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(training)
    rng = np.random.default_rng(1)
    ground = (300 + rng.normal(0, 0.3, (150, 200)).cumsum(axis=0)).astype(np.float32)
    ground[40:60, 90:120] = np.nan
    np.testing.assert_array_equal(to_channels(ground), training.to_channels(ground))


def test_the_cpu_takes_over_from_a_gpu_that_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    ground = np.random.default_rng(1).normal(0, 0.1, (50, 50)).astype(np.float32)
    expected = find_likeness(ground)
    tried: list[bool] = []

    def load() -> None:
        tried.append(True)
        raise RuntimeError("out of memory")

    def list_providers() -> list[str]:
        return [tracks.GPU]

    monkeypatch.setattr("onnxruntime.get_available_providers", list_providers)
    monkeypatch.setattr(tracks, "load_on_gpu", load)
    assert np.array_equal(find_likeness(ground), expected)
    assert tried


def test_lines_that_meet_share_a_point() -> None:
    found = np.zeros((200, 200), dtype=np.bool_)
    found[98:103, 20:180] = True
    found[100:180, 98:103] = True
    found[10:15, 10:30] = True  # Too short to be a track.
    lines = trace_lines(to_center_lines(found))
    assert len(lines) == 3
    ends = [tuple(line[end]) for line in lines for end in (0, -1)]
    shared = [end for end in ends if ends.count(end) == 3]
    assert len(shared) == 3
    assert shared[0] == pytest.approx((100.5, 100.5), abs=2)


def test_tangles_are_dropped() -> None:
    def star(row: float, reach: float) -> list[Points]:
        return [
            np.array([[row, 0.0], [row + down, right]])
            for down, right in ((reach, 0.0), (-reach, 0.0), (0.0, reach))
        ]

    junction, tangle = star(0, 100), star(500, 20)
    single: Points = np.array([[900.0, 0.0], [900.0, 20.0]])
    assert len(drop_tangles([*junction, *tangle, single])) == 4
    assert drop_tangles([]) == []
    # The road to a quarry stays, without the tangle inside.
    short: list[Points] = [
        np.array([[0.0, 0.0], [20 * np.sin(turn), 20 * np.cos(turn)]]) for turn in range(1, 7)
    ]
    road: Points = np.array([[0.0, 0.0], [0.0, 120.0]])
    assert [line.tolist() for line in drop_tangles([*short, road])] == [road.tolist()]


def test_lines_that_head_for_each_other_are_joined() -> None:
    def east(row: float, start: float, end: float) -> Points:
        columns = np.arange(start, end + 1, dtype=np.float64)
        return np.stack((np.full(len(columns), row), columns), axis=1)

    dashes = [east(0, 0, 60), east(5, 100, 160)]
    joined = join_lines(dashes)
    assert len(joined) == 3
    assert joined[-1].tolist() == [[0, 60], [5, 100]]
    assert len(drop_short_networks(joined)) == 3
    assert drop_short_networks(dashes) == []

    assert len(join_lines([east(0, 0, 60), east(0, 130, 190)])) == 2  # Too far apart.
    assert len(join_lines([east(0, 0, 60), east(40, 0, 60)])) == 2  # Side by side.
    assert len(join_lines([east(0, 0, 60), east(0, 100, 160)[:, ::-1]])) == 2  # Across.
    # An end that already meets another line isn't loose, and the nearest loose end wins.
    assert len(join_lines([east(0, 0, 60), east(0, 60, 90), east(0, 100, 160)])) == 4
    assert join_lines([]) == drop_short_networks([]) == []


def test_a_loop_is_one_closed_line() -> None:
    rows, columns = np.mgrid[:100, :100]
    found = np.abs(np.hypot(rows - 50, columns - 50) - 30) <= 2
    lines = trace_lines(to_center_lines(found))
    assert len(lines) == 1
    assert tuple(lines[0][0]) == tuple(lines[0][-1])
    length = np.linalg.norm(np.diff(lines[0], axis=0), axis=1).sum()
    assert length == pytest.approx(2 * np.pi * 30, rel=0.15)


def test_a_line_moves_onto_the_track_beside_it() -> None:
    likeness = np.zeros((200, 400), dtype=np.uint8)
    likeness[98:103, :250] = 1
    line: Points = np.array([[120.0, 5.0], [120.0, 400.0]])
    aligned = align(line, likeness, 40)
    assert aligned is not None
    moved = aligned.stations + aligned.shifts
    near_track = aligned.stations[:, 1] < 220
    assert aligned.is_sure[near_track].all()
    assert np.abs(moved[near_track, 0] - 100.5).max() <= 2
    assert not aligned.is_sure[aligned.stations[:, 1] > 290].any()
    far = align(line, likeness, 15)
    assert far is not None
    assert not far.is_sure.any()
