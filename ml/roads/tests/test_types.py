import numpy as np
import torch
from tarn_roads.labels.align import TRACK, Traced
from tarn_roads.labels.types import (
    LOGGING_ROAD,
    MAIN_ROAD,
    OTHER_TRAIL,
    UNKNOWN,
    combine,
    type_traced,
    vote_by_track,
)
from tarn_roads.model import TYPES, UNet, pick_device, predict_types
from tarn_roads.train import kind_loss_of, load
from tarn_roads.utils.terrain import CHANNELS


def test_sources_that_disagree_leave_the_kind_unknown() -> None:
    places = {kind: np.zeros((100, 100), dtype=np.bool_) for kind in range(4)}
    places[LOGGING_ROAD][20] = True
    places[MAIN_ROAD][60] = True
    # A trail along the closed road, but only on one half.
    places[OTHER_TRAIL][22, :50] = True
    track = np.ones((100, 100), dtype=np.bool_)
    types = combine(places, track)
    assert types[20, 20] == UNKNOWN
    assert types[20, 90] == LOGGING_ROAD
    assert types[60, 20] == MAIN_ROAD
    assert not combine(places, ~track).any()


def test_kind_loss_ignores_unknown_cells() -> None:
    kinds = torch.zeros(1, 4, 4, dtype=torch.uint8)
    logits = torch.zeros(1, TYPES, 4, 4)
    assert kind_loss_of(logits, kinds) == 0
    kinds[0, 0, 0] = LOGGING_ROAD
    logits[0, LOGGING_ROAD - 1, 0, 0] = 20
    assert kind_loss_of(logits, kinds) < 0.01


def test_earlier_models_load_without_kinds(tmp_path) -> None:  # noqa: ANN001
    saved = {name: w for name, w in UNet().state_dict().items() if not name.startswith("types")}
    torch.save(saved, tmp_path / "old.pt")
    model = load(tmp_path / "old.pt").to(pick_device())
    shares = predict_types(model, np.zeros((CHANNELS, 100, 80), dtype=np.float32))
    assert shares.shape == (TYPES, 100, 80)
    np.testing.assert_allclose(shares.sum(axis=0), 1, atol=1e-3)


def test_traced_kinds_replace_mapped_ones_only_where_given() -> None:
    labels = np.full((100, 100), TRACK, dtype=np.uint8)
    types = np.full((100, 100), OTHER_TRAIL, dtype=np.uint8)
    lines = [[[10.0, 0.0], [10.0, 50.0]], [[40.0, 0.0], [40.0, 50.0]]]
    part = Traced(
        split="train",
        square="a",
        row=20,
        column=30,
        size=50,
        lines=lines,
        unsure=[],
        kinds=["logging road", None],
    )
    type_traced(types, labels, part)
    assert types[30, 50] == LOGGING_ROAD
    assert types[60, 50] == OTHER_TRAIL
    assert types[30, 20] == OTHER_TRAIL


def test_each_track_gets_one_kind_between_junctions() -> None:
    lines = np.zeros((100, 100), dtype=np.bool_)
    lines[50] = True
    lines[50:, 50] = True
    shares = np.zeros((TYPES, 100, 100), dtype=np.float32)
    shares[0] = 1
    # Most of the left arm looks like the second kind, and none of the others do.
    shares[:, 48:53, :30] = np.array([0, 1, 0])[:, None, None]
    best = vote_by_track(shares, lines).argmax(axis=0)
    assert (best[50, :45] == 1).all()
    assert (best[50, 56:] == 0).all()
    assert (best[56:, 50] == 0).all()
