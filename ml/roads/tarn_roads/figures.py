"""Draw the pictures in ``docs/model.md``: ``python -m tarn_roads.figures before.pt after.pt``.

Only validation squares are shown. Choosing pictures from the test squares would mean looking at
them, and no private land belongs here.
"""

import sys
from pathlib import Path

import numpy as np
from numpy.typing import NDArray
from PIL import Image, ImageDraw
from scipy import ndimage

from tarn_roads import squares
from tarn_roads.align import near
from tarn_roads.evaluate import MARGIN, TOLERANCE_M, draw_all, to_center_lines
from tarn_roads.model import UNet, predict, predict_types
from tarn_roads.terrain import Floats, fill, find_cliffs, to_channels
from tarn_roads.train import load
from tarn_roads.types import vote_by_track

IMAGES = Path(__file__).parents[1] / "docs" / "images"
SCALE = 2
WHITE, BLACK = (255, 255, 255), (0, 0, 0)
FOUND, WRONG, MISSED, UNCLEAR = (0, 114, 178), (213, 94, 0), (240, 228, 66), (150, 150, 150)
KINDS = ((230, 159, 0), (204, 121, 167), (0, 158, 115))
"""Colors that stay distinct with color blindness."""
TRACED = {
    "works": [("lincoln-mt-2", 811, 481), ("plumas-ca-2", 633, 1628), ("bankhead-al-0", 991, 909)],
    "fails": [
        ("bankhead-al-1", 1403, 422),
        ("bankhead-al-1", 1490, 1628),
        ("lincoln-mt-1", 475, 545),
    ],
}
SIZE = 400
CLIFFS = ("bankhead-al-0", "bankhead-al-2")

type Picture = NDArray[np.uint8]


def shade(elevations_m: Floats) -> Picture:
    """Light the terrain from several sides, so that tracks show whichever way they run."""
    ground = ndimage.gaussian_filter(elevations_m, 0.7)
    dy, dx = np.gradient(ground)
    steepness = np.sqrt(1 + dx**2 + dy**2)
    light = np.zeros_like(ground)
    for degrees, weight in ((315, 0.4), (45, 0.2), (270, 0.2), (0, 0.2)):
        angle = np.radians(degrees)
        facing = (0.6 + 0.8 * (-dx * np.sin(angle) + dy * np.cos(angle))) / steepness
        light += weight * np.clip(facing, 0, 1)
    detail = np.clip((ground - ndimage.gaussian_filter(ground, 4)) / 0.5, -1, 1)
    grey = (np.clip(light * 1.15 + detail * 0.18, 0, 1) * 255).astype(np.uint8)
    return np.repeat(grey[..., None], 3, axis=2)


def enlarge(cells: NDArray[np.generic]) -> NDArray[np.generic]:
    return cells.repeat(SCALE, axis=0).repeat(SCALE, axis=1)


def paint(picture: Picture, lines: NDArray[np.bool_], color: tuple[int, int, int]) -> None:
    picture[enlarge(near(lines, 1))] = color


def read_window(name: str, row: int, column: int) -> tuple[Floats, tuple[slice, slice]]:
    """Return terrain with a margin, and where the window is in it."""
    square = squares.read(squares.DATA / "validate" / f"{name}.npz")
    top, left = max(0, row - MARGIN), max(0, column - MARGIN)
    ground = square.elevations_m[top : row + SIZE + MARGIN, left : column + SIZE + MARGIN]
    inner = (slice(row - top, row - top + SIZE), slice(column - left, column - left + SIZE))
    return fill(ground), inner


