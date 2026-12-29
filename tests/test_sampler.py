"""Unit tests for image fitting, cropping, wraparound slicing, and sheet stripping."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image

from printed_edges.models import ArtworkMode, BookConfig, EdgeImageConfig, FitMode
from printed_edges.sampler import (
    build_edge_textures,
    extract_page_strips,
    fit_and_sample_image,
)


def test_fit_modes_cropping() -> None:
    # Wide 200x100 image: left half red, right half blue
    arr = np.zeros((100, 200, 3), dtype=np.uint8)
    arr[:, :100] = [255, 0, 0]
    arr[:, 100:] = [0, 0, 255]
    img = Image.fromarray(arr, mode="RGB")

    # Fit Height into a square 1:1 target -> crops width (centered = half red, half blue)
    center = fit_and_sample_image(img, 1.0, 1.0, 20, 20, FitMode.FIT_HEIGHT, offset_x=0.0)
    assert center[10, 2, 0] > 200  # left is red
    assert center[10, 17, 2] > 200  # right is blue

    # Pan all the way left (-1.0) -> all red
    left = fit_and_sample_image(img, 1.0, 1.0, 20, 20, FitMode.FIT_HEIGHT, offset_x=-1.0)
    assert left[:, :, 0].mean() > 240
    assert left[:, :, 2].mean() < 15

    # Pan all the way right (+1.0) -> all blue
    right = fit_and_sample_image(img, 1.0, 1.0, 20, 20, FitMode.FIT_HEIGHT, offset_x=1.0)
    assert right[:, :, 2].mean() > 240
    assert right[:, :, 0].mean() < 15


def test_single_wraparound_corner_continuity(tmp_path: Path) -> None:
    # Build a smooth vertical gradient wraparound image so seams must match continuously
    h, w = 300, 40
    arr = np.zeros((h, w, 3), dtype=np.uint8)
    arr[:, :, 0] = np.linspace(0, 255, h, dtype=np.uint8)[:, None]
    arr[:, :, 1] = np.linspace(0, 255, w, dtype=np.uint8)[None, :]
    img_path = tmp_path / "wrap.png"
    Image.fromarray(arr, mode="RGB").save(img_path)

    cfg = BookConfig(
        total_pages=20,  # 10 sheets
        page_width_pt=441.0,
        page_height_pt=666.0,
        book_thickness_pt=72.0,
        artwork_mode=ArtworkMode.SINGLE_WRAPAROUND,
        wraparound=EdgeImageConfig(path=str(img_path), fit_mode=FitMode.STRETCH),
    )
    tex = build_edge_textures(cfg, dpi=36)
    assert tex.top is not None and tex.fore is not None and tex.bottom is not None
    assert tex.fore.shape[1] == 10

    # Check recto (fore on right) & verso (fore on left) corner continuity on sheet 4
    r_top, r_fore, r_bot = extract_page_strips(tex, 4, "right")
    v_top, v_fore, v_bot = extract_page_strips(tex, 4, "left")
    assert r_top is not None and r_fore is not None and r_bot is not None
    assert v_top is not None and v_fore is not None and v_bot is not None

    # Recto: right end of top strip meets top of fore-edge
    assert np.allclose(r_top[-1], r_fore[0], atol=5)
    # Recto: right end of bottom strip meets bottom of fore-edge
    assert np.allclose(r_bot[-1], r_fore[-1], atol=5)
    # Verso: left end of top strip meets top of fore-edge
    assert np.allclose(v_top[0], v_fore[0], atol=5)
    # Verso: left end of bottom strip meets bottom of fore-edge
    assert np.allclose(v_bot[0], v_fore[-1], atol=5)
    # Verso top strip is exact horizontal mirror of recto top strip
    assert np.array_equal(v_top, r_top[::-1])
    assert np.array_equal(v_bot, r_bot[::-1])
