# Tracks found in lidar: what is left to do

Finding roads and trails with the [lidar model](../ml/roads/docs/model.md), storing them, and using them in
plans is built. [How road planning works](road-planning.md#roads-and-trails-that-ai-finds) explains it. These
parts are still open.

## Share the steps around the network

`tarn_road_planner.tracks` has copies of `to_channels`, `to_center_lines`, and `align` from `ml/roads`. If they
drift apart, the model quietly gets worse in the app. `ml/roads` should import them from there, once no model is
training.

## Swap in a better model

Run `tarn_roads.export` in `ml/roads` with the new model, and commit `tracks.onnx`. The file holds the
model's name, so areas are searched again when next loaded.

## Check new kinds of land

Scores come from forests. Nobody has measured farmland, desert, or towns, where ditches and field edges could
be mistaken for tracks. If false finds turn out to be a problem, let people remove single lines.
