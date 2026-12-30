"""PDF inspection, on-the-fly single-page preview, and full-book PDF export."""

from __future__ import annotations

import io
from dataclasses import dataclass
from typing import Callable, Optional

import pymupdf as fitz  # PyMuPDF
import numpy as np
from PIL import Image

from printed_edges.geometry import (
    PageBoxes,
    compute_page_boxes,
    page_sheet_info,
)
from printed_edges.models import BlendMode, BookConfig
from printed_edges.sampler import EdgeTextures, extract_page_strips


@dataclass(frozen=True)
class PdfInfo:
    path: str
    total_pages: int
    page_width_pt: float
    page_height_pt: float
    detected_bleed_top_pt: Optional[float] = None
    detected_bleed_bottom_pt: Optional[float] = None
    detected_bleed_outer_pt: Optional[float] = None
    detected_bleed_inner_pt: Optional[float] = None


def inspect_pdf(path: str) -> PdfInfo:
    """Read basic geometry and optional TrimBox bleed hints from a PDF."""
    with fitz.open(path) as doc:
        total = len(doc)
        if total == 0:
            raise ValueError("PDF has no pages.")
        p0 = doc[0]
        rect = p0.rect  # rotation-normalized visible rect
        w, h = float(rect.width), float(rect.height)

        bleed_top = bleed_bottom = bleed_outer = bleed_inner = None
        trim = p0.trimbox
        media = p0.mediabox
        if trim and media and (trim != media):
            # Convert mediabox/trimbox margins (taking rotation into account simply
            # for standard upright pages; fallback if rotated)
            if p0.rotation == 0:
                left_m = max(0.0, float(trim.x0 - media.x0))
                right_m = max(0.0, float(media.x1 - trim.x1))
                top_m = max(0.0, float(trim.y0 - media.y0))
                bot_m = max(0.0, float(media.y1 - trim.y1))
                if any(v > 0.1 for v in (left_m, right_m, top_m, bot_m)):
                    bleed_top = top_m
                    bleed_bottom = bot_m
                    # Page 1 is typically recto (spine left, fore-edge right)
                    bleed_inner = left_m
                    bleed_outer = right_m

        return PdfInfo(
            path=path,
            total_pages=total,
            page_width_pt=w,
            page_height_pt=h,
            detected_bleed_top_pt=bleed_top,
            detected_bleed_bottom_pt=bleed_bottom,
            detected_bleed_outer_pt=bleed_outer,
            detected_bleed_inner_pt=bleed_inner,
        )


def _pad_1d_strip(
    strip: np.ndarray,
    pad_start_pt: float,
    trim_span_pt: float,
    pad_end_pt: float,
) -> np.ndarray:
    """Pad a 1D (N, 3) strip across bleed margins by clamping edge pixels."""
    n = strip.shape[0]
    if trim_span_pt <= 1e-6 or n == 0:
        return strip
    px_per_pt = n / trim_span_pt
    pad_start = max(0, int(round(pad_start_pt * px_per_pt)))
    pad_end = max(0, int(round(pad_end_pt * px_per_pt)))
    parts = []
    if pad_start > 0:
        parts.append(np.repeat(strip[0:1], pad_start, axis=0))
    parts.append(strip)
    if pad_end > 0:
        parts.append(np.repeat(strip[-1:], pad_end, axis=0))
    return np.concatenate(parts, axis=0)


def _strip_to_png_bytes(strip: np.ndarray, horizontal: bool) -> bytes:
    """Encode a 1D RGB strip as a minimal 1-pixel-thick PNG."""
    if horizontal:
        arr = strip[np.newaxis, :, :]  # (1, W, 3)
    else:
        arr = strip[:, np.newaxis, :]  # (H, 1, 3)
    img = Image.fromarray(arr, mode="RGB")
    buf = io.BytesIO()
    img.save(buf, format="PNG", compress_level=6)
    return buf.getvalue()


