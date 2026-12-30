"""Unit tests for image fitting, cropping, wraparound slicing, and sheet stripping."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image

from printed_edges.models import (
    ArtworkMode,
    BookConfig,
    CoverArtMode,
    EdgeImageConfig,
    FitMode,
)
from printed_edges.sampler import (
    build_cover_textures,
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


def test_cover_textures_none_wraparound_and_separate(tmp_path: Path) -> None:
    # None mode returns empty CoverTextures
    cfg_none = BookConfig(cover_art_mode=CoverArtMode.NONE)
    tex_none = build_cover_textures(cfg_none, dpi=36)
    assert not tex_none.has_any

    # Wraparound mode: smooth horizontal gradient (Back -> Spine -> Front)
    h, w = 100, 300
    arr = np.zeros((h, w, 3), dtype=np.uint8)
    arr[:, :, 0] = np.linspace(0, 255, w, dtype=np.uint8)[None, :]
    wrap_path = tmp_path / "cover_wrap.png"
    Image.fromarray(arr, mode="RGB").save(wrap_path)

    cfg_wrap = BookConfig(
        page_width_pt=441.0,
        page_height_pt=666.0,
        book_thickness_pt=72.0,
        cover_art_mode=CoverArtMode.WRAPAROUND,
        cover_wraparound=EdgeImageConfig(path=str(wrap_path), fit_mode=FitMode.STRETCH),
    )
    tex_wrap = build_cover_textures(cfg_wrap, dpi=36)
    assert tex_wrap.front is not None
    assert tex_wrap.spine is not None
    assert tex_wrap.back is not None
    # Back right edge meets spine left edge; spine right edge meets front left edge
    assert np.allclose(tex_wrap.back[:, -1], tex_wrap.spine[:, 0], atol=5)
    assert np.allclose(tex_wrap.spine[:, -1], tex_wrap.front[:, 0], atol=5)

    # Separate mode: distinct solid colors for front, spine, back
    for name, rgb in [
        ("front.png", (255, 0, 0)),
        ("spine.png", (0, 255, 0)),
        ("back.png", (0, 0, 255)),
    ]:
        Image.fromarray(np.full((32, 32, 3), rgb, dtype=np.uint8), mode="RGB").save(
            tmp_path / name
        )

    cfg_sep = BookConfig(
        page_width_pt=441.0,
        page_height_pt=666.0,
        book_thickness_pt=72.0,
        cover_art_mode=CoverArtMode.SEPARATE,
        front_cover=EdgeImageConfig(path=str(tmp_path / "front.png")),
        spine_cover=EdgeImageConfig(path=str(tmp_path / "spine.png")),
        back_cover=EdgeImageConfig(path=str(tmp_path / "back.png")),
    )
    tex_sep = build_cover_textures(cfg_sep, dpi=36)
    assert tex_sep.front is not None and tex_sep.front[:, :, 0].mean() > 240
    assert tex_sep.spine is not None and tex_sep.spine[:, :, 1].mean() > 240
    assert tex_sep.back is not None and tex_sep.back[:, :, 2].mean() > 240
