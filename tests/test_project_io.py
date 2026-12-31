"""Tests for monolithic .peproj project save/load and MainWindow integration."""

from __future__ import annotations

import json
import os
from pathlib import Path
import zipfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pymupdf as fitz
import numpy as np
from PIL import Image
import pytest
from PySide6.QtWidgets import QApplication

from printed_edges.geometry import PT_PER_INCH, PT_PER_MM
from printed_edges.models import (
    ArtworkMode,
    BleedConfig,
    BlendMode,
    BookConfig,
    ColorOrigin,
    CoverArtMode,
    EdgeImageConfig,
    FitMode,
    ThicknessMode,
    Unit,
)
from printed_edges.pdf_processor import export_pdf
from printed_edges.project_io import (
    MANIFEST_FILENAME,
    UiState,
    load_project,
    save_project,
)
from printed_edges.sampler import build_cover_textures, build_edge_textures
from printed_edges.ui.main_window import MainWindow


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _make_sample_pdf(path: Path, pages: int = 8) -> bytes:
    doc = fitz.open()
    for i in range(pages):
        page = doc.new_page(width=6.0 * PT_PER_INCH, height=9.0 * PT_PER_INCH)
        page.insert_text((72, 72), f"Page {i + 1}", fontsize=16)
    doc.save(str(path))
    doc.close()
    return path.read_bytes()


def _make_sample_image(path: Path, color: tuple[int, int, int], size=(64, 96)) -> bytes:
    arr = np.full((size[1], size[0], 3), color, dtype=np.uint8)
    Image.fromarray(arr, mode="RGB").save(str(path))
    return path.read_bytes()


