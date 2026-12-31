# Finding roads and trails under dense forest cover

_A living document. Last updated December 31, 2026, after round 6. The [change log](#change-log) lists what
each round changed._

## Summary

Dense forest hides roads and trails from aerial photos, and many of them are on no map. Airborne
lidar can still find them: some of its pulses reach the ground between the leaves, and a road or
trail shows up there as a narrow, flattened strip.

We trained a small neural network to find those strips in public 1 m lidar, and to say whether each
is a main road, a logging road, or a trail.

**Where it stands after round 6:** in regions it never trained on, the model finds 82% of the tracks
we could see in the lidar, and 81% of what it finds is real. It no longer mistakes cliffs for roads
to any real extent. Its weak points are faint footpaths, which it often misses, and telling trails
from logging roads: it calls about a third of trails logging roads. On one private area checked by
someone who knows the land, it finds only 28% of the tracks, fewer than round 5 did.

This is a trial, not a product. Treat its output as places worth a look, not as a map.

![Terrain, finds, and kinds in three validation areas where the model does well](images/works.jpg)

_Three areas the model did not train on. Left: the terrain. Middle: its finds, judged against tracks
traced by eye. Right: the kind it gave each find. These were chosen because they show the model
working. [Where it fails](#where-it-fails) shows the opposite._

## The problem

Under a closed canopy, even a road in use can be invisible from above. Maps don't fill the gap:

- **Many tracks are missing from maps**, especially footpaths and logging roads.
- **Mapped lines are often in the wrong place.** Lines in The National Map can be 40 m from the
  track they stand for.
- **No national map separates logging roads from other roads.** Only the Forest Service records
  come close, and only on its own land.

So there is no ready-made answer key. Most of the work below went into making one that is good
enough to learn from, and into measuring the model against something better than the maps.

Three things look like tracks but aren't, and have to be learned as such: stream banks, the edges of
cliffs, and field boundaries.

## Data

| Source                                 | Used for                               | Notes                                               |
| -------------------------------------- | -------------------------------------- | --------------------------------------------------- |
| USGS 3DEP 1 m lidar terrain            | What the model sees                    | The only input                                      |
| USGS National Map roads and trails     | Labels                                 | Can be 40 m off                                     |
| Overture Maps (from OpenStreetMap)     | Labels and kinds                       | Usually closer. Under the Open Database License     |
| Forest Service road records (RoadCore) | Labels and kinds                       | The only source of closed roads                     |
| National Hydrography Dataset streams   | Examples of what is **not** a track    | Moved onto the channels in the lidar                |
| Tracks traced by eye                   | Labels, kinds, validation, and testing | 71 areas of 400 × 400 m, traced from shaded terrain |

The terrain is 113 squares of 2,048 × 2,048 m in 38 forest regions across the United States. Whole
regions are held back, so scores show how the model does somewhere new:

| Split      | Regions | Squares | Areas traced by eye | Used for                               |
| ---------- | ------: | ------: | ------------------: | -------------------------------------- |
| Training   |      29 |      86 |                  42 | Learning                               |
| Validation |       4 |      12 |                  14 | Every choice between versions          |
| Test       |       5 |      15 |                  15 | One score per round, never for choices |

**The tracing was done by an AI model** (Claude, which also wrote the code), looking at shaded
terrain. Nobody has checked it in the field. Lines it wasn't sure of are marked unsure, and count
neither for nor against the model.

There is also one private area, traced by someone who knows the land. It is only ever used to check
the model, never to train it, and its location is left out here.

## Method

```mermaid
flowchart LR
  L[1 m lidar] --> C[4 channels:<br>slope, and height above<br>3, 10 and 30 m averages]
  C --> U[U-Net<br>1.58 M weights]
  U --> T[Is it a track?<br>for each 1 m cell]
  U --> K[Which kind?<br>for each 1 m cell]
  T --> S[Thin to center lines<br>drop pieces under 40 m]
  K --> V[Average along each track<br>between junctions]
  S --> V
  V --> O[Lines, each with a kind]
```

### What the model sees

Elevation itself says little, so each cell gets four numbers instead: how steep it is, and how far it
stands above or below the average ground within blurs of 3, 10, and 30 m. Those bring out paths,
roads, and then valleys and ridges.

### The network

It is a U-Net with five levels (16, 32, 64, 128, and 192 channels). The deepest works on 16 m cells
and supplies context, and skip connections bring back the detail needed to place a line to within a
meter or two. Two outputs share it: whether each cell is a track, and which kind it would be.

The network is small on purpose. It trains on a desktop graphics card in half an hour.

### Labels

1. **Slide each mapped line onto the track it stands for.** Dynamic programming finds the path near
   the line that follows the most track-like ground without sudden jumps. The first round measured
   that with a simple filter for flat strips. Later rounds use the previous model.
2. **Label 2.5 m on each side as track.** Cells up to 7 m away are left out, since they may be either.
3. **Leave out what we can't be sure of.** That covers mapped lines with no visible track, and
   visible strips that aren't mapped. Calling those strips ground taught early versions to miss them.
4. **Mark look-alikes.** Finds that stay beside a stream or cliff are labeled as not a track, and
   training looks at them more often.
5. **Put the traced areas on top.** They replace everything else inside them.

### Kinds of track

A kind is only used where the sources agree. Forest Service closed roads stand for logging
roads. Its high-clearance roads could be either kind, so they are left out. Since round 6, lines
traced by eye carry a kind too, but only where the pattern makes it plain.

### Training

Batches of 48 patches, each 256 × 256 m, randomly turned and mirrored. Of those, 20% are centered
near a track, 15% near a look-alike, 25% near a track of known kind, and 30% are in traced areas. The
rest are anywhere. The loss adds weighted cross-entropy, overlap (Dice), and, at half weight,
cross-entropy for the kind, in which each kind counts the same however rare it is. The optimizer is
AdamW with a cosine schedule. Each round continues from the one before.

## Results

A track counts as found if the model draws a line within 10 m of it. A find counts as real if it is
within 10 m of a traced track. F1 combines the two. The threshold was fixed at 0.5 before the first
round.

### On the test regions

| Version            | Tracks found | Finds that are real |  F1  |
| ------------------ | -----------: | ------------------: | :--: |
| Best simple filter |          71% |                 49% | 0.58 |
| Round 1            |          65% |                 67% | 0.66 |
| Round 2            |          70% |                 73% | 0.72 |
| Round 3            |          71% |                 85% | 0.77 |
| Round 4            |          81% |                 76% | 0.78 |
| Round 5            |          77% |                 77% | 0.77 |
| Round 6            |          82% |                 81% | 0.81 |

The simple filter's threshold is the best of three on these same squares, which flatters it.

Round 6 is the best so far, but the last three rounds are close enough that chance could explain
much of the difference. Results also vary a lot by place. It finds 88% or more of the tracks in all
three Tennessee areas, and none in one area each in Idaho and Colorado.

### On the validation areas

These are harder than the test areas, and each round adds to what is known about them. Round 6 more
than doubled them, from 6 to 14, so earlier rounds were scored again.

| Version | Tracks found | Finds that are real |  F1  |
| ------- | -----------: | ------------------: | :--: |
| Round 1 |          46% |                 59% | 0.52 |
| Round 2 |          47% |                 73% | 0.58 |
| Round 3 |          48% |                 93% | 0.64 |
| Round 4 |          53% |                 81% | 0.64 |
| Round 5 |          57% |                 81% | 0.67 |
| Round 6 |          61% |                 94% | 0.74 |

Rounds 4 and 5 found more tracks than round 3 but made more false finds. Round 6 finds more still,
and is as reliable as round 3.

### On the private area

This is the hardest check, because its tracks were traced by someone who knows them from the ground.
Many are faint or barely visible in 1 m lidar.

| Version | Tracks found | Finds that are real |
| ------- | -----------: | ------------------: |
| Round 3 |          23% |                 99% |
| Round 4 |          32% |                 94% |
| Round 5 |          42% |                 93% |
| Round 6 |          28% |                 97% |

**Round 6 is a step back here.** It still finds nearly all of the road, but only 26% of the trail
length, down from 47%. Lowering the threshold to 0.1 brings that back to just 39%, so the model has
stopped seeing those trails, not merely become more cautious. We don't know why yet. It is one small
area, but it is the only one checked by a person.

### Cliffs

Round 2 drew roads along about 14 km of cliff edge in the 12 validation squares. Round 3 found the
cliffs in the terrain itself and used their edges as examples of what isn't a track.

![Finds around cliffs in Alabama before and after they were used as examples](images/cliffs.jpg)

_Two squares in the Bankhead National Forest, Alabama. Middle: round 2. Right: round 6. Everything the
model called a track is drawn, including the real roads at the top right of the first square._

| Version | Finds along cliffs, validation squares |
| ------- | -------------------------------------: |
| Round 1 |                               14,970 m |
| Round 2 |                               14,069 m |
| Round 3 |                                    0 m |
| Round 4 |                                   41 m |
| Round 5 |                                  224 m |
| Round 6 |                                   48 m |

### Kinds

Each 50 m stretch of validation track whose kind is known, whether or not the model finds it. Rows
are the real kind, and columns are what round 6 called it:

| Real kind    | Main road | Logging road | Trail | Right |
| ------------ | --------: | -----------: | ----: | ----: |
| Main road    |       592 |          108 |    35 |   81% |
| Logging road |         5 |          100 |     2 |   93% |
| Trail        |        91 |          232 |   395 |   55% |

The three kinds average 76% right, where guessing would give 33%. Round 5 averaged 78% (83%, 93%,
and 59%), so **round 6 did not improve the kinds**. It calls far too many trails logging roads: of
the 440 stretches it called logging roads, only 100 are. The logging road score rests on just 107
stretches, all from Forest Service records.

### Where it fails

![Terrain, finds, and kinds in three validation areas where the model does badly](images/fails.jpg)

_Three validation areas, chosen because the model does badly there: it finds 16%, 0%, and 33% of the
tracks._

- **Faint footpaths** (top and bottom). They are visible to a person because they run on smoothly for
  hundreds of meters, but at any one spot they are only a few centimeters of relief.
- **Tracks beside streams and cliffs** (middle). It misses a clear track that runs below a cliff and
  then along a drainage. Teaching it to ignore cliffs and stream banks may have cost it tracks that
  run next to them.
- **Some stream banks still fool it**, as in the lower cliff picture above.

## What separates a logging road from a trail

We measured known tracks of both kinds: closed Forest Service roads, and mapped trails. Each number
is the chance that a random stretch of closed road scores higher than a random stretch of trail, so
0.5 means the feature says nothing. Comparing within a region stops the model from learning where
roads are common instead of what they look like.

| Feature of a 60 m stretch            | All regions | Within a region |
| ------------------------------------ | ----------: | --------------: |
| Width of the flattened bench         |        0.56 |            0.70 |
| Width that is flat from side to side |        0.46 |            0.66 |
| Depth below the ground beside it     |        0.49 |            0.63 |
| Bends                                |        0.52 |            0.50 |
| Steepness of the cut                 |        0.50 |            0.49 |
| Slope of the hillside                |        0.57 |            0.44 |
| Grade along the track                |        0.45 |            0.41 |
| Roughness (lower is smoother)        |        0.41 |            0.33 |

- **Closed roads are wider and smoother than trails**, but the two overlap a lot.
- **The network of tracks around them didn't help.** We expected logging roads to stand out by coming
  in dense, parallel sets. The amount of other track within 50 to 200 m scored 0.48 to 0.50. It was
  measured from what round 5 finds, so tracks it misses are missing here too.
- **"Logging road" may mean two different things.** On the private area, five of the six logging
  roads climb at 10% or more, and only two of the seven trails do. The closed Forest Service roads
  climb at about 4%. That fits two kinds of road: graded haul roads, which the records cover, and
  steep skid roads, which they don't. It rests on 13 lines in one place, so it is a lead, not a
  result.

This would explain why round 5 called all six of those logging roads trails: nothing had shown it a
skid road. Round 6 added 36 traced lines of dense or landing-linked logging tracks, 6.5 km in all,
mostly in West Virginia. It didn't
help: round 6 still calls all six trails,
and it now calls the area's one main road a logging road.

## Limits

- **The answer keys come from the same terrain the model sees.** A track that lidar doesn't show is
  missing from both. Only the private area includes what someone knows from the ground.
- **The samples are small.** The test set is 9.8 km of track in 15 areas, so changes of a few points
  between rounds are within chance.
- **The test set has been scored six times.** No choice was made from it, but it is less untouched
  than it was.
- **Validation is slightly flattered.** Training keeps the version that does best on patches of
  the validation squares, some of which overlap the traced areas.
- **Each round learns partly from the one before.** That can lock in mistakes. The traced areas are
  the main guard against it.
- **Kinds are only as good as the records.** "Closed" is a decision about access, not proof of
  logging.
- **It has only seen forests in the United States with good lidar.** Farmland and towns are untested.

## Next steps

1. **Find out why round 6 lost faint trails on the private area.** Train round 6 again with a
   different random seed. If the result swings, the loss is noise, and future rounds should average a
   few runs. If it doesn't, the new training mix is the likely cause.
2. **Train for less time, on more varied data.** Round 6 did best 4 minutes into its 28, and got no
   better on validation after that while still improving on its training patches. More time won't
   help. More traced areas should, above all ones with faint footpaths.
3. **Test 0.5 m lidar on the traced areas.** Faint paths are about as wide as one or two cells at 1 m.
   A small comparison would show whether finer terrain is worth the larger downloads.
4. **Collect examples of steep skid roads** from people who know the ground, since no public record
   has them.
5. **Try aerial photos (NAIP) for the kind of track.** They can't see under a closed canopy, so they
   are more likely to help with kinds and open ground than with finding tracks.

## Change log

| Round | What changed                                                                                        |
| ----: | --------------------------------------------------------------------------------------------------- |
|     6 | 38 more traced areas (30 for training, 8 for validation), kinds on traced lines, one kind per track |
|     5 | Forest Service records, and a second output for the kind of track                                   |
|     4 | Overture lines, the first 18 traced areas, and faint unmapped strips left out instead of ground     |
|     3 | Cliff edges as examples of what isn't a track                                                       |
|     2 | Labels made with the first model, and stream banks as examples of what isn't a track                |
|     1 | First model, with labels from a simple filter                                                       |

## Updating this document

After each round, run from `ml/roads`:

```sh
uv run python -m tarn_roads.evaluate ../../data/roads/models/roundN.pt --validate
uv run python -m tarn_roads.evaluate_types ../../data/roads/models/roundN.pt
uv run python -m tarn_roads.evaluate ../../data/roads/models/roundN.pt      # Once, at the end
uv run python -m tarn_roads.figures ../../data/roads/models/round2.pt ../../data/roads/models/roundN.pt
```

Then update the results, the limits, and the change log. Keep pictures to validation squares, and
keep private land out.
