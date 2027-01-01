"""Test whether 0.5 m terrain helps: ``python -m tarn_roads.experiments.half start.pt``.

Trains the same model on the traced parts three ways, several times each:

- ``one``: 1 m terrain.
- ``smooth``: the same with the extra layers for 0.5 m cells, but fed 1 m terrain cut into halves.
- ``half``: those layers fed real 0.5 m terrain.

So ``half`` against ``smooth`` shows what the detail is worth, whatever the extra layers do. All the
terrain comes from the same points, which ``points`` reads. Every version trains for the same number
of steps, and its last weights count, so no luck comes from picking the best.
"""

import argparse
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import torch
from numpy.typing import NDArray
from scipy import ndimage
from torch import Tensor, nn

from tarn_roads.data import squares
from tarn_roads.evaluate import describe, draw_all, score, to_center_lines
from tarn_roads.labels.align import UNSURE, Traced
from tarn_roads.model import WIDTHS, UNet, block, pick_device
from tarn_roads.train import load, loss_of
from tarn_roads.utils.terrain import CHANNELS, Floats, double, fill, halve, to_channels

VERSIONS = ("one", "smooth", "half")
FOLDER = squares.DATA / "half"
PATCH_M = 256
BATCH = 16
LEARNING_RATE = 5e-4
"""Lower than usual, because these are few places to learn from."""
WARM_UP = 100


@dataclass(frozen=True, slots=True)
class Place:
    """A traced part with some ground around it. Its terrain stays on the GPU, to save memory."""

    part: Traced
    margin_m: int
    coarse: Tensor
    """What the model sees at 1 m."""
    fine: dict[str, Tensor]
    """What the extra layers see at 0.5 m, in the versions that have them."""
    labels: Tensor


class FineUNet(nn.Module):
    """The U-Net, with extra layers that look at 0.5 m cells and add what they see at 1 m.

    They add nothing at first, so every version starts out as the same model. The U-Net still sees
    the same ground around each cell, which it wouldn't if its own cells were smaller.
    """

    def __init__(self, unet: UNet) -> None:
        super().__init__()
        self.unet = unet
        self.look = block(CHANNELS, WIDTHS[0])
        self.shrink = nn.Conv2d(WIDTHS[0], WIDTHS[0], 2, stride=2)
        self.add = nn.Conv2d(WIDTHS[0], WIDTHS[0], 1)
        nn.init.zeros_(self.add.weight)
        nn.init.zeros_(self.add.bias)

    def forward(self, coarse: Tensor, fine: Tensor | None) -> Tensor:
        unet = self.unet
        x = unet.down[0](coarse)
        if fine is not None:
            x = x + self.add(torch.relu(self.shrink(self.look(fine))))
        skips = [x]
        for down in unet.down[1:]:
            x = down(unet.pool(x))
            skips.append(x)
        skips.pop()
        for level in reversed(range(len(unet.up))):
            x = unet.join[level](torch.cat((unet.up[level](x), skips[level]), dim=1))
        return unet.last(x)[:, 0]


def to_fine_channels(elevations_m: Floats) -> Floats:
    """Describe the ground around each 0.5 m cell, at the scale of a footpath."""
    rows, columns = np.gradient(ndimage.gaussian_filter(elevations_m, 0.7), 0.5)
    channels = [np.hypot(rows, columns) - 0.3]
    for blur_m, scale_m in ((1, 0.06), (3, 0.15), (10, 0.7)):
        around = ndimage.gaussian_filter(elevations_m, blur_m / 0.5)
        channels.append((elevations_m - around) / scale_m)
    return np.clip(np.stack(channels), -4, 4).astype(np.float32)


def read_places(split: str, device: torch.device) -> list[Place]:
    def send(cells: Floats) -> Tensor:
        return torch.from_numpy(cells.astype(np.float16)).to(device)

    places = []
    for part in squares.read_traced(split):
        path = FOLDER / f"{part['square']}-{part['row']}-{part['column']}.npz"
        if not path.exists():
            continue
        with np.load(path) as saved:
            detailed, margin = fill(saved["elevations_m"]), int(saved["margin_m"])
        plain = halve(detailed)
        whole = np.load(squares.DATA / "prepared" / split / f"{part['square']}.labels.npy")
        padded = np.pad(whole, margin, constant_values=UNSURE)
        size = part["size"] + 2 * margin
        window = (slice(part["row"], part["row"] + size), slice(part["column"], None))
        places.append(
            Place(
                part,
                margin,
                send(to_channels(plain)),
                {
                    "smooth": send(to_fine_channels(double(plain))),
                    "half": send(to_fine_channels(detailed)),
                },
                torch.from_numpy(padded[window][:, :size].copy()).to(device),
            )
        )
    return places


