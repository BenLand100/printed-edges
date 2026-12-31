"""Left sidebar controls panel for configuring PDF, bleed, and edge artwork."""

from __future__ import annotations

import os
from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from printed_edges.geometry import (
    compute_page_boxes,
    from_pt,
    inferred_sheet_thickness_pt,
    sheet_count,
    to_pt,
)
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
from printed_edges.pdf_processor import PdfInfo
from printed_edges.ui.widgets import (
    NoWheelComboBox,
    NoWheelDoubleSpinBox,
    NoWheelSlider,
    NoWheelSpinBox,
)


class EdgeImageControl(QWidget):
    """Reusable widget for picking and configuring a single edge image."""

    changed = Signal()

    def __init__(self, title: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._path: Optional[str] = None
        self._rotate_90: int = 0
        self._flip_h: bool = False
        self._flip_v: bool = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 6)
        layout.setSpacing(4)

        row1 = QHBoxLayout()
        lbl = QLabel(title)
        lbl.setStyleSheet("font-weight: 600;")
        row1.addWidget(lbl)
        row1.addStretch()

        self.pick_btn = QPushButton("Choose Image...")
        self.pick_btn.clicked.connect(self._choose_file)
        row1.addWidget(self.pick_btn)

        self.clear_btn = QPushButton("Clear")
        self.clear_btn.setFixedWidth(52)
        self.clear_btn.setEnabled(False)
        self.clear_btn.clicked.connect(self._clear_file)
        row1.addWidget(self.clear_btn)
        layout.addLayout(row1)

        self.file_label = QLabel("No image selected")
        self.file_label.setStyleSheet("color: #8892a0; font-size: 11px;")
        self.file_label.setWordWrap(True)
        layout.addWidget(self.file_label)

        form = QFormLayout()
        form.setContentsMargins(0, 2, 0, 0)
        form.setSpacing(4)

        self.fit_combo = NoWheelComboBox()
        for mode in FitMode:
            self.fit_combo.addItem(mode.label, mode)
        self.fit_combo.currentIndexChanged.connect(self._on_fit_changed)
        form.addRow("Scaling:", self.fit_combo)

        self.offset_slider = NoWheelSlider(Qt.Orientation.Horizontal)
        self.offset_slider.setRange(-100, 100)
        self.offset_slider.setValue(0)
        self.offset_slider.setEnabled(False)
        self.offset_slider.valueChanged.connect(lambda _: self.changed.emit())
        self.offset_label = QLabel("Crop Offset:")
        form.addRow(self.offset_label, self.offset_slider)
        layout.addLayout(form)

        # Orientation buttons
        orient_row = QHBoxLayout()
        self.rot_btn = QPushButton("Rotate 90°")
        self.rot_btn.clicked.connect(self._rotate)
        orient_row.addWidget(self.rot_btn)

        self.fliph_btn = QPushButton("Flip H")
        self.fliph_btn.setCheckable(True)
        self.fliph_btn.toggled.connect(self._on_flip_h)
        orient_row.addWidget(self.fliph_btn)

        self.flipv_btn = QPushButton("Flip V")
        self.flipv_btn.setCheckable(True)
        self.flipv_btn.toggled.connect(self._on_flip_v)
        orient_row.addWidget(self.flipv_btn)
        layout.addLayout(orient_row)

    def _choose_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Select Edge Artwork Image",
            "",
            "Images (*.png *.jpg *.jpeg *.webp *.tif *.tiff *.bmp);;All Files (*)",
        )
        if path:
            self._path = path
            self.file_label.setText(os.path.basename(path))
            self.file_label.setToolTip(path)
            self.clear_btn.setEnabled(True)
            self.changed.emit()

    def _clear_file(self) -> None:
        self._path = None
        self.file_label.setText("No image selected")
        self.file_label.setToolTip("")
        self.clear_btn.setEnabled(False)
        self.changed.emit()

    def _on_fit_changed(self) -> None:
        mode: FitMode = self.fit_combo.currentData()
        is_crop = mode is not FitMode.STRETCH
        self.offset_slider.setEnabled(is_crop)
        self.changed.emit()

    def _rotate(self) -> None:
        self._rotate_90 = (self._rotate_90 + 90) % 360
        self.rot_btn.setText(
            f"Rotate ({self._rotate_90}°)" if self._rotate_90 else "Rotate 90°"
        )
        self.changed.emit()

    def _on_flip_h(self, checked: bool) -> None:
        self._flip_h = checked
        self.changed.emit()

    def _on_flip_v(self, checked: bool) -> None:
        self._flip_v = checked
        self.changed.emit()

    def to_config(self) -> EdgeImageConfig:
        mode: FitMode = self.fit_combo.currentData()
        offset = self.offset_slider.value() / 100.0
        return EdgeImageConfig(
            path=self._path,
            fit_mode=mode,
            offset_x=offset if mode is FitMode.FIT_HEIGHT else 0.0,
            offset_y=offset if mode is FitMode.FIT_WIDTH else 0.0,
            rotate_90=self._rotate_90,
            flip_h=self._flip_h,
            flip_v=self._flip_v,
        )

    def set_config(self, cfg: EdgeImageConfig) -> None:
        self._path = cfg.path
        if cfg.path:
            self.file_label.setText(os.path.basename(cfg.path))
            self.file_label.setToolTip(cfg.path)
            self.clear_btn.setEnabled(True)
        else:
            self.file_label.setText("No image selected")
            self.file_label.setToolTip("")
            self.clear_btn.setEnabled(False)

        self.fit_combo.blockSignals(True)
        idx = self.fit_combo.findData(cfg.fit_mode)
        self.fit_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self.fit_combo.blockSignals(False)

        is_crop = cfg.fit_mode is not FitMode.STRETCH
        self.offset_slider.blockSignals(True)
        self.offset_slider.setEnabled(is_crop)
        if cfg.fit_mode is FitMode.FIT_HEIGHT:
            raw_offset = cfg.offset_x
        elif cfg.fit_mode is FitMode.FIT_WIDTH:
            raw_offset = cfg.offset_y
        else:
            raw_offset = 0.0
        self.offset_slider.setValue(
            max(-100, min(100, int(round(raw_offset * 100.0))))
        )
        self.offset_slider.blockSignals(False)

        self._rotate_90 = cfg.rotate_90 % 360
        self.rot_btn.setText(
            f"Rotate ({self._rotate_90}°)" if self._rotate_90 else "Rotate 90°"
        )

        self._flip_h = bool(cfg.flip_h)
        self.fliph_btn.blockSignals(True)
        self.fliph_btn.setChecked(self._flip_h)
        self.fliph_btn.blockSignals(False)

        self._flip_v = bool(cfg.flip_v)
        self.flipv_btn.blockSignals(True)
        self.flipv_btn.setChecked(self._flip_v)
        self.flipv_btn.blockSignals(False)


