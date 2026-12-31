"""Book geometry, unit conversion, bleed/trim boxes, and recto/verso math."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from printed_edges.models import BleedConfig, BookConfig, ColorOrigin, Unit

PT_PER_INCH: float = 72.0
PT_PER_MM: float = 72.0 / 25.4


def to_pt(value: float, unit: Unit) -> float:
    return value * (PT_PER_INCH if unit is Unit.INCHES else PT_PER_MM)


def from_pt(pt: float, unit: Unit) -> float:
    return pt / (PT_PER_INCH if unit is Unit.INCHES else PT_PER_MM)


def sheet_count(total_pages: int, first_page_is_verso: bool = False) -> int:
    """Return number of physical sheets (leaves) in the book block."""
    if total_pages <= 0:
        return 0
    if first_page_is_verso:
        return (total_pages // 2) + 1
    return (total_pages + 1) // 2


def inferred_sheet_thickness_pt(book_thickness_pt: float, num_sheets: int) -> float:
    if num_sheets <= 0 or book_thickness_pt <= 0:
        return 0.0
    return book_thickness_pt / num_sheets


@dataclass(frozen=True)
class PageSheetInfo:
    page_index: int  # 0-based page index
    sheet_index: int  # 0-based physical sheet index
    is_recto: bool
    fore_edge_side: Literal["right", "left"]


def page_sheet_info(
    page_index_0: int,
    first_page_is_verso: bool = False,
    rtl_binding: bool = False,
) -> PageSheetInfo:
    """Map a 0-based PDF page index to its physical leaf and fore-edge side."""
    if first_page_is_verso:
        is_recto = (page_index_0 % 2) == 1
        sheet_index = (page_index_0 + 1) // 2
    else:
        is_recto = (page_index_0 % 2) == 0
        sheet_index = page_index_0 // 2

    if rtl_binding:
        fore_edge_side: Literal["right", "left"] = "left" if is_recto else "right"
    else:
        fore_edge_side = "right" if is_recto else "left"

    return PageSheetInfo(
        page_index=page_index_0,
        sheet_index=sheet_index,
        is_recto=is_recto,
        fore_edge_side=fore_edge_side,
    )


@dataclass(frozen=True)
class RectPt:
    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def width(self) -> float:
        return max(0.0, self.x1 - self.x0)

    @property
    def height(self) -> float:
        return max(0.0, self.y1 - self.y0)


@dataclass(frozen=True)
class PageBoxes:
    output_w_pt: float
    output_h_pt: float
    content_offset_x: float
    content_offset_y: float
    trim_rect: RectPt
    inward_rect: RectPt
    fore_edge_side: Literal["right", "left"]
    top_poly: tuple[tuple[float, float], ...]
    fore_poly: tuple[tuple[float, float], ...]
    bottom_poly: tuple[tuple[float, float], ...]


def compute_trim_size_pt(config: BookConfig) -> tuple[float, float]:
    """Return nominal trimmed (width_pt, height_pt) of the finished book."""
    b = config.bleed
    if b.adjust_margins:
        out_w = max(1.0, config.page_width_pt + b.margin_outer_pt + b.margin_inner_pt)
        out_h = max(1.0, config.page_height_pt + b.margin_top_pt + b.margin_bottom_pt)
    else:
        out_w = max(1.0, config.page_width_pt)
        out_h = max(1.0, config.page_height_pt)
    trim_w = max(1.0, out_w - b.outer_pt - b.inner_pt)
    trim_h = max(1.0, out_h - b.top_pt - b.bottom_pt)
    return trim_w, trim_h


def compute_page_boxes(
    input_w_pt: float,
    input_h_pt: float,
    bleed: BleedConfig,
    fore_edge_side: Literal["right", "left"],
) -> PageBoxes:
    """Compute output page dimensions, nominal cut rect, inward rect, and mitered polygons.

    Coordinate system follows PyMuPDF: (0, 0) is top-left, +x right, +y down.
    """
    if bleed.adjust_margins:
        m_top = bleed.margin_top_pt
        m_bottom = bleed.margin_bottom_pt
        m_outer = bleed.margin_outer_pt
        m_inner = bleed.margin_inner_pt
    else:
        m_top = m_bottom = m_outer = m_inner = 0.0

    output_w = max(1.0, input_w_pt + m_outer + m_inner)
    output_h = max(1.0, input_h_pt + m_top + m_bottom)
    offset_x = m_inner if fore_edge_side == "right" else m_outer
    offset_y = m_top

    if fore_edge_side == "right":
        trim_x0 = bleed.inner_pt
        trim_x1 = output_w - bleed.outer_pt
    else:
        trim_x0 = bleed.outer_pt
        trim_x1 = output_w - bleed.inner_pt
    trim_y0 = bleed.top_pt
    trim_y1 = output_h - bleed.bottom_pt

    # Guard against degenerate trim boxes
    trim_x0 = max(0.0, min(output_w, trim_x0))
    trim_x1 = max(trim_x0, min(output_w, trim_x1))
    trim_y0 = max(0.0, min(output_h, trim_y0))
    trim_y1 = max(trim_y0, min(output_h, trim_y1))
    trim_rect = RectPt(trim_x0, trim_y0, trim_x1, trim_y1)

    d_in = max(0.0, bleed.inward_depth_pt)
    if bleed.color_origin is ColorOrigin.EDGE:
        iy_top = min(output_h, d_in)
        iy_bot = max(0.0, output_h - d_in)
        if iy_top > iy_bot:
            mid_y = 0.5 * output_h
            iy_top = mid_y
            iy_bot = mid_y
        if fore_edge_side == "right":
            ix_outer = max(0.0, output_w - d_in)
        else:
            ix_outer = min(output_w, d_in)
    else:
        iy_top = min(output_h, trim_y0 + d_in)
        iy_bot = max(0.0, trim_y1 - d_in)
        if iy_top > iy_bot:
            mid_y = 0.5 * (trim_y0 + trim_y1)
            iy_top = mid_y
            iy_bot = mid_y
        if fore_edge_side == "right":
            ix_outer = max(0.0, trim_x1 - d_in)
        else:
            ix_outer = min(output_w, trim_x0 + d_in)

    if fore_edge_side == "right":
        inward_rect = RectPt(trim_x0, iy_top, ix_outer, iy_bot)
        top_poly = (
            (0.0, 0.0),
            (output_w, 0.0),
            (ix_outer, iy_top),
            (0.0, iy_top),
        )
        fore_poly = (
            (output_w, 0.0),
            (output_w, output_h),
            (ix_outer, iy_bot),
            (ix_outer, iy_top),
        )
        bottom_poly = (
            (0.0, iy_bot),
            (ix_outer, iy_bot),
            (output_w, output_h),
            (0.0, output_h),
        )
    else:
        inward_rect = RectPt(ix_outer, iy_top, trim_x1, iy_bot)
        top_poly = (
            (0.0, 0.0),
            (output_w, 0.0),
            (output_w, iy_top),
            (ix_outer, iy_top),
        )
        fore_poly = (
            (0.0, 0.0),
            (ix_outer, iy_top),
            (ix_outer, iy_bot),
            (0.0, output_h),
        )
        bottom_poly = (
            (ix_outer, iy_bot),
            (output_w, iy_bot),
            (output_w, output_h),
            (0.0, output_h),
        )

    return PageBoxes(
        output_w_pt=output_w,
        output_h_pt=output_h,
        content_offset_x=offset_x,
        content_offset_y=offset_y,
        trim_rect=trim_rect,
        inward_rect=inward_rect,
        fore_edge_side=fore_edge_side,
        top_poly=top_poly,
        fore_poly=fore_poly,
        bottom_poly=bottom_poly,
    )