def draw_traced(model: UNet, name: str, row: int, column: int) -> list[Picture]:
    """Return the bare terrain, the finds against the traced tracks, and the kinds."""
    ground, inner = read_window(name, row, column)
    channels = to_channels(ground)
    likely = predict(model, channels)
    lines = to_center_lines(likely, 0.5)
    kinds = vote_by_track(predict_types(model, channels), lines).argmax(axis=0)[inner]
    found = lines[inner]
    part = next(
        p
        for p in squares.read_traced("validate")
        if (p["square"], p["row"], p["column"]) == (name, row, column)
    )
    traced, unsure = draw_all(part["lines"], SIZE), draw_all(part["unsure"], SIZE)
    plain = np.asarray(
        Image.fromarray(shade(ground)[inner]).resize((SIZE * SCALE,) * 2, Image.Resampling.BICUBIC)
    )
    judged, typed = plain.copy(), plain.copy()
    real = near(traced, TOLERANCE_M)
    paint(judged, traced & ~near(found, TOLERANCE_M), MISSED)
    paint(judged, found & ~real & near(unsure, TOLERANCE_M), UNCLEAR)
    paint(judged, found & ~real & ~near(unsure, TOLERANCE_M), WRONG)
    paint(judged, found & real, FOUND)
    for kind, color in enumerate(KINDS):
        paint(typed, found & (kinds == kind), color)
    return [plain, judged, typed]


def draw_cliffs(models: list[UNet], name: str) -> list[Picture]:
    """Return each model's finds around the cliffs of a square."""
    ground = fill(squares.read(squares.DATA / "validate" / f"{name}.npz").elevations_m)
    cliffs = np.argwhere(find_cliffs(ground))
    row, column = np.clip(cliffs[len(cliffs) // 2] - SIZE // 2, 0, np.array(ground.shape) - SIZE)
    ground, inner = read_window(name, int(row), int(column))
    plain = np.asarray(
        Image.fromarray(shade(ground)[inner]).resize((SIZE * SCALE,) * 2, Image.Resampling.BICUBIC)
    )
    pictures = [plain]
    for model in models:
        picture = plain.copy()
        found = to_center_lines(predict(model, to_channels(ground)), 0.5)[inner]
        paint(picture, found, WRONG)
        pictures.append(picture)
    return pictures


def save(
    name: str,
    rows: list[list[Picture]],
    titles: list[str],
    key: list[tuple[str, tuple[int, int, int]]],
) -> None:
    side, gap, head = SIZE * SCALE, 8, 34
    width = len(titles) * (side + gap) - gap
    sheet = Image.new("RGB", (width, head + len(rows) * (side + gap) + 30), WHITE)
    pen = ImageDraw.Draw(sheet)
    for column, title in enumerate(titles):
        pen.text((column * (side + gap) + 4, 6), title, BLACK, font_size=20)
    for row, pictures in enumerate(rows):
        for column, picture in enumerate(pictures):
            sheet.paste(
                Image.fromarray(picture), (column * (side + gap), head + row * (side + gap))
            )
    left, bottom = 4, sheet.height - 28
    for words, color in key:
        pen.line((left, bottom + 12, left + 34, bottom + 12), color, 5)
        pen.text((left + 42, bottom), words, BLACK, font_size=20)
        left += 42 + int(pen.textlength(words, font_size=20)) + 34
    IMAGES.mkdir(parents=True, exist_ok=True)
    sheet.resize((sheet.width * 2 // 3, sheet.height * 2 // 3), Image.Resampling.LANCZOS).save(
        IMAGES / f"{name}.jpg", quality=86
    )


def main() -> None:
    before, after = (load(path) for path in sys.argv[1:3])
    key = [("found", FOUND), ("missed", MISSED), ("not a track", WRONG), ("can't tell", UNCLEAR)]
    kinds = list(zip(("main road", "logging road", "trail"), KINDS, strict=True))
    for name, windows in TRACED.items():
        rows = [draw_traced(after, *window) for window in windows]
        save(name, rows, ["Terrain, 400 m across", "Finds", "Kinds"], key + kinds)
    rows = [draw_cliffs([before, after], name) for name in CLIFFS]
    titles = ["Terrain, 400 m across", "Earlier model", "Latest model"]
    save("cliffs", rows, titles, [("called a track", WRONG)])


if __name__ == "__main__":
    main()
