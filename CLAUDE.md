# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Tarn is a set of terrain tools on a 3D globe. It draws terrain profiles, exports GeoTIFFs, finds pond sites, and plans roads.

## Commands

All apps run in Docker Compose. Checks and code generation run on the host, and need Node 24+, pnpm, and uv (`pnpm install`, then `uv sync`).

```sh
docker compose up --build --watch     # Everything: web on 5173, API on 8000 (/docs), Postgres on 5432
docker compose run --rm migrate       # Apply new migrations (also runs on every `up`)
docker compose down --volumes         # Stop and delete the database
docker compose run --rm --build cli search nasadem --wkt "POLYGON((-105.3 39.9, -105.2 39.9, -105.2 40, -105.3 40, -105.3 39.9))"

pnpm check                            # Everything CI checks except the builds and the generated client
pnpm check:web                        # Prettier, ESLint, tsc, Vitest
pnpm check:python                     # Ruff, strict Pyright, pytest
pnpm format                           # Fix formatting and lint
pnpm build                            # Production web build
pnpm generate:api                     # Regenerate the TypeScript client

uv run pytest apps/api/tests/test_api.py::test_list_datasets    # One test
```

Python tests need neither a database nor the network. Web tests (Vitest) cover plain functions only, such as WKT parsing: `pnpm --filter @tarn/web exec vitest run src/map/path.test.ts`.

`.devcontainer` has the same tools plus Docker-in-Docker. Keep its uv and pnpm versions in step with `docker/`. On Windows it must be cloned into a volume, because `--watch` gets no change events from a mounted Windows folder.

## Architecture

The repo holds two workspaces side by side: pnpm (`apps/web`, `packages/api-client`) and uv (`apps/api`, `apps/worker`, `db`, `packages/data`, `packages/ponds`, `packages/roads`, `packages/terrain`).

- **Types flow from Python to the web app.** Pydantic models in `apps/api` produce `packages/api-client/openapi.json`, which produces `src/schema.d.ts`; the web app calls the API through that typed client. After changing an endpoint or model, run `pnpm generate:api` and commit both generated files, or CI fails. API function names become the operation ids.
- **Each Python package has one job.** `packages/data` finds, reads, and stores everything from outside: elevations, maps, and soil. `packages/terrain` has the terrain math that the others share. `packages/ponds` and `packages/roads` (imported as `tarn_road_planner`, since `ml/roads` has `tarn_roads`) use both, and never each other. `data` uses only `terrain`.
- **`tarn_data.stac` is generic.** It searches any STAC API or GeoParquet index, and knows nothing about Tarn's datasets. `tarn_data.elevation.search` adds those. `datasets.py` beside it is the only list of elevation datasets, used by the API and the CLI. Dataset ids match Planetary Computer collection ids, except `3dep-1m`.
- **Profiles read PostGIS first, then the source files.** `tarn_data.elevation.paths` samples the stored rasters that intersect the path. Only if some points still have no value does it search Planetary Computer, reading just the blocks it needs over HTTP. The API then queues a `load_raster` job for each remote raster it used (at most 20 per profile), and the worker copies the whole file into PostGIS. Newer surveys win within each source, but stored rasters win over the catalog, even when the catalog has a newer one.
- **The 1 m data comes from USGS, not Planetary Computer.** `tarn_data.elevation.search` finds it through a GeoParquet index of a third-party STAC catalog (`uw-cryo/stac-3dep-1m`, released monthly), kept in memory for a day. Its files are often over 250 MB. They are copied into the database like the others, so it grows quickly. Areas with cells of 2 m or more read the smaller copies inside the files, and stored ones are averaged to match (`coarsen`).
- **Exports use the same order of sources.** `POST /api/exports` joins rasters over a polygon (`tarn_data.elevation.mosaic`), on the pixel grid and in the coordinate system of the first raster found, so rasters that share a grid aren't resampled. The GeoTIFF and its preview PNG (`tarn_data.elevation.export`) go in the `exports` table, and the next export deletes those over a day old. It runs within the request, so `MAX_PIXELS` limits the area.
- **Pond searches are split in two.** `POST /api/pond-searches` reads the terrain plus a 500 m margin (`tarn_data.elevation.areas`), saves it in `pond_searches`, and returns the preview. The worker then runs `tarn_ponds.siting`, and the web app polls for the results. The margin only supplies water: ponds and dams stay in the user's area. `tarn_terrain.drainage` traces where water flows, in plain Python and NumPy, so `MAX_CELLS` limits the grid. Criteria describe a pond's shape, never its purpose. `docs/pond-siting.md` explains the algorithm to users: keep it in step with the constants and weights.
- **Soil is optional.** The worker reads it (`tarn_data.soil.survey`) before searching: a map of keys from Planetary Computer's `gnatsgo-rasters`, then the USDA's ratings for those keys from Soil Data Access. It is 30% of a pond's score and never rules out a site. If it can't be read, or nothing there is rated, the search goes on without it and `soil_status` says so. Slope is left out of the USDA's rating, because the terrain already covers it.
- **Roads are planned in an area that is loaded first.** `POST /api/road-areas` reads its terrain and maps into `road_areas`, and returns the existing roads to show. `POST /api/road-plans` then queues a plan there, and the worker runs `tarn_road_planner.plan`, which reads nothing from the network. An area and its plans are deleted a day after its last plan. Maps are stored like rasters: `tarn_data.maps.map_store` reads them from PostGIS if every 0.1° tile of the area is there, and otherwise online, and the API queues a `load_map_tile` job for each missing tile, or one over 30 days old. Roads, trails, and water come from the USGS (`tarn_data.maps.national_map`), and the area fails to load without them, since a route that ignores a lake is worse than none. Overture Maps (`tarn_data.maps.overture`) adds many more trails, and wins where both show the same track, but an area can do without it. It is under the ODbL: keep its credit on the page. `tarn_road_planner.routing` searches (cell, heading) states with SciPy's Dijkstra, so grade and turn radius are hard limits. Existing roads are a separate network beside that grid, which keeps their mapped shape. A switchback is a single step with its own earthwork. `MAX_LINKS` limits memory, and so sets the cell size. `docs/road-planning.md` explains it to users, and `docs/water-bars.md` has the research behind the water bar advice: keep both in step with the constants.
- **A model fills gaps in the maps.** `POST /api/road-areas/{id}/found-tracks` queues a search, and the worker runs `tarn_road_planner.found_tracks`: it reads 1 m lidar in blocks, runs `tracks.onnx` (`tarn_road_planner.tracks`), and keeps every line in `track_scans` and `found_tracks`. A later area inside a scan by the same model reuses it. A scan that lacked some lidar (`coverage`) only counts for the same area, for 30 days. Each area then gets its own list in `road_areas.found`: mapped lines moved onto the finds, plus finds that no map shows (`TrackKind.FOUND`, planned like a trail). Plans share its lock, so they wait for it. The steps around the network are copies of those in `ml/roads`: change both. Joining lines and dropping short networks happen only in the app. Raise `MODEL_STEPS` when those steps change, so that areas are searched again. `tarn_roads.export` there writes the model file. `docker-compose.gpu.yml` is optional: it builds the worker with ONNX Runtime for NVIDIA GPUs, and the CPU takes over if the GPU fails.
- **Pictures of an area are read separately.** Searches use larger cells than the data has, to stay fast, so `draw_area` reads the terrain again at its own resolution (up to `MAX_PREVIEW_PIXELS`) where that shows more.
- **The worker has two slots.** Raster and map loads share a lock, so they use only one, and searches needn't wait for them.
- **Stored rasters** are a row in `rasters` plus 256-pixel tiles in `raster_tiles`, loaded in one transaction, so a visible row is complete. Tiles without data are left out. `tarn_data.elevation.raster_wkb` converts pixels to and from PostGIS's binary format.
- **The globe stays mounted across pages.** `Layout.tsx` owns it, and pages render a `.panel` and optional `.results` around it. Pages change what the globe shows through `useMap()` in `apps/web/src/map`.
- **Postgres is also the job queue.** `apps/worker` runs Procrastinate tasks, so there is no Redis or other broker. Long-running raster work belongs in the worker.
- **The browser only talks to the web origin.** Vite proxies `/api` to the API (`API_URL` in Compose, `127.0.0.1:8000` otherwise), so there is no CORS setup.
- **One Python image** (`docker/python.Dockerfile`) serves `api`, `worker`, and `cli`; Compose picks the command.

