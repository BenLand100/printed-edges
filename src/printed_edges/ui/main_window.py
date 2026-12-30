"""Main application window coordinating controls, live previews, and PDF export."""

from __future__ import annotations

import os
from typing import Optional

import pymupdf as fitz
from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QFileDialog,
    QMainWindow,
    QMessageBox,
    QProgressDialog,
    QSplitter,
    QWidget,
)

from printed_edges.geometry import (
    compute_trim_size_pt,
    page_sheet_info,
    sheet_count,
)
from printed_edges.models import BookConfig
from printed_edges.pdf_processor import export_pdf, inspect_pdf, render_page_preview
from printed_edges.sampler import (
    CoverTextures,
    EdgeTextures,
    build_cover_textures,
    build_edge_textures,
)
from printed_edges.ui.book_preview import BookBlockPreviewWidget
from printed_edges.ui.controls_panel import ControlsPanel
from printed_edges.ui.page_preview import PagePreviewWidget


class _ExportWorker(QThread):
    progress = Signal(int, int)
    finished_ok = Signal(str)
    failed = Signal(str)

    def __init__(self, config: BookConfig, output_path: str) -> None:
        super().__init__()
        self._config = config
        self._output_path = output_path
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> None:
        try:
            textures = build_edge_textures(self._config, dpi=self._config.export_dpi)
            export_pdf(
                config=self._config,
                textures=textures,
                output_path=self._output_path,
                progress_cb=lambda cur, tot: self.progress.emit(cur, tot),
                cancel_check=lambda: self._cancelled,
            )
            self.finished_ok.emit(self._output_path)
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(str(exc))


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Printed Edges — Book PDF Bleed Art Generator")
        self.resize(1280, 800)

        self._src_doc: Optional[fitz.Document] = None
        self._preview_textures: EdgeTextures = EdgeTextures()
        self._export_worker: Optional[_ExportWorker] = None

        # Debounce timer so dragging sliders stays smooth
        self._refresh_timer = QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.setInterval(60)
        self._refresh_timer.timeout.connect(self._refresh_all_previews)

        # Layout: [ Controls | 3D Book Block | Page Preview ]
        main_splitter = QSplitter(Qt.Orientation.Horizontal, self)

        self.controls = ControlsPanel(self)
        self.controls.pdf_selected.connect(self._load_pdf)
        self.controls.config_changed.connect(self._schedule_refresh)
        self.controls.export_requested.connect(self._start_export)

        self.book_preview = BookBlockPreviewWidget(self)
        self.book_preview.export_render_requested.connect(self._export_hd_render)
        self.page_preview = PagePreviewWidget(self)
        self.page_preview.page_changed.connect(self._refresh_page_preview)

        main_splitter.addWidget(self.controls)
        main_splitter.addWidget(self.book_preview)
        main_splitter.addWidget(self.page_preview)
        main_splitter.setStretchFactor(0, 0)
        main_splitter.setStretchFactor(1, 1)
        main_splitter.setStretchFactor(2, 1)
        main_splitter.setSizes([390, 445, 445])

        self.setCentralWidget(main_splitter)
        self.statusBar().showMessage("Ready — open a book PDF and select edge artwork.")
        self._refresh_all_previews()

    def closeEvent(self, event) -> None:  # noqa: ANN001
        if self._src_doc is not None:
            self._src_doc.close()
            self._src_doc = None
        super().closeEvent(event)

    def _load_pdf(self, path: str) -> None:
        try:
            info = inspect_pdf(path)
            doc = fitz.open(path)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Failed to Open PDF", str(exc))
            return

        if self._src_doc is not None:
            self._src_doc.close()
        self._src_doc = doc

        self.controls.set_pdf_info(info)
        self.page_preview.set_total_pages(info.total_pages)
        self.statusBar().showMessage(
            f"Loaded {os.path.basename(path)} ({info.total_pages} pages)"
        )
        self._refresh_all_previews()

    def _schedule_refresh(self) -> None:
        self._refresh_timer.start()

    def _refresh_all_previews(self) -> None:
        config = self.controls.build_config()
        try:
            self._preview_textures = build_edge_textures(config, dpi=100)
            cover_textures = build_cover_textures(config, dpi=100)
        except Exception as exc:  # noqa: BLE001
            self.statusBar().showMessage(f"Artwork error: {exc}")
            return

        trim_w, trim_h = compute_trim_size_pt(config)
        self.book_preview.update_preview(
            trim_w_pt=trim_w,
            trim_h_pt=trim_h,
            thickness_pt=config.book_thickness_pt,
            textures=self._preview_textures,
            cover_textures=cover_textures,
        )
        self._refresh_page_preview(self.page_preview.current_page_index())

    def _export_hd_render(
        self, width: int, height: int, background: Optional[QColor]
    ) -> None:
        config = self.controls.build_config()
        if config.pdf_path:
            base, _ = os.path.splitext(config.pdf_path)
            suggested = f"{base}_render.png"
        else:
            suggested = "book_render.png"

        out_path, _ = QFileDialog.getSaveFileName(
            self, "Save HD 3D Render", suggested, "PNG Image (*.png)"
        )
        if not out_path:
            return
        if not out_path.lower().endswith(".png"):
            out_path += ".png"

        try:
            edge_textures = build_edge_textures(config, dpi=300)
            cover_textures = build_cover_textures(config, dpi=300)
            trim_w, trim_h = compute_trim_size_pt(config)
            img = self.book_preview.render_hd_image(
                width=width,
                height=height,
                background=background,
                trim_w_pt=trim_w,
                trim_h_pt=trim_h,
                thickness_pt=config.book_thickness_pt,
                textures=edge_textures,
                cover_textures=cover_textures,
            )
            if not img.save(out_path, "PNG"):
                raise RuntimeError(f"Could not write PNG to {out_path}")
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "HD Render Export Failed", str(exc))
            return

        bg_str = "transparent" if background is None else background.name()
        self.statusBar().showMessage(
            f"Saved {width}×{height} ({bg_str}) render to {out_path}"
        )
        QMessageBox.information(
            self,
            "HD Render Exported",
            f"Saved {width}×{height} ({bg_str} background) render to:\n{out_path}",
        )

    def _refresh_page_preview(self, page_index_0: int) -> None:
        if self._src_doc is None or len(self._src_doc) == 0:
            return
        idx = max(0, min(len(self._src_doc) - 1, page_index_0))
        config = self.controls.build_config()
        try:
            arr, boxes = render_page_preview(
                self._src_doc, idx, config, self._preview_textures, dpi=110
            )
            info = page_sheet_info(
                idx,
                first_page_is_verso=config.first_page_is_verso,
                rtl_binding=config.rtl_binding,
            )
            total_sheets = sheet_count(len(self._src_doc), config.first_page_is_verso)
            self.page_preview.set_rendered_page(
                arr, boxes, info.sheet_index, total_sheets, info.is_recto
            )
        except Exception as exc:  # noqa: BLE001
            self.statusBar().showMessage(f"Preview error: {exc}")

    def _start_export(self) -> None:
        config = self.controls.build_config()
        if not config.pdf_path:
            QMessageBox.warning(self, "No PDF", "Please open an input book PDF first.")
            return

        base, _ = os.path.splitext(config.pdf_path)
        suggested = f"{base}_painted_edges.pdf"
        out_path, _ = QFileDialog.getSaveFileName(
            self, "Save Painted Book PDF", suggested, "PDF Files (*.pdf)"
        )
        if not out_path:
            return

        progress = QProgressDialog("Exporting painted PDF...", "Cancel", 0, config.total_pages, self)
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setMinimumDuration(0)
        progress.setValue(0)

        worker = _ExportWorker(config, out_path)
        self._export_worker = worker

        progress.canceled.connect(worker.cancel)
        worker.progress.connect(
            lambda cur, tot: (progress.setMaximum(tot), progress.setValue(cur))
        )

        def on_ok(saved_path: str) -> None:
            progress.close()
            self.statusBar().showMessage(f"Exported to {saved_path}")
            QMessageBox.information(
                self, "Export Complete", f"Saved painted PDF to:\n{saved_path}"
            )

        def on_err(msg: str) -> None:
            progress.close()
            if "cancelled" in msg.lower():
                self.statusBar().showMessage("Export cancelled.")
            else:
                QMessageBox.critical(self, "Export Failed", msg)

        worker.finished_ok.connect(on_ok)
        worker.failed.connect(on_err)
        worker.start()
