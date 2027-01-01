# Finding roads and trails under dense forest cover

_A living document. Last updated January 1, 2027, after round 11._

## Summary

Dense forest hides roads and trails from aerial photos, and many of them are on no map. Airborne
lidar can still find them: some of its pulses reach the ground between the leaves, and a road or
trail shows up there as a narrow, flattened strip.

This project trains a small neural network to find those strips in public 1 m lidar. The latest version,
round 11, was trained twice, to see how much is luck:

| Where it was scored                                          | Tracks found | Finds that are real |
| ------------------------------------------------------------ | -----------: | ------------------: |
| Test areas, in regions it never trained on                   |  86% and 82% |         79% and 77% |
| Validation areas, which are harder and used to choose models |  72% and 72% |         95% and 95% |
| A private area, traced by someone who knows the land         |  59% and 54% |         99% and 99% |

It now rarely mistakes cliffs for roads. It still misses many faint footpaths.

This is a trial, not a product. Treat its output as places worth a look, not as a map.

![Terrain and finds in three validation areas where the model does well](images/works.jpg)

_Three validation areas, chosen because the model does well there. Left: the terrain. Right: what it
found, judged against tracks traced by eye. [Where it fails](#where-it-fails) shows the opposite._

## The problem

Maps don't fill the gap that the forest leaves:

- **Many tracks are missing from maps**, especially footpaths and logging roads.
- **Mapped lines are often in the wrong place.** Lines in The National Map can be 40 m from the
  track they stand for.

So there is no ready-made answer key. Most of this work went into making one that is good enough to
learn from, and into measuring the model against something better than the maps.

Three things look like tracks but aren't: stream banks, the edges of cliffs, and field boundaries.

## Data

| Source                                 | Used for                            | Notes                                            |
| -------------------------------------- | ----------------------------------- | ------------------------------------------------ |
| USGS 3DEP 1 m lidar terrain            | What the model sees                 | The only input                                   |
| USGS National Map roads and trails     | Labels                              | Can be 40 m off                                  |
| Overture Maps (from OpenStreetMap)     | Labels                              | Usually closer. Under the Open Database License  |
| Forest Service road records (RoadCore) | Labels                              | Include closed roads                             |
| National Park Service trails           | Labels                              | Only those marked as accurate to within 5 m      |
| National Hydrography Dataset streams   | Examples of what is **not** a track | Moved onto the channels in the lidar             |
| Tracks traced by eye                   | Labels, validation, and testing     | 71 areas of 400 × 400 m, traced from the terrain |

The terrain comes in squares of 2,048 × 2,048 m, from forests across the United States. Whole regions
are held back, so that scores show how the model does somewhere new:

| Split      | Squares | Areas traced by eye | Used for                               |
| ---------- | ------: | ------------------: | -------------------------------------- |
| Training   |     140 |                  42 | Learning                               |
| Validation |      12 |                  14 | Every choice between versions          |
| Test       |      15 |                  15 | Scoring finished rounds, never choices |

Of the training squares, 86 are spread over 29 regions. The other 54 have surveyed Park Service trails:
42 in Great Smoky Mountains National Park and 12 at New River Gorge.

**The tracing was done by an AI model** (Claude, which also wrote the code), looking at shaded
terrain. Nobody has checked it in the field. Lines it wasn't sure of count neither for nor against
the model. Two validation areas and two test areas have no clear track, so they only test for false
finds.

**The private area is the only one traced by a person who knows the land.** It is only used to check
the model, never to train it, and its location is left out here. After round 11, that person corrected the
tracing: three logging roads (about 670 m) came out, and 25 m of road went in. Every private score here uses
the corrected version. Tracks found rose by 4 to 8 points, mostly because the models had missed
nearly all of what came out.

## Method

```mermaid
flowchart LR
  L[1 m lidar] --> C[4 channels:<br>slope, and height above<br>3, 10 and 30 m averages]
  C --> U[U-Net<br>1.58 M weights]
  U --> T[Is it a track?<br>for each 1 m cell]
  T --> S[Thin to center lines<br>drop pieces under 40 m]
  S --> O[Lines]
```

**Input.** Elevation itself says little, so each cell gets four numbers instead: how steep it is, and how
far it stands above or below the average ground within blurs of 3, 10, and 30 m. Those bring out paths,
then roads, then valleys and ridges.

**Network.** It is a U-Net with five levels (16, 32, 64, 128, and 192 channels), small enough to train on
a desktop graphics card in half an hour. The deepest level works on 16 m cells and supplies context.
Skip connections bring back the detail needed to place a line to within a meter or two.

**Labels.** These are made in five steps:

1. **Slide each mapped line onto the track it stands for.** Dynamic programming finds the path near
   the line that follows the most track-like ground, as judged by an earlier model and a simple filter.
2. **Label 2.5 m on each side as track.** Cells up to 7 m away are ignored, since they may be either.
3. **Ignore what is uncertain:** mapped lines with no visible track, and visible strips that
   aren't mapped. Calling those strips ground taught early versions to miss them.
4. **Mark look-alikes.** Finds that stay beside a stream or cliff are labeled as not a track.
5. **Let better sources win.** Surveyed Park Service trails are labeled along their whole length, whether
   or not they show, and slide at most 8 m. Every other track in those squares is ignored. Traced areas
   replace everything inside them.

**Training.** Each batch has 48 patches of 256 × 256 m, randomly turned and mirrored. Of those, 30% are in
traced areas, 25% near a surveyed trail, 20% near any track, 15% near a look-alike, and 10% anywhere. The
loss adds weighted cross-entropy, overlap (Dice), and, at half weight, a term that makes gaps in tracks
expensive (clDice). The optimizer is AdamW with a cosine schedule. Each round continues from an earlier
one, and keeps the version that does best on patches of the validation squares.

## Results

A track counts as found if the model draws a line within 10 m of it. A find counts as real if it is
within 10 m of a traced track. F1 combines the two. The threshold was fixed at 0.5 before round 1.

Each cell gives tracks found / finds that are real, and F1 where it was kept. Rounds 7 to 11 were each
trained twice.

| Round | Test areas         | Validation areas   | Private area | Finds along cliffs |
| ----: | ------------------ | ------------------ | ------------ | -----------------: |
|     1 | 65% / 67%, F1 0.66 | 46% / 59%, F1 0.52 | –            |           14,970 m |
|     2 | 70% / 73%, F1 0.72 | 47% / 73%, F1 0.58 | –            |           14,069 m |
|     3 | 71% / 85%, F1 0.77 | 48% / 93%, F1 0.64 | 27% / 100%   |                0 m |
|     4 | 81% / 76%, F1 0.78 | 53% / 81%, F1 0.64 | 38% / 95%    |               41 m |
|     5 | 77% / 77%, F1 0.77 | 57% / 81%, F1 0.67 | 49% / 94%    |              224 m |
|     6 | 82% / 81%, F1 0.81 | 61% / 94%, F1 0.74 | 32% / 99%    |               48 m |
|     7 | –                  | 62% / 91%, F1 0.74 | 50% / 96%    |               42 m |
|       | –                  | 61% / 93%, F1 0.74 | 55% / 98%    |               67 m |
|     8 | –                  | 65% / 93%, F1 0.76 | 48% / 98%    |               63 m |
|       | –                  | 64% / 91%, F1 0.75 | 55% / 94%    |              170 m |
|     9 | –                  | 51% / 96%, F1 0.67 | 36% / 100%   |                0 m |
|       | –                  | 52% / 94%, F1 0.67 | 28% / 100%   |                0 m |
|    10 | –                  | 61% / 94%, F1 0.74 | 47% / 100%   |                0 m |
|       | –                  | 57% / 93%, F1 0.71 | 39% / 100%   |                0 m |
|    11 | 86% / 79%, F1 0.82 | 72% / 95%, F1 0.82 | 59% / 99%    |               41 m |
|       | 82% / 77%, F1 0.80 | 72% / 95%, F1 0.82 | 54% / 99%    |               42 m |

The [change log](#change-log) says what each round changed. Cliffs are measured over all 12 validation
squares.

- **Validation: round 11 is clearly the best.** Both of its runs beat every earlier one.
- **Test: round 11 is level with round 6.** Its two runs differ from each other by as much as they
  differ from round 6. Results also vary a lot by place. The first run finds 91% or more of the tracks in
  all three Tennessee areas, but only 26% of its finds are real in one Colorado area.
- **Private area: round 11 is the best on average**, but its two runs overlap those of rounds 7 and 8.
  Every version misses many of the same trails there.

### Simpler methods

Methods with fixed rules and no training do worse. Their settings were picked on the same validation
areas they are scored on, which flatters them:

| Method                        | F1 on validation |
| ----------------------------- | ---------------: |
| Ridge filter                  |             0.41 |
| Simple filter for flat strips |             0.47 |
| Filter for long flat strips   |             0.57 |
| Round 11                      |             0.82 |

### Cliffs

Rounds 1 and 2 drew roads along about 14 km of cliff edge. Round 3 found the cliffs in the terrain itself
and used their edges as examples of what isn't a track, which nearly ended the problem.

![Finds around cliffs in Alabama before and after they were used as examples](images/cliffs.jpg)

_Two places in the Bankhead National Forest, Alabama. Middle: round 2. Right: round 11. Everything the
model called a track is drawn, including real roads and trails._

### Where it fails

![Terrain and finds in three validation areas where the model does badly](images/fails.jpg)

_The three validation areas where round 11 finds the least: 42%, 42%, and 49% of the tracks._

Most of what it misses is **faint footpaths**. People can see them because they run on smoothly for
hundreds of meters, but at any one spot they are only a few centimeters of relief.

## Lessons

### Accurately surveyed trails help

The Park Service says how accurate each of its trails is. Round 11 added 346 km of trail marked as accurate to
within 5 m. Round 8 doesn't find about half of it, so these labels could teach it something new.

- **Validation F1 rose from 0.76 and 0.75 to 0.82.** Much of the gain is in Alabama and Montana, far from
  these parks. One Virginia area got worse, from 97% and 93% of its tracks found to 82% and 77%.
- **False finds didn't rise** on validation or the private area, though about 7% of the trail that was checked
  leaves no trace in the terrain.
- **More training didn't help.** The best versions came after 7 and 10 of the 28 minutes.

Some of the gain could come from the extra training or the new mix of patches. Those haven't been tested alone.

### Maps the model already agrees with don't help

Mapped lines are a poor answer key as they are: only about 43% of their length is within 6 m of a track traced
by eye. So round 9 used 434 training squares, but learned tracks only from places where the maps matched what
round 3 could already see. It had about 880 km of track and no traced areas, and did far worse than round 8.
Round 10 put the traced areas back and continued from round 8, and still did worse than round 8.

The likely reason is that the model chose its own examples. Anything too faint for it was left out, so there was
little new to learn.

### Learning the kind of track may cost some trails

Rounds 5 and 6 also learned whether a track is a main road, a logging road, or a trail. Round 6 got the
kind right 76% of the time, averaged over the three, but called about a third of trails logging roads.
Finding tracks matters more here, so round 7 dropped the kinds. Validation didn't change, and the private
area went from 32% found to 50% and 55%. Round 7 also changed the mix of patches, so this isn't proof.

What separates the kinds is mostly width and smoothness. Closed Forest Service roads were compared with mapped
trails in the same region. Each number is the chance that a random stretch of road scores higher than a random
stretch of trail, so 0.5 means the feature says nothing:

| Feature of a 60 m stretch            | Within a region |
| ------------------------------------ | --------------: |
| Width of the flattened bench         |            0.70 |
| Width that is flat from side to side |            0.66 |
| Depth below the ground beside it     |            0.63 |
| Bends                                |            0.50 |
| Steepness of the cut                 |            0.49 |
| Slope of the hillside                |            0.44 |
| Grade along the track                |            0.41 |
| Roughness (lower is smoother)        |            0.33 |

The records may not cover every kind of logging road. On the private area, all three logging roads climb
at 10% or more, while closed Forest Service roads climb at about 4%. They may be steep skid roads, which no
known public record has.

### Finer terrain didn't help

For this test, 0.5 m terrain was built from the raw lidar points for 48 traced areas. Starting from round 7,
three versions were trained three times each: on 1 m terrain, on 1 m terrain cut into 0.5 m cells, and on real 0.5 m terrain. All
three reached an F1 of 0.72 on validation, the same as before that training.

This doesn't prove the detail is useless. The network hardly used its extra layers, the answer key was traced
from 1 m terrain, and most of these surveys have only about one ground point for each 0.5 m cell.

### Penalizing gaps helps a little

Round 8 added the loss that makes gaps expensive. It finds slightly more on validation, but its lines are not
less broken: they average 174 and 178 m before a break, against 194 and 213 m in round 7. Gaps are mostly places
where the model sees nothing at all.

## Limits

- **Most answer keys come from the same terrain the model sees.** A track that lidar doesn't show is
  missing from both. Only the private area includes what someone knows from the ground.
- **The samples are small.** The test set is 9.8 km of track in 15 areas, so changes of a few points
  are within chance.
- **The test set has been scored in seven rounds.** No choice was made from it, but it is less untouched
  than it was.
- **Validation is slightly flattered.** Training keeps the version that does best on patches of the
  validation squares, some of which overlap the traced areas.
- **Each round learns partly from an earlier one.** That can lock in mistakes. The traced areas and
  surveyed trails are the main guards against it.
- **Most of the surveyed trail is in one park**, so the model may be learning what trails look like there.
- **It has only seen forests in the United States with good lidar.** Farmland and towns are untested.

## Next steps

1. **Add accurately surveyed trails from more places.** Most other accurate Park Service trails are in
   deserts or Alaska, so these would have to come from states or others.
2. **Add faint footpaths known from the ground.** Tracing from the terrain leaves out whatever can't be
   seen there.
3. **See farther along a line.** The network sees at most about 200 m of ground around each cell. A
   design that looks farther, such as D-LinkNet, could join up faint pieces.

## Change log

| Round | Started from | What changed                                                                             |
| ----: | ------------ | ---------------------------------------------------------------------------------------- |
|     1 | –            | First model, with labels from a simple filter                                            |
|     2 | Round 1      | Labels made with the first model, and stream banks as examples of what isn't a track     |
|     3 | Round 2      | Cliff edges as examples of what isn't a track                                            |
|     4 | Round 3      | Overture lines, the first 18 traced areas, and faint unmapped strips ignored, not ground |
|     5 | Round 4      | Forest Service records, and a second output for the kind of track                        |
|     6 | Round 5      | 38 more traced areas (30 for training, 8 for validation), and kinds on traced lines      |
|     7 | Round 5      | No kinds: their patches go to other tracks and traced areas                              |
|     8 | Round 5      | A loss that makes gaps in tracks expensive                                               |
|     9 | Round 3      | 434 squares, with only mapped lines already on a visible track, and no traced areas      |
|    10 | Round 8      | Round 9's places and the traced areas together                                           |
|    11 | Round 8      | Round 8's labels, plus surveyed Park Service trails labeled along their whole length     |

## Updating this document

After each round, run from `ml/roads`:

```sh
uv run python -m tarn_roads.evaluate ../../data/roads/models/roundN.pt --validate
uv run python -m tarn_roads.evaluate ../../data/roads/models/roundN.pt      # Once, when the round is settled
uv run python -m tarn_roads.utils.figures ../../data/roads/models/round2.pt ../../data/roads/models/roundN.pt
```

Then update the summary, the results, the limits, and the change log. Keep pictures to validation squares,
and keep private land out.