class ControlsPanel(QScrollArea):
    """Scrollable left-hand configuration panel."""

    pdf_selected = Signal(str)
    config_changed = Signal()
    export_requested = Signal()
    open_project_requested = Signal()
    save_project_requested = Signal()
    save_project_as_requested = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setMinimumWidth(260)

        self._unit: Unit = Unit.INCHES
        self._pdf_info: Optional[PdfInfo] = None
        self._thickness_mode: ThicknessMode = ThicknessMode.TOTAL
        self._saved_total_pt: float = 36.0
        self._saved_sheet_pt: float = 0.288

        container = QWidget()
        container.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        root = QVBoxLayout(container)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(10)

        # Top standalone Open Project button (no section)
        self.open_project_btn = QPushButton("Open Project...")
        self.open_project_btn.setMinimumHeight(36)
        self.open_project_btn.setStyleSheet("font-weight: 600;")
        self.open_project_btn.clicked.connect(self.open_project_requested.emit)
        root.addWidget(self.open_project_btn)

        # 1. Input PDF Group
        pdf_group = QGroupBox("1. Book PDF")
        pdf_layout = QVBoxLayout(pdf_group)
        self.open_pdf_btn = QPushButton("Open Book PDF...")
        self.open_pdf_btn.clicked.connect(self._choose_pdf)
        pdf_layout.addWidget(self.open_pdf_btn)

        self.pdf_info_label = QLabel("No PDF loaded")
        self.pdf_info_label.setStyleSheet("color: #8892a0; font-size: 11px;")
        self.pdf_info_label.setWordWrap(True)
        pdf_layout.addWidget(self.pdf_info_label)

        range_row = QHBoxLayout()
        range_row.addWidget(QLabel("Apply pages:"))
        self.start_page_spin = NoWheelSpinBox()
        self.start_page_spin.setMinimum(1)
        self.start_page_spin.setMaximum(99999)
        self.start_page_spin.setValue(1)
        self.start_page_spin.valueChanged.connect(self._emit_changed)
        self.start_page_spin.editingFinished.connect(self._emit_changed)
        range_row.addWidget(self.start_page_spin)
        range_row.addWidget(QLabel("to"))
        self.end_page_spin = NoWheelSpinBox()
        self.end_page_spin.setMinimum(0)
        self.end_page_spin.setMaximum(99999)
        self.end_page_spin.setSpecialValueText("Last")
        self.end_page_spin.setValue(0)
        self.end_page_spin.valueChanged.connect(self._emit_changed)
        self.end_page_spin.editingFinished.connect(self._emit_changed)
        range_row.addWidget(self.end_page_spin)
        pdf_layout.addLayout(range_row)
        root.addWidget(pdf_group)

        # 2. Book Dimensions & Bleed Group
        dim_group = QGroupBox("2. Thickness, Bleed && Nominal Cut")
        dim_form = QFormLayout(dim_group)
        dim_form.setSpacing(6)
        self._dim_form = dim_form

        self.unit_combo = NoWheelComboBox()
        self.unit_combo.addItem("Inches (in)", Unit.INCHES)
        self.unit_combo.addItem("Millimeters (mm)", Unit.MM)
        self.unit_combo.currentIndexChanged.connect(self._on_unit_changed)
        dim_form.addRow("Units:", self.unit_combo)

        # Thickness mode: Total vs Sheet
        thick_mode_row = QHBoxLayout()
        self.thickness_total_radio = QRadioButton("Total")
        self.thickness_total_radio.setChecked(True)
        self.thickness_sheet_radio = QRadioButton("Sheet")
        self._thickness_btn_group = QButtonGroup(self)
        self._thickness_btn_group.addButton(self.thickness_total_radio)
        self._thickness_btn_group.addButton(self.thickness_sheet_radio)
        self.thickness_total_radio.toggled.connect(self._on_thickness_mode_changed)
        thick_mode_row.addWidget(self.thickness_total_radio)
        thick_mode_row.addWidget(self.thickness_sheet_radio)
        thick_mode_row.addStretch()
        dim_form.addRow("Thickness is:", thick_mode_row)

        self.thickness_label = QLabel("Book Thickness:")
        self.thickness_spin = self._make_dim_spin(0.500, 0.001, 10.0, 0.05)
        dim_form.addRow(self.thickness_label, self.thickness_spin)

        self.inferred_thickness_title = QLabel("Inferred Sheet:")
        self.caliper_label = QLabel("—")
        self.caliper_label.setStyleSheet("color: #8892a0; font-size: 11px;")
        dim_form.addRow(self.inferred_thickness_title, self.caliper_label)

        # Color origin: Cut vs Edge
        color_origin_row = QHBoxLayout()
        self.color_from_cut_radio = QRadioButton("Cut")
        self.color_from_cut_radio.setChecked(True)
        self.color_from_edge_radio = QRadioButton("Edge")
        self._color_origin_btn_group = QButtonGroup(self)
        self._color_origin_btn_group.addButton(self.color_from_cut_radio)
        self._color_origin_btn_group.addButton(self.color_from_edge_radio)
        self.color_from_cut_radio.toggled.connect(self._emit_changed)
        color_origin_row.addWidget(self.color_from_cut_radio)
        color_origin_row.addWidget(self.color_from_edge_radio)
        color_origin_row.addStretch()
        dim_form.addRow("Color from:", color_origin_row)

        self.inward_spin = self._make_dim_spin(0.060, 0.0, 2.0, 0.01)
        dim_form.addRow("Color Distance:", self.inward_spin)

        self.blend_combo = NoWheelComboBox()
        for bm in BlendMode:
            self.blend_combo.addItem(bm.label, bm)
        self.blend_combo.currentIndexChanged.connect(self._emit_changed)
        dim_form.addRow("Color Layering:", self.blend_combo)

        self.bleed_top_spin = self._make_dim_spin(0.125, 0.0, 2.0, 0.025)
        self.bleed_bottom_spin = self._make_dim_spin(0.125, 0.0, 2.0, 0.025)
        self.bleed_outer_spin = self._make_dim_spin(0.125, 0.0, 2.0, 0.025)
        self.bleed_inner_spin = self._make_dim_spin(0.0, 0.0, 2.0, 0.025)

        dim_form.addRow("Top Bleed / Cut:", self.bleed_top_spin)
        dim_form.addRow("Bottom Bleed / Cut:", self.bleed_bottom_spin)
        dim_form.addRow("Outer Bleed / Cut:", self.bleed_outer_spin)
        dim_form.addRow("Spine Bleed / Cut:", self.bleed_inner_spin)

        self.adjust_margins_check = QCheckBox(
            "Adjust PDF size (add or remove margin)"
        )
        self.adjust_margins_check.setChecked(False)
        self.adjust_margins_check.setToolTip(
            "Checked: expand (positive) or crop (negative) output PDF edges by these margins."
        )
        self.adjust_margins_check.toggled.connect(self._on_adjust_margins_changed)
        dim_form.addRow(self.adjust_margins_check)

        self.margin_top_spin = self._make_dim_spin(0.0, -2.0, 2.0, 0.025)
        self.margin_bottom_spin = self._make_dim_spin(0.0, -2.0, 2.0, 0.025)
        self.margin_outer_spin = self._make_dim_spin(0.0, -2.0, 2.0, 0.025)
        self.margin_inner_spin = self._make_dim_spin(0.0, -2.0, 2.0, 0.025)

        dim_form.addRow("Top Margin:", self.margin_top_spin)
        dim_form.addRow("Bottom Margin:", self.margin_bottom_spin)
        dim_form.addRow("Outer Margin:", self.margin_outer_spin)
        dim_form.addRow("Spine Margin:", self.margin_inner_spin)

        binding_row = QHBoxLayout()
        self.verso_first_check = QCheckBox("Page 1 is Verso")
        self.verso_first_check.toggled.connect(self._emit_changed)
        binding_row.addWidget(self.verso_first_check)

        self.rtl_check = QCheckBox("RTL Binding")
        self.rtl_check.toggled.connect(self._emit_changed)
        binding_row.addWidget(self.rtl_check)
        dim_form.addRow(binding_row)

        root.addWidget(dim_group)

        # 3. Artwork Group
        art_group = QGroupBox("3. Edge Artwork")
        art_layout = QVBoxLayout(art_group)

        mode_row = QHBoxLayout()
        self.single_radio = QRadioButton("1 Wraparound Image")
        self.single_radio.setChecked(True)
        self.three_radio = QRadioButton("3 Separate Images")
        self.single_radio.toggled.connect(self._on_art_mode_changed)
        mode_row.addWidget(self.single_radio)
        mode_row.addWidget(self.three_radio)
        art_layout.addLayout(mode_row)

        # Mode 0: Single wraparound
        self.single_page = QWidget()
        sp_layout = QVBoxLayout(self.single_page)
        sp_layout.setContentsMargins(0, 0, 0, 0)
        hint = QLabel(
            "Single continuous image ordered Top → Fore-edge → Bottom "
            "(width = book thickness)."
        )
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #8892a0; font-size: 11px;")
        sp_layout.addWidget(hint)
        self.wrap_ctrl = EdgeImageControl("Wraparound Image")
        self.wrap_ctrl.changed.connect(self._emit_changed)
        sp_layout.addWidget(self.wrap_ctrl)
        art_layout.addWidget(self.single_page)

        # Mode 1: Three separate images
        self.three_page = QWidget()
        tp_layout = QVBoxLayout(self.three_page)
        tp_layout.setContentsMargins(0, 0, 0, 0)
        self.top_ctrl = EdgeImageControl("Top Edge")
        self.fore_ctrl = EdgeImageControl("Fore-edge (Side)")
        self.bottom_ctrl = EdgeImageControl("Bottom Edge")
        for ctrl in (self.top_ctrl, self.fore_ctrl, self.bottom_ctrl):
            ctrl.changed.connect(self._emit_changed)
            tp_layout.addWidget(ctrl)
        self.three_page.setVisible(False)
        art_layout.addWidget(self.three_page)

        root.addWidget(art_group)

        # 3b. Cover Art (Optional, Display-Only) Group
        cover_group = QGroupBox("3b. Cover Art (Optional)")
        cover_layout = QVBoxLayout(cover_group)

        cover_note = QLabel(
            "Display-only for 3D preview & HD renders (not written to PDF)."
        )
        cover_note.setWordWrap(True)
        cover_note.setStyleSheet("color: #8892a0; font-size: 11px;")
        cover_layout.addWidget(cover_note)

        cover_mode_row = QHBoxLayout()
        self.cover_none_radio = QRadioButton("None")
        self.cover_none_radio.setChecked(True)
        self.cover_wrap_radio = QRadioButton("Wraparound")
        self.cover_sep_radio = QRadioButton("Separate")
        for rb in (
            self.cover_none_radio,
            self.cover_wrap_radio,
            self.cover_sep_radio,
        ):
            rb.toggled.connect(self._on_cover_mode_changed)
            cover_mode_row.addWidget(rb)
        cover_layout.addLayout(cover_mode_row)

        # Cover mode: Wraparound
        self.cover_wrap_page = QWidget()
        cw_layout = QVBoxLayout(self.cover_wrap_page)
        cw_layout.setContentsMargins(0, 0, 0, 0)
        cw_hint = QLabel(
            "Single continuous cover ordered Back → Spine → Front."
        )
        cw_hint.setWordWrap(True)
        cw_hint.setStyleSheet("color: #8892a0; font-size: 11px;")
        cw_layout.addWidget(cw_hint)
        self.cover_wrap_ctrl = EdgeImageControl("Wraparound Cover")
        self.cover_wrap_ctrl.changed.connect(self._emit_changed)
        cw_layout.addWidget(self.cover_wrap_ctrl)
        self.cover_wrap_page.setVisible(False)
        cover_layout.addWidget(self.cover_wrap_page)

        # Cover mode: Separate (Front / Spine / Back)
        self.cover_sep_page = QWidget()
        cs_layout = QVBoxLayout(self.cover_sep_page)
        cs_layout.setContentsMargins(0, 0, 0, 0)
        self.front_cover_ctrl = EdgeImageControl("Front Cover")
        self.spine_cover_ctrl = EdgeImageControl("Spine")
        self.back_cover_ctrl = EdgeImageControl("Back Cover")
        for ctrl in (
            self.front_cover_ctrl,
            self.spine_cover_ctrl,
            self.back_cover_ctrl,
        ):
            ctrl.changed.connect(self._emit_changed)
            cs_layout.addWidget(ctrl)
        self.cover_sep_page.setVisible(False)
        cover_layout.addWidget(self.cover_sep_page)

        root.addWidget(cover_group)

        # 4. Export Group
        exp_group = QGroupBox("4. Export")
        exp_layout = QVBoxLayout(exp_group)

        self.pdf_size_label = QLabel("Total PDF Size: —")
        self.pdf_size_label.setStyleSheet("color: #8892a0; font-size: 11px;")
        self.pdf_size_label.setWordWrap(True)
        exp_layout.addWidget(self.pdf_size_label)

        self.cut_size_label = QLabel("After Cut Size: —")
        self.cut_size_label.setStyleSheet("color: #8892a0; font-size: 11px;")
        self.cut_size_label.setWordWrap(True)
        exp_layout.addWidget(self.cut_size_label)

        dpi_row = QHBoxLayout()
        dpi_row.addWidget(QLabel("Strip DPI:"))
        self.dpi_combo = NoWheelComboBox()
        for dpi in (150, 300, 600):
            self.dpi_combo.addItem(f"{dpi} DPI", dpi)
        self.dpi_combo.setCurrentIndex(1)  # 300 DPI default
        self.dpi_combo.currentIndexChanged.connect(self._emit_changed)
        dpi_row.addWidget(self.dpi_combo)
        exp_layout.addLayout(dpi_row)

        self.export_btn = QPushButton("Export Painted PDF...")
        self.export_btn.setMinimumHeight(36)
        self.export_btn.setStyleSheet("font-weight: 600;")
        self.export_btn.setEnabled(False)
        self.export_btn.clicked.connect(self.export_requested.emit)
        exp_layout.addWidget(self.export_btn)
        root.addWidget(exp_group)

        # Standalone Save Project buttons below 4. Export (no section)
        save_row = QHBoxLayout()
        self.save_project_btn = QPushButton("Save Project")
        self.save_project_btn.setMinimumHeight(34)
        self.save_project_btn.setStyleSheet("font-weight: 600;")
        self.save_project_btn.clicked.connect(self.save_project_requested.emit)
        save_row.addWidget(self.save_project_btn)

        self.save_project_as_btn = QPushButton("Save Project As...")
        self.save_project_as_btn.setMinimumHeight(34)
        self.save_project_as_btn.clicked.connect(self.save_project_as_requested.emit)
        save_row.addWidget(self.save_project_as_btn)
        root.addLayout(save_row)

        root.addStretch()
        self.setWidget(container)
        self._update_margin_controls_state()
        self._update_caliper_label()
        self._update_export_size_label()

    def _make_dim_spin(
        self, default: float, minimum: float, maximum: float, step: float
    ) -> QDoubleSpinBox:
        spin = NoWheelDoubleSpinBox()
        spin.setDecimals(3)
        spin.setRange(minimum, maximum)
        spin.setSingleStep(step)
        spin.setValue(default)
        spin.setSuffix(" in")
        spin.valueChanged.connect(self._emit_changed)
        spin.editingFinished.connect(self._emit_changed)
        return spin

    def _bleed_dim_spins(self) -> list[QDoubleSpinBox]:
        return [
            self.bleed_top_spin,
            self.bleed_bottom_spin,
            self.bleed_outer_spin,
            self.bleed_inner_spin,
            self.inward_spin,
        ]

    def _margin_dim_spins(self) -> list[QDoubleSpinBox]:
        return [
            self.margin_top_spin,
            self.margin_bottom_spin,
            self.margin_outer_spin,
            self.margin_inner_spin,
        ]

    def _configure_thickness_spin(self, mode: ThicknessMode, unit: Unit) -> None:
        suffix = f" {unit.label}"
        self.thickness_spin.blockSignals(True)
        if mode is ThicknessMode.TOTAL:
            self.thickness_label.setText("Book Thickness:")
            self.inferred_thickness_title.setText("Inferred Sheet:")
            self.thickness_spin.setDecimals(3)
            if unit is Unit.MM:
                self.thickness_spin.setRange(0.01, 250.0)
                self.thickness_spin.setSingleStep(0.5)
            else:
                self.thickness_spin.setRange(0.001, 10.0)
                self.thickness_spin.setSingleStep(0.05)
        else:
            self.thickness_label.setText("Sheet Thickness:")
            self.inferred_thickness_title.setText("Inferred Total:")
            self.thickness_spin.setDecimals(4)
            if unit is Unit.MM:
                self.thickness_spin.setRange(0.005, 10.0)
                self.thickness_spin.setSingleStep(0.01)
            else:
                self.thickness_spin.setRange(0.0001, 0.5)
                self.thickness_spin.setSingleStep(0.0005)
        self.thickness_spin.setSuffix(suffix)
        self.thickness_spin.blockSignals(False)

    def _on_thickness_mode_changed(self) -> None:
        new_mode = (
            ThicknessMode.TOTAL
            if self.thickness_total_radio.isChecked()
            else ThicknessMode.SHEET
        )
        if new_mode is self._thickness_mode:
            return
        pages = self._pdf_info.total_pages if self._pdf_info else 0
        sheets = sheet_count(pages, self.verso_first_check.isChecked())
        cur_pt = to_pt(self.thickness_spin.value(), self._unit)

        if self._thickness_mode is ThicknessMode.TOTAL:
            self._saved_total_pt = cur_pt
            next_pt = (cur_pt / sheets) if sheets > 0 else self._saved_sheet_pt
        else:
            self._saved_sheet_pt = cur_pt
            next_pt = (cur_pt * sheets) if sheets > 0 else self._saved_total_pt

        self._thickness_mode = new_mode
        self._configure_thickness_spin(new_mode, self._unit)
        self.thickness_spin.blockSignals(True)
        self.thickness_spin.setValue(from_pt(next_pt, self._unit))
        self.thickness_spin.blockSignals(False)
        self._emit_changed()

    def _on_unit_changed(self) -> None:
        new_unit: Unit = self.unit_combo.currentData()
        if new_unit is self._unit:
            return
        old_unit = self._unit
        self._unit = new_unit

        suffix = f" {new_unit.label}"
        max_val = 250.0 if new_unit is Unit.MM else 10.0
        margin_bound = 50.0 if new_unit is Unit.MM else 2.0
        step = 0.5 if new_unit is Unit.MM else 0.025

        # Convert thickness spin respecting Total vs Sheet precision/range
        thick_pt = to_pt(self.thickness_spin.value(), old_unit)
        self._configure_thickness_spin(self._thickness_mode, new_unit)
        self.thickness_spin.blockSignals(True)
        self.thickness_spin.setValue(from_pt(thick_pt, new_unit))
        self.thickness_spin.blockSignals(False)

        for spin in self._bleed_dim_spins():
            spin.blockSignals(True)
            pt_val = to_pt(spin.value(), old_unit)
            spin.setRange(0.0, max_val)
            spin.setSingleStep(step)
            spin.setSuffix(suffix)
            spin.setValue(from_pt(pt_val, new_unit))
            spin.blockSignals(False)

        for spin in self._margin_dim_spins():
            spin.blockSignals(True)
            pt_val = to_pt(spin.value(), old_unit)
            spin.setRange(-margin_bound, margin_bound)
            spin.setSingleStep(step)
            spin.setSuffix(suffix)
            spin.setValue(from_pt(pt_val, new_unit))
            spin.blockSignals(False)

        self._update_pdf_info_label()
        self._update_caliper_label()
        self._update_export_size_label()
        self._emit_changed()

    def _on_adjust_margins_changed(self) -> None:
        self._update_margin_controls_state()
        self._emit_changed()

    def _update_margin_controls_state(self) -> None:
        visible = self.adjust_margins_check.isChecked()
        for spin in self._margin_dim_spins():
            self._dim_form.setRowVisible(spin, visible)

    def _on_art_mode_changed(self) -> None:
        is_single = self.single_radio.isChecked()
        self.single_page.setVisible(is_single)
        self.three_page.setVisible(not is_single)
        self._emit_changed()

    def _on_cover_mode_changed(self) -> None:
        self.cover_wrap_page.setVisible(self.cover_wrap_radio.isChecked())
        self.cover_sep_page.setVisible(self.cover_sep_radio.isChecked())
        self._emit_changed()

    def _choose_pdf(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Open Book Interior PDF", "", "PDF Files (*.pdf);;All Files (*)"
        )
        if path:
            self.pdf_selected.emit(path)

    def _update_pdf_info_label(self) -> None:
        if self._pdf_info is None:
            self.pdf_info_label.setText("No PDF loaded")
            self.pdf_info_label.setToolTip("")
            return
        info = self._pdf_info
        w_u = from_pt(info.page_width_pt, self._unit)
        h_u = from_pt(info.page_height_pt, self._unit)
        self.pdf_info_label.setText(
            f"{os.path.basename(info.path)}\n"
            f"{info.total_pages} pages · {w_u:.3f} × {h_u:.3f} {self._unit.label}"
        )
        self.pdf_info_label.setToolTip(info.path)

    def set_pdf_info(
        self, info: PdfInfo, apply_detected_bleed: bool = True
    ) -> None:
        self._pdf_info = info
        self._update_pdf_info_label()

        self.start_page_spin.blockSignals(True)
        self.end_page_spin.blockSignals(True)
        self.start_page_spin.setMaximum(info.total_pages)
        self.start_page_spin.setValue(1)
        self.end_page_spin.setMaximum(info.total_pages)
        self.end_page_spin.setValue(0)
        self.start_page_spin.blockSignals(False)
        self.end_page_spin.blockSignals(False)

        # If TrimBox bleed was detected in the PDF, populate the bleed spinboxes
        if apply_detected_bleed and info.detected_bleed_top_pt is not None:
            for spin, pt_val in [
                (self.bleed_top_spin, info.detected_bleed_top_pt),
                (self.bleed_bottom_spin, info.detected_bleed_bottom_pt or 0.0),
                (self.bleed_outer_spin, info.detected_bleed_outer_pt or 0.0),
                (self.bleed_inner_spin, info.detected_bleed_inner_pt or 0.0),
            ]:
                spin.blockSignals(True)
                spin.setValue(from_pt(pt_val, self._unit))
                spin.blockSignals(False)

        self.export_btn.setEnabled(True)
        self._update_caliper_label()
        self._update_export_size_label()

    def clear_pdf_info(self) -> None:
        self._pdf_info = None
        self._update_pdf_info_label()

        self.start_page_spin.blockSignals(True)
        self.end_page_spin.blockSignals(True)
        self.start_page_spin.setMaximum(99999)
        self.start_page_spin.setValue(1)
        self.end_page_spin.setMaximum(99999)
        self.end_page_spin.setValue(0)
        self.start_page_spin.blockSignals(False)
        self.end_page_spin.blockSignals(False)

        self.export_btn.setEnabled(False)
        self._update_caliper_label()
        self._update_export_size_label()

    def _current_bleed_config(self) -> BleedConfig:
        u = self._unit
        return BleedConfig(
            top_pt=to_pt(self.bleed_top_spin.value(), u),
            bottom_pt=to_pt(self.bleed_bottom_spin.value(), u),
            outer_pt=to_pt(self.bleed_outer_spin.value(), u),
            inner_pt=to_pt(self.bleed_inner_spin.value(), u),
            inward_depth_pt=to_pt(self.inward_spin.value(), u),
            color_origin=(
                ColorOrigin.CUT
                if self.color_from_cut_radio.isChecked()
                else ColorOrigin.EDGE
            ),
            adjust_margins=self.adjust_margins_check.isChecked(),
            margin_top_pt=to_pt(self.margin_top_spin.value(), u),
            margin_bottom_pt=to_pt(self.margin_bottom_spin.value(), u),
            margin_outer_pt=to_pt(self.margin_outer_spin.value(), u),
            margin_inner_pt=to_pt(self.margin_inner_spin.value(), u),
        )

    def _update_export_size_label(self) -> None:
        if self._pdf_info is None:
            self.pdf_size_label.setText("Total PDF Size: —")
            self.cut_size_label.setText("After Cut Size: —")
            return
        info = self._pdf_info
        boxes = compute_page_boxes(
            info.page_width_pt,
            info.page_height_pt,
            self._current_bleed_config(),
            "right",
        )
        old_w = from_pt(info.page_width_pt, self._unit)
        old_h = from_pt(info.page_height_pt, self._unit)
        new_w = from_pt(boxes.output_w_pt, self._unit)
        new_h = from_pt(boxes.output_h_pt, self._unit)
        cut_w = from_pt(boxes.trim_rect.width, self._unit)
        cut_h = from_pt(boxes.trim_rect.height, self._unit)
        u_lbl = self._unit.label
        self.pdf_size_label.setText(
            f"Total PDF Size: {old_w:.3f} × {old_h:.3f} → {new_w:.3f} × {new_h:.3f} {u_lbl}"
        )
        self.cut_size_label.setText(
            f"After Cut Size: {cut_w:.3f} × {cut_h:.3f} {u_lbl}"
        )

    def _update_caliper_label(self) -> None:
        pages = self._pdf_info.total_pages if self._pdf_info else 0
        sheets = sheet_count(pages, self.verso_first_check.isChecked())
        cur_pt = to_pt(self.thickness_spin.value(), self._unit)
        if self._thickness_mode is ThicknessMode.TOTAL:
            if sheets > 0 and cur_pt > 0:
                sheet_pt = inferred_sheet_thickness_pt(cur_pt, sheets)
                um = from_pt(sheet_pt, Unit.MM) * 1000.0
                mil = from_pt(sheet_pt, Unit.INCHES) * 1000.0
                self.caliper_label.setText(
                    f"{um:.1f} µm ({mil:.2f} mil) · {sheets} sheets"
                )
            else:
                self.caliper_label.setText("Load PDF to compute sheet thickness")
        else:
            if sheets > 0 and cur_pt > 0:
                total_pt = cur_pt * sheets
                val_in = from_pt(total_pt, Unit.INCHES)
                val_mm = from_pt(total_pt, Unit.MM)
                if self._unit is Unit.INCHES:
                    self.caliper_label.setText(
                        f"{val_in:.3f} in ({val_mm:.2f} mm) · {sheets} sheets"
                    )
                else:
                    self.caliper_label.setText(
                        f"{val_mm:.2f} mm ({val_in:.3f} in) · {sheets} sheets"
                    )
            else:
                self.caliper_label.setText("Load PDF to compute total thickness")

    def _emit_changed(self) -> None:
        self._update_caliper_label()
        self._update_export_size_label()
        self.config_changed.emit()

    def build_config(self) -> BookConfig:
        u = self._unit
        bleed = self._current_bleed_config()
        pages = self._pdf_info.total_pages if self._pdf_info else 0
        sheets = sheet_count(pages, self.verso_first_check.isChecked())
        cur_pt = to_pt(self.thickness_spin.value(), u)
        if self._thickness_mode is ThicknessMode.TOTAL:
            total_pt = cur_pt
            sheet_pt = (cur_pt / sheets) if sheets > 0 else self._saved_sheet_pt
        else:
            sheet_pt = cur_pt
            total_pt = (cur_pt * sheets) if sheets > 0 else (cur_pt * 100.0)

        return BookConfig(
            pdf_path=self._pdf_info.path if self._pdf_info else None,
            total_pages=pages,
            page_width_pt=self._pdf_info.page_width_pt if self._pdf_info else 441.0,
            page_height_pt=self._pdf_info.page_height_pt if self._pdf_info else 666.0,
            book_thickness_pt=total_pt,
            thickness_mode=self._thickness_mode,
            sheet_thickness_pt=sheet_pt,
            unit=u,
            bleed=bleed,
            artwork_mode=(
                ArtworkMode.SINGLE_WRAPAROUND
                if self.single_radio.isChecked()
                else ArtworkMode.THREE_EDGES
            ),
            wraparound=self.wrap_ctrl.to_config(),
            top_edge=self.top_ctrl.to_config(),
            fore_edge=self.fore_ctrl.to_config(),
            bottom_edge=self.bottom_ctrl.to_config(),
            cover_art_mode=(
                CoverArtMode.WRAPAROUND
                if self.cover_wrap_radio.isChecked()
                else (
                    CoverArtMode.SEPARATE
                    if self.cover_sep_radio.isChecked()
                    else CoverArtMode.NONE
                )
            ),
            cover_wraparound=self.cover_wrap_ctrl.to_config(),
            front_cover=self.front_cover_ctrl.to_config(),
            spine_cover=self.spine_cover_ctrl.to_config(),
            back_cover=self.back_cover_ctrl.to_config(),
            blend_mode=self.blend_combo.currentData(),
            first_page_is_verso=self.verso_first_check.isChecked(),
            rtl_binding=self.rtl_check.isChecked(),
            start_page=self.start_page_spin.value(),
            end_page=self.end_page_spin.value(),
            export_dpi=int(self.dpi_combo.currentData()),
        )

    def apply_config(self, config: BookConfig) -> None:
        """Restore all UI controls from a BookConfig without firing intermediate signals."""
        # 1. Units and spinbox ranges/suffixes
        self._unit = config.unit
        self.unit_combo.blockSignals(True)
        unit_idx = self.unit_combo.findData(config.unit)
        self.unit_combo.setCurrentIndex(unit_idx if unit_idx >= 0 else 0)
        self.unit_combo.blockSignals(False)

        suffix = f" {config.unit.label}"
        max_val = 250.0 if config.unit is Unit.MM else 10.0
        margin_bound = 50.0 if config.unit is Unit.MM else 2.0
        step = 0.5 if config.unit is Unit.MM else 0.025
        for spin in self._bleed_dim_spins():
            spin.blockSignals(True)
            spin.setRange(0.0, max_val)
            spin.setSingleStep(step)
            spin.setSuffix(suffix)
            spin.blockSignals(False)
        for spin in self._margin_dim_spins():
            spin.blockSignals(True)
            spin.setRange(-margin_bound, margin_bound)
            spin.setSingleStep(step)
            spin.setSuffix(suffix)
            spin.blockSignals(False)

        # 2. Thickness mode & value
        self._thickness_mode = config.thickness_mode
        self._saved_total_pt = config.book_thickness_pt
        self._saved_sheet_pt = config.sheet_thickness_pt
        self.thickness_total_radio.blockSignals(True)
        self.thickness_sheet_radio.blockSignals(True)
        self.thickness_total_radio.setChecked(
            config.thickness_mode is ThicknessMode.TOTAL
        )
        self.thickness_sheet_radio.setChecked(
            config.thickness_mode is ThicknessMode.SHEET
        )
        self.thickness_total_radio.blockSignals(False)
        self.thickness_sheet_radio.blockSignals(False)
        self._configure_thickness_spin(config.thickness_mode, config.unit)
        thick_pt = (
            config.book_thickness_pt
            if config.thickness_mode is ThicknessMode.TOTAL
            else config.sheet_thickness_pt
        )
        self.thickness_spin.blockSignals(True)
        self.thickness_spin.setValue(from_pt(thick_pt, config.unit))
        self.thickness_spin.blockSignals(False)

        # 3. Color origin, distance, bleed, margins, blend, binding, page range, DPI
        self.color_from_cut_radio.blockSignals(True)
        self.color_from_edge_radio.blockSignals(True)
        self.color_from_cut_radio.setChecked(
            config.bleed.color_origin is ColorOrigin.CUT
        )
        self.color_from_edge_radio.setChecked(
            config.bleed.color_origin is ColorOrigin.EDGE
        )
        self.color_from_cut_radio.blockSignals(False)
        self.color_from_edge_radio.blockSignals(False)

        for spin, pt_val in [
            (self.bleed_top_spin, config.bleed.top_pt),
            (self.bleed_bottom_spin, config.bleed.bottom_pt),
            (self.bleed_outer_spin, config.bleed.outer_pt),
            (self.bleed_inner_spin, config.bleed.inner_pt),
            (self.inward_spin, config.bleed.inward_depth_pt),
            (self.margin_top_spin, config.bleed.margin_top_pt),
            (self.margin_bottom_spin, config.bleed.margin_bottom_pt),
            (self.margin_outer_spin, config.bleed.margin_outer_pt),
            (self.margin_inner_spin, config.bleed.margin_inner_pt),
        ]:
            spin.blockSignals(True)
            spin.setValue(from_pt(pt_val, config.unit))
            spin.blockSignals(False)

        self.adjust_margins_check.blockSignals(True)
        self.adjust_margins_check.setChecked(config.bleed.adjust_margins)
        self.adjust_margins_check.blockSignals(False)
        self._update_margin_controls_state()

        self.blend_combo.blockSignals(True)
        blend_idx = self.blend_combo.findData(config.blend_mode)
        self.blend_combo.setCurrentIndex(blend_idx if blend_idx >= 0 else 0)
        self.blend_combo.blockSignals(False)

        self.verso_first_check.blockSignals(True)
        self.verso_first_check.setChecked(config.first_page_is_verso)
        self.verso_first_check.blockSignals(False)

        self.rtl_check.blockSignals(True)
        self.rtl_check.setChecked(config.rtl_binding)
        self.rtl_check.blockSignals(False)

        max_pages = self._pdf_info.total_pages if self._pdf_info else 99999
        self.start_page_spin.blockSignals(True)
        self.start_page_spin.setMaximum(max(1, max_pages))
        self.start_page_spin.setValue(max(1, min(max_pages, config.start_page)))
        self.start_page_spin.blockSignals(False)

        self.end_page_spin.blockSignals(True)
        self.end_page_spin.setMaximum(max(1, max_pages))
        self.end_page_spin.setValue(max(0, min(max_pages, config.end_page)))
        self.end_page_spin.blockSignals(False)

        self.dpi_combo.blockSignals(True)
        dpi_idx = self.dpi_combo.findData(config.export_dpi)
        self.dpi_combo.setCurrentIndex(dpi_idx if dpi_idx >= 0 else 1)
        self.dpi_combo.blockSignals(False)

        # 4. Edge artwork mode & image slots
        is_single = config.artwork_mode is ArtworkMode.SINGLE_WRAPAROUND
        self.single_radio.blockSignals(True)
        self.three_radio.blockSignals(True)
        self.single_radio.setChecked(is_single)
        self.three_radio.setChecked(not is_single)
        self.single_radio.blockSignals(False)
        self.three_radio.blockSignals(False)
        self.single_page.setVisible(is_single)
        self.three_page.setVisible(not is_single)

        self.wrap_ctrl.set_config(config.wraparound)
        self.top_ctrl.set_config(config.top_edge)
        self.fore_ctrl.set_config(config.fore_edge)
        self.bottom_ctrl.set_config(config.bottom_edge)

        # 5. Cover art mode & image slots
        for rb in (
            self.cover_none_radio,
            self.cover_wrap_radio,
            self.cover_sep_radio,
        ):
            rb.blockSignals(True)
        self.cover_none_radio.setChecked(
            config.cover_art_mode is CoverArtMode.NONE
        )
        self.cover_wrap_radio.setChecked(
            config.cover_art_mode is CoverArtMode.WRAPAROUND
        )
        self.cover_sep_radio.setChecked(
            config.cover_art_mode is CoverArtMode.SEPARATE
        )
        for rb in (
            self.cover_none_radio,
            self.cover_wrap_radio,
            self.cover_sep_radio,
        ):
            rb.blockSignals(False)
        self.cover_wrap_page.setVisible(
            config.cover_art_mode is CoverArtMode.WRAPAROUND
        )
        self.cover_sep_page.setVisible(
            config.cover_art_mode is CoverArtMode.SEPARATE
        )

        self.cover_wrap_ctrl.set_config(config.cover_wraparound)
        self.front_cover_ctrl.set_config(config.front_cover)
        self.spine_cover_ctrl.set_config(config.spine_cover)
        self.back_cover_ctrl.set_config(config.back_cover)

        self._update_pdf_info_label()
        self._update_caliper_label()
        self._update_export_size_label()
