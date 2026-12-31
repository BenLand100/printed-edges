"""End-to-end tests for PDF inspection, rendering, bleed expansion, and export."""

from __future__ import annotations

from pathlib import Path

import pymupdf as fitz
import numpy as np
from PIL import Image

from printed_edges.models import (
    ArtworkMode,
    BleedConfig,
    BlendMode,
    BookConfig,
    ColorOrigin,
    EdgeImageConfig,
)
from printed_edges.pdf_processor import export_pdf, inspect_pdf, render_page_preview
from printed_edges.sampler import build_edge_textures


def _make_sample_pdf(path: Path, pages: int = 4, w: float = 200.0, h: float = 300.0) -> None:
    doc = fitz.open()
    for i in range(pages):
        page = doc.new_page(width=w, height=h)
        page.insert_text((60, 150), f"Page {i + 1}", fontsize=18, color=(0, 0, 0))
    doc.save(str(path))
    doc.close()


def _make_solid_image(path: Path, rgb: tuple[int, int, int]) -> None:
    arr = np.full((64, 32, 3), rgb, dtype=np.uint8)
    Image.fromarray(arr, mode="RGB").save(path)


def test_export_three_edges_with_existing_bleed(tmp_path: Path) -> None:
    pdf_in = tmp_path / "book.pdf"
    pdf_out = tmp_path / "book_out.pdf"
    _make_sample_pdf(pdf_in, pages=4, w=200.0, h=300.0)

    top_img = tmp_path / "top.png"
    fore_img = tmp_path / "fore.png"
    bot_img = tmp_path / "bot.png"
    _make_solid_image(top_img, (255, 0, 0))    # Red top
    _make_solid_image(fore_img, (0, 255, 0))   # Green fore-edge
    _make_solid_image(bot_img, (0, 0, 255))    # Blue bottom

    info = inspect_pdf(str(pdf_in))
    assert info.total_pages == 4

    cfg = BookConfig(
        pdf_path=str(pdf_in),
        total_pages=info.total_pages,
        page_width_pt=info.page_width_pt,
        page_height_pt=info.page_height_pt,
        book_thickness_pt=36.0,
        bleed=BleedConfig(
            top_pt=10.0,
            bottom_pt=10.0,
            outer_pt=10.0,
            inner_pt=0.0,
            inward_depth_pt=10.0,
        ),
        artwork_mode=ArtworkMode.THREE_EDGES,
        top_edge=EdgeImageConfig(path=str(top_img)),
        fore_edge=EdgeImageConfig(path=str(fore_img)),
        bottom_edge=EdgeImageConfig(path=str(bot_img)),
        blend_mode=BlendMode.MULTIPLY,
    )
    textures = build_edge_textures(cfg, dpi=72)
    export_pdf(cfg, textures, str(pdf_out))

    with fitz.open(str(pdf_out)) as out_doc:
        assert len(out_doc) == 4
        # Page 1 (recto): fore-edge is on the RIGHT
        p0 = out_doc[0].get_pixmap(dpi=72, alpha=False)
        arr0 = np.frombuffer(p0.samples, dtype=np.uint8).reshape(p0.height, p0.width, 3)
        assert arr0[5, 100, 0] > 230 and arr0[5, 100, 1] < 20      # Top edge = Red
        assert arr0[150, -5, 1] > 230 and arr0[150, -5, 0] < 20    # Right fore-edge = Green
        assert arr0[-5, 100, 2] > 230 and arr0[-5, 100, 0] < 20    # Bottom edge = Blue
        assert arr0[150, 5, :].min() > 240                          # Left spine = untouched white
        assert arr0[150, 100, :].min() > 240                        # Page center = untouched white

        # Page 2 (verso): fore-edge is on the LEFT
        p1 = out_doc[1].get_pixmap(dpi=72, alpha=False)
        arr1 = np.frombuffer(p1.samples, dtype=np.uint8).reshape(p1.height, p1.width, 3)
        assert arr1[150, 5, 1] > 230 and arr1[150, 5, 0] < 20      # Left fore-edge = Green
        assert arr1[150, -5, :].min() > 240                         # Right spine = untouched white


