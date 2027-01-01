import torch
from tarn_roads.labels.align import GROUND, TRACK, UNSURE
from tarn_roads.utils.unbroken import gap_loss_of, thin


def make_track() -> torch.Tensor:
    labels = torch.full((1, 64, 64), GROUND)
    labels[:, 25:38] = UNSURE
    labels[:, 29:34] = TRACK
    return labels


def to_logits(found: torch.Tensor) -> torch.Tensor:
    return torch.where(found, 8.0, -8.0)


def test_thinning_leaves_the_middle_of_a_track() -> None:
    lines = thin((make_track() == TRACK).float())
    assert lines[0, 31, 10:54].min() > 0.9
    assert lines[0, :29].max() == 0
    assert lines[0, 10:54, 32].sum() < 2


def test_a_gap_costs_more_than_a_narrow_find() -> None:
    labels = make_track()
    whole = labels == TRACK
    narrow, gap = whole.clone(), whole.clone()
    narrow[:, [29, 33]] = False
    gap[:, :, 20:44] = False
    perfect, thinner, broken = (
        gap_loss_of(to_logits(found), labels) for found in (whole, narrow, gap)
    )
    assert perfect < 0.02
    assert thinner < 0.05
    assert broken > 0.15


def test_unsure_ground_costs_nothing_and_gradients_reach_a_gap() -> None:
    labels = make_track()
    wide = labels != GROUND
    assert gap_loss_of(to_logits(wide), labels) < 0.1

    found = labels == TRACK
    found[:, :, 20:44] = False
    logits = torch.where(found, 3.0, -3.0).requires_grad_()
    gap_loss_of(logits, labels).backward()
    assert logits.grad is not None
    assert logits.grad[0, 31, 32] < 0
