"""Turn squares into what training reads: ``python -m tarn_roads.prepare [model.pt]``.

The first round finds tracks near mapped lines with ``track_likeness``. Later rounds use a trained
model instead, which sees tracks that the simple filter misses. They also label the stream banks
and cliff edges that are easily mistaken for tracks, and say what kind each track is. They need
``tarn_roads.data.streams``, ``tarn_roads.data.overture``, and ``tarn_roads.data.forest`` first. In
squares with accurately surveyed trails (``tarn_roads.data.parks``), only those count as tracks.
Parts that were traced by eye replace the labels there.
"""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from itertools import repeat
from pathlib import Path

import numpy as np
import torch

from tarn_roads.data import forest, overture, parks, squares, streams
from tarn_roads.labels.align import (
    BANK_M,
    GROUND,
    LOOKALIKE,
    RIM_M,
    TRACK,
    UNSURE,
    find_streams,
    label_surveyed,
    label_traced,
    make_labels,
    near,
)
from tarn_roads.labels.choose import CLOSE_M, STREETS, Tile, choose
from tarn_roads.labels.types import NAMES, make_types, type_traced
from tarn_roads.model import predict
from tarn_roads.train import load
from tarn_roads.utils.terrain import channel_likeness, find_cliffs, to_channels, track_likeness

LIKENESS_THRESHOLD = 0.4
MODEL_THRESHOLD = 0.5
CHANNEL_THRESHOLD = 0.5
CAREFUL = {"strip_threshold": 0.2, "doubt_threshold": 0.15, "furthest_m": CLOSE_M}
"""With only maps to go by: ignore fainter strips, and lines that aren't on their track."""


def prepare(path: Path, checkpoint: str | None, good: bool) -> str:
    square = squares.read(path)
    channels = to_channels(square.elevations_m)
    tiles: list[Tile] = []
    if checkpoint:
        torch.set_num_threads(4)
        channel = channel_likeness(square.elevations_m)
        found = find_streams(streams.read(square.name), channel, CHANNEL_THRESHOLD)
        likeness = likely = predict(load(checkpoint), channels)
        cliffs = find_cliffs(square.elevations_m)
        strips = track_likeness(square.elevations_m, keep_sunken=True)
        closed = [] if good else forest.read(square.name)[0]
        labels = make_labels(
            [*square.lines, *closed],
            likeness,
            MODEL_THRESHOLD,
            streams=found,
            cliffs=cliffs,
            close_lines=overture.read(square.name),
            strips=strips,
            **(CAREFUL if good else {}),
        )
        if parks.path_for(square.name).exists():
            surveyed = squares.read_lines(parks.path_for(square.name))
            # Trails stay where they are mapped here, or they would slide onto the banks and edges.
            steep = near(found, BANK_M) | near(cliffs, RIM_M)
            label_surveyed(labels, surveyed, np.maximum(likeness, np.where(steep, 0, strips)))
        traced = [] if good else squares.read_traced(path.parent.name)
        parts = [part for part in traced if part["square"] == square.name]
        for part in parts:
            label_traced(labels, part)
        if good:
            types = np.zeros_like(labels)
            # Lines along a cliff look as if they follow a track.
            likeness = np.where(near(cliffs, RIM_M), 0, np.maximum(likeness, strips))
            lines, classes = overture.read_with_classes(square.name)
            streets = [line for line, kind in zip(lines, classes, strict=True) if kind in STREETS]
            tiles = choose([*square.lines, *lines], streets, likely, likeness.astype(np.float32))
        else:
            types = make_types(square, np.maximum(likeness, strips), MODEL_THRESHOLD, labels)
        for part in parts:
            type_traced(types, labels, part)
    else:
        labels = make_labels(square.lines, track_likeness(square.elevations_m), LIKENESS_THRESHOLD)
        types = np.zeros_like(labels)
    labels[np.isnan(square.elevations_m)] = UNSURE
    folder = squares.DATA / "prepared" / path.parent.name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{path.stem}.good.json").write_text(json.dumps(tiles))
    # Plain arrays of small numbers, so that training can read parts of them from disk.
    np.save(folder / f"{path.stem}.channels.npy", channels.astype(np.float16))
    np.save(folder / f"{path.stem}.labels.npy", labels)
    np.save(folder / f"{path.stem}.types.npy", types)
    shares = [f"{(labels == kind).mean():.1%}" for kind in (GROUND, TRACK, UNSURE, LOOKALIKE)]
    kinds = [f"{(types == kind).sum() / 5:.0f} m {name}" for kind, name in enumerate(NAMES, 1)]
    return (
        f"{path.stem}: ground, track, unsure, look-alike = {', '.join(shares)};"
        f" about {', '.join(kinds)}; {len(tiles)} good tiles"
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("checkpoint", nargs="?")
    parser.add_argument("--good", action="store_true", help="Only use maps, and choose good tiles")
    options = parser.parse_args()
    found = [path for split in ("train", "validate") for path in squares.paths(split)]
    with ProcessPoolExecutor(max_workers=2) as processes:
        for line in processes.map(prepare, found, repeat(options.checkpoint), repeat(options.good)):
            print(line, flush=True)


if __name__ == "__main__":
    main()
