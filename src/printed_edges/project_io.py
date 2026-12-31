"""Monolithic project save/load (.peproj) embedding PDF, images, and UI state."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
import tempfile
from typing import Any, Optional
import zipfile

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

PROJECT_EXTENSION = ".peproj"
PROJECT_FILE_FILTER = "Printed Edges Project (*.peproj);;All Files (*)"
FORMAT_VERSION = 1
MANIFEST_FILENAME = "project.json"

_IMAGE_SLOTS: tuple[str, ...] = (
    "wraparound",
    "top_edge",
    "fore_edge",
    "bottom_edge",
    "cover_wraparound",
    "front_cover",
    "spine_cover",
    "back_cover",
)


@dataclass
class UiState:
    """View/preview state saved alongside BookConfig."""

    camera_yaw: float = -48.0
    camera_pitch: float = 24.0
    camera_zoom: float = 1.0
    render_bg_index: int = 0
    render_custom_bg_hex: str = "#d8e2ec"
    render_res_index: int = 1
    preview_page_index: int = 0
    show_nominal_cut: bool = True
    show_inward_depth: bool = True
    show_wireframe: bool = True


@dataclass
class LoadedProject:
    """Result of loading a monolithic .peproj archive."""

    config: BookConfig
    ui_state: UiState
    temp_dir: tempfile.TemporaryDirectory[str]
    source_path: str

    def cleanup(self) -> None:
        """Delete the extracted temporary asset directory."""
        self.temp_dir.cleanup()


def _safe_filename(raw_path: str, fallback: str) -> str:
    """Extract a single-segment safe filename from a path."""
    name = os.path.basename(raw_path.replace("\\", "/")).strip()
    if not name or name in (".", ".."):
        return fallback
    # Strip any remaining control chars or path separators
    cleaned = "".join(c for c in name if c not in "/\\\x00")
    return cleaned if cleaned and cleaned not in (".", "..") else fallback


def _serialize_edge_config(
    cfg: EdgeImageConfig,
    archive_path: Optional[str],
    filename: Optional[str],
) -> dict[str, Any]:
    return {
        "archive_path": archive_path,
        "filename": filename,
        "fit_mode": cfg.fit_mode.value,
        "offset_x": float(cfg.offset_x),
        "offset_y": float(cfg.offset_y),
        "rotate_90": int(cfg.rotate_90) % 360,
        "flip_h": bool(cfg.flip_h),
        "flip_v": bool(cfg.flip_v),
    }


def _deserialize_edge_config(
    data: Optional[dict[str, Any]],
    extracted_path: Optional[str],
) -> EdgeImageConfig:
    if not isinstance(data, dict):
        return EdgeImageConfig(path=extracted_path)
    try:
        fit_mode = FitMode(data.get("fit_mode", FitMode.STRETCH.value))
    except ValueError:
        fit_mode = FitMode.STRETCH
    return EdgeImageConfig(
        path=extracted_path,
        fit_mode=fit_mode,
        offset_x=float(data.get("offset_x", 0.0)),
        offset_y=float(data.get("offset_y", 0.0)),
        rotate_90=int(data.get("rotate_90", 0)) % 360,
        flip_h=bool(data.get("flip_h", False)),
        flip_v=bool(data.get("flip_v", False)),
    )


def save_project(
    path: str,
    config: BookConfig,
    ui_state: Optional[UiState] = None,
) -> None:
    """Save the full program state, embedding the PDF and all loaded images.

    Writes atomically via a temporary file in the target directory before
    replacing ``path`` so overwriting an open project file is always safe.
    """
    ui = ui_state if ui_state is not None else UiState()
    abs_path = os.path.abspath(path)
    parent_dir = os.path.dirname(abs_path) or "."
    os.makedirs(parent_dir, exist_ok=True)

    fd, tmp_path = tempfile.mkstemp(
        dir=parent_dir, prefix=".peproj_tmp_", suffix=".tmp"
    )
    os.close(fd)

    try:
        with zipfile.ZipFile(tmp_path, "w") as zf:
            # Embed PDF if loaded
            pdf_entry: Optional[dict[str, Any]] = None
            if config.pdf_path:
                if not os.path.isfile(config.pdf_path):
                    raise FileNotFoundError(
                        f"Cannot save project: source PDF not found at {config.pdf_path}"
                    )
                pdf_name = _safe_filename(config.pdf_path, "book.pdf")
                pdf_arc = f"assets/pdf/{pdf_name}"
                with open(config.pdf_path, "rb") as f:
                    zf.writestr(
                        zipfile.ZipInfo(pdf_arc),
                        f.read(),
                        compress_type=zipfile.ZIP_STORED,
                    )
                pdf_entry = {
                    "archive_path": pdf_arc,
                    "filename": pdf_name,
                }

            # Embed all loaded images across all slots, deduplicated by content hash
            blob_by_sha: dict[str, str] = {}
            image_entries: dict[str, dict[str, Any]] = {}
            for slot in _IMAGE_SLOTS:
                edge_cfg: EdgeImageConfig = getattr(config, slot)
                arc_path: Optional[str] = None
                orig_name: Optional[str] = None
                if edge_cfg.path:
                    if not os.path.isfile(edge_cfg.path):
                        raise FileNotFoundError(
                            f"Cannot save project: image for '{slot}' not found at {edge_cfg.path}"
                        )
                    orig_name = _safe_filename(edge_cfg.path, f"{slot}.png")
                    _, ext = os.path.splitext(orig_name)
                    ext = ext.lower() if ext else ".img"
                    with open(edge_cfg.path, "rb") as f:
                        img_bytes = f.read()
                    digest = hashlib.sha256(img_bytes).hexdigest()
                    if digest in blob_by_sha:
                        arc_path = blob_by_sha[digest]
                    else:
                        arc_path = f"assets/images/{digest[:16]}{ext}"
                        zf.writestr(
                            zipfile.ZipInfo(arc_path),
                            img_bytes,
                            compress_type=zipfile.ZIP_STORED,
                        )
                        blob_by_sha[digest] = arc_path

                image_entries[slot] = _serialize_edge_config(
                    edge_cfg, arc_path, orig_name
                )

            manifest: dict[str, Any] = {
                "format_version": FORMAT_VERSION,
                "pdf": pdf_entry,
                "book_config": {
                    "total_pages": int(config.total_pages),
                    "page_width_pt": float(config.page_width_pt),
                    "page_height_pt": float(config.page_height_pt),
                    "book_thickness_pt": float(config.book_thickness_pt),
                    "thickness_mode": config.thickness_mode.value,
                    "sheet_thickness_pt": float(config.sheet_thickness_pt),
                    "unit": config.unit.value,
                    "bleed": {
                        "top_pt": float(config.bleed.top_pt),
                        "bottom_pt": float(config.bleed.bottom_pt),
                        "outer_pt": float(config.bleed.outer_pt),
                        "inner_pt": float(config.bleed.inner_pt),
                        "inward_depth_pt": float(config.bleed.inward_depth_pt),
                        "color_origin": config.bleed.color_origin.value,
                        "adjust_margins": bool(config.bleed.adjust_margins),
                        "margin_top_pt": float(config.bleed.margin_top_pt),
                        "margin_bottom_pt": float(config.bleed.margin_bottom_pt),
                        "margin_outer_pt": float(config.bleed.margin_outer_pt),
                        "margin_inner_pt": float(config.bleed.margin_inner_pt),
                    },
                    "artwork_mode": config.artwork_mode.value,
                    "cover_art_mode": config.cover_art_mode.value,
                    "blend_mode": config.blend_mode.value,
                    "first_page_is_verso": bool(config.first_page_is_verso),
                    "rtl_binding": bool(config.rtl_binding),
                    "start_page": int(config.start_page),
                    "end_page": int(config.end_page),
                    "export_dpi": int(config.export_dpi),
                    "images": image_entries,
                },
                "ui_state": {
                    "camera_yaw": float(ui.camera_yaw),
                    "camera_pitch": float(ui.camera_pitch),
                    "camera_zoom": float(ui.camera_zoom),
                    "render_bg_index": int(ui.render_bg_index),
                    "render_custom_bg_hex": str(ui.render_custom_bg_hex),
                    "render_res_index": int(ui.render_res_index),
                    "preview_page_index": int(ui.preview_page_index),
                    "show_nominal_cut": bool(ui.show_nominal_cut),
                    "show_inward_depth": bool(ui.show_inward_depth),
                    "show_wireframe": bool(ui.show_wireframe),
                },
            }

            manifest_bytes = json.dumps(manifest, indent=2).encode("utf-8")
            zf.writestr(
                MANIFEST_FILENAME,
                manifest_bytes,
                compress_type=zipfile.ZIP_DEFLATED,
            )

        os.replace(tmp_path, abs_path)
    except Exception:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass
        raise


def load_project(path: str) -> LoadedProject:
    """Load a monolithic .peproj archive, extracting embedded assets to a temp dir.

    The caller owns ``LoadedProject.temp_dir`` and must call ``cleanup()`` when
    the project is closed or replaced.
    """
    abs_path = os.path.abspath(path)
    if not zipfile.is_zipfile(abs_path):
        raise ValueError(f"Not a valid Printed Edges project file: {path}")

    temp_dir = tempfile.TemporaryDirectory(prefix="printed_edges_proj_")
    try:
        with zipfile.ZipFile(abs_path, "r") as zf:
            try:
                manifest_raw = zf.read(MANIFEST_FILENAME)
            except KeyError as exc:
                raise ValueError(
                    f"Project file is missing {MANIFEST_FILENAME}."
                ) from exc

            manifest = json.loads(manifest_raw.decode("utf-8"))
            if not isinstance(manifest, dict):
                raise ValueError("Invalid project manifest structure.")

            version = manifest.get("format_version")
            if not isinstance(version, int) or version < 1 or version > FORMAT_VERSION:
                raise ValueError(
                    f"Unsupported project format version: {version!r} "
                    f"(supported: 1..{FORMAT_VERSION})."
                )

            bc = manifest.get("book_config")
            if not isinstance(bc, dict):
                raise ValueError("Project manifest is missing book_config.")

            # Extract embedded PDF if present
            extracted_pdf_path: Optional[str] = None
            pdf_entry = manifest.get("pdf")
            if isinstance(pdf_entry, dict) and pdf_entry.get("archive_path"):
                pdf_arc = str(pdf_entry["archive_path"])
                pdf_name = _safe_filename(
                    str(pdf_entry.get("filename") or pdf_arc), "book.pdf"
                )
                pdf_dir = os.path.join(temp_dir.name, "pdf")
                os.makedirs(pdf_dir, exist_ok=True)
                extracted_pdf_path = os.path.join(pdf_dir, pdf_name)
                with open(extracted_pdf_path, "wb") as out_f:
                    out_f.write(zf.read(pdf_arc))

            # Extract embedded images for each slot
            images_dict = bc.get("images")
            if not isinstance(images_dict, dict):
                images_dict = {}

            slot_configs: dict[str, EdgeImageConfig] = {}
            for slot in _IMAGE_SLOTS:
                slot_data = images_dict.get(slot)
                extracted_img_path: Optional[str] = None
                if isinstance(slot_data, dict) and slot_data.get("archive_path"):
                    img_arc = str(slot_data["archive_path"])
                    img_name = _safe_filename(
                        str(slot_data.get("filename") or img_arc), f"{slot}.png"
                    )
                    slot_dir = os.path.join(temp_dir.name, "images", slot)
                    os.makedirs(slot_dir, exist_ok=True)
                    extracted_img_path = os.path.join(slot_dir, img_name)
                    with open(extracted_img_path, "wb") as out_f:
                        out_f.write(zf.read(img_arc))
                slot_configs[slot] = _deserialize_edge_config(
                    slot_data if isinstance(slot_data, dict) else None,
                    extracted_img_path,
                )

            bleed_data = bc.get("bleed") if isinstance(bc.get("bleed"), dict) else {}
            try:
                color_origin = ColorOrigin(
                    bleed_data.get("color_origin", ColorOrigin.CUT.value)
                )
            except ValueError:
                color_origin = ColorOrigin.CUT

            bleed = BleedConfig(
                top_pt=float(bleed_data.get("top_pt", 9.0)),
                bottom_pt=float(bleed_data.get("bottom_pt", 9.0)),
                outer_pt=float(bleed_data.get("outer_pt", 9.0)),
                inner_pt=float(bleed_data.get("inner_pt", 0.0)),
                inward_depth_pt=float(bleed_data.get("inward_depth_pt", 4.252)),
                color_origin=color_origin,
                adjust_margins=bool(bleed_data.get("adjust_margins", False)),
                margin_top_pt=float(bleed_data.get("margin_top_pt", 0.0)),
                margin_bottom_pt=float(bleed_data.get("margin_bottom_pt", 0.0)),
                margin_outer_pt=float(bleed_data.get("margin_outer_pt", 0.0)),
                margin_inner_pt=float(bleed_data.get("margin_inner_pt", 0.0)),
            )

            try:
                thickness_mode = ThicknessMode(
                    bc.get("thickness_mode", ThicknessMode.TOTAL.value)
                )
            except ValueError:
                thickness_mode = ThicknessMode.TOTAL

            try:
                unit = Unit(bc.get("unit", Unit.INCHES.value))
            except ValueError:
                unit = Unit.INCHES

            try:
                artwork_mode = ArtworkMode(
                    bc.get("artwork_mode", ArtworkMode.SINGLE_WRAPAROUND.value)
                )
            except ValueError:
                artwork_mode = ArtworkMode.SINGLE_WRAPAROUND

            try:
                cover_art_mode = CoverArtMode(
                    bc.get("cover_art_mode", CoverArtMode.NONE.value)
                )
            except ValueError:
                cover_art_mode = CoverArtMode.NONE

            try:
                blend_mode = BlendMode(
                    bc.get("blend_mode", BlendMode.MULTIPLY.value)
                )
            except ValueError:
                blend_mode = BlendMode.MULTIPLY

            config = BookConfig(
                pdf_path=extracted_pdf_path,
                total_pages=int(bc.get("total_pages", 0)),
                page_width_pt=float(bc.get("page_width_pt", 441.0)),
                page_height_pt=float(bc.get("page_height_pt", 666.0)),
                book_thickness_pt=float(bc.get("book_thickness_pt", 36.0)),
                thickness_mode=thickness_mode,
                sheet_thickness_pt=float(bc.get("sheet_thickness_pt", 0.288)),
                unit=unit,
                bleed=bleed,
                artwork_mode=artwork_mode,
                wraparound=slot_configs["wraparound"],
                top_edge=slot_configs["top_edge"],
                fore_edge=slot_configs["fore_edge"],
                bottom_edge=slot_configs["bottom_edge"],
                cover_art_mode=cover_art_mode,
                cover_wraparound=slot_configs["cover_wraparound"],
                front_cover=slot_configs["front_cover"],
                spine_cover=slot_configs["spine_cover"],
                back_cover=slot_configs["back_cover"],
                blend_mode=blend_mode,
                first_page_is_verso=bool(bc.get("first_page_is_verso", False)),
                rtl_binding=bool(bc.get("rtl_binding", False)),
                start_page=int(bc.get("start_page", 1)),
                end_page=int(bc.get("end_page", 0)),
                export_dpi=int(bc.get("export_dpi", 300)),
            )

            ui_data = (
                manifest.get("ui_state")
                if isinstance(manifest.get("ui_state"), dict)
                else {}
            )
            ui_state = UiState(
                camera_yaw=float(ui_data.get("camera_yaw", -48.0)),
                camera_pitch=float(ui_data.get("camera_pitch", 24.0)),
                camera_zoom=float(ui_data.get("camera_zoom", 1.0)),
                render_bg_index=int(ui_data.get("render_bg_index", 0)),
                render_custom_bg_hex=str(
                    ui_data.get("render_custom_bg_hex", "#d8e2ec")
                ),
                render_res_index=int(ui_data.get("render_res_index", 1)),
                preview_page_index=int(ui_data.get("preview_page_index", 0)),
                show_nominal_cut=bool(ui_data.get("show_nominal_cut", True)),
                show_inward_depth=bool(ui_data.get("show_inward_depth", True)),
                show_wireframe=bool(ui_data.get("show_wireframe", True)),
            )

        return LoadedProject(
            config=config,
            ui_state=ui_state,
            temp_dir=temp_dir,
            source_path=abs_path,
        )
    except Exception:
        temp_dir.cleanup()
        raise
