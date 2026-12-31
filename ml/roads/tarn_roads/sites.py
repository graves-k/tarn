"""Where the training terrain comes from.

Whole regions are held back, not random squares, so scores show how the model does somewhere new.
"""

from typing import Literal

type Split = Literal["train", "validate", "test"]

REGIONS: dict[str, tuple[Split, float, float]] = {
    # Name: split, longitude, latitude. Each is the center of a 0.12 degree box to pick from.
    "pisgah-nc": ("train", -82.75, 35.30),
    "nantahala-nc": ("train", -83.55, 35.15),
    "chattahoochee-ga": ("train", -84.10, 34.75),
    "jefferson-va": ("train", -80.45, 37.35),
    "monongahela-wv": ("train", -79.85, 38.75),
    "daniel-boone-ky": ("train", -83.60, 37.80),
    "shawnee-il": ("train", -88.40, 37.55),
    "hoosier-in": ("train", -86.45, 38.55),
    "ouachita-ar": ("train", -94.10, 34.60),
    "ozark-ar": ("train", -93.40, 35.75),
    "mark-twain-mo": ("train", -91.20, 37.50),
    "allegheny-pa": ("train", -79.00, 41.70),
    "green-mountain-vt": ("train", -72.95, 43.05),
    "white-mountain-nh": ("train", -71.40, 44.00),
    "chequamegon-wi": ("train", -90.90, 46.20),
    "superior-mn": ("train", -90.60, 47.80),
    "black-hills-sd": ("train", -103.70, 44.00),
    "arapaho-co": ("train", -105.50, 39.95),
    "pike-co": ("train", -105.10, 39.10),
    "san-juan-co": ("train", -107.80, 37.40),
    "bitterroot-mt": ("train", -114.20, 46.40),
    "boise-id": ("train", -115.90, 43.90),
    "wasatch-ut": ("train", -111.60, 40.60),
    "coconino-az": ("train", -111.70, 35.25),
    "santa-fe-nm": ("train", -105.75, 35.75),
    "tahoe-ca": ("train", -120.60, 39.50),
    "mendocino-ca": ("train", -122.85, 39.35),
    "deschutes-or": ("train", -121.55, 44.00),
    "wenatchee-wa": ("train", -120.80, 47.55),
    "olympic-wa": ("train", -123.10, 47.75),
    "bankhead-al": ("validate", -87.35, 34.32),
    "gw-va": ("validate", -79.10, 38.35),
    "lincoln-mt": ("validate", -115.40, 48.35),
    "plumas-ca": ("validate", -120.90, 40.00),
    "talladega-al": ("test", -85.75, 33.45),
    "cherokee-tn": ("test", -84.45, 35.30),
    "wayne-oh": ("test", -82.60, 39.45),
    "white-river-co": ("test", -106.85, 39.35),
    "umpqua-or": ("test", -122.55, 43.35),
    "payette-id": ("test", -116.10, 44.95),
}