def test_monolithic_roundtrip_after_deleting_originals(tmp_path: Path) -> None:
    src_dir = tmp_path / "originals"
    src_dir.mkdir()
    pdf_path = src_dir / "my_novel.pdf"
    wrap_path = src_dir / "nebula_wrap.png"
    cover_path = src_dir / "front_cover.jpg"

    pdf_bytes = _make_sample_pdf(pdf_path, pages=6)
    wrap_bytes = _make_sample_image(wrap_path, (30, 140, 220))
    cover_bytes = _make_sample_image(cover_path, (200, 60, 80))

    cfg = BookConfig(
        pdf_path=str(pdf_path),
        total_pages=6,
        page_width_pt=6.0 * PT_PER_INCH,
        page_height_pt=9.0 * PT_PER_INCH,
        book_thickness_pt=25.0 * PT_PER_MM,
        thickness_mode=ThicknessMode.SHEET,
        sheet_thickness_pt=0.12 * PT_PER_MM,
        unit=Unit.MM,
        bleed=BleedConfig(
            top_pt=3.0 * PT_PER_MM,
            bottom_pt=3.0 * PT_PER_MM,
            outer_pt=3.0 * PT_PER_MM,
            inner_pt=0.0,
            inward_depth_pt=2.0 * PT_PER_MM,
            color_origin=ColorOrigin.EDGE,
            adjust_margins=True,
            margin_top_pt=3.0 * PT_PER_MM,
            margin_bottom_pt=3.0 * PT_PER_MM,
            margin_outer_pt=3.0 * PT_PER_MM,
            margin_inner_pt=0.0,
        ),
        artwork_mode=ArtworkMode.SINGLE_WRAPAROUND,
        wraparound=EdgeImageConfig(
            path=str(wrap_path),
            fit_mode=FitMode.FIT_WIDTH,
            offset_y=-0.35,
            rotate_90=90,
            flip_h=True,
            flip_v=False,
        ),
        # Reuse the exact same image in another slot to verify content deduplication
        fore_edge=EdgeImageConfig(path=str(wrap_path)),
        cover_art_mode=CoverArtMode.SEPARATE,
        front_cover=EdgeImageConfig(
            path=str(cover_path),
            fit_mode=FitMode.FIT_HEIGHT,
            offset_x=0.4,
            rotate_90=180,
            flip_h=False,
            flip_v=True,
        ),
        blend_mode=BlendMode.BEHIND,
        first_page_is_verso=True,
        rtl_binding=True,
        start_page=2,
        end_page=5,
        export_dpi=600,
    )
    ui = UiState(
        camera_yaw=-120.5,
        camera_pitch=33.0,
        camera_zoom=1.75,
        render_bg_index=6,
        render_custom_bg_hex="#123456",
        render_res_index=2,
        preview_page_index=3,
        show_nominal_cut=False,
        show_inward_depth=True,
    )

    proj_path = tmp_path / "novel_project.peproj"
    save_project(str(proj_path), cfg, ui)

    # Verify deduplication in archive: only 2 image blobs stored even though 3 slots have images
    with zipfile.ZipFile(proj_path, "r") as zf:
        img_members = [n for n in zf.namelist() if n.startswith("assets/images/")]
        assert len(img_members) == 2

    # Delete ALL original files before loading
    pdf_path.unlink()
    wrap_path.unlink()
    cover_path.unlink()
    assert not pdf_path.exists()
    assert not wrap_path.exists()
    assert not cover_path.exists()

    loaded = load_project(str(proj_path))
    try:
        lc = loaded.config
        assert lc.pdf_path is not None
        assert os.path.basename(lc.pdf_path) == "my_novel.pdf"
        assert Path(lc.pdf_path).read_bytes() == pdf_bytes

        assert lc.wraparound.path is not None
        assert os.path.basename(lc.wraparound.path) == "nebula_wrap.png"
        assert Path(lc.wraparound.path).read_bytes() == wrap_bytes
        assert lc.wraparound.fit_mode is FitMode.FIT_WIDTH
        assert lc.wraparound.offset_y == pytest.approx(-0.35)
        assert lc.wraparound.rotate_90 == 90
        assert lc.wraparound.flip_h is True
        assert lc.wraparound.flip_v is False

        assert lc.fore_edge.path is not None
        assert Path(lc.fore_edge.path).read_bytes() == wrap_bytes

        assert lc.front_cover.path is not None
        assert os.path.basename(lc.front_cover.path) == "front_cover.jpg"
        assert Path(lc.front_cover.path).read_bytes() == cover_bytes
        assert lc.front_cover.fit_mode is FitMode.FIT_HEIGHT
        assert lc.front_cover.offset_x == pytest.approx(0.4)
        assert lc.front_cover.rotate_90 == 180
        assert lc.front_cover.flip_v is True

        assert lc.unit is Unit.MM
        assert lc.thickness_mode is ThicknessMode.SHEET
        assert lc.sheet_thickness_pt == pytest.approx(0.12 * PT_PER_MM)
        assert lc.bleed.color_origin is ColorOrigin.EDGE
        assert lc.bleed.adjust_margins is True
        assert lc.bleed.margin_top_pt == pytest.approx(3.0 * PT_PER_MM)
        assert lc.blend_mode is BlendMode.BEHIND
        assert lc.first_page_is_verso is True
        assert lc.rtl_binding is True
        assert lc.start_page == 2
        assert lc.end_page == 5
        assert lc.export_dpi == 600
        assert loaded.ui_state == ui

        # Verify downstream rendering & PDF export work completely from embedded assets
        edge_tex = build_edge_textures(lc, dpi=72)
        assert edge_tex.has_any
        cover_tex = build_cover_textures(lc, dpi=72)
        assert cover_tex.front is not None

        out_pdf = tmp_path / "exported.pdf"
        export_pdf(lc, edge_tex, str(out_pdf))
        assert out_pdf.is_file() and out_pdf.stat().st_size > 0
    finally:
        loaded.cleanup()


