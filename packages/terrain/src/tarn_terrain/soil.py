"""Rate how well the soil suits a pond, from a soil survey's map units."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field

import numpy as np

from tarn_terrain.drainage import FloatArray, IntArray

MIN_RATED_SHARE = 0.5
"""A place with less of its soil rated than this has no rating."""
MIN_LIMIT = 0.25
"""Problems milder than this aren't worth a mention."""


@dataclass(frozen=True, slots=True)
class Rating:
    suitability: float
    """From 0 for poor to 1 for good."""
    limits: Mapping[str, float] = field(default_factory=dict[str, float])
    """What is wrong with the soil, in the survey's words, each from 0 to 1 for severe."""


@dataclass(frozen=True, slots=True)
class SoilUnit:
    """A kind of soil on the survey's map. Ratings are None for water, cities, and the like."""

    name: str
    holding: Rating | None
    """How well the ground would hold a pond's water."""
    dam: Rating | None
    """How good a dam the soil would make."""


@dataclass(frozen=True, slots=True)
class SoilReport:
    """The soil of one pond."""

    names: list[str]
    """The map units under the pond, largest share first."""
    holding: Rating | None
    dam: Rating | None
    """None if the pond has no dam, too."""


class SoilMap:
    def __init__(self, unit_at: IntArray, units: Sequence[SoilUnit]) -> None:
        """``unit_at`` gives each cell's index in ``units``, or -1 where it isn't known."""
        self.unit_at = unit_at.ravel()
        self.units = units
        # The extra value at the end is what an index of -1 gets.
        self.holding = suitabilities([unit.holding for unit in units])
        self.dam = suitabilities([unit.dam for unit in units])

    def rate_holding(self, cells: IntArray) -> float | None:
        return average(self.holding[self.unit_at[cells]])

    def rate_dam(self, cells: IntArray) -> float | None:
        return average(self.dam[self.unit_at[cells]])

    def report(self, pond: IntArray, dam: IntArray) -> SoilReport:
        found = self.unit_at[pond]
        counts = np.bincount(found[found >= 0], minlength=len(self.units))
        order = [int(index) for index in np.argsort(-counts, kind="stable") if counts[index]]
        return SoilReport(
            names=[self.units[index].name for index in order],
            holding=self.summarize(pond, self.rate_holding(pond), lambda unit: unit.holding),
            dam=self.summarize(dam, self.rate_dam(dam), lambda unit: unit.dam),
        )

    def summarize(
        self,
        cells: IntArray,
        suitability: float | None,
        choose: Callable[[SoilUnit], Rating | None],
    ) -> Rating | None:
        """Average each problem over the rated cells, and list the worst first."""
        if suitability is None:
            return None
        found = self.unit_at[cells]
        totals: dict[str, float] = {}
        rated = 0
        for index, count in zip(*np.unique(found[found >= 0], return_counts=True), strict=True):
            rating = choose(self.units[int(index)])
            if rating is None:
                continue
            rated += int(count)
            for limit, severity in rating.limits.items():
                totals[limit] = totals.get(limit, 0.0) + severity * int(count)
        severities = {limit: total / rated for limit, total in totals.items()}
        worst = sorted(severities.items(), key=lambda pair: (-pair[1], pair[0]))
        return Rating(suitability, {name: value for name, value in worst if value >= MIN_LIMIT})


def suitabilities(ratings: Sequence[Rating | None]) -> FloatArray:
    return np.array([*(np.nan if r is None else r.suitability for r in ratings), np.nan])


def average(values: FloatArray) -> float | None:
    rated = values[~np.isnan(values)]
    if values.size == 0 or rated.size < MIN_RATED_SHARE * values.size:
        return None
    return float(rated.mean())
