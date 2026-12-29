"""Interactive 3D book-block preview widget rendered via Qt QPainter."""

from __future__ import annotations

import math
from typing import Optional

import numpy as np
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import (
    QColor,
    QImage,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
    QTransform,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from printed_edges.sampler import EdgeTextures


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
        self.setCursor(Qt.CursorShape.OpenHandCursor)

        # Physical proportions (arbitrary consistent units, e.g. points)
        self._trim_w: float = 432.0  # 6 in
        self._trim_h: float = 648.0  # 9 in
        self._thickness: float = 72.0  # 1 in

        self._top_img: Optional[QImage] = None
        self._fore_img: Optional[QImage] = None
        self._bottom_img: Optional[QImage] = None

        # Camera spherical angles (degrees)
        # yaw=0 looks at +Z (front cover), yaw=-90 looks at +X (fore-edge)
        self._yaw: float = -48.0
        self._pitch: float = 24.0
        self._zoom: float = 1.0
        self._drag_start: Optional[QPointF] = None

    def set_book_data(
        self,
        trim_w_pt: float,
        trim_h_pt: float,
        thickness_pt: float,
        textures: EdgeTextures,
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
        self.update()

    def set_view(self, yaw: float, pitch: float, zoom: float = 1.0) -> None:
        self._yaw = yaw
        self._pitch = pitch
        self._zoom = zoom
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
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        # Clean dark studio backdrop
        painter.fillRect(self.rect(), QColor(30, 32, 38))

        # Normalize book dimensions so max extent fits nicely in [-1, 1]
        max_dim = max(self._trim_w, self._trim_h, self._thickness, 1.0)
        hx = (self._trim_w / max_dim) * 0.5
        hy = (self._trim_h / max_dim) * 0.5
        hz = (self._thickness / max_dim) * 0.5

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
        scale = min(self.width(), self.height()) * 0.62 * self._zoom
        cx = self.width() * 0.5
        cy = self.height() * 0.5

        rot_verts = [self._rotate_point(*v) for v in verts_3d]
        proj_2d: list[QPointF] = []
        for rx, ry, rz in rot_verts:
            persp = cam_dist / max(0.5, cam_dist - rz)
            sx = cx + rx * scale * persp
            sy = cy - ry * scale * persp
            proj_2d.append(QPointF(sx, sy))

        # Faces defined in (TL, TR, BR, BL) order matching texture coordinates
        # (u=0..W along TL->TR, v=0..H along TL->BL)
        faces = [
            # Fore-edge (+X): TL=(fore,top,front)=6, TR=(fore,top,back)=2,
            #                 BR=(fore,bot,back)=1,  BL=(fore,bot,front)=5
            ("fore", (6, 2, 1, 5), self._fore_img, QColor(238, 234, 224)),
            # Top edge (+Y): TL=(spine,top,front)=7, TR=(spine,top,back)=3,
            #                BR=(fore,top,back)=2,   BL=(fore,top,front)=6
            ("top", (7, 3, 2, 6), self._top_img, QColor(244, 240, 232)),
            # Bottom edge (-Y): TL=(fore,bot,front)=5, TR=(fore,bot,back)=1,
            #                   BR=(spine,bot,back)=0, BL=(spine,bot,front)=4
            ("bottom", (5, 1, 0, 4), self._bottom_img, QColor(228, 224, 214)),
            # Front cover (+Z): 7, 6, 5, 4
            ("front", (7, 6, 5, 4), None, QColor(58, 72, 92)),
            # Back cover (-Z): 2, 3, 0, 1
            ("back", (2, 3, 0, 1), None, QColor(48, 60, 78)),
            # Spine (-X): 3, 7, 4, 0
            ("spine", (3, 7, 4, 0), None, QColor(40, 50, 66)),
        ]

        # Sort back-to-front by average rotated Z
        def avg_z(f) -> float:  # noqa: ANN001
            idxs = f[1]
            return sum(rot_verts[i][2] for i in idxs) / 4.0

        faces.sort(key=avg_z)

        outline_pen = QPen(QColor(18, 20, 24, 170), 1.0)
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

            # Subtle cover label on front cover
            if name == "front":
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

            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(outline_pen)
            painter.drawPolygon(poly)

        # Bottom-left hint
        painter.setPen(QColor(160, 168, 180))
        painter.drawText(
            10,
            self.height() - 10,
            "Drag to rotate · Scroll to zoom",
        )


class BookBlockPreviewWidget(QWidget):
    """3D Book Block preview with quick camera preset buttons."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setMinimumWidth(180)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        header = QHBoxLayout()
        title = QLabel("3D Book Block Preview")
        title.setStyleSheet("font-weight: 600;")
        header.addWidget(title)
        header.addStretch()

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
        layout.addWidget(self.canvas, stretch=1)

    def update_preview(
        self,
        trim_w_pt: float,
        trim_h_pt: float,
        thickness_pt: float,
        textures: EdgeTextures,
    ) -> None:
        self.canvas.set_book_data(trim_w_pt, trim_h_pt, thickness_pt, textures)