def test_add_bleed_mode_expands_pages(tmp_path: Path) -> None:
    pdf_in = tmp_path / "nobleed.pdf"
    _make_sample_pdf(pdf_in, pages=2, w=200.0, h=300.0)
    wrap_img = tmp_path / "wrap.png"
    _make_solid_image(wrap_img, (200, 100, 50))

    cfg = BookConfig(
        pdf_path=str(pdf_in),
        total_pages=2,
        page_width_pt=200.0,
        page_height_pt=300.0,
        book_thickness_pt=18.0,
        bleed=BleedConfig(
            top_pt=10.0,
            bottom_pt=10.0,
            outer_pt=12.0,
            inner_pt=0.0,
            inward_depth_pt=6.0,
            adjust_margins=True,
            margin_top_pt=10.0,
            margin_bottom_pt=10.0,
            margin_outer_pt=12.0,
            margin_inner_pt=0.0,
        ),
        artwork_mode=ArtworkMode.SINGLE_WRAPAROUND,
        wraparound=EdgeImageConfig(path=str(wrap_img)),
    )
    textures = build_edge_textures(cfg, dpi=72)
    with fitz.open(str(pdf_in)) as src_doc:
        arr, boxes = render_page_preview(src_doc, 0, cfg, textures, dpi=72)
    assert boxes.output_w_pt == 212.0
    assert boxes.output_h_pt == 320.0
    assert arr.shape[1] == 212
    assert arr.shape[0] == 320
    # Outer right bleed strip should be painted with (200, 100, 50)
    assert abs(int(arr[160, -4, 0]) - 200) <= 5
    assert abs(int(arr[160, -4, 1]) - 100) <= 5
    assert abs(int(arr[160, -4, 2]) - 50) <= 5


def test_no_bleed_inward_only_keeps_page_size(tmp_path: Path) -> None:
    pdf_in = tmp_path / "nobleed_inward.pdf"
    _make_sample_pdf(pdf_in, pages=2, w=200.0, h=300.0)
    wrap_img = tmp_path / "wrap.png"
    _make_solid_image(wrap_img, (200, 100, 50))

    cfg = BookConfig(
        pdf_path=str(pdf_in),
        total_pages=2,
        page_width_pt=200.0,
        page_height_pt=300.0,
        book_thickness_pt=18.0,
        bleed=BleedConfig(
            top_pt=10.0,
            bottom_pt=10.0,
            outer_pt=12.0,
            inner_pt=5.0,
            inward_depth_pt=8.0,
            color_origin=ColorOrigin.EDGE,
            adjust_margins=False,
        ),
        artwork_mode=ArtworkMode.SINGLE_WRAPAROUND,
        wraparound=EdgeImageConfig(path=str(wrap_img)),
    )
    textures = build_edge_textures(cfg, dpi=72)
    with fitz.open(str(pdf_in)) as src_doc:
        arr, boxes = render_page_preview(src_doc, 0, cfg, textures, dpi=72)
    assert boxes.output_w_pt == 200.0
    assert boxes.output_h_pt == 300.0
    assert arr.shape[1] == 200
    assert arr.shape[0] == 300
    # Inside right edge (within inward_depth_pt=8) should be painted
    assert abs(int(arr[150, -4, 0]) - 200) <= 5
    assert abs(int(arr[150, -4, 1]) - 100) <= 5
    assert abs(int(arr[150, -4, 2]) - 50) <= 5
    # Further inside (beyond 8pt) and left spine should remain white
    assert arr[150, -20, :].min() > 240
    assert arr[150, 4, :].min() > 240


def test_add_bleed_fractional_mm_trimbox_in_mediabox(tmp_path: Path) -> None:
    """Fractional pt values (e.g. mm bleed with 0 inner bleed on verso) must not raise
    'TrimBox not in MediaBox' due to PyMuPDF float32 MediaBox rounding."""
    from printed_edges.geometry import to_pt
    from printed_edges.models import Unit

    pdf_in = tmp_path / "fractional.pdf"
    pdf_out = tmp_path / "fractional_out.pdf"
    _make_sample_pdf(pdf_in, pages=2, w=432.0, h=648.0)
    wrap_img = tmp_path / "wrap.png"
    _make_solid_image(wrap_img, (180, 90, 45))

    bleed_3mm = to_pt(3.0, Unit.MM)
    cfg = BookConfig(
        pdf_path=str(pdf_in),
        total_pages=2,
        page_width_pt=432.0,
        page_height_pt=648.0,
        book_thickness_pt=18.0,
        bleed=BleedConfig(
            top_pt=bleed_3mm,
            bottom_pt=bleed_3mm,
            outer_pt=bleed_3mm,
            inner_pt=0.0,
            inward_depth_pt=to_pt(2.0, Unit.MM),
            adjust_margins=True,
            margin_top_pt=bleed_3mm,
            margin_bottom_pt=bleed_3mm,
            margin_outer_pt=bleed_3mm,
            margin_inner_pt=0.0,
        ),
        artwork_mode=ArtworkMode.SINGLE_WRAPAROUND,
        wraparound=EdgeImageConfig(path=str(wrap_img)),
    )
    textures = build_edge_textures(cfg, dpi=72)
    export_pdf(cfg, textures, str(pdf_out))

    with fitz.open(str(pdf_out)) as out_doc:
        assert len(out_doc) == 2
        for page in out_doc:
            assert page.trimbox in page.mediabox
            assert abs(page.trimbox.width - 432.0) < 0.01
            assert abs(page.trimbox.height - 648.0) < 0.01
