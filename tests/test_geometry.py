"""Unit tests for book geometry, bleed boxes, and recto/verso mapping."""

from __future__ import annotations

import pytest

from printed_edges.geometry import (
    PT_PER_INCH,
    compute_page_boxes,
    from_pt,
    inferred_sheet_thickness_pt,
    page_sheet_info,
    sheet_count,
    to_pt,
)
from printed_edges.models import BleedConfig, ColorOrigin, Unit


def test_unit_conversions() -> None:
    assert to_pt(1.0, Unit.INCHES) == pytest.approx(72.0)
    assert from_pt(72.0, Unit.INCHES) == pytest.approx(1.0)
    assert to_pt(25.4, Unit.MM) == pytest.approx(72.0)
    assert from_pt(72.0, Unit.MM) == pytest.approx(25.4)


def test_sheet_count_and_thickness() -> None:
    assert sheet_count(0) == 0
    assert sheet_count(1) == 1
    assert sheet_count(2) == 1
    assert sheet_count(3) == 2
    assert sheet_count(200) == 100
    assert sheet_count(200, first_page_is_verso=True) == 101
    assert inferred_sheet_thickness_pt(72.0, 200) == pytest.approx(0.36)


def test_recto_verso_mapping() -> None:
    p0 = page_sheet_info(0)
    p1 = page_sheet_info(1)
    p2 = page_sheet_info(2)
    assert (p0.sheet_index, p0.is_recto, p0.fore_edge_side) == (0, True, "right")
    assert (p1.sheet_index, p1.is_recto, p1.fore_edge_side) == (0, False, "left")
    assert (p2.sheet_index, p2.is_recto, p2.fore_edge_side) == (1, True, "right")

    # RTL flips fore-edge side
    p0_rtl = page_sheet_info(0, rtl_binding=True)
    p1_rtl = page_sheet_info(1, rtl_binding=True)
    assert p0_rtl.fore_edge_side == "left"
    assert p1_rtl.fore_edge_side == "right"


def test_page_boxes_existing_bleed() -> None:
    bleed = BleedConfig(
        top_pt=9.0,
        bottom_pt=9.0,
        outer_pt=9.0,
        inner_pt=0.0,
        inward_depth_pt=4.0,
        color_origin=ColorOrigin.CUT,
        adjust_margins=False,
    )
    w, h = 6.125 * PT_PER_INCH, 9.25 * PT_PER_INCH

    recto = compute_page_boxes(w, h, bleed, "right")
    assert recto.output_w_pt == pytest.approx(w)
    assert recto.output_h_pt == pytest.approx(h)
    assert recto.trim_rect.x0 == pytest.approx(0.0)
    assert recto.trim_rect.x1 == pytest.approx(w - 9.0)
    assert recto.trim_rect.y0 == pytest.approx(9.0)
    assert recto.trim_rect.y1 == pytest.approx(h - 9.0)
    assert recto.inward_rect.x1 == pytest.approx(w - 13.0)

    verso = compute_page_boxes(w, h, bleed, "left")
    assert verso.trim_rect.x0 == pytest.approx(9.0)
    assert verso.trim_rect.x1 == pytest.approx(w)
    assert verso.inward_rect.x0 == pytest.approx(13.0)


def test_page_boxes_adjust_margins_expand_and_crop() -> None:
    bleed = BleedConfig(
        top_pt=9.0,
        bottom_pt=9.0,
        outer_pt=9.0,
        inner_pt=0.0,
        inward_depth_pt=5.0,
        color_origin=ColorOrigin.CUT,
        adjust_margins=True,
        margin_top_pt=9.0,
        margin_bottom_pt=9.0,
        margin_outer_pt=9.0,
        margin_inner_pt=0.0,
    )
    trim_w, trim_h = 6.0 * PT_PER_INCH, 9.0 * PT_PER_INCH

    recto = compute_page_boxes(trim_w, trim_h, bleed, "right")
    assert recto.output_w_pt == pytest.approx(trim_w + 9.0)
    assert recto.output_h_pt == pytest.approx(trim_h + 18.0)
    assert recto.content_offset_x == pytest.approx(0.0)
    assert recto.content_offset_y == pytest.approx(9.0)
    assert recto.trim_rect.width == pytest.approx(trim_w)
    assert recto.trim_rect.height == pytest.approx(trim_h)

    verso = compute_page_boxes(trim_w, trim_h, bleed, "left")
    assert verso.content_offset_x == pytest.approx(9.0)
    assert verso.trim_rect.x0 == pytest.approx(9.0)
    assert verso.trim_rect.x1 == pytest.approx(9.0 + trim_w)

    # Negative margin crops the output PDF
    crop_bleed = BleedConfig(
        top_pt=0.0,
        bottom_pt=0.0,
        outer_pt=0.0,
        inner_pt=0.0,
        inward_depth_pt=5.0,
        adjust_margins=True,
        margin_top_pt=-6.0,
        margin_bottom_pt=-6.0,
        margin_outer_pt=-10.0,
        margin_inner_pt=0.0,
    )
    cropped = compute_page_boxes(trim_w, trim_h, crop_bleed, "right")
    assert cropped.output_w_pt == pytest.approx(trim_w - 10.0)
    assert cropped.output_h_pt == pytest.approx(trim_h - 12.0)
    assert cropped.content_offset_y == pytest.approx(-6.0)


def test_page_boxes_color_from_edge_vs_cut() -> None:
    w, h = 6.0 * PT_PER_INCH, 9.0 * PT_PER_INCH
    bleed_edge = BleedConfig(
        top_pt=9.0,
        bottom_pt=9.0,
        outer_pt=9.0,
        inner_pt=0.0,
        inward_depth_pt=5.0,
        color_origin=ColorOrigin.EDGE,
        adjust_margins=False,
    )

    recto = compute_page_boxes(w, h, bleed_edge, "right")
    assert recto.output_w_pt == pytest.approx(w)
    assert recto.output_h_pt == pytest.approx(h)
    # Trim rect still reflects bleed/cut inset
    assert recto.trim_rect.x1 == pytest.approx(w - 9.0)
    assert recto.trim_rect.y0 == pytest.approx(9.0)
    # Color distance is measured from the PDF edge (5pt), not from trim (9+5=14pt)
    assert recto.inward_rect.x1 == pytest.approx(w - 5.0)
    assert recto.inward_rect.y0 == pytest.approx(5.0)
    assert recto.inward_rect.y1 == pytest.approx(h - 5.0)

    verso = compute_page_boxes(w, h, bleed_edge, "left")
    assert verso.inward_rect.x0 == pytest.approx(5.0)
    assert verso.inward_rect.y0 == pytest.approx(5.0)
