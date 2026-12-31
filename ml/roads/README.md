# Road and trail detection

A trial: can a small U-Net find roads and trails in 1 m lidar? It isn't part of the app yet.

[Finding roads and trails under dense forest cover](docs/model.md) describes the model, how well it
does, and where it fails. Update it after each round.

This project has its own environment, so PyTorch stays out of the app. Run everything from this
folder, and don't leave out `UV_PROJECT_ENVIRONMENT`: the devcontainer points it at the app's
environment, which `uv sync` would overwrite.

```sh
export UV_PROJECT_ENVIRONMENT=$PWD/.venv
uv sync
uv run python -m tarn_roads.collect                          # Download terrain (about 1.5 GB)
uv run python -m tarn_roads.prepare                          # Make labels
uv run python -m tarn_roads.train ../../data/roads/models/round1.pt --minutes 40
uv run python -m tarn_roads.evaluate ../../data/roads/models/round1.pt
uv run pytest
```

For a second round, download mapped streams, make better labels with the first model, and continue
training from it:

```sh
uv run python -m tarn_roads.streams                          # A minute or two, and very small
uv run python -m tarn_roads.prepare ../../data/roads/models/round1.pt
uv run python -m tarn_roads.train ../../data/roads/models/round2.pt --start ../../data/roads/models/round1.pt --minutes 25
```

Later rounds do the same with the latest model, and with more to learn from:

```sh
uv run python -m tarn_roads.overture                         # Roads and trails from OpenStreetMap
uv run python -m tarn_roads.forest                           # Open and closed Forest Service roads
uv run python -m tarn_roads.evaluate_types ../../data/roads/models/round6.pt
uv run python -m tarn_roads.figures ../../data/roads/models/round2.pt ../../data/roads/models/round6.pt
```

`forest` needs a 430 MB file: see the top of `forest.py`.

Each `prepare` replaces the last round's labels. The F1 that `train` prints is against the current
labels, so it can't be compared between rounds. Use `evaluate` for that.

## GPU

Training and prediction use an NVIDIA GPU if one works, and the CPU if not. The first line that
`train` prints says which. The devcontainer passes the GPU through if the computer has one: rebuild
it after changing `.devcontainer`, then check with `nvidia-smi`.

## How it works

- **Terrain** is USGS 3DEP 1 m lidar, as slope and height above the ground nearby at three scales.
- **Labels** come from the roads and trails in The National Map. They can be 40 m from the real
  track, so `align.py` first slides each line onto the track it stands for. Doubtful places,
  including tracks that aren't mapped, are left out of training.
- **Stream banks** look like tracks to the first model. The second round moves the streams of the
  National Hydrography Dataset onto the channels in the lidar, and labels whatever the first model
  found along them as not a track. Finds that soon leave the stream may be roads, so they are left
  out instead.
- **Cliff edges** get the same treatment. `find_cliffs` finds cliffs in the terrain itself, since no
  map has them, and mapped lines can't slide onto their edges.
- **Faint tracks** that no source maps are left out of training, not labeled as ground. Parts of some
  squares have every track traced by eye, in `traced_more.json`. `evaluate --validate` scores the
  ones from validation squares, so use it to compare choices, and keep the test squares for last.
- **Kinds** are main road, logging road, and trail. The Forest Service's closed roads stand for
  logging roads. Its high-clearance roads could be either, so they are left out.
  Lines in `traced_more.json` can carry a kind too. Each track between junctions gets one kind.
- **Scores** use `traced.json`: tracks traced by eye in random parts of regions the model never saw.
