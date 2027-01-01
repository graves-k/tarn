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
uv run python -m tarn_roads.data.collect  # Download terrain (about 1.5 GB)
uv run python -m tarn_roads.prepare       # Make labels
uv run python -m tarn_roads.train ../../data/roads/models/round1.pt --minutes 40
uv run python -m tarn_roads.evaluate ../../data/roads/models/round1.pt
uv run pytest
```

For a second round, download mapped streams, make better labels with the first model, and continue
training from it:

```sh
uv run python -m tarn_roads.data.streams  # A minute or two, and very small
uv run python -m tarn_roads.prepare ../../data/roads/models/round1.pt
uv run python -m tarn_roads.train ../../data/roads/models/round2.pt --start ../../data/roads/models/round1.pt --minutes 25
```

Later rounds do the same with the latest model, and with more to learn from:

```sh
uv run python -m tarn_roads.data.overture  # Roads and trails from OpenStreetMap
uv run python -m tarn_roads.data.forest    # Open and closed Forest Service roads
uv run python -m tarn_roads.evaluate_types ../../data/roads/models/round6.pt
uv run python -m tarn_roads.utils.figures ../../data/roads/models/round2.pt ../../data/roads/models/round11-seed0.pt
```

`forest` needs a 430 MB file: see the top of `data/forest.py`.

Add `--no-kinds` to `train` to only learn where tracks are, as round 7 does, and `--seed` to repeat a
run with different luck. Round 8 adds `--unbroken`, which makes gaps in tracks expensive.

Round 9 learns only from places where mapped lines already lie on a visible track, which `labels/choose.py`
picks. It did worse than round 8 (see the paper). Pass `--good` to both steps:

```sh
uv run python -m tarn_roads.prepare ../../data/roads/models/round3.pt --good  # About an hour
uv run python -m tarn_roads.train ../../data/roads/models/round9.pt --start ../../data/roads/models/round3.pt --minutes 28 --good --unbroken
```

Round 10 continued from round 8 with `--good --traced --unbroken`, which adds the parts traced by eye. It
didn't beat round 8 either.

Round 11 is the best so far. It adds squares with accurately surveyed Park Service trails, which `prepare`
then labels along their whole length:

```sh
uv run python -m tarn_roads.data.parks  # 42 squares, about 15 minutes
uv run python -m tarn_roads.data.streams
uv run python -m tarn_roads.data.overture
uv run python -m tarn_roads.train ../../data/roads/models/round11.pt --start ../../data/roads/models/round8-seed0.pt --minutes 28 --parks --unbroken
```

It trained on round 6's labels for the older squares, and on labels from `prepare --good` with round 8 for
the squares with surveyed trails. The model at the end of training is saved too, as `.last.pt`.

To repeat the test of 0.5 m terrain, which didn't help (see the paper):

```sh
uv run --with "laspy[lazrs]" --with pyproj python -m tarn_roads.experiments.points  # Under an hour, and 0.4 GB
uv run python -m tarn_roads.experiments.half ../../data/roads/models/round7-seed0.pt
```

Each `prepare` replaces the last round's labels. The F1 that `train` prints is against the current
labels, so it can't be compared between rounds. Use `evaluate` for that.

## Where the code is

| Folder in `tarn_roads` | Contents                                                            |
| ---------------------- | ------------------------------------------------------------------- |
| (top)                  | The main steps: prepare, train, evaluate, and export, and the model |
| `data`                 | Downloads terrain, maps, and streams, and reads the squares         |
| `labels`               | Turns mapped and traced lines into labels                           |
| `utils`                | Terrain filters, the loss for gaps, and pictures for the write-up   |
| `experiments`          | The test of 0.5 m terrain                                           |

## GPU

Training and prediction use an NVIDIA GPU if one works, and the CPU if not. The first line that
`train` prints says which. The devcontainer passes the GPU through if the computer has one: rebuild
it after changing `.devcontainer`, then check with `nvidia-smi`.

## How it works

- **Terrain** is USGS 3DEP 1 m lidar, as slope and height above the ground nearby at three scales.
- **Labels** come from the roads and trails in The National Map. They can be 40 m from the real
  track, so `labels/align.py` first slides each line onto the track it stands for. Doubtful places,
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