### Adding a Python package

Workspace members are listed by hand. Update the root `pyproject.toml` (`dependencies`, `tool.uv.workspace`, `tool.uv.sources`, and Pyright's `include`), both `COPY` groups in `docker/python.Dockerfile`, and the `develop.watch` entries of each Compose service that uses it.

## Database

Flyway runs the plain SQL files in `db/migrations`, named like `V3__add_rasters.sql`. Never edit a migration that has already been applied: Flyway checks checksums and refuses to continue. There are no undo migrations.

`V2__job_queue.sql` is a copy of Procrastinate's own schema. When upgrading Procrastinate, add a migration with the SQL its release notes list.

## Things to know

- **Vertical datums differ.** 3DEP heights are NAVD88, NASADEM's are EGM96, and Cesium expects heights above the ellipsoid. Convert before mixing datasets or drawing on the globe.
- **Planetary Computer's lidar has mistakes.** Some surveys are in feet but labelled meters, and a few are misplaced or unusable. `tarn_data.elevation.surveys` lists them: feet are converted whenever elevations are read, so stored rasters keep the original values, and unusable surveys are left out of searches. Use `3dep-lidar-dtm-native`, not `3dep-lidar-dtm`, which has the wrong location for over a quarter of its files. Show users which source files a result came from.
- **`3dep-seamless` mixes 10 m and 30 m files.** `catalog_gsd` in `datasets.py` keeps only the 10 m ones.
- **Planetary Computer asset URLs are signed and expire.** Don't store them.
- **The API uses a synchronous psycopg pool on purpose.** Write database endpoints as `def`, not `async def`, so blocking work stays in FastAPI's thread pool.
- **Cesium's static files** are copied to `/cesium/` by `apps/web/vite.config.ts`. The globe's maps and terrain (`sources.ts` in `apps/web/src/map`) need no key or Cesium ion token: keep it that way, and show each source's credit.
- **The globe can have hills.** Draw lines and points clamped to the ground, and never assume the ground is at height 0.
- **TypeScript stays on 5.x** because `openapi-typescript` requires it.
- **The pnpm version is set three times:** `packageManager` in `package.json`, `docker/web.Dockerfile`, and `.devcontainer/Dockerfile`.
