# How pond siting works

Tarn looks for places in an area where a pond could be built with a small dam, a levee, or some
digging. This page explains how it finds and scores them, where its data comes from, and what it
can't tell you.

**Treat the results as a list of places worth visiting, not as a design.** Have an engineer check a
site before building a dam, and find out which permits and water rights you need.

## The short version

1. Read the ground's elevation in the area, plus 500 m around it.
2. Work out where rain would flow, and how much land drains to each spot.
3. Try thousands of dams, dug basins, and natural hollows on that terrain.
4. Drop those that don't fit the pond you asked for, or wouldn't get enough water.
5. Score the rest on earthwork, water supply, depth, and soil.
6. Show the best 10 that don't overlap.

You describe the pond by its shape: surface area, depth, how much of it should be at that depth, and
whether it must drain without a pump. You also set the most you would build or dig, and the yearly
rainfall. **Start from** fills in everything but the rainfall for a few common shapes, which you can
then adjust. Tarn never asks what the pond is for.

## The algorithm

### 1. Prepare the terrain

The terrain is resampled to square cells, measured in meters. Cells are as small as the source data
allows, but grow up to 10 m in large areas to keep searches quick.

The extra 500 m only supplies water. Ponds and dams stay inside the area you drew, so a natural
hollow that crosses its edge is left out.

### 2. Trace the water

