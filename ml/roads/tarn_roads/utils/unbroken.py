"""A loss that rewards unbroken lines, called clDice (Shit et al., CVPR 2021).

Judged cell by cell, a gap in a track costs almost nothing. This thins the tracks to center lines
first, so that every meter of a line matters as much as its whole width there.
"""

import torch
from torch import Tensor
from torch.nn import functional

from tarn_roads.labels.align import TRACK, UNSURE

THINNINGS = 6
"""Cells taken off each side. Labels reach 2.5 m from the center line, and finds a little more."""


def erode(x: Tensor) -> Tensor:
    across = -functional.max_pool2d(-x, (3, 1), 1, (1, 0))
    along = -functional.max_pool2d(-x, (1, 3), 1, (0, 1))
    return torch.minimum(across, along)


def reopen(x: Tensor) -> Tensor:
    return functional.max_pool2d(erode(x), 3, 1, 1)


def thin(x: Tensor) -> Tensor:
    """Thin (batch, rows, columns) of values from 0 to 1 to center lines, keeping gradients."""
    x = x[:, None]
    lines = functional.relu(x - reopen(x))
    for _ in range(THINNINGS):
        x = erode(x)
        ridge = functional.relu(x - reopen(x))
        lines = lines + functional.relu(ridge - lines * ridge)
    return lines[:, 0]


def gap_loss_of(logits: Tensor, labels: Tensor) -> Tensor:
    """Return 0 if the center lines of tracks and finds lie inside each other, or up to 1."""
    counts = (labels != UNSURE).float()
    truth = (labels == TRACK).float()
    likely = torch.sigmoid(logits)
    found_lines, true_lines = thin(likely) * counts, thin(truth)
    real = ((found_lines * truth).sum() + 1) / (found_lines.sum() + 1)
    found = ((true_lines * likely).sum() + 1) / (true_lines.sum() + 1)
    return 1 - 2 * real * found / (real + found)
