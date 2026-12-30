"""UI tests for ControlsPanel and MainWindow layout and bleed behavior."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pytest
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication, QGroupBox, QSplitter

from printed_edges.geometry import PT_PER_INCH
from printed_edges.models import CoverArtMode
from printed_edges.pdf_processor import PdfInfo
from printed_edges.sampler import CoverTextures, EdgeTextures
from printed_edges.ui.book_preview import BookBlockPreviewWidget
from printed_edges.ui.controls_panel import ControlsPanel
from printed_edges.ui.main_window import MainWindow


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_splitter_allows_wider_settings_panel(qapp: QApplication) -> None:
    win = MainWindow()
    win.resize(1400, 800)
    win.show()
    qapp.processEvents()

    splitter = win.centralWidget()
    assert isinstance(splitter, QSplitter)
    assert splitter.count() == 3

    # Settings side should not be capped at 460px
    assert win.controls.maximumWidth() > 460
    splitter.setSizes([650, 375, 375])
    qapp.processEvents()
    assert splitter.sizes()[0] >= 600
    win.close()


def test_section3_artwork_dynamically_resizes_vertically(qapp: QApplication) -> None:
    panel = ControlsPanel()
    panel.show()
    qapp.processEvents()

    art_group = next(
        gb for gb in panel.findChildren(QGroupBox) if "Edge Artwork" in gb.title()
    )
    h_single = art_group.sizeHint().height()

    panel.three_radio.setChecked(True)
    qapp.processEvents()
    h_three = art_group.sizeHint().height()

    assert h_three > h_single + 100

    panel.single_radio.setChecked(True)
    qapp.processEvents()
    h_single_again = art_group.sizeHint().height()
    assert h_single_again == h_single
    panel.close()


def test_section2_order_and_add_bleed_behavior(qapp: QApplication) -> None:
    panel = ControlsPanel()
    panel.show()
    qapp.processEvents()

    form = panel._dim_form
    caliper_row, _ = form.getWidgetPosition(panel.caliper_label)
    inward_row, _ = form.getWidgetPosition(panel.inward_spin)
    blend_row, _ = form.getWidgetPosition(panel.blend_combo)
    has_bleed_row, _ = form.getWidgetPosition(panel.has_bleed_check)
    add_bleed_row, _ = form.getWidgetPosition(panel.add_bleed_check)
    top_bleed_row, _ = form.getWidgetPosition(panel.bleed_top_spin)

    assert caliper_row < inward_row < blend_row < has_bleed_row < add_bleed_row < top_bleed_row

    # Default: pdf_has_bleed is checked -> add_bleed hidden, bleed spins enabled
    assert panel.has_bleed_check.isChecked()
    assert panel.add_bleed_check.isChecked()
    assert not panel.add_bleed_check.isVisible()
    for spin in (
        panel.bleed_top_spin,
        panel.bleed_bottom_spin,
        panel.bleed_outer_spin,
        panel.bleed_inner_spin,
    ):
        assert spin.isEnabled()

    # Uncheck pdf_has_bleed -> add_bleed visible (default checked), bleed spins enabled
    panel.has_bleed_check.setChecked(False)
    qapp.processEvents()
    assert panel.add_bleed_check.isVisible()
    assert panel.add_bleed_check.isChecked()
    assert panel.bleed_top_spin.isEnabled()
    cfg = panel.build_config()
    assert not cfg.bleed.pdf_has_bleed
    assert cfg.bleed.add_bleed

    # Uncheck add_bleed -> bleed spins disabled
    panel.add_bleed_check.setChecked(False)
    qapp.processEvents()
    for spin in (
        panel.bleed_top_spin,
        panel.bleed_bottom_spin,
        panel.bleed_outer_spin,
        panel.bleed_inner_spin,
    ):
        assert not spin.isEnabled()
    cfg = panel.build_config()
    assert not cfg.bleed.pdf_has_bleed
    assert not cfg.bleed.add_bleed

    # Re-check pdf_has_bleed -> add_bleed hidden, bleed spins re-enabled
    panel.has_bleed_check.setChecked(True)
    qapp.processEvents()
    assert not panel.add_bleed_check.isVisible()
    assert panel.bleed_top_spin.isEnabled()
    panel.close()


def test_export_total_pdf_size_label(qapp: QApplication) -> None:
    panel = ControlsPanel()
    panel.show()
    qapp.processEvents()

    assert panel.pdf_size_label.text() == "Total PDF Size: —"
    assert panel.cut_size_label.text() == "After Cut Size: —"

    info = PdfInfo(
        path="/tmp/book.pdf",
        total_pages=100,
        page_width_pt=6.0 * PT_PER_INCH,
        page_height_pt=9.0 * PT_PER_INCH,
    )
    panel.set_pdf_info(info)
    qapp.processEvents()

    # PDF already includes bleed (default 0.125 in top/bot/outer) -> size unchanged, cut inset
    assert panel.pdf_size_label.text() == "Total PDF Size: 6.000 × 9.000 → 6.000 × 9.000 in"
    assert panel.cut_size_label.text() == "After Cut Size: 5.875 × 8.750 in"

    # Uncheck pdf_has_bleed (add_bleed is checked by default, 0.125 in top/bot/outer)
    panel.has_bleed_check.setChecked(False)
    qapp.processEvents()
    assert panel.pdf_size_label.text() == "Total PDF Size: 6.000 × 9.000 → 6.125 × 9.250 in"
    assert panel.cut_size_label.text() == "After Cut Size: 6.000 × 9.000 in"

    # Uncheck add_bleed -> size unchanged and cut is PDF edge
    panel.add_bleed_check.setChecked(False)
    qapp.processEvents()
    assert panel.pdf_size_label.text() == "Total PDF Size: 6.000 × 9.000 → 6.000 × 9.000 in"
    assert panel.cut_size_label.text() == "After Cut Size: 6.000 × 9.000 in"

    # Switch to mm
    panel.unit_combo.setCurrentIndex(1)
    qapp.processEvents()
    assert panel.pdf_size_label.text().endswith(" mm")
    assert panel.cut_size_label.text().endswith(" mm")
    panel.close()


def test_section3b_cover_art_modes_and_sizing(qapp: QApplication) -> None:
    panel = ControlsPanel()
    panel.show()
    qapp.processEvents()

    cover_group = next(
        gb for gb in panel.findChildren(QGroupBox) if "Cover Art" in gb.title()
    )

    # Default: None -> both selectors hidden
    assert panel.cover_none_radio.isChecked()
    assert not panel.cover_wrap_page.isVisible()
    assert not panel.cover_sep_page.isVisible()
    assert panel.build_config().cover_art_mode is CoverArtMode.NONE
    h_none = cover_group.sizeHint().height()

    # Wraparound -> wrap selector shown, height expands
    panel.cover_wrap_radio.setChecked(True)
    qapp.processEvents()
    assert panel.cover_wrap_page.isVisible()
    assert not panel.cover_sep_page.isVisible()
    assert panel.build_config().cover_art_mode is CoverArtMode.WRAPAROUND
    h_wrap = cover_group.sizeHint().height()
    assert h_wrap > h_none + 50

    # Separate -> 3 selectors shown, height expands further
    panel.cover_sep_radio.setChecked(True)
    qapp.processEvents()
    assert not panel.cover_wrap_page.isVisible()
    assert panel.cover_sep_page.isVisible()
    assert panel.build_config().cover_art_mode is CoverArtMode.SEPARATE
    h_sep = cover_group.sizeHint().height()
    assert h_sep > h_wrap + 100

    # Back to None -> contracts back to original height
    panel.cover_none_radio.setChecked(True)
    qapp.processEvents()
    assert not panel.cover_wrap_page.isVisible()
    assert not panel.cover_sep_page.isVisible()
    assert cover_group.sizeHint().height() == h_none
    panel.close()


def test_hd_render_backgrounds_and_cover_art(qapp: QApplication) -> None:
    widget = BookBlockPreviewWidget()
    widget.canvas.set_view(yaw=0.0, pitch=0.0, zoom=1.0)  # Face front cover head-on

    front_red = np.full((64, 48, 3), (220, 30, 30), dtype=np.uint8)
    covers = CoverTextures(front=front_red)

    # Preset dropdown includes Transparent, White, Warm Paper, Light Gray, Dark Studio, Black, Custom
    assert widget.bg_combo.count() == 7

    # Transparent background render
    img_t = widget.render_hd_image(
        width=640,
        height=480,
        background=None,
        trim_w_pt=432.0,
        trim_h_pt=648.0,
        thickness_pt=72.0,
        textures=EdgeTextures(),
        cover_textures=covers,
    )
    assert (img_t.width(), img_t.height()) == (640, 480)
    corner_t = img_t.pixelColor(2, 2)
    assert corner_t.alpha() == 0
    center_t = img_t.pixelColor(320, 240)
    assert center_t.alpha() == 255
    assert center_t.red() > 200 and center_t.green() < 50

    # Custom solid color background render
    custom_bg = QColor("#2a4d3e")
    img_c = widget.render_hd_image(
        width=640,
        height=480,
        background=custom_bg,
        trim_w_pt=432.0,
        trim_h_pt=648.0,
        thickness_pt=72.0,
        textures=EdgeTextures(),
        cover_textures=covers,
    )
    corner_c = img_c.pixelColor(2, 2)
    assert (corner_c.red(), corner_c.green(), corner_c.blue(), corner_c.alpha()) == (
        custom_bg.red(),
        custom_bg.green(),
        custom_bg.blue(),
        255,
    )
    center_c = img_c.pixelColor(320, 240)
    assert center_c.red() > 200 and center_c.green() < 50

    # Even when heavily zoomed in and rotated in the preview, HD render auto-fits without clipping
    widget.canvas.set_view(yaw=-48.0, pitch=35.0, zoom=3.5)
    img_fit = widget.render_hd_image(
        width=800,
        height=450,
        background=None,
        trim_w_pt=432.0,
        trim_h_pt=648.0,
        thickness_pt=90.0,
        textures=EdgeTextures(),
        cover_textures=covers,
    )
    # Entire 1px outer border must remain transparent (zero clipping)
    for x in range(0, 800, 10):
        assert img_fit.pixelColor(x, 0).alpha() == 0
        assert img_fit.pixelColor(x, 449).alpha() == 0
    for y in range(0, 450, 10):
        assert img_fit.pixelColor(0, y).alpha() == 0
        assert img_fit.pixelColor(799, y).alpha() == 0
    widget.close()