def _set_page_resource_entry(
    doc: fitz.Document, page: fitz.Page, category: str, name: str, target_xref: int
) -> None:
    """Safely add ``/name target_xref 0 R`` under page ``/Resources/<category>``,
    handling both inline and indirect /Resources and /<category> dictionaries."""
    page_xref = page.xref
    res_type, res_val = doc.xref_get_key(page_xref, "Resources")
    if res_type == "xref":
        container_xref = int(res_val.split()[0])
        cat_key = category
    elif res_type == "dict":
        container_xref = page_xref
        cat_key = f"Resources/{category}"
    else:
        doc.xref_set_key(page_xref, "Resources", "<<>>")
        container_xref = page_xref
        cat_key = f"Resources/{category}"

    cat_type, cat_val = doc.xref_get_key(container_xref, cat_key)
    if cat_type == "xref":
        sub_xref = int(cat_val.split()[0])
        sub_obj = doc.xref_object(sub_xref)
        if f"/{name} " not in sub_obj:
            new_dict = sub_obj.rstrip()[:-2] + f" /{name} {target_xref} 0 R>>"
            doc.update_object(sub_xref, new_dict)
    elif cat_type == "dict":
        if f"/{name} " not in cat_val:
            new_dict = cat_val.rstrip()[:-2] + f" /{name} {target_xref} 0 R>>"
            doc.xref_set_key(container_xref, cat_key, new_dict)
    else:
        doc.xref_set_key(container_xref, cat_key, f"<</{name} {target_xref} 0 R>>")


def _ensure_multiply_extgstate(doc: fitz.Document, page: fitz.Page) -> str:
    """Ensure the page Resources dictionary has a /PE_Mul Multiply ExtGState."""
    gs_name = "PE_Mul"
    gs_xref = getattr(doc, "_pe_mul_gs_xref", None)
    if gs_xref is None:
        gs_xref = doc.get_new_xref()
        doc.update_object(gs_xref, "<</Type /ExtGState /BM /Multiply>>")
        setattr(doc, "_pe_mul_gs_xref", gs_xref)

    _set_page_resource_entry(doc, page, "ExtGState", gs_name, gs_xref)
    return gs_name


def _create_image_xobject(doc: fitz.Document, png_bytes: bytes) -> tuple[int, int, int]:
    """Create a raw RGB Image XObject in ``doc`` and return (xref, w, h)."""
    with Image.open(io.BytesIO(png_bytes)) as img:
        rgb = img.convert("RGB")
        w, h = rgb.size
        raw = rgb.tobytes()

    xref = doc.get_new_xref()
    doc.update_object(
        xref,
        f"<</Type /XObject /Subtype /Image /Width {w} /Height {h} "
        f"/ColorSpace /DeviceRGB /BitsPerComponent 8>>",
    )
    doc.update_stream(xref, raw, compress=True)
    return xref, w, h


def _attach_xobject(doc: fitz.Document, page: fitz.Page, name: str, xref: int) -> None:
    _set_page_resource_entry(doc, page, "XObject", name, xref)


def _draw_clipped_strip(
    doc: fitz.Document,
    page: fitz.Page,
    xobj_name: str,
    xobj_xref: int,
    poly_fitz: tuple[tuple[float, float], ...],
    rect_fitz: tuple[float, float, float, float],
    use_multiply: bool,
) -> bytes:
    """Build PDF content-stream commands drawing an image XObject clipped to a polygon.

    ``poly_fitz`` and ``rect_fitz`` (x0, y0, x1, y1) are in PyMuPDF top-left coordinates
    and converted to PDF bottom-left coordinates here.
    """
    _attach_xobject(doc, page, xobj_name, xobj_xref)
    page_h = float(page.rect.height)

    rx0, ry0, rx1, ry1 = rect_fitz
    rw = max(1e-3, rx1 - rx0)
    rh = max(1e-3, ry1 - ry0)
    pdf_tx = rx0
    pdf_ty = page_h - ry1  # bottom edge in PDF coords

    cmds = ["q"]
    if use_multiply:
        gs_name = _ensure_multiply_extgstate(doc, page)
        cmds.append(f"/{gs_name} gs")

    # Polygon clip path in PDF bottom-left coordinates
    for idx, (px, py) in enumerate(poly_fitz):
        op = "m" if idx == 0 else "l"
        cmds.append(f"{px:.4f} {page_h - py:.4f} {op}")
    cmds.append("h W n")

    # Map unit square [0,1]x[0,1] to target rectangle and paint XObject
    cmds.append(f"{rw:.4f} 0 0 {rh:.4f} {pdf_tx:.4f} {pdf_ty:.4f} cm")
    cmds.append(f"/{xobj_name} Do")
    cmds.append("Q")
    return ("\n".join(cmds) + "\n").encode("ascii")