def pick(places: list[Place], version: str, random: np.random.Generator) -> list[Tensor | None]:
    """Return a batch of 1 m terrain, 0.5 m terrain, and labels, randomly turned and mirrored."""
    coarse, fine, labels = [], [], []
    for _ in range(BATCH):
        place = places[random.integers(len(places))]
        # Mostly inside the traced part, which every patch overlaps by at least half.
        low, high = place.margin_m - PATCH_M // 4, place.margin_m + place.part["size"]
        row, column = random.integers(low, high - PATCH_M * 3 // 4, 2)
        turns, mirror = int(random.integers(4)), random.random() < 0.5

        def cut(
            cells: Tensor,
            scale: int,
            at: tuple[int, int] = (int(row), int(column)),
            turns: int = turns,
            mirror: bool = mirror,
        ) -> Tensor:
            (top, left), side = (place * scale for place in at), PATCH_M * scale
            patch = torch.rot90(cells[..., top : top + side, left : left + side], turns, (-2, -1))
            return patch.flip(-1) if mirror else patch

        coarse.append(cut(place.coarse, 1))
        labels.append(cut(place.labels, 1))
        if version != "one":
            fine.append(cut(place.fine[version], 2))
    return [torch.stack(arrays) if arrays else None for arrays in (coarse, fine, labels)]


def train(model: FineUNet, places: list[Place], version: str, steps: int, seed: int) -> None:
    device = next(model.parameters()).device
    # The same patches in the same order for every version.
    random = np.random.default_rng(seed)
    optimizer = torch.optim.AdamW(model.parameters(), lr=LEARNING_RATE, weight_decay=1e-2)
    model.train()
    for step in range(steps):
        rate = LEARNING_RATE * min(1, (step + 1) / WARM_UP) * (1 + np.cos(np.pi * step / steps)) / 2
        for group in optimizer.param_groups:
            group["lr"] = rate
        coarse, fine, labels = pick(places, version, random)
        assert coarse is not None and labels is not None
        with torch.autocast(device.type, torch.bfloat16, enabled=device.type == "cuda"):
            logits = model(coarse.float(), None if fine is None else fine.float())
        loss = loss_of(logits.float(), labels)
        optimizer.zero_grad()
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        optimizer.step()


@torch.inference_mode()
def test(model: FineUNet, places: list[Place], version: str) -> NDArray[np.int64]:
    """Return the counts of ``evaluate.score`` for each place."""
    model.eval()
    counts = []
    for place in places:
        size, margin = place.part["size"], place.margin_m
        coarse = place.coarse[None].float()
        fine = None if version == "one" else place.fine[version][None].float()
        likely = torch.sigmoid(model(coarse, fine))[0].cpu().numpy()
        found = to_center_lines(likely, 0.5)[margin : margin + size, margin : margin + size]
        lines = (draw_all(place.part[kind], size) for kind in ("lines", "unsure"))
        counts.append(score(found, *lines))
    return np.array(counts)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("start", type=Path)
    parser.add_argument("--steps", type=int, default=2500)
    parser.add_argument("--seeds", type=int, default=3)
    options = parser.parse_args()
    device = pick_device()
    training, checking = (read_places(split, device) for split in ("train", "validate"))
    print(f"{len(training)} places to train on, {len(checking)} to check", flush=True)
    results: dict[str, list[list[list[int]]]] = {}
    before = test(FineUNet(load(options.start)).to(device), checking, "one")
    results["before"] = [before.tolist()]
    print(f"before        : {describe(before.sum(axis=0))}", flush=True)
    for seed in range(options.seeds):
        for version in VERSIONS:
            torch.manual_seed(seed)
            model = FineUNet(load(options.start)).to(device)
            train(model, training, version, options.steps, seed)
            counts = test(model, checking, version)
            results.setdefault(version, []).append(counts.tolist())
            torch.save(model.state_dict(), squares.DATA / "models" / f"half-{version}-{seed}.pt")
            print(f"{version:6}, seed {seed}: {describe(counts.sum(axis=0))}", flush=True)
            names = [place.part["square"] for place in checking]
            saved = {"places": names, "counts": results}
            (squares.DATA / "half.json").write_text(json.dumps(saved))
    print()
    for version, runs in results.items():
        print(f"{version:6} over all runs: {describe(np.array(runs).sum(axis=(0, 1)))}")


if __name__ == "__main__":
    main()
