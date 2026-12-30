"""Artwork loading, scaling/cropping, wraparound slicing, and per-sheet sampling."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import numpy as np
from PIL import Image

from printed_edges.geometry import compute_trim_size_pt, sheet_count
from printed_edges.models import (
    ArtworkMode,
    BookConfig,
    CoverArtMode,
    EdgeImageConfig,
    FitMode,
)


@dataclass
class EdgeTextures:
    """Canonical RGB uint8 textures for the three book edges.

    All textures have their second dimension equal to ``num_sheets`` (index 0 =
    first sheet / front cover side, index num_sheets - 1 = last sheet / back):

    - ``top``: shape (W_px, num_sheets, 3), row 0 = spine, row W_px-1 = fore-edge
    - ``fore``: shape (H_px, num_sheets, 3), row 0 = top, row H_px-1 = bottom
    - ``bottom``: shape (W_px, num_sheets, 3), row 0 = fore-edge, row W_px-1 = spine
    """

    top: Optional[np.ndarray] = None
    fore: Optional[np.ndarray] = None
    bottom: Optional[np.ndarray] = None

    @property
    def has_any(self) -> bool:
        return self.top is not None or self.fore is not None or self.bottom is not None


@dataclass
class CoverTextures:
    """Canonical RGB uint8 textures for display-only 3D book covers.

    All textures are upright (row 0 = top, row H-1 = bottom):
    - ``front``: shape (H_px, W_px, 3), col 0 = spine, col W-1 = fore-edge
    - ``spine``: shape (H_px, T_px, 3), col 0 = back, col T-1 = front
    - ``back``: shape (H_px, W_px, 3), col 0 = fore-edge, col W-1 = spine
    """

    front: Optional[np.ndarray] = None
    spine: Optional[np.ndarray] = None
    back: Optional[np.ndarray] = None

    @property
    def has_any(self) -> bool:
        return (
            self.front is not None
            or self.spine is not None
            or self.back is not None
        )


def load_oriented_image(cfg: EdgeImageConfig) -> Optional[Image.Image]:
    """Load an RGB PIL Image and apply rotation/flip settings."""
    if not cfg.path:
        return None
    with Image.open(cfg.path) as raw:
        img = raw.convert("RGB")
    rot = cfg.rotate_90 % 360
    if rot == 90:
        img = img.transpose(Image.Transpose.ROTATE_270)  # clockwise 90
    elif rot == 180:
        img = img.transpose(Image.Transpose.ROTATE_180)
    elif rot == 270:
        img = img.transpose(Image.Transpose.ROTATE_90)  # clockwise 270
    if cfg.flip_h:
        img = img.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    if cfg.flip_v:
        img = img.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    return img


def fit_and_sample_image(
    img: Image.Image,
    target_phys_w: float,
    target_phys_h: float,
    out_px_w: int,
    out_px_h: int,
    fit_mode: FitMode,
    offset_x: float = 0.0,
    offset_y: float = 0.0,
) -> np.ndarray:
    """Fit ``img`` into physical aspect ratio (target_phys_w x target_phys_h)
    and resample to ``(out_px_h, out_px_w, 3)`` RGB uint8.

    - ``STRETCH``: scales image independently in X and Y to fill target.
    - ``FIT_WIDTH``: matches target physical width; crops height if taller than
      target aspect (using ``offset_y`` in [-1, 1]), or scales up to fill if shorter
      (Wait: if image is shorter than target when Fit Width is chosen, we pad with
      edge pixels or clamp — actually, to avoid ugly unexpected borders while keeping
      exact width scale, let's check: for Fit Width, scale = target_w / img_w;
      visible_img_h = target_h / scale = img_w * (target_h / target_w). If visible_img_h
      <= img_h, we crop vertically; if visible_img_h > img_h, we clamp/extend edge
      pixels or center on white—edge-pixel clamping is much nicer for book edges!).
    - ``FIT_HEIGHT``: symmetric to ``FIT_WIDTH`` along the horizontal axis.
    """
    out_px_w = max(1, int(out_px_w))
    out_px_h = max(1, int(out_px_h))
    src_w, src_h = img.size
    target_aspect = max(1e-6, target_phys_w) / max(1e-6, target_phys_h)

    if fit_mode is FitMode.STRETCH:
        resized = img.resize((out_px_w, out_px_h), Image.Resampling.LANCZOS)
        return np.asarray(resized, dtype=np.uint8)

    ox = max(-1.0, min(1.0, offset_x))
    oy = max(-1.0, min(1.0, offset_y))

    if fit_mode is FitMode.FIT_WIDTH:
        # Width matches full source width; height window is src_w / target_aspect
        win_h = src_w / target_aspect
        if win_h <= src_h:
            max_shift = (src_h - win_h) * 0.5
            cy = src_h * 0.5 + oy * max_shift
            top = cy - win_h * 0.5
            bottom = cy + win_h * 0.5
            cropped = img.crop((0.0, top, float(src_w), bottom))
            resized = cropped.resize((out_px_w, out_px_h), Image.Resampling.LANCZOS)
            return np.asarray(resized, dtype=np.uint8)
        else:
            # Source is shorter than target height: place scaled source inside output
            # and extend edge pixels vertically so there are no unintended blank bands.
            scaled_h = max(1, int(round(out_px_h * (src_h / win_h))))
            scaled = np.asarray(
                img.resize((out_px_w, scaled_h), Image.Resampling.LANCZOS),
                dtype=np.uint8,
            )
            out = np.empty((out_px_h, out_px_w, 3), dtype=np.uint8)
            pad_total = out_px_h - scaled_h
            pad_top = int(round(pad_total * 0.5 * (1.0 + oy)))
            pad_top = max(0, min(pad_total, pad_top))
            out[pad_top : pad_top + scaled_h] = scaled
            if pad_top > 0:
                out[:pad_top] = scaled[0:1]
            if pad_top + scaled_h < out_px_h:
                out[pad_top + scaled_h :] = scaled[-1:]
            return out

    # FitMode.FIT_HEIGHT
    win_w = src_h * target_aspect
    if win_w <= src_w:
        max_shift = (src_w - win_w) * 0.5
        cx = src_w * 0.5 + ox * max_shift
        left = cx - win_w * 0.5
        right = cx + win_w * 0.5
        cropped = img.crop((left, 0.0, right, float(src_h)))
        resized = cropped.resize((out_px_w, out_px_h), Image.Resampling.LANCZOS)
        return np.asarray(resized, dtype=np.uint8)
    else:
        scaled_w = max(1, int(round(out_px_w * (src_w / win_w))))
        scaled = np.asarray(
            img.resize((scaled_w, out_px_h), Image.Resampling.LANCZOS),
            dtype=np.uint8,
        )
        out = np.empty((out_px_h, out_px_w, 3), dtype=np.uint8)
        pad_total = out_px_w - scaled_w
        pad_left = int(round(pad_total * 0.5 * (1.0 + ox)))
        pad_left = max(0, min(pad_total, pad_left))
        out[:, pad_left : pad_left + scaled_w] = scaled
        if pad_left > 0:
            out[:, :pad_left] = scaled[:, 0:1]
        if pad_left + scaled_w < out_px_w:
            out[:, pad_left + scaled_w :] = scaled[:, -1:]
        return out


def build_edge_textures(
    config: BookConfig,
    dpi: int = 150,
    num_sheets_override: Optional[int] = None,
) -> EdgeTextures:
    """Build the canonical (top, fore, bottom) edge textures for ``config``."""
    num_sheets = (
        num_sheets_override
        if num_sheets_override is not None
        else sheet_count(config.total_pages, config.first_page_is_verso)
    )
    if num_sheets <= 0:
        num_sheets = 100  # Fallback for preview before PDF is loaded

    trim_w_pt, trim_h_pt = compute_trim_size_pt(config)
    thickness_pt = max(1.0, config.book_thickness_pt)

    w_px = max(4, int(round((trim_w_pt / 72.0) * dpi)))
    h_px = max(4, int(round((trim_h_pt / 72.0) * dpi)))

    if config.artwork_mode is ArtworkMode.SINGLE_WRAPAROUND:
        img = load_oriented_image(config.wraparound)
        if img is None:
            return EdgeTextures()
        total_wrap_pt = trim_w_pt + trim_h_pt + trim_w_pt
        total_wrap_px = w_px + h_px + w_px
        sampled = fit_and_sample_image(
            img=img,
            target_phys_w=thickness_pt,
            target_phys_h=total_wrap_pt,
            out_px_w=num_sheets,
            out_px_h=total_wrap_px,
            fit_mode=config.wraparound.fit_mode,
            offset_x=config.wraparound.offset_x,
            offset_y=config.wraparound.offset_y,
        )
        top_tex = sampled[:w_px, :, :].copy()
        fore_tex = sampled[w_px : w_px + h_px, :, :].copy()
        bottom_tex = sampled[w_px + h_px :, :, :].copy()
        return EdgeTextures(top=top_tex, fore=fore_tex, bottom=bottom_tex)

    # THREE_EDGES mode
    top_tex = None
    fore_tex = None
    bottom_tex = None

    top_img = load_oriented_image(config.top_edge)
    if top_img is not None:
        top_tex = fit_and_sample_image(
            img=top_img,
            target_phys_w=thickness_pt,
            target_phys_h=trim_w_pt,
            out_px_w=num_sheets,
            out_px_h=w_px,
            fit_mode=config.top_edge.fit_mode,
            offset_x=config.top_edge.offset_x,
            offset_y=config.top_edge.offset_y,
        )

    fore_img = load_oriented_image(config.fore_edge)
    if fore_img is not None:
        fore_tex = fit_and_sample_image(
            img=fore_img,
            target_phys_w=thickness_pt,
            target_phys_h=trim_h_pt,
            out_px_w=num_sheets,
            out_px_h=h_px,
            fit_mode=config.fore_edge.fit_mode,
            offset_x=config.fore_edge.offset_x,
            offset_y=config.fore_edge.offset_y,
        )

    bottom_img = load_oriented_image(config.bottom_edge)
    if bottom_img is not None:
        bottom_tex = fit_and_sample_image(
            img=bottom_img,
            target_phys_w=thickness_pt,
            target_phys_h=trim_w_pt,
            out_px_w=num_sheets,
            out_px_h=w_px,
            fit_mode=config.bottom_edge.fit_mode,
            offset_x=config.bottom_edge.offset_x,
            offset_y=config.bottom_edge.offset_y,
        )

    return EdgeTextures(top=top_tex, fore=fore_tex, bottom=bottom_tex)


def build_cover_textures(
    config: BookConfig,
    dpi: int = 150,
) -> CoverTextures:
    """Build display-only (front, spine, back) cover textures for ``config``."""
    if config.cover_art_mode is CoverArtMode.NONE:
        return CoverTextures()

    trim_w_pt, trim_h_pt = compute_trim_size_pt(config)
    thickness_pt = max(1.0, config.book_thickness_pt)

    w_px = max(4, int(round((trim_w_pt / 72.0) * dpi)))
    h_px = max(4, int(round((trim_h_pt / 72.0) * dpi)))
    t_px = max(4, int(round((thickness_pt / 72.0) * dpi)))

    if config.cover_art_mode is CoverArtMode.WRAPAROUND:
        img = load_oriented_image(config.cover_wraparound)
        if img is None:
            return CoverTextures()
        total_w_pt = trim_w_pt + thickness_pt + trim_w_pt
        total_w_px = w_px + t_px + w_px
        sampled = fit_and_sample_image(
            img=img,
            target_phys_w=total_w_pt,
            target_phys_h=trim_h_pt,
            out_px_w=total_w_px,
            out_px_h=h_px,
            fit_mode=config.cover_wraparound.fit_mode,
            offset_x=config.cover_wraparound.offset_x,
            offset_y=config.cover_wraparound.offset_y,
        )
        back_tex = sampled[:, :w_px, :].copy()
        spine_tex = sampled[:, w_px : w_px + t_px, :].copy()
        front_tex = sampled[:, w_px + t_px :, :].copy()
        return CoverTextures(front=front_tex, spine=spine_tex, back=back_tex)

    # CoverArtMode.SEPARATE
    front_tex = None
    spine_tex = None
    back_tex = None

    front_img = load_oriented_image(config.front_cover)
    if front_img is not None:
        front_tex = fit_and_sample_image(
            img=front_img,
            target_phys_w=trim_w_pt,
            target_phys_h=trim_h_pt,
            out_px_w=w_px,
            out_px_h=h_px,
            fit_mode=config.front_cover.fit_mode,
            offset_x=config.front_cover.offset_x,
            offset_y=config.front_cover.offset_y,
        )

    spine_img = load_oriented_image(config.spine_cover)
    if spine_img is not None:
        spine_tex = fit_and_sample_image(
            img=spine_img,
            target_phys_w=thickness_pt,
            target_phys_h=trim_h_pt,
            out_px_w=t_px,
            out_px_h=h_px,
            fit_mode=config.spine_cover.fit_mode,
            offset_x=config.spine_cover.offset_x,
            offset_y=config.spine_cover.offset_y,
        )

    back_img = load_oriented_image(config.back_cover)
    if back_img is not None:
        back_tex = fit_and_sample_image(
            img=back_img,
            target_phys_w=trim_w_pt,
            target_phys_h=trim_h_pt,
            out_px_w=w_px,
            out_px_h=h_px,
            fit_mode=config.back_cover.fit_mode,
            offset_x=config.back_cover.offset_x,
            offset_y=config.back_cover.offset_y,
        )

    return CoverTextures(front=front_tex, spine=spine_tex, back=back_tex)


def extract_page_strips(
    textures: EdgeTextures,
    sheet_index: int,
    fore_edge_side: str,
) -> tuple[Optional[np.ndarray], Optional[np.ndarray], Optional[np.ndarray]]:
    """Extract 1D RGB strips (top, fore, bottom) oriented for a specific page.

    Returns:
      - ``top_strip``: shape (W_px, 3) running left-to-right across the page trim width
      - ``fore_strip``: shape (H_px, 3) running top-to-bottom across the page trim height
      - ``bottom_strip``: shape (W_px, 3) running left-to-right across the page trim width
    """
    top_strip = None
    fore_strip = None
    bottom_strip = None

    if textures.top is not None:
        s = max(0, min(textures.top.shape[1] - 1, sheet_index))
        strip = textures.top[:, s, :]  # spine (0) -> fore-edge (W-1)
        top_strip = strip if fore_edge_side == "right" else strip[::-1].copy()

    if textures.fore is not None:
        s = max(0, min(textures.fore.shape[1] - 1, sheet_index))
        fore_strip = textures.fore[:, s, :]  # top (0) -> bottom (H-1)

    if textures.bottom is not None:
        s = max(0, min(textures.bottom.shape[1] - 1, sheet_index))
        strip = textures.bottom[:, s, :]  # fore-edge (0) -> spine (W-1)
        bottom_strip = strip[::-1].copy() if fore_edge_side == "right" else strip

    return top_strip, fore_strip, bottom_strip