def test_mainwindow_save_load_and_resave_full_state(
    qapp: QApplication, tmp_path: Path
) -> None:
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    pdf_path = src_dir / "book_interior.pdf"
    top_img = src_dir / "top.png"
    fore_img = src_dir / "fore.png"
    bot_img = src_dir / "bottom.png"
    cover_wrap = src_dir / "cover_wrap.png"

    _make_sample_pdf(pdf_path, pages=10)
    _make_sample_image(top_img, (255, 0, 0))
    _make_sample_image(fore_img, (0, 255, 0))
    _make_sample_image(bot_img, (0, 0, 255))
    _make_sample_image(cover_wrap, (240, 200, 40), size=(128, 96))

    win1 = MainWindow()
    win1._load_pdf(str(pdf_path))
    # Configure non-default state across all controls
    win1.controls.unit_combo.setCurrentIndex(1)  # MM
    win1.controls.thickness_sheet_radio.setChecked(True)
    win1.controls.thickness_spin.setValue(0.15)  # 0.15 mm/sheet
    win1.controls.color_from_edge_radio.setChecked(True)
    win1.controls.inward_spin.setValue(2.5)
    win1.controls.blend_combo.setCurrentIndex(2)  # Overwrite
    win1.controls.bleed_top_spin.setValue(3.5)
    win1.controls.bleed_bottom_spin.setValue(4.0)
    win1.controls.bleed_outer_spin.setValue(3.2)
    win1.controls.bleed_inner_spin.setValue(1.0)
    win1.controls.adjust_margins_check.setChecked(True)
    win1.controls.margin_top_spin.setValue(3.0)
    win1.controls.margin_bottom_spin.setValue(3.0)
    win1.controls.margin_outer_spin.setValue(2.5)
    win1.controls.margin_inner_spin.setValue(-0.5)
    win1.controls.verso_first_check.setChecked(True)
    win1.controls.rtl_check.setChecked(True)
    win1.controls.start_page_spin.setValue(2)
    win1.controls.end_page_spin.setValue(9)
    win1.controls.dpi_combo.setCurrentIndex(2)  # 600 DPI

    win1.controls.three_radio.setChecked(True)
    win1.controls.top_ctrl.set_config(
        EdgeImageConfig(
            path=str(top_img),
            fit_mode=FitMode.FIT_WIDTH,
            offset_y=0.25,
            rotate_90=90,
            flip_h=True,
        )
    )
    win1.controls.fore_ctrl.set_config(
        EdgeImageConfig(
            path=str(fore_img),
            fit_mode=FitMode.FIT_HEIGHT,
            offset_x=-0.5,
            rotate_90=270,
            flip_v=True,
        )
    )
    win1.controls.bottom_ctrl.set_config(EdgeImageConfig(path=str(bot_img)))

    win1.controls.cover_wrap_radio.setChecked(True)
    win1.controls.cover_wrap_ctrl.set_config(EdgeImageConfig(path=str(cover_wrap)))

    win1.book_preview.apply_view_state(
        yaw=-75.0,
        pitch=18.5,
        zoom=1.4,
        bg_index=6,
        custom_bg_hex="#336699",
        res_index=3,
        show_wireframe=False,
    )
    win1.page_preview.set_guides_state(False, True)
    win1.page_preview.set_current_page_index(4)
    qapp.processEvents()

    proj_path = tmp_path / "my_book.peproj"
    assert win1.save_project_file(str(proj_path))
    expected_cfg = win1.controls.build_config()
    win1.close()

    # Delete original files so only the .peproj exists
    for p in (pdf_path, top_img, fore_img, bot_img, cover_wrap):
        p.unlink()

    # Open in a brand-new MainWindow
    win2 = MainWindow()
    assert win2.load_project_file(str(proj_path))
    qapp.processEvents()

    restored = win2.controls.build_config()
    assert restored.unit is Unit.MM
    assert restored.total_pages == 10
    assert restored.thickness_mode is ThicknessMode.SHEET
    assert restored.sheet_thickness_pt == pytest.approx(expected_cfg.sheet_thickness_pt, rel=1e-3)
    assert restored.book_thickness_pt == pytest.approx(expected_cfg.book_thickness_pt, rel=1e-3)
    assert restored.bleed.color_origin is ColorOrigin.EDGE
    assert restored.bleed.adjust_margins is True
    assert restored.bleed.margin_top_pt == pytest.approx(expected_cfg.bleed.margin_top_pt, rel=1e-3)
    assert restored.bleed.margin_outer_pt == pytest.approx(expected_cfg.bleed.margin_outer_pt, rel=1e-3)
    assert restored.bleed.margin_inner_pt == pytest.approx(expected_cfg.bleed.margin_inner_pt, rel=1e-3)
    assert restored.bleed.top_pt == pytest.approx(expected_cfg.bleed.top_pt, rel=1e-3)
    assert restored.bleed.bottom_pt == pytest.approx(expected_cfg.bleed.bottom_pt, rel=1e-3)
    assert restored.bleed.outer_pt == pytest.approx(expected_cfg.bleed.outer_pt, rel=1e-3)
    assert restored.bleed.inner_pt == pytest.approx(expected_cfg.bleed.inner_pt, rel=1e-3)
    assert restored.bleed.inward_depth_pt == pytest.approx(expected_cfg.bleed.inward_depth_pt, rel=1e-3)
    assert restored.blend_mode is BlendMode.OVERWRITE
    assert restored.first_page_is_verso is True
    assert restored.rtl_binding is True
    assert restored.start_page == 2
    assert restored.end_page == 9
    assert restored.export_dpi == 600
    assert restored.artwork_mode is ArtworkMode.THREE_EDGES
    assert restored.cover_art_mode is CoverArtMode.WRAPAROUND

    assert restored.top_edge.path is not None and os.path.basename(restored.top_edge.path) == "top.png"
    assert restored.top_edge.fit_mode is FitMode.FIT_WIDTH
    assert restored.top_edge.offset_y == pytest.approx(0.25)
    assert restored.top_edge.rotate_90 == 90
    assert restored.top_edge.flip_h is True

    assert restored.fore_edge.path is not None and os.path.basename(restored.fore_edge.path) == "fore.png"
    assert restored.fore_edge.fit_mode is FitMode.FIT_HEIGHT
    assert restored.fore_edge.offset_x == pytest.approx(-0.5)
    assert restored.fore_edge.rotate_90 == 270
    assert restored.fore_edge.flip_v is True

    assert restored.bottom_edge.path is not None and os.path.basename(restored.bottom_edge.path) == "bottom.png"
    assert restored.cover_wraparound.path is not None and os.path.basename(restored.cover_wraparound.path) == "cover_wrap.png"

    assert win2.book_preview.view_state() == (-75.0, 18.5, 1.4, 6, "#336699", 3, False)
    assert win2.page_preview.guides_state() == (False, True)
    assert win2.page_preview.current_page_index() == 4
    assert "my_book.peproj" in win2.windowTitle()

    # Suggested export path should point to the project directory, NOT the temp dir
    suggested = win2._suggest_output_path("_painted_edges.pdf", "painted_edges.pdf")
    assert Path(suggested) == tmp_path / "book_interior_painted_edges.pdf"

    # Re-saving over the SAME .peproj file (even though originals are gone) must succeed
    assert win2.save_project_file(str(proj_path))
    win2.close()

    # Reload once more to verify the overwritten archive is intact
    win3 = MainWindow()
    assert win3.load_project_file(str(proj_path))
    assert win3.controls.build_config().total_pages == 10
    assert win3.controls.build_config().top_edge.path is not None
    win3.close()


