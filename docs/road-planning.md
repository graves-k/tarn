# How road planning works

Tarn plans a road or trail for vehicles through places you choose. It looks for the route that takes
the least work to build, uses existing roads and trails where it can, and says how to build each
section. This page explains how it decides, where its data comes from, and what it can't tell you.

**Treat the result as a route to walk, not as a design.** Have an engineer check steep parts and
water crossings before you build, and find out which permits you need.

## The short version

1. You choose an area. Tarn reads the ground's elevation there.
2. Read the roads and trails there from Overture Maps and the USGS, and the railways and water from
   the USGS. The page shows the roads and trails. An AI model then looks for more in the lidar.
3. You add waypoints. Find the cheapest route that visits them in order, stays in the area, and keeps to your limits.
4. Level the road, and work out how much earth to dig and fill.
5. Split it into sections, with advice for each, and mark where it crosses water.

## What you set

| Setting                       | Truck or tractor | ATV or UTV | What it means                                                     |
| ----------------------------- | ---------------: | ---------: | ----------------------------------------------------------------- |
| **Road width**                |              4 m |        2 m | The surface to drive on, without its banks                        |
| **Turn radius**               |             12 m |        5 m | The tightest curve                                                |
| **Grade**                     |              12% |        18% | The steepest climb or descent of new road, and of trails to widen |
| **Hillside**                  |              60% |        60% | The steepest slope to build across                                |
| **Detour for existing roads** |               10 |         10 | How many meters of existing road to follow rather than build 1 m  |

**Tracks missing from maps:** draw any track you know of that is wide enough to drive. The plan uses
it like a mapped one.

## The algorithm

### 1. Prepare the terrain

Roads stay inside your area, even along existing ones, so leave room around the waypoints for the
route to go around hills and water. The area can be up to about 30 km²,
and the rectangle around it, with sides facing north and east, up to 100 km². It is divided into square
cells of about 2 to 20 m, which are larger for larger areas: a small area gives a more detailed plan.
Bumps are
smoothed out, and gullies up to about 16 m wide are treated as filled by up to 3 m, because building a
road levels both.

### 2. Search for a route

The search moves in short steps, and remembers which way it is heading. A step is only allowed if:

- its grade is within your limit
- the hillside across it is within your limit
- the turn from the last step fits your turn radius
- it doesn't touch a lake, wide river, railway, or freeway.

**Switchbacks** are a step of their own. Halfway around, a switchback faces straight up the hill, so
its curve is dug in at the top and raised at the bottom, by up to about 2.5 m each. The road runs on
before and after the curve until the whole of it is long enough for the climb.

**Existing roads and trails** are a network that the route can join and leave anywhere. They keep
their mapped shape. Existing roads and tracks don't have to fit your limits, but trails do, because they must
be widened. Lines that cross, or that end within 15 m of each other, are taken to meet.

**Two maps are combined.** Where Overture and the USGS both show a track, within 12 m of each other,
Overture's line is used, because it is usually closer to the real one. The USGS's lines fill in the rest.

#### Roads and trails that AI finds

With **Use AI to find unmapped trails** checked, which it is by default, a [neural network](../ml/roads/docs/model.md)
looks for narrow, flattened strips in the 1 m lidar once the area has loaded. What it finds is stored, so an
area is only searched once. If part of the area has no 1 m lidar, the page says how much it could look in, and the
area is searched again after 30 days. Then:

1. **Mapped lines move onto the track in the lidar,** by up to 40 m for the USGS's and 15 m for Overture's.
   Parts without a clear track beside them stay where they were mapped, and lines that met still meet.
2. **Finds beside a railway or freeway are dropped,** because those look like roads in lidar. So are
   connected lines that fork every 40 m or less on average, which are usually boulders or quarries. Lines of at
   least 100 m among them stay, such as the road to a quarry.
3. **Broken lines are joined, and short ones dropped.** A straight line bridges a gap of up to 60 m where two
   ends head for each other, within 30°. Connected finds that add up to less than 100 m are then left out.
4. **Finds that no map shows are added.** The plan treats them like trails, which must be widened and must fit
   your limits, because the model can't tell a logging road from a footpath.

Plans wait for the search to finish. If it fails, or there is no 1 m lidar, they use the maps as they are.

**Check finds on the ground.** In forests that the model didn't train on, 95% of what it found was real, and it found
72% of the tracks that could be seen in the lidar. It hasn't been measured on farmland, in deserts, or in towns.

Moving mapped lines was tested in the same places, on 7 km of each map. This much was within 5 m of the real track:

| Map      | Before | After |
| -------- | -----: | ----: |
| USGS     |    55% |   70% |
| Overture |    75% |   79% |

Under 0.3% of it was right before and more than 10 m off after.

Among all the routes that fit, Tarn picks the one with the lowest cost. If a leg goes back over road
that an earlier leg builds, that road counts as existing, so a dead end is only built once.

**At a waypoint, the road goes on** in the direction it arrived. It only turns around and doubles back if that costs less
than half as much as going on, as at a dead end, or if nothing else fits your limits. To compare them, existing road
counts double after turning around, since a long way around is otherwise too cheap. Going on can't quietly turn around
on a road or trail either: following it back costs as much as new road.

### 3. What things cost

Costs are measured in meters of new road on dry, level ground.

