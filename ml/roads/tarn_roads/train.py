"""Train the U-Net: ``python -m tarn_roads.train out.pt --minutes 60 [--start earlier.pt]``.

Add ``--no-kinds`` to only learn where tracks are. The kinds such a model gives mean nothing.

Uses an NVIDIA GPU if there is one, and otherwise the CPU.
"""

import argparse
import time
from collections import deque
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import torch
from torch import Tensor
from torch.nn import functional

from tarn_roads import squares
from tarn_roads.align import LOOKALIKE, TRACK, UNSURE
from tarn_roads.model import TYPES, UNet, pick_device

PATCH = 256
BATCH = {"cuda": 48, "cpu": 12}
LOADERS = 6
"""Threads that read patches, so that a GPU doesn't wait for them."""
TRACK_SHARE, LOOKALIKE_SHARE, TRACED_SHARE, KIND_SHARE = 0.2, 0.15, 0.3, 0.25
"""How many patches are centered near a track, near a look-alike, in a part traced by eye, and near
a track whose kind is known. Those take turns, because some kinds are rare."""
TRACK_SHARE_ALONE, TRACED_SHARE_ALONE = 0.3, 0.45
"""The same without kinds: their patches go to other tracks and to traced parts."""
KIND_WEIGHT = 0.5
STEPS_PER_CHECK = 200
LEARNING_RATE = 2e-3


type Batch = tuple[Tensor, Tensor, Tensor]
"""Terrain, labels, and kinds of track."""


