import numpy as np
from tarn_terrain.render import UNRATED, hillshade, render, render_ratings


def test_render() -> None:
    elevations = np.array([[0, 0, 0], [0, 0, 0], [0, 0, np.nan]], dtype=np.float32)
    image = render(elevations, 10)
    assert image[0, 0].tolist() == [0x3A, 0x24, 0x16, 255]
    assert image[2, 2].tolist() == [0, 0, 0, 0]


def test_hillshade_lights_slopes_that_face_northwest() -> None:
    rows, columns = np.mgrid[0:5, 0:5].astype(np.float32)
    faces_northwest = hillshade(rows + columns, 10)[2, 2]
    faces_southeast = hillshade(-rows - columns, 10)[2, 2]
    assert faces_southeast < 1 < faces_northwest


def test_render_ratings() -> None:
    ratings = np.array([[0, 1, UNRATED, np.nan]], dtype=np.float32)
    image = render_ratings(ratings)
    assert image[0, 0].tolist() == [0x22, 0x64, 0x3D, 255]
    assert image[0, 1].tolist() == [0xDC, 0xF6, 0xE0, 255]
    assert image[0, 2].tolist() == [0x5A, 0x5F, 0x63, 255]
    assert image[0, 3, 3] == 0