| What                                  | Cost                                                            |
| ------------------------------------- | --------------------------------------------------------------- |
| New road                              | 1 for each meter                                                |
| Earth to move                         | 0.3 for each m³, counting the larger of digging and filling     |
| Steep grades                          | Up to 0.5 more for each meter, at the steepest grade you allow  |
| Existing road                         | 0.1 for each meter, with the default detour of 10               |
| Existing track, such as a closed road | 0.1 more for each meter, for clearing and grading               |
| Trail to widen                        | A share of new road: 75% for a 4 m road, and 50% for a 2 m road |
| Joining or leaving a road             | 10                                                              |
| Switchback                            | 40, besides its length and earth                                |
| Turning around at a waypoint          | 30                                                              |
| Touching a mapped stream              | 60 for each step                                                |
| Touching a channel that isn't mapped  | 10 for each step                                                |
| Within 15 m of water                  | 1.5 times as much                                               |
| Wetland                               | 4 times as much                                                 |

These are a judgment, not prices. They haven't been tuned against real projects.

### 4. Shape the road

New road is leveled so that it stays as close to the ground as possible without going over your grade.
Where it meets a road or trail that is already there, it is at the same height.
The earth to move comes from the road's cross-section:

- **On nearly level ground** (hillside under 10%), the road sits on the surface with its middle raised.
- **On a hillside**, the inner half is cut in, and that earth makes the outer half.
- **On hillsides over 55%**, loose earth slides off, so the full width is cut in and the earth is hauled
  away.

Banks above the road go back 1 m for each meter up. Banks below go out 1.5 m for each meter down.

**Water on the road** ruins it faster than traffic does. The suggested distance between broad
dips is a rule of thumb for forest roads: 400 divided by the grade in percent, plus 100, in feet, and
at most 90 m.

**Water bars** are suggested wherever unpaved road is steeper than 10%, including existing tracks and
trails to widen. The page lists each steep part, where its first water bar goes, and how far apart the
rest should be. Check **Show water bars** to mark each one on the map with a blue dot, at the wider spacing, for rocky or gravelly soil. Steep parts less than 40 m apart count as one, and those shorter than the closer spacing are left out. [Water bars](water-bars.md) explains
how to build them, and where the numbers come from.

### 5. Mark the crossings

New or widened road is marked where it crosses a mapped stream, or a channel in the terrain that
drains at least 5 hectares. The land that drains to it is measured within the area only, so the page
says "over" when more may arrive from outside.

## When no road fits

The page names the two waypoints, and what would help. Tarn tries again with a grade and a hillside
1.5 times as steep, with half the turn radius, and as if there were no water, railways, or freeways.

## Data sources

| Data                         | Source                                                                                                                                                                                                     |
| ---------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Elevation                    | The USGS data that [pond siting](pond-siting.md#data-sources) uses, 1 m lidar by default                                                                                                                   |
| Roads and trails             | [Overture Maps](https://docs.overturemaps.org/guides/transportation/), mostly from OpenStreetMap, and the [USGS National Map](https://carto.nationalmap.gov/arcgis/rest/services/transportation/MapServer) |
| Railways and freeways        | The USGS National Map                                                                                                                                                                                      |
| Unmapped roads and trails    | The USGS's 1 m lidar, where there is any, whichever elevation data you choose                                                                                                                              |
| Streams, lakes, and wetlands | [USGS National Hydrography Dataset](https://hydro.nationalmap.gov/arcgis/rest/services/nhd/MapServer)                                                                                                      |

The first time you load an area, its maps are read online, and a background job then stores them in the
database in tiles of 0.1° (about 10 km). After that, areas in those tiles use the stored maps. Tiles over 30 days
old are downloaded again, or used as they are if the source is down. If the USGS maps
can't be read and aren't stored, the area doesn't load, because a plan could otherwise lead through a lake. If Overture's can't
be, plans use only the USGS's roads and trails, and the page says so. A loaded area is kept until a
day after its last plan.

Overture's roads and trails are © OpenStreetMap contributors and the Overture Maps Foundation, under
the [Open Database License](https://opendatacommons.org/licenses/odbl/1-0/).

## Limits

- **Maps are incomplete and imprecise.** Some trails and logging roads are on no map, AI only finds some of those and makes mistakes, and USGS lines can be about 40 m from the real track. Grades along existing roads are then those of the ground
  beside them.
- **Large areas are planned in less detail,** and very large ones are refused. Plan long roads in parts.
- **It doesn't know** property lines, permits, protected areas, soil, rock, landslides, trees,
  buildings, buried pipes, or whether vehicles are allowed on a trail.
- **Overpasses** look like junctions, so check that a route doesn't turn onto a road above or below it.
- **Bridges** aren't planned. New road never crosses a lake or wide river. Existing roads can.
- **Culverts** aren't sized.
- **Only the United States** has the maps this needs.

### How well it has been checked

Automated tests cover made-up hills, lakes, rivers, and gullies. Plans in Kansas and North Carolina
gave believable routes. Nobody has yet compared a plan with a road that was built.

## Where the code is

| Part                            | File                                                                                       |
| ------------------------------- | ------------------------------------------------------------------------------------------ |
| Search, leveling, and earthwork | [`routing.py`](../packages/roads/src/tarn_road_planner/routing.py), with costs at the top  |
| Reading USGS maps               | [`national_map.py`](../packages/data/src/tarn_data/maps/national_map.py)                   |
| Reading Overture Maps           | [`overture.py`](../packages/data/src/tarn_data/maps/overture.py)                           |
| Finding tracks in lidar         | [`tracks.py`](../packages/roads/src/tarn_road_planner/tracks.py)                           |
| Storing finds, and fixing maps  | [`found_tracks.py`](../packages/roads/src/tarn_road_planner/found_tracks.py)               |
| Reading areas, and saving plans | [`plan.py`](../packages/roads/src/tarn_road_planner/plan.py)                               |
| API                             | [`roads.py`](../apps/api/src/tarn_api/roads.py)                                            |
| Water bars                      | [`routing.py`](../packages/roads/src/tarn_road_planner/routing.py), `find_steep_stretches` |
| Advice in words                 | [`describe.ts`](../apps/web/src/roads/describe.ts)                                         |