def _append_content_stream(
    doc: fitz.Document, page: fitz.Page, stream_bytes: bytes
) -> None:
    """Append a standalone content stream to ``page``."""
    xref = doc.get_new_xref()
    doc.update_object(xref, "<<>>")
    doc.update_stream(xref, stream_bytes)

    page_xref = page.xref
    c_type, c_val = doc.xref_get_key(page_xref, "Contents")
    if c_type == "array":
        inner = c_val.strip()[1:-1].strip()
        doc.xref_set_key(page_xref, "Contents", f"[{inner} {xref} 0 R]")
    elif c_type == "xref":
        doc.xref_set_key(page_xref, "Contents", f"[{c_val} {xref} 0 R]")
    else:
        doc.xref_set_key(page_xref, "Contents", f"{xref} 0 R")


def _paint_strips_on_page(
    out_doc: fitz.Document,
    out_page: fitz.Page,
    boxes: PageBoxes,
    top_strip: Optional[np.ndarray],
    fore_strip: Optional[np.ndarray],
    bottom_strip: Optional[np.ndarray],
    use_multiply: bool,
) -> None:
    """Draw the three mitered bleed strips onto ``out_page``."""
    stream_parts: list[bytes] = []
    trim = boxes.trim_rect
    W = boxes.output_w_pt
    H = boxes.output_h_pt

    if top_strip is not None and top_strip.shape[0] > 0:
        padded = _pad_1d_strip(top_strip, trim.x0, trim.width, W - trim.x1)
        png = _strip_to_png_bytes(padded, horizontal=True)
        xref, _, _ = _create_image_xobject(out_doc, png)
        # Height of top band goes from y=0 down to max y in top_poly
        band_h = max(p[1] for p in boxes.top_poly)
        if band_h > 0.01:
            stream_parts.append(
                _draw_clipped_strip(
                    out_doc,
                    out_page,
                    "PE_Top",
                    xref,
                    boxes.top_poly,
                    (0.0, 0.0, W, band_h),
                    use_multiply,
                )
            )

    if fore_strip is not None and fore_strip.shape[0] > 0:
        padded = _pad_1d_strip(fore_strip, trim.y0, trim.height, H - trim.y1)
        png = _strip_to_png_bytes(padded, horizontal=False)
        xref, _, _ = _create_image_xobject(out_doc, png)
        xs = [p[0] for p in boxes.fore_poly]
        x0, x1 = min(xs), max(xs)
        if (x1 - x0) > 0.01:
            stream_parts.append(
                _draw_clipped_strip(
                    out_doc,
                    out_page,
                    "PE_Fore",
                    xref,
                    boxes.fore_poly,
                    (x0, 0.0, x1, H),
                    use_multiply,
                )
            )

    if bottom_strip is not None and bottom_strip.shape[0] > 0:
        padded = _pad_1d_strip(bottom_strip, trim.x0, trim.width, W - trim.x1)
        png = _strip_to_png_bytes(padded, horizontal=True)
        xref, _, _ = _create_image_xobject(out_doc, png)
        y0 = min(p[1] for p in boxes.bottom_poly)
        if (H - y0) > 0.01:
            stream_parts.append(
                _draw_clipped_strip(
                    out_doc,
                    out_page,
                    "PE_Bot",
                    xref,
                    boxes.bottom_poly,
                    (0.0, y0, W, H),
                    use_multiply,
                )
            )

    if stream_parts:
        _append_content_stream(out_doc, out_page, b"".join(stream_parts))


