import numpy as np
import torch
from tarn_roads.experiments.half import FineUNet
from tarn_roads.model import UNet
from tarn_roads.utils.terrain import CHANNELS, double, halve


def test_doubling_and_halving_keep_a_slope_in_place() -> None:
    rows, columns = np.mgrid[0:20, 0:30].astype(np.float32)
    slope = 0.3 * rows + 0.1 * columns
    assert np.allclose(halve(double(slope))[1:-1, 1:-1], slope[1:-1, 1:-1], atol=1e-4)


def test_extra_layers_start_out_changing_nothing() -> None:
    unet = UNet().eval()
    coarse, fine = torch.randn(1, CHANNELS, 64, 64), torch.randn(1, CHANNELS, 128, 128)
    with torch.inference_mode():
        plain = unet(coarse)
        assert torch.allclose(FineUNet(unet).eval()(coarse, fine), plain, atol=1e-5)
