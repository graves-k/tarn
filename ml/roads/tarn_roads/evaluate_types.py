"""Score the kinds of track on the validation squares: ``python -m tarn_roads.evaluate_types m.pt``.

Compares with the Forest Service, Overture, and USGS, for each 50 m stretch of track. This only asks
which kind a track is, not whether the model finds it. Each track gets one kind between junctions.
"""

import sys

import numpy as np
from scipy import ndimage

from tarn_roads.data import squares
from tarn_roads.evaluate import to_center_lines
from tarn_roads.labels.types import NAMES, vote_by_track
from tarn_roads.model import predict, predict_types
from tarn_roads.train import load

BLOCK = 50
FEWEST_CELLS = 60


def main() -> None:
    model = load(sys.argv[1])
    folder = squares.DATA / "prepared" / "validate"
    totals = np.zeros((2, len(NAMES), len(NAMES)), dtype=np.int64)
    for path in sorted(folder.glob("*.types.npy")):
        types = np.load(path)
        channels = np.load(folder / path.name.replace("types", "channels")).astype(np.float32)
        likely = predict(model, channels)
        kinds = vote_by_track(predict_types(model, channels), to_center_lines(likely, 0.5))
        rows, columns = np.indices(types.shape) // BLOCK
        blocks = rows * (types.shape[1] // BLOCK + 1) + columns
        for kind in range(len(NAMES)):
            cells = types == kind + 1
            numbers = np.unique(blocks[cells])
            if not len(numbers):
                continue
            count = ndimage.sum_labels(cells, blocks, numbers)
            votes = np.stack([ndimage.sum_labels(k * cells, blocks, numbers) for k in kinds])
            found = ndimage.sum_labels((likely >= 0.5) & cells, blocks, numbers) >= count / 2
            for only, wanted in enumerate((count >= FEWEST_CELLS, (count >= FEWEST_CELLS) & found)):
                guesses = votes[:, wanted].argmax(axis=0)
                totals[only, kind] += np.bincount(guesses, minlength=len(NAMES))
    for title, table in zip(("every stretch", "stretches the model finds"), totals, strict=True):
        print(f"{title}: rows are the real kind, columns the model's ({', '.join(NAMES)})")
        for name, row in zip(NAMES, table, strict=True):
            print(f"  {name:13} {row.tolist()}  {row[NAMES.index(name)] / max(row.sum(), 1):.0%}")
        shares = np.diag(table) / np.maximum(table.sum(axis=1), 1)
        print(f"  average {shares[table.sum(axis=1) > 0].mean():.0%}, by chance 33%")


if __name__ == "__main__":
    main()