def test_loading_no_pdf_project_clears_existing_pdf(
    qapp: QApplication, tmp_path: Path
) -> None:
    # Save a project with NO PDF loaded
    win_empty = MainWindow()
    empty_proj = tmp_path / "no_pdf.peproj"
    assert win_empty.save_project_file(str(empty_proj))
    win_empty.close()

    # Load a PDF in another window, then load the no-PDF project
    pdf_path = tmp_path / "existing.pdf"
    _make_sample_pdf(pdf_path, pages=4)
    win = MainWindow()
    win._load_pdf(str(pdf_path))
    assert win.controls.build_config().pdf_path is not None
    assert win.controls.export_btn.isEnabled()

    assert win.load_project_file(str(empty_proj))
    assert win.controls.build_config().pdf_path is None
    assert win.controls.build_config().total_pages == 0
    assert not win.controls.export_btn.isEnabled()
    win.close()


def test_invalid_project_files_raise_clear_errors(tmp_path: Path) -> None:
    not_zip = tmp_path / "bad.peproj"
    not_zip.write_text("not a zip archive", encoding="utf-8")
    with pytest.raises(ValueError, match="Not a valid"):
        load_project(str(not_zip))

    missing_manifest = tmp_path / "no_manifest.peproj"
    with zipfile.ZipFile(missing_manifest, "w") as zf:
        zf.writestr("hello.txt", "world")
    with pytest.raises(ValueError, match="missing project.json"):
        load_project(str(missing_manifest))

    future_version = tmp_path / "future.peproj"
    with zipfile.ZipFile(future_version, "w") as zf:
        zf.writestr(
            MANIFEST_FILENAME,
            json.dumps({"format_version": 999, "book_config": {}}),
        )
    with pytest.raises(ValueError, match="Unsupported project format version"):
        load_project(str(future_version))

    # Missing source file on save
    with pytest.raises(FileNotFoundError, match="source PDF not found"):
        save_project(
            str(tmp_path / "fail.peproj"),
            BookConfig(pdf_path=str(tmp_path / "nonexistent.pdf")),
        )
