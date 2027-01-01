import numpy as np
import pytest
import torch
from tarn_roads.labels.align import (
    GROUND,
    LOOKALIKE,
    TRACK,
    UNSURE,
    align,
    find_beside,
    find_streams,
    label_traced,
    make_labels,
)
from tarn_roads.model import FACTOR, UNet, pick_device, predict
from tarn_roads.utils.terrain import (
    CHANNELS,
    channel_likeness,
    find_cliffs,
    to_channels,
    track_likeness,
)

SIZE = 300
TRACK_ROW = 150


@pytest.fixture
def hillside() -> np.ndarray:
    """A 30% slope with a 4 m wide level bench along one row."""
    rows = np.arange(SIZE, dtype=np.float32)
    height = rows * 0.3
    bench = np.abs(rows - TRACK_ROW) <= 2
    height[bench] = TRACK_ROW * 0.3
    return np.repeat(height[:, None], SIZE, axis=1).astype(np.float32)


def test_likeness_finds_a_bench_but_not_a_stream(hillside: np.ndarray) -> None:
    likeness = track_likeness(hillside)
    assert likeness[TRACK_ROW, 100] > 0.5
    assert likeness[TRACK_ROW + 40, 100] < 0.1
    stream = hillside.copy()
    stream[:, 200:204] -= 2
    assert track_likeness(stream)[80, 202] == 0


def test_align_moves_a_line_onto_the_track(hillside: np.ndarray) -> None:
    mapped = np.array([[TRACK_ROW + 20, 30], [TRACK_ROW + 15, 270]], dtype=np.float64)
    aligned = align(mapped, track_likeness(hillside), 0.4)
    assert aligned is not None
    middle = aligned.points[15:-15]
    assert np.abs(middle[:, 0] - TRACK_ROW).max() < 4
    assert aligned.is_sure[15:-15].all()


def test_labels_leave_out_what_is_not_certain(hillside: np.ndarray) -> None:
    likeness = track_likeness(hillside)
    mapped = np.array([[TRACK_ROW + 10, 30], [TRACK_ROW + 10, 270]], dtype=np.float64)
    labels = make_labels([mapped], likeness, 0.4)
    assert labels[TRACK_ROW, 150] == TRACK
    assert labels[20, 150] == GROUND
    # The same track without a mapped line is neither track nor ground.
    unmapped = make_labels([], likeness, 0.4)
    assert unmapped[TRACK_ROW, 150] == UNSURE
    assert not (unmapped == TRACK).any()


def test_streams_move_onto_their_channel() -> None:
    ground = np.zeros((SIZE, SIZE), dtype=np.float32)
    ground[:, 148:153] = -3
    mapped = np.array([[10, 165], [290, 165]], dtype=np.float64)
    streams = find_streams([mapped], channel_likeness(ground), 0.5)
    assert np.abs(np.argwhere(streams)[:, 1] - 150).max() <= 3
    # Without a channel, the mapped line may be in the wrong place.
    assert not find_streams([mapped], channel_likeness(np.zeros_like(ground)), 0.5).any()


def test_only_finds_that_stay_beside_a_stream_are_banks() -> None:
    streams, found = (np.zeros((SIZE, SIZE), dtype=np.bool_) for _ in range(2))
    streams[:, 150] = True
    found[20:120, 157:160] = True
    # A road that crosses the stream, and then goes on.
    found[200:203, 100:200] = True
    banks = find_beside(found, streams, 12)
    assert banks[70, 158]
    assert not banks[201].any()

    likeness = found.astype(np.float32)
    assert make_labels([], likeness, 0.5)[70, 158] == UNSURE
    labels = make_labels([], likeness, 0.5, streams)
    assert labels[70, 158] == LOOKALIKE
    assert labels[201, 150] == UNSURE
    # A mapped trail beside the stream is still a track.
    trail = np.array([[20, 158], [119, 158]], dtype=np.float64)
    assert make_labels([trail], likeness, 0.5, streams)[70, 158] == TRACK


def test_cliff_edges_are_not_tracks(hillside: np.ndarray) -> None:
    # A road cut into a slope isn't a cliff, however long it is.
    assert not find_cliffs(hillside).any()
    ground = hillside * 0.3
    ground[:, 200:] -= 15
    cliffs = find_cliffs(ground)
    assert cliffs[100, 200]
    assert not cliffs[:, :180].any()

    likeness = np.zeros(ground.shape, dtype=np.float32)
    likeness[20:280, 193:197] = 1
    # A trail mapped nearby must not move onto the edge.
    trail = np.array([[20, 170], [280, 170]], dtype=np.float64)
    assert make_labels([trail], likeness, 0.5)[150, 195] == TRACK
    labels = make_labels([trail], likeness, 0.5, cliffs=cliffs)
    assert labels[150, 195] == LOOKALIKE
    assert not (labels == TRACK).any()


def test_faint_strips_are_unsure_unless_they_are_mapped() -> None:
    nothing, strips = (np.zeros((SIZE, SIZE), dtype=np.float32) for _ in range(2))
    strips[TRACK_ROW - 1 : TRACK_ROW + 2, 20:280] = 0.6
    assert make_labels([], nothing, 0.5)[TRACK_ROW, 150] == GROUND
    assert make_labels([], nothing, 0.5, strips=strips)[TRACK_ROW, 150] == UNSURE
    line = np.array([[TRACK_ROW + 5, 20], [TRACK_ROW + 5, 280]], dtype=np.float64)
    labels = make_labels([], nothing, 0.5, close_lines=[line], strips=strips)
    assert labels[TRACK_ROW, 150] == TRACK
    # A strip along a cliff is its edge, so the model must still learn that it is ground.
    cliffs = np.zeros((SIZE, SIZE), dtype=np.bool_)
    cliffs[TRACK_ROW + 5 : TRACK_ROW + 8] = True
    assert make_labels([], nothing, 0.5, cliffs=cliffs, strips=strips)[TRACK_ROW, 150] == LOOKALIKE


def test_traced_parts_replace_labels() -> None:
    labels = np.full((SIZE, SIZE), UNSURE, dtype=np.uint8)
    part = {"split": "train", "square": "x", "row": 50, "column": 60, "size": 100}
    label_traced(labels, {**part, "lines": [[[20, 0], [20, 100]]], "unsure": [[[70, 0], [70, 99]]]})
    assert labels[70, 100] == TRACK
    assert labels[95, 100] == GROUND
    assert labels[120, 100] == UNSURE
    assert labels[10, 10] == UNSURE


def test_channels_ignore_height_and_gaps(hillside: np.ndarray) -> None:
    channels = to_channels(hillside)
    assert channels.shape == (CHANNELS, SIZE, SIZE)
    np.testing.assert_allclose(to_channels(hillside + 1000), channels, atol=0.01)
    hillside[10:20, 10:20] = np.nan
    assert np.isfinite(to_channels(hillside)).all()


def test_predict_gives_the_same_result_however_the_terrain_is_cut() -> None:
    torch.manual_seed(0)
    model = UNet().to(pick_device()).eval()
    channels = np.random.default_rng(0).normal(size=(CHANNELS, 700, 500)).astype(np.float32)
    whole = predict(model, channels)
    assert whole.shape == (700, 500)
    # Shift by whole steps of the deepest level, so both see the same grid.
    part = predict(model, channels[:, FACTOR * 12 :])
    np.testing.assert_allclose(part[200:-100], whole[FACTOR * 12 + 200 : -100], atol=0.02)
