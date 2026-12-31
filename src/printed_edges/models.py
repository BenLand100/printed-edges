"""Data models and configuration enums for Printed Edges."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class Unit(Enum):
    INCHES = "in"
    MM = "mm"

    @property
    def label(self) -> str:
        return "in" if self is Unit.INCHES else "mm"


class FitMode(Enum):
    STRETCH = "stretch"
    FIT_WIDTH = "fit_width"
    FIT_HEIGHT = "fit_height"

    @property
    def label(self) -> str:
        return {
            FitMode.STRETCH: "Scale Both (Stretch)",
            FitMode.FIT_WIDTH: "Fit Width (Crop Height)",
            FitMode.FIT_HEIGHT: "Fit Height (Crop Width)",
        }[self]


class ArtworkMode(Enum):
    SINGLE_WRAPAROUND = "single"
    THREE_EDGES = "three"


class CoverArtMode(Enum):
    NONE = "none"
    WRAPAROUND = "wraparound"
    SEPARATE = "separate"


class BlendMode(Enum):
    MULTIPLY = "multiply"
    BEHIND = "behind"
    OVERWRITE = "overwrite"

    @property
    def label(self) -> str:
        return {
            BlendMode.MULTIPLY: "Multiply on Top (Recommended)",
            BlendMode.BEHIND: "Behind Page Content",
            BlendMode.OVERWRITE: "Overwrite on Top",
        }[self]


class ColorOrigin(Enum):
    CUT = "cut"
    EDGE = "edge"


class ThicknessMode(Enum):
    TOTAL = "total"
    SHEET = "sheet"


@dataclass
class EdgeImageConfig:
    path: Optional[str] = None
    fit_mode: FitMode = FitMode.STRETCH
    offset_x: float = 0.0  # -1.0 (left/top) to +1.0 (right/bottom), 0.0 = center
    offset_y: float = 0.0
    rotate_90: int = 0  # 0, 90, 180, 270 clockwise
    flip_h: bool = False
    flip_v: bool = False


@dataclass
class BleedConfig:
    top_pt: float = 9.0  # 0.125 in
    bottom_pt: float = 9.0  # 0.125 in
    outer_pt: float = 9.0  # 0.125 in
    inner_pt: float = 0.0  # 0 in at spine by default
    inward_depth_pt: float = 4.252  # ~1.5 mm color distance
    color_origin: ColorOrigin = ColorOrigin.CUT
    adjust_margins: bool = False
    margin_top_pt: float = 0.0
    margin_bottom_pt: float = 0.0
    margin_outer_pt: float = 0.0
    margin_inner_pt: float = 0.0


@dataclass
class BookConfig:
    pdf_path: Optional[str] = None
    total_pages: int = 0
    page_width_pt: float = 441.0  # 6.125 in default (6x9 with 0.125 bleed)
    page_height_pt: float = 666.0  # 9.25 in default
    book_thickness_pt: float = 36.0  # 0.5 in default
    thickness_mode: ThicknessMode = ThicknessMode.TOTAL
    sheet_thickness_pt: float = 0.288  # ~0.004 in (~101.6 um) default
    unit: Unit = Unit.INCHES
    bleed: BleedConfig = field(default_factory=BleedConfig)
    artwork_mode: ArtworkMode = ArtworkMode.SINGLE_WRAPAROUND
    wraparound: EdgeImageConfig = field(default_factory=EdgeImageConfig)
    top_edge: EdgeImageConfig = field(default_factory=EdgeImageConfig)
    fore_edge: EdgeImageConfig = field(default_factory=EdgeImageConfig)
    bottom_edge: EdgeImageConfig = field(default_factory=EdgeImageConfig)
    cover_art_mode: CoverArtMode = CoverArtMode.NONE
    cover_wraparound: EdgeImageConfig = field(default_factory=EdgeImageConfig)
    front_cover: EdgeImageConfig = field(default_factory=EdgeImageConfig)
    spine_cover: EdgeImageConfig = field(default_factory=EdgeImageConfig)
    back_cover: EdgeImageConfig = field(default_factory=EdgeImageConfig)
    blend_mode: BlendMode = BlendMode.MULTIPLY
    first_page_is_verso: bool = False
    rtl_binding: bool = False
    start_page: int = 1  # 1-indexed inclusive
    end_page: int = 0  # 0 = through last page
    export_dpi: int = 300