def compose_single_page(
    src_doc: fitz.Document,
    out_doc: fitz.Document,
    page_index_0: int,
    config: BookConfig,
    textures: EdgeTextures,
) -> tuple[fitz.Page, PageBoxes]:
    """Build one output page in ``out_doc`` from ``src_doc[page_index_0]``."""
    src_page = src_doc[page_index_0]
    src_w = float(src_page.rect.width)
    src_h = float(src_page.rect.height)

    info = page_sheet_info(
        page_index_0,
        first_page_is_verso=config.first_page_is_verso,
        rtl_binding=config.rtl_binding,
    )
    boxes = compute_page_boxes(src_w, src_h, config.bleed, info.fore_edge_side)

    out_page = out_doc.new_page(width=boxes.output_w_pt, height=boxes.output_h_pt)

    # Set TrimBox and BleedBox metadata for print workflows.
    # Clamp to out_page.mediabox because PyMuPDF stores MediaBox in 32-bit
    # float precision, which can round down slightly below float64 output dims.
    trim = boxes.trim_rect
    trim_rect = fitz.Rect(trim.x0, trim.y0, trim.x1, trim.y1) & out_page.mediabox
    if not trim_rect.is_empty and trim_rect.width > 1.0 and trim_rect.height > 1.0:
        out_page.set_trimbox(trim_rect)
    out_page.set_bleedbox(out_page.mediabox)

    # Check if this page falls inside the user's paint page range
    page_num_1 = page_index_0 + 1
    end_page = config.end_page if config.end_page > 0 else len(src_doc)
    should_paint = (
        textures.has_any
        and config.start_page <= page_num_1 <= end_page
    )

    content_rect = fitz.Rect(
        boxes.content_offset_x,
        boxes.content_offset_y,
        boxes.content_offset_x + src_w,
        boxes.content_offset_y + src_h,
    )

    if should_paint:
        top_strip, fore_strip, bottom_strip = extract_page_strips(
            textures, info.sheet_index, info.fore_edge_side
        )
        if config.blend_mode is BlendMode.BEHIND:
            _paint_strips_on_page(
                out_doc, out_page, boxes, top_strip, fore_strip, bottom_strip, False
            )
            out_page.show_pdf_page(content_rect, src_doc, page_index_0)
        else:
            out_page.show_pdf_page(content_rect, src_doc, page_index_0)
            out_page.wrap_contents()
            _paint_strips_on_page(
                out_doc,
                out_page,
                boxes,
                top_strip,
                fore_strip,
                bottom_strip,
                use_multiply=(config.blend_mode is BlendMode.MULTIPLY),
            )
    else:
        out_page.show_pdf_page(content_rect, src_doc, page_index_0)

    return out_page, boxes


def render_page_preview(
    src_doc: fitz.Document,
    page_index_0: int,
    config: BookConfig,
    textures: EdgeTextures,
    dpi: int = 120,
) -> tuple[np.ndarray, PageBoxes]:
    """Render a single composed page to an RGB uint8 numpy array for live preview."""
    with fitz.open() as tmp_doc:
        out_page, boxes = compose_single_page(
            src_doc, tmp_doc, page_index_0, config, textures
        )
        scale = dpi / 72.0
        pix = out_page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
        arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(
            pix.height, pix.width, 3
        )
        return arr.copy(), boxes


def export_pdf(
    config: BookConfig,
    textures: EdgeTextures,
    output_path: str,
    progress_cb: Optional[Callable[[int, int], None]] = None,
    cancel_check: Optional[Callable[[], bool]] = None,
) -> None:
    """Export the full book PDF with painted edge borders to ``output_path``."""
    if not config.pdf_path:
        raise ValueError("No input PDF configured.")

    with fitz.open(config.pdf_path) as src_doc:
        total = len(src_doc)
        with fitz.open() as out_doc:
            for idx in range(total):
                if cancel_check and cancel_check():
                    raise RuntimeError("Export cancelled.")
                compose_single_page(src_doc, out_doc, idx, config, textures)
                if progress_cb:
                    progress_cb(idx + 1, total)

            # Preserve document metadata and table of contents
            if src_doc.metadata:
                out_doc.set_metadata(src_doc.metadata)
            toc = src_doc.get_toc()
            if toc:
                out_doc.set_toc(toc)

            out_doc.save(output_path, garbage=3, deflate=True)
