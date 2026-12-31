<img src="apps/web/public/icon.png" alt="Tarn icon" width="96" />

# Tarn

> **tarn** (noun): a small mountain lake, especially one in a hollow carved by a glacier. From the
> Old Norse _tjǫrn_, a small lake or pond.

A tarn is what happens when the shape of the land is just right for holding water. This project
studies the shape of the land, and looks for places where a pond could go.

Terrain tools on a 3D globe. It does three things:

1. **Profiles:** draw a path or paste WKT, and see its elevations and statistics.
2. **Exports:** draw an area or paste WKT, preview its terrain, and download it as a GeoTIFF.
3. **Pond siting:** draw an area, describe a pond by its size and depth, and see the best places
   to build one with a dam, a levee, or some digging. In the United States, the scores
   include how well the soil holds water and packs into a dam, from USDA soil maps. The map can also
   show how well the soil holds water, as a heatmap. This is a first screening. It doesn't check property lines or water rights.
   [How pond siting works](docs/pond-siting.md) explains the algorithm, data, and limits.

## Screenshots

![Drawing an area in Kansas, finding ponds with the General settings, then with Shallow and drainable, and viewing a site and its soil map](screenshots/pond-search.gif)

| Screenshot                                                                                            | What it shows                                                                                                            |
| ----------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------ |
| <img src="screenshots/profile.png" alt="Elevation profile of a path in the Swiss Alps" width="600">   | **Profile:** the elevation along a path in the Swiss Alps, with its length, climb, and steepest slopes.                  |
| <img src="screenshots/mosaic.png" alt="Shaded terrain of an area in the Swiss Alps" width="600">      | **Mosaic:** a preview of an area's terrain, ready to download as a GeoTIFF.                                              |
| <img src="screenshots/pond-sites.png" alt="Ten numbered pond sites on terrain in Kansas" width="600"> | **Pond sites:** the 10 best places for a pond in an area of Kansas, scored and compared.                                 |
| <img src="screenshots/pond-dam.png" alt="A pond outlined in yellow behind a red dam" width="600">     | **One site up close:** the pond's outline, its dam in red, and details such as depth, earthwork, water supply, and soil. |
| <img src="screenshots/pond-soil.png" alt="Green heatmap of soil under the pond sites" width="600">    | **Soil heatmap:** how well the soil holds water across the same area. Lighter green is better.                           |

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
`VITE_DEFAULT_PROFILE_PATH`, `VITE_DEFAULT_MOSAIC_AREA`, or `VITE_DEFAULT_POND_AREA`, and start the
app again.

Search Planetary Computer for terrain data that intersects a point, line, or area, given as
[WKT](https://en.wikipedia.org/wiki/Well-known_text_representation_of_geometry) with longitude first:

```sh
docker compose run --rm --build cli search nasadem --wkt "POLYGON((-105.3 39.9, -105.2 39.9, -105.2 40, -105.3 40, -105.3 39.9))"
```

The first profile or export in an area reads from Planetary Computer, and a background job then loads the files it
used into the database. Later ones there read from the database. The 1 m lidar files are too big for
that, so they are always read from the USGS. A NASADEM or 2 m lidar file takes up
roughly 5 to 65 MB, and a 3DEP seamless file about 450 MB. To delete them all:

```sh
docker compose exec db psql -U tarn -c "TRUNCATE rasters CASCADE"
```

## Layout

| Path                  | Contents                                             |
| --------------------- | ---------------------------------------------------- |
| `apps/web`            | React and Cesium web app                             |
| `apps/api`            | FastAPI service                                      |
| `apps/worker`         | Background jobs, queued in Postgres by Procrastinate |
| `packages/terrain`    | Terrain types and algorithms                         |
| `packages/stac`       | STAC search and the `tarn` command line tool         |
| `packages/api-client` | TypeScript client generated from the API             |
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
