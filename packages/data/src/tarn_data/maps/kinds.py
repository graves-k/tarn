"""The kinds of roads and trails that every map is sorted into."""

from enum import StrEnum


class TrackKind(StrEnum):
    ROAD = "road"
    TRACK = "track"
    """Unpaved or closed, but wide enough to drive."""
    TRAIL = "trail"
    """Must be widened for a vehicle."""
    FOUND = "found"
    """Seen in lidar by a model, and on no map. Taken to be a trail, since it can't tell."""