- **Fill the hollows.** Every hollow is filled to the level where it would spill over, with the
  [priority-flood](https://doi.org/10.1016/j.cageo.2013.04.024) method. This also shows where water
  would already collect.
- **Find the way down.** Each cell drains to its steepest downhill neighbor.
- **Add up the land.** Following those paths gives each cell its _catchment_: all the land that
  drains through it.

### 3. Try ponds

| Kind       | What it is                              | Where it is tried                                                                                                                                |
| ---------- | --------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------ |
| **Dam**    | One straight dam across a valley        | Up to 800 spots along channels, each at three angles and up to 10 heights                                                                        |
| **Levee**  | A bank around the low sides of a square | Ground no steeper than 8%, at up to 800 spots for each of up to four sizes, with several water levels and depths. The bank is no more than 1.5 m |
| **Dug**    | The same square, but mostly dug out     | As for levees                                                                                                                                    |
| **Hollow** | A natural hollow, deepened if needed    | Every hollow of a suitable size                                                                                                                  |

For each one, Tarn measures the surface, depth, and volume of the water, and the earth to move. It
assumes that:

- Dams and levees have a 3 m wide top, and sides that go 3 m across for each 1 m up.
- Dams are at most 4 m high. The top is 0.3 to 0.6 m above the water, and higher dams get more.
- Dug sides have the same 3:1 slope.
- Earth that is dug out goes into the dam, so the earth to move is the larger of the two amounts.
- A pond can drain by itself if the ground falls to the level of its floor within 100 m downstream.

### 4. Drop the ones that don't work

A site is dropped if:

- It doesn't fit your limits on area, depth, dam size, or digging.
- Water would escape around the dam.
- More than 10% of it is perfectly level. Source data flattens lakes and rivers, so that is probably
  water already.
- A year's runoff would fill it less than half way.
- It holds less than 0.3 m³ of water for each 1 m³ of earth moved.

**Runoff** is estimated from your rainfall with Budyko's curve, a rule of thumb for how much rain
evaporates. It assumes the air could take up 1,000 mm of water a year, which is typical of the
middle of the United States. About 7% runs off where 400 mm falls, and about 30% where 1,000 mm
does.

### 5. Score the rest

| Part         | Weight with soil | Weight without | Full marks for                                                                   |
| ------------ | ---------------: | -------------: | -------------------------------------------------------------------------------- |
| Earthwork    |              35% |            50% | Much more water held than earth moved. Equal amounts get half marks              |
| Water supply |            17.5% |            25% | A year's runoff that fills it 2 to 30 times. More would need a larger spillway   |
| Depth        |            17.5% |            25% | All of the pond at the depth you asked for                                       |
| Soil         |              30% |              – | Soil that holds water and, for a pond with a dam or levee, that makes a good one |

The weights are a judgment. They haven't been tuned against real ponds, so use scores to compare the
sites in one search, not as a measure of success.

### 6. How soil is rated

The USDA rates each soil for ponds and for dams by its problems, such as seepage or shallow bedrock.
As in the USDA's own rules, a soil is only as good as its worst problem lets it be.

- **Two problems are left out:** slope, because the terrain shows it better, and dust, because it
  doesn't harm a finished dam.
- **A mapped area often mixes several soils,** without saying where each one is. Their ratings are
  averaged by how much of the area they cover.
- **Holding water counts twice as much as the dam.** Soil for a dam can be brought in, but a leaky
  pond is harder to fix.
- **Unrated soil gets half marks** in a search where other soil is rated.
- **Soil never rules out a site,** since a liner can make up for it. The page warns about poor soil.

Good is at least two thirds of full marks, Fair at least one third, and Poor anything less. The
Soil column in the results is about holding water only.

**On the map:** after a search, choose **Soil** above the results to see how well the soil holds water
across the whole area, from dark green for poor to light green for good. Gray stripes mean it isn't
rated. This is only the holding-water rating, not the dam rating or a site's full score.

## Data sources

| Data                 | Source                                                                                                                 | Detail | Covers                            |
| -------------------- | ---------------------------------------------------------------------------------------------------------------------- | ------ | --------------------------------- |
| Lidar elevation, 1 m | [USGS 3DEP 1-meter DEMs](https://data.usgs.gov/datacatalog/data/USGS:77ae0551-c61e-4979-aedd-d797abdcde0e), bare earth | 1 m    | About 94% of the lower 48 states  |
| Lidar elevation, 2 m | [USGS 3DEP lidar](https://planetarycomputer.microsoft.com/dataset/3dep-lidar-dtm-native), bare earth, up to 2020       | 2 m    | About half of the lower 48 states |
| Elevation            | [USGS 3DEP seamless](https://planetarycomputer.microsoft.com/dataset/3dep-seamless)                                    | 10 m   | United States                     |
| Soil map             | [gNATSGO](https://planetarycomputer.microsoft.com/dataset/gnatsgo-rasters), from 2020                                  | 10 m   | United States                     |
| Soil ratings         | [USDA Soil Data Access](https://sdmdataaccess.sc.egov.usda.gov/), read live for each search                            | –      | United States                     |
| Rainfall             | You enter it                                                                                                           | –      | –                                 |

Searches use the 1 m lidar unless you choose otherwise. Where there is none, try the 2 m lidar, and
then the 10 m data. The coverage figures come from testing about 400 random points.

The 1 m files come from the USGS, and are found with the University of Washington's
[catalog of them](https://github.com/uw-cryo/stac-3dep-1m), which is updated monthly. The other
elevations and the soil map come from Microsoft's Planetary Computer. Some of its lidar surveys are
in feet but labelled as meters, which Tarn corrects, and it skips 11 surveys with mistakes that it
can't. Elevation files already copied
into Tarn's database are used first. NASADEM, the 30 m dataset that Tarn uses for profiles and
exports, is too coarse for ponds.

The USDA ratings used are "WMS - Pond Reservoir Area" and "WMS - Embankments, Dikes, and Levees".

If the soil data can't be read, or nothing in the area is rated, the search goes on without it and
the results say so. The source files behind each search are listed under its results.

## Limits

### What the data can miss

- **Small ponds.** A pond needs at least 12 cells, which is 12 m² with 1 m cells, 48 m² with 2 m
  cells, and 1,200 m² with 10 m cells. Cells grow with the area. With the 1 m data they are over 1 m
  for almost any area, about 2 m at 2 km², and the same as the 2 m data's beyond that.
- **Culverts.** Elevation data shows a road as a solid wall, so the land above it can look like a
  natural hollow or an existing dam.
- **Ponds that are already there.** Not all are flattened in the data. The page warns when the
  ground already holds at least 30% of the water, or when the soil map shows water.
- **Recent changes.** The elevations are as old as their survey, which can be many years.
- **Soil at one spot.** Soil maps describe whole fields and hillsides. Dig test pits before relying
  on them. Some wilderness, desert, and military land has no ratings at all.
- **Land further away.** Where the catchment runs past the extra 500 m, the results say "over",
  because more water may arrive than was counted.

### What it doesn't consider

- Groundwater and springs. Only runoff counts as water supply, so a pond fed by groundwater can be
  missed or scored too low.
- Seepage and evaporation from the pond itself, dry years, and seasons.
- The size of the largest floods, or the spillway they need.
- Whether a dam is stable or safe, and what lies downstream if it fails.
- Property lines, water rights, permits, wetlands, protected species, buildings, and buried pipes
  or cables.
- Cost, or how to get machines to the site.

### What it can't search

- Areas over about 100 to 150 km² with their extra 500 m, depending on the dataset.
- Dams over 4 m, curved dams, or several dams that work together.
- Basins that aren't square, other than natural hollows.

### How well it has been checked

Automated tests cover simple made-up valleys, and searches of real terrain in Kansas, Ohio, and
Georgia gave believable results. Nobody has yet compared the suggestions with ponds that were
actually built.

## Where the code is

| Part                         | File                                                                                  |
| ---------------------------- | ------------------------------------------------------------------------------------- |
| Water flow                   | [`drainage.py`](../packages/terrain/src/tarn_terrain/drainage.py)                     |
| Finding and scoring ponds    | [`siting.py`](../packages/ponds/src/tarn_ponds/siting.py), with its limits at the top |
| Rating the soil under a pond | [`soil.py`](../packages/ponds/src/tarn_ponds/soil.py)                                 |
| Reading soil data            | [`survey.py`](../packages/data/src/tarn_data/soil/survey.py)                          |
| Reading terrain              | [`areas.py`](../packages/data/src/tarn_data/elevation/areas.py)                       |
| Running and saving searches  | [`search.py`](../packages/ponds/src/tarn_ponds/search.py)                             |
| API                          | [`ponds.py`](../apps/api/src/tarn_api/ponds.py)                                       |
