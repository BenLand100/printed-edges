"""Interactive 3D book-block preview widget rendered via Qt QPainter."""

from __future__ import annotations

import math
from typing import Optional

import numpy as np
from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QIcon,
    QImage,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QTransform,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from printed_edges.sampler import CoverTextures, EdgeTextures
from printed_edges.ui.widgets import NoWheelComboBox


def _make_swatch_icon(color: Optional[QColor], size: int = 12) -> QIcon:
    """Create a small color swatch icon (checkerboard for transparent)."""
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    if color is None:
        half = size // 2
        p.fillRect(0, 0, half, half, QColor(220, 220, 220))
        p.fillRect(half, half, size - half, size - half, QColor(220, 220, 220))
        p.fillRect(half, 0, size - half, half, QColor(150, 150, 150))
        p.fillRect(0, half, half, size - half, QColor(150, 150, 150))
    else:
        p.fillRect(0, 0, size, size, color)
    p.setPen(QColor(110, 115, 125))
    p.drawRect(0, 0, size - 1, size - 1)
    p.end()
    return QIcon(pm)


def _ndarray_to_qimage(arr: np.ndarray) -> QImage:
    """Convert contiguous RGB uint8 (H, W, 3) ndarray to a standalone QImage."""
    c = np.ascontiguousarray(arr, dtype=np.uint8)
    h, w, _ = c.shape
    img = QImage(c.data, w, h, w * 3, QImage.Format.Format_RGB888)
    return img.copy()


