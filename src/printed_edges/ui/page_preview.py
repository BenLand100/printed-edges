"""On-the-fly single-page PDF preview widget with nominal cut & inward guides."""

from __future__ import annotations

from typing import Optional

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from printed_edges.geometry import PageBoxes
from printed_edges.ui.widgets import NoWheelSlider, NoWheelSpinBox


class _PageCanvas(QWidget):
    """Displays a rendered PDF page with optional trim/inward guide overlays."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(160, 160)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self._image: Optional[QImage] = None
        self._boxes: Optional[PageBoxes] = None
        self._show_cut: bool = True
        self._show_inward: bool = True
        self._placeholder_text: str = "Load a book PDF to preview individual pages"

    def set_page_image(
        self, arr: Optional[np.ndarray], boxes: Optional[PageBoxes]
    ) -> None:
        if arr is None:
            self._image = None
            self._boxes = None
        else:
            c = np.ascontiguousarray(arr, dtype=np.uint8)
            h, w, _ = c.shape
            self._image = QImage(
                c.data, w, h, w * 3, QImage.Format.Format_RGB888
            ).copy()
            self._boxes = boxes
        self.update()

    def set_guides(self, show_cut: bool, show_inward: bool) -> None:
        self._show_cut = show_cut
        self._show_inward = show_inward
        self.update()

    def paintEvent(self, event) -> None:  # noqa: ANN001
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.fillRect(self.rect(), QColor(36, 38, 44))

        if self._image is None or self._boxes is None:
            painter.setPen(QColor(160, 168, 180))
            painter.drawText(
                self.rect(), Qt.AlignmentFlag.AlignCenter, self._placeholder_text
            )
            return

        margin = 16.0
        avail_w = max(10.0, self.width() - 2 * margin)
        avail_h = max(10.0, self.height() - 2 * margin)

        img_w = float(self._image.width())
        img_h = float(self._image.height())
        scale = min(avail_w / img_w, avail_h / img_h)

        draw_w = img_w * scale
        draw_h = img_h * scale
        ox = (self.width() - draw_w) * 0.5
        oy = (self.height() - draw_h) * 0.5
        target_rect = QRectF(ox, oy, draw_w, draw_h)

        # Drop shadow
        painter.fillRect(
            target_rect.translated(4, 4), QColor(0, 0, 0, 90)
        )
        painter.drawImage(target_rect, self._image)

        # Outer page border
        painter.setPen(QPen(QColor(100, 105, 115), 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(target_rect)

        # Convert PDF points -> canvas pixels
        boxes = self._boxes
        sx = draw_w / max(1e-6, boxes.output_w_pt)
        sy = draw_h / max(1e-6, boxes.output_h_pt)

        def pt_rect(r) -> QRectF:  # noqa: ANN001
            return QRectF(
                ox + r.x0 * sx,
                oy + r.y0 * sy,
                r.width * sx,
                r.height * sy,
            )

        if self._show_cut:
            pen = QPen(QColor(0, 220, 255), 1.5, Qt.PenStyle.DashLine)
            painter.setPen(pen)
            painter.drawRect(pt_rect(boxes.trim_rect))

        if self._show_inward:
            pen = QPen(QColor(255, 180, 0), 1.25, Qt.PenStyle.DotLine)
            painter.setPen(pen)
            painter.drawRect(pt_rect(boxes.inward_rect))

            # Subtle miter corner lines
            miter_pen = QPen(QColor(255, 180, 0, 120), 1.0, Qt.PenStyle.DotLine)
            painter.setPen(miter_pen)
            for poly in (boxes.top_poly, boxes.fore_poly, boxes.bottom_poly):
                qpoly = QPolygonF(
                    [QPointF(ox + x * sx, oy + y * sy) for x, y in poly]
                )
                painter.drawPolygon(qpoly)


class PagePreviewWidget(QWidget):
    """On-the-fly PDF page preview with page scrubber and guide toggles."""

    page_changed = Signal(int)  # 0-based page index

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setMinimumWidth(180)
        self._total_pages: int = 0

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        # Top header bar
        top_bar = QHBoxLayout()
        title = QLabel("Page Preview")
        title.setStyleSheet("font-weight: 600;")
        top_bar.addWidget(title)

        self.info_label = QLabel("")
        self.info_label.setStyleSheet("color: #9aa4b2;")
        top_bar.addWidget(self.info_label)
        top_bar.addStretch()

        self.cut_check = QCheckBox("Nominal Cut")
        self.cut_check.setChecked(True)
        self.cut_check.toggled.connect(self._on_guides_changed)
        top_bar.addWidget(self.cut_check)

        self.inward_check = QCheckBox("Inward Depth")
        self.inward_check.setChecked(True)
        self.inward_check.toggled.connect(self._on_guides_changed)
        top_bar.addWidget(self.inward_check)

        layout.addLayout(top_bar)

        # Canvas
        self.canvas = _PageCanvas(self)
        layout.addWidget(self.canvas, stretch=1)

        # Bottom navigation bar
        nav = QHBoxLayout()
        self.prev_btn = QPushButton("◀ Prev")
        self.prev_btn.setFixedWidth(68)
        self.prev_btn.clicked.connect(self._prev_page)
        nav.addWidget(self.prev_btn)

        self.page_spin = NoWheelSpinBox()
        self.page_spin.setMinimum(1)
        self.page_spin.setMaximum(1)
        self.page_spin.setPrefix("Page ")
        self.page_spin.valueChanged.connect(self._on_spin_changed)
        nav.addWidget(self.page_spin)

        self.total_label = QLabel("/ 0")
        nav.addWidget(self.total_label)

        self.page_slider = NoWheelSlider(Qt.Orientation.Horizontal)
        self.page_slider.setMinimum(1)
        self.page_slider.setMaximum(1)
        self.page_slider.valueChanged.connect(self._on_slider_changed)
        nav.addWidget(self.page_slider, stretch=1)

        self.next_btn = QPushButton("Next ▶")
        self.next_btn.setFixedWidth(68)
        self.next_btn.clicked.connect(self._next_page)
        nav.addWidget(self.next_btn)

        layout.addLayout(nav)
        self._set_nav_enabled(False)

    def _set_nav_enabled(self, enabled: bool) -> None:
        self.prev_btn.setEnabled(enabled)
        self.next_btn.setEnabled(enabled)
        self.page_spin.setEnabled(enabled)
        self.page_slider.setEnabled(enabled)

    def set_total_pages(self, total_pages: int) -> None:
        self._total_pages = max(0, total_pages)
        has_pages = self._total_pages > 0
        self._set_nav_enabled(has_pages)
        self.total_label.setText(f"/ {self._total_pages}")
        if has_pages:
            self.page_spin.blockSignals(True)
            self.page_slider.blockSignals(True)
            self.page_spin.setMaximum(self._total_pages)
            self.page_slider.setMaximum(self._total_pages)
            cur = min(self.page_spin.value(), self._total_pages)
            self.page_spin.setValue(max(1, cur))
            self.page_slider.setValue(max(1, cur))
            self.page_spin.blockSignals(False)
            self.page_slider.blockSignals(False)
        else:
            self.canvas.set_page_image(None, None)
            self.info_label.setText("")

    def current_page_index(self) -> int:
        return max(0, self.page_spin.value() - 1)

    def set_current_page_index(self, page_index_0: int) -> None:
        if self._total_pages <= 0:
            return
        page_1 = max(1, min(self._total_pages, page_index_0 + 1))
        self.page_spin.blockSignals(True)
        self.page_slider.blockSignals(True)
        self.page_spin.setValue(page_1)
        self.page_slider.setValue(page_1)
        self.page_spin.blockSignals(False)
        self.page_slider.blockSignals(False)

    def guides_state(self) -> tuple[bool, bool]:
        return (self.cut_check.isChecked(), self.inward_check.isChecked())

    def set_guides_state(self, show_cut: bool, show_inward: bool) -> None:
        self.cut_check.blockSignals(True)
        self.inward_check.blockSignals(True)
        self.cut_check.setChecked(show_cut)
        self.inward_check.setChecked(show_inward)
        self.cut_check.blockSignals(False)
        self.inward_check.blockSignals(False)
        self.canvas.set_guides(show_cut, show_inward)

    def set_rendered_page(
        self,
        arr: Optional[np.ndarray],
        boxes: Optional[PageBoxes],
        sheet_index: int,
        num_sheets: int,
        is_recto: bool,
    ) -> None:
        self.canvas.set_page_image(arr, boxes)
        if boxes is not None:
            side_str = "Recto" if is_recto else "Verso"
            edge_str = "Right" if boxes.fore_edge_side == "right" else "Left"
            self.info_label.setText(
                f"· {side_str} ({edge_str}) · Sheet {sheet_index + 1}/{num_sheets}"
            )
        else:
            self.info_label.setText("")

    def _on_guides_changed(self) -> None:
        self.canvas.set_guides(
            self.cut_check.isChecked(), self.inward_check.isChecked()
        )

    def _on_spin_changed(self, value: int) -> None:
        self.page_slider.blockSignals(True)
        self.page_slider.setValue(value)
        self.page_slider.blockSignals(False)
        self.page_changed.emit(value - 1)

    def _on_slider_changed(self, value: int) -> None:
        self.page_spin.blockSignals(True)
        self.page_spin.setValue(value)
        self.page_spin.blockSignals(False)
        self.page_changed.emit(value - 1)

    def _prev_page(self) -> None:
        if self.page_spin.value() > 1:
            self.page_spin.setValue(self.page_spin.value() - 1)

    def _next_page(self) -> None:
        if self.page_spin.value() < self._total_pages:
            self.page_spin.setValue(self.page_spin.value() + 1)
