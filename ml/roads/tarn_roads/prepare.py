"""Turn squares into what training reads: ``python -m tarn_roads.prepare [model.pt]``.

The first round finds tracks near mapped lines with ``track_likeness``. Later rounds use a trained
model instead, which sees tracks that the simple filter misses. They also label the stream banks
and cliff edges that are easily mistaken for tracks, and say what kind each track is. They need
``tarn_roads.streams``, ``tarn_roads.overture``, and ``tarn_roads.forest`` first. Parts that were
traced by eye replace the labels there.
"""

import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import torch

from tarn_roads import forest, overture, squares, streams
from tarn_roads.align import (
    GROUND,
    LOOKALIKE,
    TRACK,
    UNSURE,
    find_streams,
    label_traced,
    make_labels,
)
from tarn_roads.model import predict
from tarn_roads.terrain import channel_likeness, find_cliffs, to_channels, track_likeness
from tarn_roads.train import load
from tarn_roads.types import NAMES, make_types, type_traced

LIKENESS_THRESHOLD = 0.4
MODEL_THRESHOLD = 0.5
CHANNEL_THRESHOLD = 0.5


def prepare(path: Path, checkpoint: str | None) -> str:
    square = squares.read(path)
    channels = to_channels(square.elevations_m)
    if checkpoint:
        torch.set_num_threads(4)
        channel = channel_likeness(square.elevations_m)
        found = find_streams(streams.read(square.name), channel, CHANNEL_THRESHOLD)
        likeness = predict(load(checkpoint), channels)
        cliffs = find_cliffs(square.elevations_m)
        strips = track_likeness(square.elevations_m, keep_sunken=True)
        labels = make_labels(
            [*square.lines, *forest.read(square.name)[0]],
            likeness,
            MODEL_THRESHOLD,
            streams=found,
            cliffs=cliffs,
            close_lines=overture.read(square.name),
            strips=strips,
        )
        traced = squares.read_traced(path.parent.name)
        parts = [part for part in traced if part["square"] == square.name]
        for part in parts:
            label_traced(labels, part)
        types = make_types(square, np.maximum(likeness, strips), MODEL_THRESHOLD, labels)
        for part in parts:
            type_traced(types, labels, part)
    else:
        labels = make_labels(square.lines, track_likeness(square.elevations_m), LIKENESS_THRESHOLD)
        types = np.zeros_like(labels)
    labels[np.isnan(square.elevations_m)] = UNSURE
    folder = squares.DATA / "prepared" / path.parent.name
    folder.mkdir(parents=True, exist_ok=True)
    # Plain arrays of small numbers, so that training can read parts of them from disk.
    np.save(folder / f"{path.stem}.channels.npy", channels.astype(np.float16))
    np.save(folder / f"{path.stem}.labels.npy", labels)
    np.save(folder / f"{path.stem}.types.npy", types)
    shares = [f"{(labels == kind).mean():.1%}" for kind in (GROUND, TRACK, UNSURE, LOOKALIKE)]
    kinds = [f"{(types == kind).sum() / 5:.0f} m {name}" for kind, name in enumerate(NAMES, 1)]
    return (
        f"{path.stem}: ground, track, unsure, look-alike = {', '.join(shares)};"
        f" about {', '.join(kinds)}"
    )


def main() -> None:
    checkpoint = sys.argv[1] if len(sys.argv) > 1 else None
    found = [path for split in ("train", "validate") for path in squares.paths(split)]
    with ProcessPoolExecutor(max_workers=3) as processes:
        for line in processes.map(prepare, found, [checkpoint] * len(found)):
            print(line, flush=True)


if __name__ == "__main__":
    main()