class _BookBlockCanvas(QWidget):
    """Custom 3D software-projected book block canvas."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(160, 160)
        self.setMouseTracking(False)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setCursor(Qt.CursorShape.OpenHandCursor)

        # Physical proportions (arbitrary consistent units, e.g. points)
        self._trim_w: float = 432.0  # 6 in
        self._trim_h: float = 648.0  # 9 in
        self._thickness: float = 72.0  # 1 in

        self._top_img: Optional[QImage] = None
        self._fore_img: Optional[QImage] = None
        self._bottom_img: Optional[QImage] = None
        self._front_img: Optional[QImage] = None
        self._spine_img: Optional[QImage] = None
        self._back_img: Optional[QImage] = None

        # Camera spherical angles (degrees)
        # yaw=0 looks at +Z (front cover), yaw=-90 looks at +X (fore-edge)
        self._yaw: float = -48.0
        self._pitch: float = 24.0
        self._zoom: float = 1.0
        self._show_wireframe: bool = True
        self._drag_start: Optional[QPointF] = None

    def set_book_data(
        self,
        trim_w_pt: float,
        trim_h_pt: float,
        thickness_pt: float,
        textures: EdgeTextures,
        cover_textures: Optional[CoverTextures] = None,
    ) -> None:
        self._trim_w = max(1.0, trim_w_pt)
        self._trim_h = max(1.0, trim_h_pt)
        self._thickness = max(1.0, thickness_pt)

        self._top_img = (
            _ndarray_to_qimage(textures.top) if textures.top is not None else None
        )
        self._fore_img = (
            _ndarray_to_qimage(textures.fore) if textures.fore is not None else None
        )
        self._bottom_img = (
            _ndarray_to_qimage(textures.bottom) if textures.bottom is not None else None
        )
        if cover_textures is not None:
            self._front_img = (
                _ndarray_to_qimage(cover_textures.front)
                if cover_textures.front is not None
                else None
            )
            self._spine_img = (
                _ndarray_to_qimage(cover_textures.spine)
                if cover_textures.spine is not None
                else None
            )
            self._back_img = (
                _ndarray_to_qimage(cover_textures.back)
                if cover_textures.back is not None
                else None
            )
        else:
            self._front_img = None
            self._spine_img = None
            self._back_img = None
        self.update()

    def set_view(self, yaw: float, pitch: float, zoom: float = 1.0) -> None:
        self._yaw = yaw
        self._pitch = pitch
        self._zoom = zoom
        self.update()

    def set_show_wireframe(self, show: bool) -> None:
        self._show_wireframe = bool(show)
        self.update()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_start = event.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_start is not None:
            delta = event.position() - self._drag_start
            self._drag_start = event.position()
            self._yaw = (self._yaw + delta.x() * 0.55) % 360.0
            self._pitch = max(-89.0, min(89.0, self._pitch + delta.y() * 0.55))
            self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_start = None
            self.setCursor(Qt.CursorShape.OpenHandCursor)

    def wheelEvent(self, event: QWheelEvent) -> None:
        delta = event.angleDelta().y()
        factor = 1.1 if delta > 0 else 1.0 / 1.1
        self._zoom = max(0.4, min(3.5, self._zoom * factor))
        self.update()

    def _rotate_point(self, x: float, y: float, z: float) -> tuple[float, float, float]:
        """Rotate 3D point by camera yaw (around Y) then pitch (around X)."""
        yr = math.radians(self._yaw)
        pr = math.radians(self._pitch)
        cy, sy = math.cos(yr), math.sin(yr)
        cp, sp = math.cos(pr), math.sin(pr)

        # Rotate around Y axis
        x1 = x * cy + z * sy
        z1 = -x * sy + z * cy
        y1 = y

        # Rotate around X axis
        y2 = y1 * cp - z1 * sp
        z2 = y1 * sp + z1 * cp
        return x1, y2, z2

    def paintEvent(self, event) -> None:  # noqa: ANN001
        painter = QPainter(self)
        self.render_scene(
            painter=painter,
            width=self.width(),
            height=self.height(),
            background=QColor(30, 32, 38),
            show_hint=True,
        )

    def render_to_image(
        self,
        width: int,
        height: int,
        background: Optional[QColor],
        trim_w_pt: Optional[float] = None,
        trim_h_pt: Optional[float] = None,
        thickness_pt: Optional[float] = None,
        textures: Optional[EdgeTextures] = None,
        cover_textures: Optional[CoverTextures] = None,
    ) -> QImage:
        """Render the current 3D view into a standalone HD QImage."""
        img = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(Qt.GlobalColor.transparent if background is None else background)
        painter = QPainter(img)
        try:
            self.render_scene(
                painter=painter,
                width=width,
                height=height,
                background=background,
                show_hint=False,
                fit_to_frame=True,
                trim_w_pt=trim_w_pt,
                trim_h_pt=trim_h_pt,
                thickness_pt=thickness_pt,
                top_img=(
                    _ndarray_to_qimage(textures.top)
                    if textures is not None and textures.top is not None
                    else (None if textures is not None else self._top_img)
                ),
                fore_img=(
                    _ndarray_to_qimage(textures.fore)
                    if textures is not None and textures.fore is not None
                    else (None if textures is not None else self._fore_img)
                ),
                bottom_img=(
                    _ndarray_to_qimage(textures.bottom)
                    if textures is not None and textures.bottom is not None
                    else (None if textures is not None else self._bottom_img)
                ),
                front_img=(
                    _ndarray_to_qimage(cover_textures.front)
                    if cover_textures is not None and cover_textures.front is not None
                    else (None if cover_textures is not None else self._front_img)
                ),
                spine_img=(
                    _ndarray_to_qimage(cover_textures.spine)
                    if cover_textures is not None and cover_textures.spine is not None
                    else (None if cover_textures is not None else self._spine_img)
                ),
                back_img=(
                    _ndarray_to_qimage(cover_textures.back)
                    if cover_textures is not None and cover_textures.back is not None
                    else (None if cover_textures is not None else self._back_img)
                ),
            )
        finally:
            painter.end()
        return img

    def render_scene(
        self,
        painter: QPainter,
        width: int,
        height: int,
        background: Optional[QColor],
        show_hint: bool,
        fit_to_frame: bool = False,
        trim_w_pt: Optional[float] = None,
        trim_h_pt: Optional[float] = None,
        thickness_pt: Optional[float] = None,
        top_img: Optional[QImage] = None,
        fore_img: Optional[QImage] = None,
        bottom_img: Optional[QImage] = None,
        front_img: Optional[QImage] = None,
        spine_img: Optional[QImage] = None,
        back_img: Optional[QImage] = None,
    ) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        if background is not None:
            painter.fillRect(0, 0, width, height, background)

        trim_w = max(1.0, trim_w_pt if trim_w_pt is not None else self._trim_w)
        trim_h = max(1.0, trim_h_pt if trim_h_pt is not None else self._trim_h)
        thickness = max(
            1.0, thickness_pt if thickness_pt is not None else self._thickness
        )

        t_img = top_img if top_img is not None or trim_w_pt is not None else self._top_img
        f_img = fore_img if fore_img is not None or trim_w_pt is not None else self._fore_img
        b_img = bottom_img if bottom_img is not None or trim_w_pt is not None else self._bottom_img
        fr_img = front_img if front_img is not None or trim_w_pt is not None else self._front_img
        sp_img = spine_img if spine_img is not None or trim_w_pt is not None else self._spine_img
        bk_img = back_img if back_img is not None or trim_w_pt is not None else self._back_img

        # Normalize book dimensions so max extent fits nicely in [-1, 1]
        max_dim = max(trim_w, trim_h, thickness, 1.0)
        hx = (trim_w / max_dim) * 0.5
        hy = (trim_h / max_dim) * 0.5
        hz = (thickness / max_dim) * 0.5

        # 8 box vertices: X=spine(-)->fore(+), Y=bottom(-)->top(+), Z=back(-)->front(+)
        verts_3d = [
            (-hx, -hy, -hz),  # 0: spine, bottom, back
            (+hx, -hy, -hz),  # 1: fore,  bottom, back
            (+hx, +hy, -hz),  # 2: fore,  top,    back
            (-hx, +hy, -hz),  # 3: spine, top,    back
            (-hx, -hy, +hz),  # 4: spine, bottom, front
            (+hx, -hy, +hz),  # 5: fore,  bottom, front
            (+hx, +hy, +hz),  # 6: fore,  top,    front
            (-hx, +hy, +hz),  # 7: spine, top,    front
        ]

        cam_dist = 3.2
        rot_verts = [self._rotate_point(*v) for v in verts_3d]
        norm_2d: list[tuple[float, float]] = []
        for rx, ry, rz in rot_verts:
            persp = cam_dist / max(0.5, cam_dist - rz)
            norm_2d.append((rx * persp, -ry * persp))

        if fit_to_frame:
            xs = [p[0] for p in norm_2d]
            ys = [p[1] for p in norm_2d]
            min_x, max_x = min(xs), max(xs)
            min_y, max_y = min(ys), max(ys)
            span_x = max(1e-6, max_x - min_x)
            span_y = max(1e-6, max_y - min_y)
            pad = 0.06
            scale = min(
                (width * (1.0 - 2.0 * pad)) / span_x,
                (height * (1.0 - 2.0 * pad)) / span_y,
            )
            mid_x = 0.5 * (min_x + max_x)
            mid_y = 0.5 * (min_y + max_y)
            proj_2d = [
                QPointF(width * 0.5 + (ux - mid_x) * scale, height * 0.5 + (uy - mid_y) * scale)
                for ux, uy in norm_2d
            ]
        else:
            scale = min(width, height) * 0.62 * self._zoom
            cx = width * 0.5
            cy = height * 0.5
            proj_2d = [QPointF(cx + ux * scale, cy + uy * scale) for ux, uy in norm_2d]

        # Faces defined in (TL, TR, BR, BL) order matching texture coordinates
        # (u=0..W along TL->TR, v=0..H along TL->BL)
        faces = [
            # Fore-edge (+X): TL=(fore,top,front)=6, TR=(fore,top,back)=2,
            #                 BR=(fore,bot,back)=1,  BL=(fore,bot,front)=5
            ("fore", (6, 2, 1, 5), f_img, QColor(238, 234, 224)),
            # Top edge (+Y): TL=(spine,top,front)=7, TR=(spine,top,back)=3,
            #                BR=(fore,top,back)=2,   BL=(fore,top,front)=6
            ("top", (7, 3, 2, 6), t_img, QColor(244, 240, 232)),
            # Bottom edge (-Y): TL=(fore,bot,front)=5, TR=(fore,bot,back)=1,
            #                   BR=(spine,bot,back)=0, BL=(spine,bot,front)=4
            ("bottom", (5, 1, 0, 4), b_img, QColor(228, 224, 214)),
            # Front cover (+Z): 7, 6, 5, 4
            ("front", (7, 6, 5, 4), fr_img, QColor(58, 72, 92)),
            # Back cover (-Z): 2, 3, 0, 1
            ("back", (2, 3, 0, 1), bk_img, QColor(48, 60, 78)),
            # Spine (-X): 3, 7, 4, 0
            ("spine", (3, 7, 4, 0), sp_img, QColor(40, 50, 66)),
        ]

        # Sort back-to-front by average rotated Z
        def avg_z(f) -> float:  # noqa: ANN001
            idxs = f[1]
            return sum(rot_verts[i][2] for i in idxs) / 4.0

        faces.sort(key=avg_z)

        outline_width = max(1.0, min(width, height) / 600.0)
        outline_pen = QPen(QColor(18, 20, 24, 170), outline_width)
        for name, idxs, img, fallback_color in faces:
            pts = [proj_2d[i] for i in idxs]

            # 2D winding check (back-face culling in screen coordinates, Y-down)
            # Visible faces have positive signed area for clockwise (TL, TR, BR, BL)
            e1x = pts[1].x() - pts[0].x()
            e1y = pts[1].y() - pts[0].y()
            e2x = pts[2].x() - pts[0].x()
            e2y = pts[2].y() - pts[0].y()
            cross = e1x * e2y - e1y * e2x
            if cross <= 0.0:
                continue

            poly = QPolygonF(pts)

            if img is not None and not img.isNull():
                src_quad = QPolygonF(
                    [
                        QPointF(0.0, 0.0),
                        QPointF(float(img.width()), 0.0),
                        QPointF(float(img.width()), float(img.height())),
                        QPointF(0.0, float(img.height())),
                    ]
                )
                xform = QTransform()
                if QTransform.quadToQuad(src_quad, poly, xform):
                    painter.save()
                    clip_path = QPainterPath()
                    clip_path.addPolygon(poly)
                    painter.setClipPath(clip_path)
                    painter.setTransform(xform, combine=True)
                    painter.drawImage(0, 0, img)
                    painter.restore()
                else:
                    painter.setBrush(fallback_color)
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.drawPolygon(poly)
            else:
                painter.setBrush(fallback_color)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawPolygon(poly)

            # Subtle cover label on front cover when no front cover image is set
            if name == "front" and img is None:
                painter.save()
                painter.setPen(QColor(180, 195, 215, 110))
                center = QPointF(
                    sum(p.x() for p in pts) / 4.0,
                    sum(p.y() for p in pts) / 4.0,
                )
                painter.drawText(
                    int(center.x() - 35),
                    int(center.y() - 10),
                    70,
                    20,
                    Qt.AlignmentFlag.AlignCenter,
                    "FRONT",
                )
                painter.restore()

            if self._show_wireframe:
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(outline_pen)
                painter.drawPolygon(poly)

        if show_hint:
            painter.setPen(QColor(160, 168, 180))
            painter.drawText(
                10,
                height - 10,
                "Drag to rotate · Scroll to zoom",
            )


class BookBlockPreviewWidget(QWidget):
    """3D Book Block preview with quick camera presets and HD render export."""

    export_render_requested = Signal(int, int, object)  # width, height, Optional[QColor]

    _BG_PRESETS: tuple[tuple[str, Optional[QColor]], ...] = (
        ("Transparent", None),
        ("White", QColor("#ffffff")),
        ("Warm Paper", QColor("#f5f0e6")),
        ("Light Gray", QColor("#e6e8ec")),
        ("Dark Studio", QColor("#1e2026")),
        ("Black", QColor("#000000")),
    )

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setMinimumWidth(180)
        self._custom_bg_color = QColor("#d8e2ec")
        self._last_bg_index = 0
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        header = QHBoxLayout()
        title = QLabel("3D Book Block Preview")
        title.setStyleSheet("font-weight: 600;")
        header.addWidget(title)
        header.addStretch()

        self.wireframe_check = QCheckBox("Wireframe")
        self.wireframe_check.setChecked(True)
        self.wireframe_check.setToolTip(
            "Show or hide edge outlines in the 3D preview and HD renders."
        )
        header.addWidget(self.wireframe_check)

        for label, yaw, pitch in [
            ("Isometric", -48.0, 24.0),
            ("Fore-edge", -90.0, 0.0),
            ("Top", -90.0, 82.0),
            ("Bottom", -90.0, -82.0),
        ]:
            btn = QPushButton(label)
            btn.setFixedHeight(24)
            btn.clicked.connect(
                lambda _checked=False, y=yaw, p=pitch: self.canvas.set_view(y, p, 1.0)
            )
            header.addWidget(btn)

        layout.addLayout(header)
        self.canvas = _BookBlockCanvas(self)
        self.wireframe_check.toggled.connect(self.canvas.set_show_wireframe)
        layout.addWidget(self.canvas, stretch=1)

        # Bottom HD render export bar
        render_bar = QHBoxLayout()
        render_bar.addWidget(QLabel("Render:"))

        self.bg_combo = NoWheelComboBox()
        for label, color in self._BG_PRESETS:
            self.bg_combo.addItem(_make_swatch_icon(color), label, color)
        self.bg_combo.addItem(
            _make_swatch_icon(self._custom_bg_color), "Custom Color...", "custom"
        )
        self.bg_combo.activated.connect(self._on_bg_activated)
        render_bar.addWidget(self.bg_combo)

        self.res_combo = NoWheelComboBox()
        for label, size in [
            ("1920×1080", (1920, 1080)),
            ("2560×1440", (2560, 1440)),
            ("3840×2160 (4K)", (3840, 2160)),
            ("2048×2048", (2048, 2048)),
        ]:
            self.res_combo.addItem(label, size)
        self.res_combo.setCurrentIndex(1)  # 2560×1440 default
        render_bar.addWidget(self.res_combo)

        render_bar.addStretch()

        self.export_render_btn = QPushButton("Export HD Render...")
        self.export_render_btn.clicked.connect(self._on_export_render)
        render_bar.addWidget(self.export_render_btn)
        layout.addLayout(render_bar)

    def _on_bg_activated(self, index: int) -> None:
        if self.bg_combo.itemData(index) == "custom":
            chosen = QColorDialog.getColor(
                self._custom_bg_color, self, "Choose Render Background Color"
            )
            if chosen.isValid():
                self._custom_bg_color = chosen
                self.bg_combo.setItemIcon(index, _make_swatch_icon(chosen))
                self.bg_combo.setItemText(index, f"Custom ({chosen.name()})")
                self._last_bg_index = index
            else:
                self.bg_combo.setCurrentIndex(self._last_bg_index)
        else:
            self._last_bg_index = index

    def selected_background(self) -> Optional[QColor]:
        data = self.bg_combo.currentData()
        if data == "custom":
            return QColor(self._custom_bg_color)
        return data

    def view_state(self) -> tuple[float, float, float, int, str, int, bool]:
        """Return (yaw, pitch, zoom, bg_index, custom_bg_hex, res_index, show_wireframe)."""
        return (
            self.canvas._yaw,
            self.canvas._pitch,
            self.canvas._zoom,
            self.bg_combo.currentIndex(),
            self._custom_bg_color.name(),
            self.res_combo.currentIndex(),
            self.wireframe_check.isChecked(),
        )

    def apply_view_state(
        self,
        yaw: float,
        pitch: float,
        zoom: float,
        bg_index: int,
        custom_bg_hex: str,
        res_index: int,
        show_wireframe: bool = True,
    ) -> None:
        self.canvas.set_view(yaw, pitch, max(0.4, min(3.5, zoom)))
        self.wireframe_check.blockSignals(True)
        self.wireframe_check.setChecked(bool(show_wireframe))
        self.wireframe_check.blockSignals(False)
        self.canvas.set_show_wireframe(bool(show_wireframe))

        color = QColor(custom_bg_hex)
        if color.isValid():
            self._custom_bg_color = color
        custom_idx = self.bg_combo.findData("custom")
        if custom_idx >= 0:
            self.bg_combo.setItemIcon(
                custom_idx, _make_swatch_icon(self._custom_bg_color)
            )

        clamped_bg = max(0, min(self.bg_combo.count() - 1, bg_index))
        self.bg_combo.blockSignals(True)
        self.bg_combo.setCurrentIndex(clamped_bg)
        if custom_idx >= 0:
            if clamped_bg == custom_idx:
                self.bg_combo.setItemText(
                    custom_idx, f"Custom ({self._custom_bg_color.name()})"
                )
            else:
                self.bg_combo.setItemText(custom_idx, "Custom Color...")
        self.bg_combo.blockSignals(False)
        self._last_bg_index = clamped_bg

        clamped_res = max(0, min(self.res_combo.count() - 1, res_index))
        self.res_combo.blockSignals(True)
        self.res_combo.setCurrentIndex(clamped_res)
        self.res_combo.blockSignals(False)

    def _on_export_render(self) -> None:
        w, h = self.res_combo.currentData()
        self.export_render_requested.emit(w, h, self.selected_background())

    def update_preview(
        self,
        trim_w_pt: float,
        trim_h_pt: float,
        thickness_pt: float,
        textures: EdgeTextures,
        cover_textures: Optional[CoverTextures] = None,
    ) -> None:
        self.canvas.set_book_data(
            trim_w_pt, trim_h_pt, thickness_pt, textures, cover_textures
        )

    def render_hd_image(
        self,
        width: int,
        height: int,
        background: Optional[QColor],
        trim_w_pt: float,
        trim_h_pt: float,
        thickness_pt: float,
        textures: EdgeTextures,
        cover_textures: Optional[CoverTextures] = None,
    ) -> QImage:
        return self.canvas.render_to_image(
            width=width,
            height=height,
            background=background,
            trim_w_pt=trim_w_pt,
            trim_h_pt=trim_h_pt,
            thickness_pt=thickness_pt,
            textures=textures,
            cover_textures=cover_textures,
        )