class Patches:
    """Random parts of squares, most of them near a track, a look-alike, or a trace.

    Most ground has neither.
    """

    def __init__(self, split: str, seed: int, with_kinds: bool = True) -> None:
        self.track_share = TRACK_SHARE if with_kinds else TRACK_SHARE_ALONE
        self.traced_share = TRACED_SHARE if with_kinds else TRACED_SHARE_ALONE
        folder = squares.DATA / "prepared" / split
        self.channels = [np.load(p, mmap_mode="r") for p in sorted(folder.glob("*.channels.npy"))]
        self.labels = [np.load(p, mmap_mode="r") for p in sorted(folder.glob("*.labels.npy"))]
        self.tracks, self.lookalikes = (
            [np.argwhere(labels[::4, ::4] == kind) * 4 for labels in self.labels]
            for kind in (TRACK, LOOKALIKE)
        )
        self.types = [np.load(p, mmap_mode="r") for p in sorted(folder.glob("*.types.npy"))]
        # For each kind, where it is in each square that has it.
        self.kinds = [
            [(index, cells) for index, cells in enumerate(found) if len(cells)]
            for found in (
                [np.argwhere(types[::2, ::2] == kind) * 2 for types in self.types]
                for kind in range(1, TYPES + 1)
            )
        ]
        self.kinds = [found for found in self.kinds if found and with_kinds]
        names = [p.name.removesuffix(".labels.npy") for p in sorted(folder.glob("*.labels.npy"))]
        self.traced = [
            (names.index(part["square"]), part["row"], part["column"], part["size"])
            for part in squares.read_traced(split)
            if part["square"] in names
        ]
        self.seed = seed

    def batch(self, number: int, size: int, turn: bool) -> Batch:
        """Return the batch with this number, which is always the same."""
        random = np.random.default_rng((self.seed, number))
        inputs, targets, kinds = [], [], []
        for _ in range(size):
            index = int(random.integers(len(self.labels)))
            choice = random.random()
            traced = None
            if self.traced and choice >= 1 - self.traced_share:
                index, *traced = self.traced[random.integers(len(self.traced))]
            centers = self.tracks[index] if choice < self.track_share else self.lookalikes[index]
            is_centered = choice < self.track_share + LOOKALIKE_SHARE
            if self.kinds and 0 <= choice - self.track_share - LOOKALIKE_SHARE < KIND_SHARE:
                found = self.kinds[random.integers(len(self.kinds))]
                index, centers = found[random.integers(len(found))]
                is_centered = True
            labels = self.labels[index]
            limit = np.array(labels.shape) - PATCH
            if traced:
                row, column, size_m = traced
                corner = np.array([row, column]) + random.integers(0, size_m - PATCH + 1, 2)
            elif len(centers) and is_centered:
                near = centers[random.integers(len(centers))]
                corner = near - random.integers(PATCH // 4, PATCH * 3 // 4, 2)
            else:
                corner = random.integers(0, limit + 1)
            top, left = np.clip(corner, 0, limit)
            window = (slice(top, top + PATCH), slice(left, left + PATCH))
            x, y = np.array(self.channels[index][:, *window]), np.array(labels[window])
            kind = np.array(self.types[index][window])
            if turn:
                # Terrain has no right way up.
                turns = int(random.integers(4))
                x, y = np.rot90(x, turns, (1, 2)), np.rot90(y, turns)
                kind = np.rot90(kind, turns)
                if random.random() < 0.5:
                    x, y, kind = x[:, :, ::-1], y[:, ::-1], kind[:, ::-1]
            inputs.append(x.astype(np.float32))
            targets.append(y.copy())
            kinds.append(kind.copy())
        x, y, kind = (torch.from_numpy(np.stack(arrays)) for arrays in (inputs, targets, kinds))
        return x, y, kind

    def batches(self, size: int) -> Iterator[Batch]:
        """Return turned batches without end, reading a few ahead."""
        with ThreadPoolExecutor(LOADERS) as threads:
            waiting = deque(
                threads.submit(self.batch, number, size, True) for number in range(LOADERS)
            )
            number = LOADERS
            while True:
                yield waiting.popleft().result()
                waiting.append(threads.submit(self.batch, number, size, True))
                number += 1


def loss_of(logits: Tensor, labels: Tensor) -> Tensor:
    counts = labels != UNSURE
    logits, truth = logits[counts], (labels[counts] == TRACK).float()
    by_cell = functional.binary_cross_entropy_with_logits(
        logits, truth, pos_weight=torch.tensor(3.0, device=logits.device)
    )
    # Overlap, so that the few cells of track matter as much as all the ground.
    likely = torch.sigmoid(logits)
    overlap = (2 * (likely * truth).sum() + 1) / (likely.sum() + truth.sum() + 1)
    return by_cell + 1 - overlap


def kind_loss_of(logits: Tensor, kinds: Tensor) -> Tensor:
    """Compare the kinds where they are known. Every kind counts the same, however rare it is."""
    known = kinds > 0
    if not known.any():
        return logits.sum() * 0
    truth = kinds[known].long() - 1
    counts = torch.bincount(truth, minlength=TYPES).float()
    weights = torch.where(counts > 0, 1 / counts.clamp(min=1), 0)
    by_cell = functional.cross_entropy(logits.movedim(1, -1)[known], truth, reduction="none")
    return (by_cell * weights[truth]).sum() / (counts > 0).sum()


def load(path: str | Path) -> UNet:
    """Load a model onto the best device here, wherever it was trained."""
    model = UNet()
    saved = torch.load(path, map_location="cpu", weights_only=True)
    # The first rounds couldn't tell the kinds apart. Theirs stay random until trained.
    model.load_state_dict({**model.state_dict(), **saved})
    return model.to(pick_device()).eval()


@torch.inference_mode()
def check(model: UNet, batches: list[Batch]) -> tuple[float, float, float, float]:
    """Return precision, recall, and F1 and how often each kind is right on average, for cells."""
    model.eval()
    device = next(model.parameters()).device
    hits = claimed = real = 0
    right, known = torch.zeros(TYPES), torch.zeros(TYPES)
    for batch in batches:
        inputs, labels, kinds = (tensor.to(device) for tensor in batch)
        logits, kind_logits = model.with_types(inputs)
        guessed = kind_logits.argmax(dim=1) + 1
        for kind in range(TYPES):
            is_kind = kinds == kind + 1
            known[kind] += int(is_kind.sum())
            right[kind] += int((is_kind & (guessed == kind + 1)).sum())
        found = (logits > 0) & (labels != UNSURE)
        hits += int((found & (labels == TRACK)).sum())
        claimed += int(found.sum())
        real += int((labels == TRACK).sum())
    precision, recall = hits / max(claimed, 1), hits / max(real, 1)
    kinds_right = float((right / known.clamp(min=1))[known > 0].mean()) if known.any() else 0.0
    return precision, recall, 2 * hits / max(claimed + real, 1), kinds_right


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("--minutes", type=float, default=60)
    parser.add_argument("--start", type=Path)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--no-kinds", action="store_true")
    options = parser.parse_args()

    with_kinds = not options.no_kinds
    torch.manual_seed(options.seed)
    device = pick_device()
    size = BATCH[device.type]
    model = load(options.start) if options.start else UNet()
    model = model.to(device, memory_format=torch.channels_last)
    print(
        f"{sum(weights.numel() for weights in model.parameters()):,} weights, on {device}",
        flush=True,
    )
    training = Patches("train", options.seed, with_kinds).batches(size)
    # The same patches for every run, so that runs on the same labels can be compared.
    validation = Patches("validate", seed=1)
    checks = [validation.batch(number, 12, turn=False) for number in range(25)]
    optimizer = torch.optim.AdamW(model.parameters(), lr=LEARNING_RATE, weight_decay=1e-2)

    started, step, best = time.monotonic(), 0, 0.0
    while (done := (time.monotonic() - started) / 60 / options.minutes) < 1:
        # Warm up, then slow down to nothing by the end.
        rate = LEARNING_RATE * min(1, (step + 1) / 200) * (1 + np.cos(np.pi * done)) / 2
        for group in optimizer.param_groups:
            group["lr"] = rate
        model.train()
        inputs, labels, kinds = next(training)
        inputs = inputs.to(device, memory_format=torch.channels_last)
        # Half precision is much faster on a GPU. The loss needs full precision.
        with torch.autocast(device.type, torch.bfloat16, enabled=device.type == "cuda"):
            logits, kind_logits = model.with_types(inputs)
        loss = loss_of(logits.float(), labels.to(device))
        if with_kinds:
            loss = loss + KIND_WEIGHT * kind_loss_of(kind_logits.float(), kinds.to(device))
        optimizer.zero_grad()
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        optimizer.step()
        step += 1
        if step % STEPS_PER_CHECK == 0:
            precision, recall, f1, kinds_right = check(model, checks)
            minutes = (time.monotonic() - started) / 60
            print(
                f"{minutes:5.1f} min, step {step}: loss {loss.item():.3f},"
                f" precision {precision:.3f}, recall {recall:.3f}, F1 {f1:.3f},"
                f" kinds {kinds_right:.3f}",
                flush=True,
            )
            score = f1 + kinds_right if with_kinds else f1
            if score > best:
                best = score
                torch.save(model.state_dict(), options.out)
    print(f"best {'F1 + kinds' if with_kinds else 'F1'} {best:.3f}")


if __name__ == "__main__":
    main()
