"""The U-Net: it narrows the picture to see context, then widens it again to place the tracks."""

import sys
from collections.abc import Callable
from itertools import pairwise

import numpy as np
import torch
from numpy.typing import NDArray
from torch import Tensor, nn

from tarn_roads.utils.terrain import CHANNELS

WIDTHS = (16, 32, 64, 128, 192)
"""Channels at each level. Each level halves the resolution, so the last sees 16 m cells."""
TYPES = 3
"""Main road, logging road, and trail, in the order of ``labels/types.py``."""
FACTOR = 2 ** (len(WIDTHS) - 1)
TILE = 512
OVERLAP = 64
"""Tile edges lack context, so tiles overlap and only their middles count."""


def pick_device() -> torch.device:
    """Use an NVIDIA GPU if one works, and otherwise the CPU."""
    if torch.cuda.is_available():
        try:
            # A GPU can be there and still be too old for this version of PyTorch.
            nn.Conv2d(1, 1, 3, device="cuda")(torch.zeros(1, 1, 8, 8, device="cuda")).sum().item()
        except RuntimeError as error:
            print(f"Can't use the GPU, so using the CPU: {error}", file=sys.stderr)
        else:
            return torch.device("cuda")
    return torch.device("cpu")


def block(before: int, after: int) -> nn.Sequential:
    return nn.Sequential(
        nn.Conv2d(before, after, 3, padding=1, bias=False),
        nn.BatchNorm2d(after),
        nn.ReLU(inplace=True),
        nn.Conv2d(after, after, 3, padding=1, bias=False),
        nn.BatchNorm2d(after),
        nn.ReLU(inplace=True),
    )


class UNet(nn.Module):
    def __init__(self) -> None:
        super().__init__()
        self.down = nn.ModuleList(
            block(before, after)
            for before, after in zip((CHANNELS, *WIDTHS[:-1]), WIDTHS, strict=True)
        )
        self.up = nn.ModuleList(
            nn.ConvTranspose2d(deep, wide, 2, stride=2) for wide, deep in pairwise(WIDTHS)
        )
        self.join = nn.ModuleList(block(wide * 2, wide) for wide in WIDTHS[:-1])
        self.pool = nn.MaxPool2d(2)
        self.last = nn.Conv2d(WIDTHS[0], 1, 1)
        self.types = nn.Conv2d(WIDTHS[0], TYPES, 1)

    def forward(self, x: Tensor) -> Tensor:
        """Take (batch, channels, rows, columns) and return a logit for each cell."""
        return self.last(self.describe(x))[:, 0]

    def with_types(self, x: Tensor) -> tuple[Tensor, Tensor]:
        """Return the same logits, and (batch, types, rows, columns) logits for the kind."""
        described = self.describe(x)
        return self.last(described)[:, 0], self.types(described)

    def describe(self, x: Tensor) -> Tensor:
        skips = []
        for level, down in enumerate(self.down):
            x = down(x if level == 0 else self.pool(x))
            skips.append(x)
        skips.pop()
        for level in reversed(range(len(self.up))):
            x = self.join[level](torch.cat((self.up[level](x), skips[level]), dim=1))
        return x


def predict(model: UNet, channels: NDArray[np.float32]) -> NDArray[np.float32]:
    """Return how likely each cell is to be a track, from 0 to 1, for terrain of any size.

    Runs wherever the model is.
    """
    return run(model, channels, lambda tile: torch.sigmoid(model(tile))[:, None])[0]


def predict_types(model: UNet, channels: NDArray[np.float32]) -> NDArray[np.float32]:
    """Return how likely each kind is for each cell, if there is a track there."""
    return run(model, channels, lambda tile: torch.softmax(model.with_types(tile)[1], dim=1))


@torch.inference_mode()
def run(
    model: UNet, channels: NDArray[np.float32], infer: Callable[[Tensor], Tensor]
) -> NDArray[np.float32]:
    """Cut terrain into tiles, and return (outputs, rows, columns)."""
    model.eval()
    device = next(model.parameters()).device
    _, height, width = channels.shape
    step = TILE - 2 * OVERLAP
    below, right = -height % step, -width % step
    padding = ((0, 0), (OVERLAP, OVERLAP + below), (OVERLAP, OVERLAP + right))
    padded = np.pad(channels, padding, mode="edge")
    rows = []
    for row in range(0, height, step):
        parts = []
        for column in range(0, width, step):
            tile = torch.from_numpy(padded[:, row : row + TILE, column : column + TILE].copy())
            output = infer(tile[None].to(device))[0, :, OVERLAP:-OVERLAP, OVERLAP:-OVERLAP]
            parts.append(output.cpu().numpy())
        rows.append(np.concatenate(parts, axis=2))
    return np.concatenate(rows, axis=1)[:, :height, :width]
