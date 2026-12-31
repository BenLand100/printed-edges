"""UI tests for ControlsPanel and MainWindow layout and bleed behavior."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QWheelEvent
from PySide6.QtWidgets import QApplication, QGroupBox, QSplitter

from printed_edges.geometry import PT_PER_INCH
from printed_edges.models import ColorOrigin, CoverArtMode, ThicknessMode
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


def test_no_file_menu_and_project_buttons_placement(qapp: QApplication) -> None:
    win = MainWindow()
    win.show()
    qapp.processEvents()

    # No File menu
    assert win.menuBar().actions() == []

    # Open Project button at top above section 1; Save Project / Save Project As below section 4
    root_layout = win.controls.widget().layout()
    assert root_layout.itemAt(0).widget() is win.controls.open_project_btn
    assert win.controls.save_project_btn.text() == "Save Project"
    assert win.controls.save_project_as_btn.text() == "Save Project As..."
    win.close()


def test_mouse_wheel_does_not_change_inputs(qapp: QApplication) -> None:
    win = MainWindow()
    win.show()
    qapp.processEvents()

    def _send_wheel(widget) -> None:
        ev = QWheelEvent(
            QPointF(5, 5),
            QPointF(5, 5),
            QPoint(0, 0),
            QPoint(0, 120),
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
            Qt.ScrollPhase.NoScrollPhase,
            False,
        )
        QApplication.sendEvent(widget, ev)

    panel = win.controls
    for spin in (
        panel.thickness_spin,
        panel.inward_spin,
        panel.bleed_top_spin,
        panel.start_page_spin,
        win.page_preview.page_spin,
    ):
        before = spin.value()
        _send_wheel(spin)
        assert spin.value() == before

    for combo in (
        panel.unit_combo,
        panel.blend_combo,
        panel.dpi_combo,
        panel.wrap_ctrl.fit_combo,
        win.book_preview.bg_combo,
        win.book_preview.res_combo,
    ):
        before = combo.currentIndex()
        _send_wheel(combo)
        assert combo.currentIndex() == before

    panel.wrap_ctrl.fit_combo.setCurrentIndex(1)  # enable offset slider
    win.page_preview.set_total_pages(10)
    for slider in (panel.wrap_ctrl.offset_slider, win.page_preview.page_slider):
        before = slider.value()
        _send_wheel(slider)
        assert slider.value() == before

    win.close()


def test_section2_thickness_color_origin_and_margin_adjust(qapp: QApplication) -> None:
    panel = ControlsPanel()
    panel.show()
    qapp.processEvents()

    form = panel._dim_form
    caliper_row, _ = form.getWidgetPosition(panel.caliper_label)
    inward_row, _ = form.getWidgetPosition(panel.inward_spin)
    blend_row, _ = form.getWidgetPosition(panel.blend_combo)
    top_bleed_row, _ = form.getWidgetPosition(panel.bleed_top_spin)
    adjust_row, _ = form.getWidgetPosition(panel.adjust_margins_check)
    margin_top_row, _ = form.getWidgetPosition(panel.margin_top_spin)

    assert caliper_row < inward_row < blend_row < top_bleed_row < adjust_row < margin_top_row

    # Default: bleed spins always enabled, adjust_margins unchecked & margin spins hidden
    assert not panel.adjust_margins_check.isChecked()
    for spin in (
        panel.bleed_top_spin,
        panel.bleed_bottom_spin,
        panel.bleed_outer_spin,
        panel.bleed_inner_spin,
    ):
        assert spin.isEnabled()
        assert spin.isVisible()
    for spin in (
        panel.margin_top_spin,
        panel.margin_bottom_spin,
        panel.margin_outer_spin,
        panel.margin_inner_spin,
    ):
        assert not spin.isVisible()
        assert spin.value() == pytest.approx(0.0)

    # Default color origin is CUT; toggling to EDGE updates config
    assert panel.color_from_cut_radio.isChecked()
    assert panel.build_config().bleed.color_origin is ColorOrigin.CUT
    panel.color_from_edge_radio.setChecked(True)
    qapp.processEvents()
    assert panel.build_config().bleed.color_origin is ColorOrigin.EDGE

    # Checking adjust_margins shows margin spins
    panel.adjust_margins_check.setChecked(True)
    qapp.processEvents()
    for spin in (
        panel.margin_top_spin,
        panel.margin_bottom_spin,
        panel.margin_outer_spin,
        panel.margin_inner_spin,
    ):
        assert spin.isVisible()
        assert spin.isEnabled()
    assert panel.build_config().bleed.adjust_margins is True

    # Thickness Total <-> Sheet inference with a loaded PDF (200 pages = 100 sheets)
    info = PdfInfo(
        path="/tmp/book.pdf",
        total_pages=200,
        page_width_pt=6.0 * PT_PER_INCH,
        page_height_pt=9.0 * PT_PER_INCH,
    )
    panel.set_pdf_info(info)
    panel.thickness_spin.setValue(0.500)  # 0.5 in / 100 sheets = 0.005 in/sheet
    qapp.processEvents()
    assert panel.thickness_total_radio.isChecked()
    assert panel.build_config().thickness_mode is ThicknessMode.TOTAL

    panel.thickness_sheet_radio.setChecked(True)
    qapp.processEvents()
    assert panel.thickness_spin.value() == pytest.approx(0.005, abs=1e-4)
    assert "0.500 in" in panel.caliper_label.text()
    assert panel.build_config().thickness_mode is ThicknessMode.SHEET
    assert panel.build_config().book_thickness_pt == pytest.approx(0.5 * PT_PER_INCH, rel=1e-3)

    # Changing sheet thickness updates inferred total thickness
    panel.thickness_spin.setValue(0.008)
    qapp.processEvents()
    assert "0.800 in" in panel.caliper_label.text()
    assert panel.build_config().book_thickness_pt == pytest.approx(0.8 * PT_PER_INCH, rel=1e-3)

    # Switching back to Total carries over the 0.8 in total
    panel.thickness_total_radio.setChecked(True)
    qapp.processEvents()
    assert panel.thickness_spin.value() == pytest.approx(0.800, abs=1e-3)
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

    # Margins unadjusted (default bleed 0.125 in top/bot/outer) -> PDF size unchanged, cut inset
    assert panel.pdf_size_label.text() == "Total PDF Size: 6.000 × 9.000 → 6.000 × 9.000 in"
    assert panel.cut_size_label.text() == "After Cut Size: 5.875 × 8.750 in"

    # Enable Adjust PDF margin and expand by 0.125 in top/bot/outer
    panel.adjust_margins_check.setChecked(True)
    panel.margin_top_spin.setValue(0.125)
    panel.margin_bottom_spin.setValue(0.125)
    panel.margin_outer_spin.setValue(0.125)
    qapp.processEvents()
    assert panel.pdf_size_label.text() == "Total PDF Size: 6.000 × 9.000 → 6.125 × 9.250 in"
    assert panel.cut_size_label.text() == "After Cut Size: 6.000 × 9.000 in"

    # Uncheck Adjust PDF margin -> PDF size returns to 6.000 x 9.000
    panel.adjust_margins_check.setChecked(False)
    qapp.processEvents()
    assert panel.pdf_size_label.text() == "Total PDF Size: 6.000 × 9.000 → 6.000 × 9.000 in"
    assert panel.cut_size_label.text() == "After Cut Size: 5.875 × 8.750 in"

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

    # Wireframe toggle hides outlines in both display and HD export
    widget.canvas.set_view(yaw=0.0, pitch=0.0, zoom=1.0)
    white_cover = np.full((64, 48, 3), (255, 255, 255), dtype=np.uint8)
    white_covers = CoverTextures(front=white_cover)
    assert widget.wireframe_check.isChecked()
    img_with_wire = widget.render_hd_image(
        width=400,
        height=400,
        background=QColor("#ffffff"),
        trim_w_pt=432.0,
        trim_h_pt=648.0,
        thickness_pt=72.0,
        textures=EdgeTextures(),
        cover_textures=white_covers,
    )
    widget.wireframe_check.setChecked(False)
    img_no_wire = widget.render_hd_image(
        width=400,
        height=400,
        background=QColor("#ffffff"),
        trim_w_pt=432.0,
        trim_h_pt=648.0,
        thickness_pt=72.0,
        textures=EdgeTextures(),
        cover_textures=white_covers,
    )
    # With white cover on white background: wireframe draws dark pixels, hidden wireframe is all white
    def _min_channel(qimg):
        return min(
            qimg.pixelColor(x, y).red()
            for x in range(0, qimg.width(), 4)
            for y in range(0, qimg.height(), 4)
        )

    assert _min_channel(img_with_wire) < 180
    assert _min_channel(img_no_wire) == 255
    widget.close()


def test_pdf_preview_still_updates_when_cover_artwork_fails(
    qapp: QApplication, tmp_path
) -> None:
    import time
    import pymupdf as fitz
    from printed_edges.models import EdgeImageConfig

    pdf_path = tmp_path / "doc.pdf"
    doc = fitz.open()
    doc.new_page(width=432.0, height=648.0)
    doc.save(str(pdf_path))
    doc.close()

    win = MainWindow()
    win._load_pdf(str(pdf_path))
    # Point cover art at a missing file so build_cover_textures raises
    win.controls.cover_wrap_radio.setChecked(True)
    win.controls.cover_wrap_ctrl.set_config(
        EdgeImageConfig(path=str(tmp_path / "missing_cover.png"))
    )

    calls: list[int] = []
    orig = win._refresh_page_preview
    win._refresh_page_preview = lambda idx: (calls.append(idx), orig(idx))

    win.controls.bleed_top_spin.setValue(0.25)
    t0 = time.monotonic()
    while time.monotonic() - t0 < 0.15:
        qapp.processEvents()
        time.sleep(0.01)

    assert len(calls) >= 1
    assert win.book_preview.canvas.focusPolicy() == Qt.FocusPolicy.ClickFocus
    assert win.page_preview.canvas.focusPolicy() == Qt.FocusPolicy.ClickFocus
    win.close()
