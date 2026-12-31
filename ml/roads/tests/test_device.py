import pytest
import torch
from tarn_roads.model import UNet, pick_device
from tarn_roads.train import load
from torch import nn


def test_uses_the_cpu_without_a_gpu(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
    assert pick_device().type == "cpu"


def test_uses_the_cpu_if_the_gpu_does_not_work(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*_args: object, **_options: object) -> None:
        raise RuntimeError("no kernel image is available for execution on the device")

    monkeypatch.setattr(torch.cuda, "is_available", lambda: True)
    monkeypatch.setattr(nn, "Conv2d", fail)
    assert pick_device().type == "cpu"


def test_a_saved_model_loads_onto_the_picked_device(tmp_path) -> None:  # noqa: ANN001
    path = tmp_path / "model.pt"
    torch.save(UNet().state_dict(), path)
    model = load(path)
    assert next(model.parameters()).device.type == pick_device().type
