import numpy as np
from tarn_roads.labels.align import GROUND, TRACK, UNSURE, label_surveyed


def test_surveyed_trail_is_a_track_even_where_it_does_not_show() -> None:
    likeness = np.zeros((200, 400), np.float32)
    likeness[102:105, :200] = 0.4  # Faint, 3 m from the line, and gone halfway.
    labels = np.full(likeness.shape, GROUND, np.uint8)
    labels[20] = TRACK  # From another map.
    label_surveyed(labels, [np.array([[100.0, 10.0], [100.0, 390.0]])], likeness)
    assert labels[103, 100] == TRACK
    assert labels[98, 100] == UNSURE
    assert labels[100, 350] == TRACK
    assert labels[20, 100] == UNSURE
    assert labels[160, 100] == GROUND
