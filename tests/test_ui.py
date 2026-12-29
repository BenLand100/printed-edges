"""UI tests for ControlsPanel and MainWindow layout and bleed behavior."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication, QGroupBox, QSplitter

from printed_edges.geometry import PT_PER_INCH
from printed_edges.pdf_processor import PdfInfo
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
