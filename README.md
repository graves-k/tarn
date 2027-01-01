<img src="apps/web/public/icon.png" alt="Tarn icon" width="96" />

# Tarn

> **tarn** (noun): a small mountain lake, especially one in a hollow carved by a glacier. From the
> Old Norse _tjǫrn_, a small lake or pond.

A tarn is what happens when the shape of the land is just right for holding water. This project
studies the shape of the land, and looks for places where a pond or a road could go.

Terrain tools on a 3D globe. It does four things:

1. **Profiles:** draw a path or paste WKT, and see its elevations and statistics.
2. **Exports:** draw an area or paste WKT, preview its terrain, and download it as a GeoTIFF.
3. **Pond siting:** draw an area, describe a pond by its size and depth, and see the best places
   to build one with a dam, a levee, or some digging. In the United States, the scores
   include how well the soil holds water and packs into a dam, from USDA soil maps. The map can also
   show how well the soil holds water, as a heatmap. This is a first screening. It doesn't check property lines or water rights.
   [How pond siting works](docs/pond-siting.md) explains the algorithm, data, and limits.
4. **Road planning:** in the United States, load an area, mark the places a road or trail should
   visit, and see the route that takes the least work to build.
   - **Fills gaps in the maps:** [an AI model](#the-road-model) looks in lidar for roads and trails
     that no map shows. You can turn it off.
   - **Builds less:** the route follows existing roads and trails where it can, and keeps to the
     width, grade, hillside, and turns you set for a truck or an ATV.
   - **Says how to build it:** each section has its length, grade, earthwork, and advice. The plan
     also lists water crossings, and where steep parts need [water bars](docs/water-bars.md) to keep
     rain from washing them out.

   This is a first plan too: walk the route before you build.
   [How road planning works](docs/road-planning.md) explains the algorithm, data, and limits.

## Screenshots

![Drawing an area in Kansas, finding ponds with the General settings, then with Shallow and drainable, and viewing a site and its soil map](screenshots/pond-search.gif)

![Drawing an area in the Ozarks, showing satellite images, finding unmapped roads and trails with AI, planning an ATV route along them, and viewing its water bars](screenshots/road-plan.gif)

| Screenshot                                                                                            | What it shows                                                                                                            |
| ----------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------ |
| <img src="screenshots/profile.png" alt="Elevation profile of a path in the Swiss Alps" width="600">   | **Profile:** the elevation along a path in the Swiss Alps, with its length, climb, and steepest slopes.                  |
| <img src="screenshots/mosaic.png" alt="Shaded terrain of an area in the Swiss Alps" width="600">      | **Mosaic:** a preview of an area's terrain, ready to download as a GeoTIFF.                                              |
| <img src="screenshots/pond-sites.png" alt="Ten numbered pond sites on terrain in Kansas" width="600"> | **Pond sites:** the 10 best places for a pond in an area of Kansas, scored and compared.                                 |
| <img src="screenshots/pond-dam.png" alt="A pond outlined in yellow behind a red dam" width="600">     | **One site up close:** the pond's outline, its dam in red, and details such as depth, earthwork, water supply, and soil. |
| <img src="screenshots/pond-soil.png" alt="Green heatmap of soil under the pond sites" width="600">    | **Soil heatmap:** how well the soil holds water across the same area. Lighter green is better.                           |

## The road model

**A small neural network that finds roads and trails under dense forest, trained for this project.**
It reads public 1 m lidar, which reaches the ground between the leaves, and looks for the narrow,
flattened strips that roads and trails leave there.

<img src="ml/roads/docs/images/works.jpg" alt="Three forest areas: the bare terrain on the left, and the roads and trails the model found on the right" width="450">

_Three areas where the model does well. Blue: found. Yellow: missed._

**Why it exists:** forest hides many logging roads and footpaths from aerial photos, and many are on
no map. The ones that are mapped can be drawn 40 m from the real track. Reusing a track usually takes
less work than building a new one, so the road planner needs to know where they are.

**How well it works:** in test regions it never trained on, it found 86% of the tracks an AI model had
traced from the same terrain, and 79% of its finds were real. On land traced by someone who knows it, it found 59%. It often misses
faint footpaths, so treat its finds as places worth a look, and check them on the ground.

**[Read the full write-up: Finding roads and trails under dense forest cover](ml/roads/docs/model.md)**
covers the data, method, results, and where it fails. To train it, see
[`ml/roads`](ml/roads/README.md).

## Quickstart

With Node 24+, [pnpm](https://pnpm.io/installation), and
[uv](https://docs.astral.sh/uv/getting-started/installation/) installed, run these from the
repository root. The devcontainer already has the tools and has installed the packages.

```sh
# Install packages
pnpm install
uv sync

# Run the tests
uv run pytest    # Python
pnpm -r test     # Web
pnpm check       # All tests, plus formatting, lint, and type checks

# Build the web app for production, into apps/web/dist
pnpm build
```

The tests need neither Docker nor a database. To start the app, see [Run it](#run-it).

## Run it

You need [Docker](https://docs.docker.com/get-started/get-docker/) with Compose.

```sh
docker compose up --build --watch
```

- Web app: <http://localhost:5173>
- API docs: <http://localhost:8000/docs>

Database migrations run at startup, and code changes reach the running containers automatically.
Add `--volumes` to `docker compose down` to also delete the database.

To start a page with a path or area filled in, copy `.env.example` to `.env`, set
`VITE_DEFAULT_PROFILE_PATH`, `VITE_DEFAULT_MOSAIC_AREA`, `VITE_DEFAULT_POND_AREA`,
`VITE_DEFAULT_ROAD_AREA`, or `VITE_DEFAULT_ROAD_WAYPOINTS`, and start the app again.

To find unmapped trails on an NVIDIA GPU, set `COMPOSE_FILE` in `.env` as `.env.example` shows. This is for the
devcontainer on Windows: [`docker-compose.gpu.yml`](docker-compose.gpu.yml) says what to change elsewhere. The
worker's image grows to about 6 GB, and it uses the CPU if the GPU is full.

Search Planetary Computer for terrain data that intersects a point, line, or area, given as
[WKT](https://en.wikipedia.org/wiki/Well-known_text_representation_of_geometry) with longitude first:

```sh
docker compose run --rm --build cli search nasadem --wkt "POLYGON((-105.3 39.9, -105.2 39.9, -105.2 40, -105.3 40, -105.3 39.9))"
```

The first time you use an area, Tarn reads its terrain from Planetary Computer or the USGS, and a background job then
loads the whole files it used into the database. After that, the area is read from there. A NASADEM or
2 m lidar file takes up roughly 5 to 65 MB, a 1 m lidar file about 400 MB for 10 × 10 km, and a 3DEP seamless
file about 450 MB. A long profile can load up to 20 files. Maps of roads and water
are stored too, downloaded again after 30 days, and take up a few MB per 10 × 10 km. To delete them all:

```sh
docker compose exec db psql -U tarn -c "TRUNCATE rasters, map_tiles CASCADE"
```

## Layout

| Path                  | Contents                                             |
| --------------------- | ---------------------------------------------------- |
| `apps/web`            | React and Cesium web app                             |
| `apps/api`            | FastAPI service                                      |
| `apps/worker`         | Background jobs, queued in Postgres by Procrastinate |
| `packages/data`       | Reads and stores outside data, and the `tarn` tool   |
| `packages/terrain`    | Terrain algorithms that the others share             |
| `packages/ponds`      | Finds and scores pond sites                          |
| `packages/roads`      | Plans roads, and finds tracks in lidar               |
| `packages/api-client` | TypeScript client generated from the API             |
| `ml/roads`            | Training for the AI model that finds roads           |
| `db`                  | Database settings and Flyway migrations              |
| `docker`              | Dockerfiles                                          |

## Develop

Editor support, checks, and code generation run outside Docker. Install Node 24+,
[pnpm](https://pnpm.io/installation), and [uv](https://docs.astral.sh/uv/getting-started/installation/),
then:

```sh
pnpm install
uv sync
```

Or use the devcontainer, which has all of these and its own Docker. With VS Code's
[Dev Containers](https://marketplace.visualstudio.com/items?itemName=ms-vscode-remote.remote-containers)
extension, run **Dev Containers: Clone Repository in Container Volume**. On Windows, don't use
**Reopen in Container**: Windows folders don't report file changes to containers, so `--watch` won't
see edits. The devcontainer has its own database, and uses the same ports as an app running outside it.
It also installs the Claude Code extension. Sign in once, and rebuilt containers stay signed in.

| Command             | What it does                                            |
| ------------------- | ------------------------------------------------------- |
| `pnpm check`        | Check formatting, lint, and types, and run Python tests |
| `pnpm format`       | Fix formatting                                          |
| `pnpm generate:api` | Update the TypeScript client after changing the API     |
| `pnpm db:migrate`   | Apply new migrations to the running database            |

### Change the database

Add a SQL file to `db/migrations`, named with the next number, such as `V3__add_rasters.sql`, then
run `pnpm db:migrate`. Don't edit a migration that has already run: Flyway will refuse to continue.

## Data sources

- **Elevation:** [USGS 3DEP](https://www.usgs.gov/3d-elevation-program) in the United States, and
  [NASADEM](https://planetarycomputer.microsoft.com/dataset/nasadem) from NASA for most of the world.
- **Soil:** [gNATSGO](https://planetarycomputer.microsoft.com/dataset/gnatsgo-rasters) maps and
  [Soil Data Access](https://sdmdataaccess.sc.egov.usda.gov/) ratings, from the USDA.
- **Roads and trails:** [Overture Maps Foundation](https://overturemaps.org) and
  © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), under the
  [ODbL](https://opendatacommons.org/licenses/odbl/1-0/), and the USGS National Map.
- **Railways and water:** [USGS The National Map](https://www.usgs.gov/programs/national-geospatial-program/national-map).
- **Street map:** © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright).
- **Satellite, US:** [USGS The National Map](https://www.usgs.gov/programs/national-geospatial-program/national-map)
  and the USDA.
- **Satellite, world:** [EOxCloudless](https://cloudless.eox.at) by EOX IT Services GmbH (Contains
  modified Copernicus Sentinel data 2016), under
  [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
- **3D terrain on the globe:** [Terrain Tiles](https://registry.opendata.aws/terrain-tiles/) by
  Mapzen, from [these sources](https://github.com/tilezen/joerd/blob/master/docs/attribution.md).
  It is only for looking at. Tarn's results never use it.

Most elevation files and the soil maps are read through Microsoft's
[Planetary Computer](https://planetarycomputer.microsoft.com/). The 1 m lidar files come from the
USGS, and are found with the University of Washington's
[stac-3dep-1m](https://github.com/uw-cryo/stac-3dep-1m) catalog.

## License

Tarn's code is under the [MIT License](LICENSE). Code copied from other projects is listed in
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). The site
that `pnpm build` makes includes the licenses of its libraries, in `licenses.md`.
