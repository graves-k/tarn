"""Save a model as ONNX for the app, which runs it without PyTorch.

``CUDA_VISIBLE_DEVICES= uv run --no-sync --with onnx python -m tarn_roads.export model.pt`` replaces
the app's ``tracks.onnx``. Areas are scanned again when the model's name changes.
"""

import argparse
from pathlib import Path

import onnx
import torch
from torch import Tensor, nn

from tarn_roads.model import TILE
from tarn_roads.train import load
from tarn_roads.utils.terrain import CHANNELS

OUTPUT = Path(__file__).parents[3] / "packages/roads/src/tarn_road_planner/tracks.onnx"


class Likeness(nn.Module):
    def __init__(self, model: nn.Module) -> None:
        super().__init__()
        self.model = model

    def forward(self, x: Tensor) -> Tensor:
        return torch.sigmoid(self.model(x))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("model", type=Path)
    path = parser.parse_args().model
    tile = torch.zeros(1, CHANNELS, TILE, TILE)
    names = {"input_names": ["terrain"], "output_names": ["likeness"]}
    model = Likeness(load(path).cpu()).eval()
    torch.onnx.export(model, (tile,), OUTPUT, dynamo=False, opset_version=17, **names)
    saved = onnx.load(OUTPUT)
    onnx.helper.set_model_props(saved, {"name": path.stem})
    onnx.save(saved, OUTPUT)


if __name__ == "__main__":
    main()
