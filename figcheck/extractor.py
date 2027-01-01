"""Lossless scientific figure extraction, multi-panel auto-splitting, and vector curve extraction.

Supports:
  - PDF (.pdf): extracts raw embedded raster images (PyMuPDF extract_image) + vector polylines
    (PyMuPDF page.get_drawings) for XRD / FTIR / Raman / release curves & scatter plots
  - Word (.docx): extracts embedded media images from word/media/*
  - Standalone images (.png, .jpg, .jpeg, .tif, .tiff, .bmp, .webp) & folders

v1.1.0 Hardening for real-world biomedical PDFs:
  - Strips white text-header / caption / axis-label banners attached to microscopy & WB panels
  - Accurately separates true photographic panels (microscopy, histology, TEM/SEM, fluorescence,
    Western blots, animal/tissue photos) from charts, text strips, legends, 3D plots & watermarks
  - Masks pure-white digital halos, all 4 corner labels (a/b/c/d, Ctrl), scale bars (white/black/yellow),
    and pure-black inter-panel borders so normal annotations never trigger false alarms
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import re
from typing import Any
import zipfile

import cv2
import numpy as np

SUPPORTED_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}
SUPPORTED_DOC_EXTS = {".pdf", ".docx"} | SUPPORTED_IMAGE_EXTS


@dataclass
class ExtractedPanel:
    """One extracted figure or auto-split sub-panel with full provenance."""

    panel_id: str
    doc_id: str
    source_path: str
    page: int | None
    parent_figure: str
    sub_index: int
    width: int
    height: int
    image_bgr: np.ndarray
    panel_kind: str = "microscopy_like"  # "microscopy_like", "western_blot_like", "schematic_or_ga", "chart_or_text"
    bbox_in_parent: tuple[int, int, int, int] = (0, 0, 0, 0)  # x, y, w, h
    parent_size: tuple[int, int] = (0, 0)  # (parent_w, parent_h)
    is_graphical_abstract: bool = False
    is_captioned_schematic: bool = False
    figure_caption: str = ""

    def to_meta(self) -> dict[str, Any]:
        return {
            "panel_id": self.panel_id,
            "doc_id": self.doc_id,
            "source_path": self.source_path,
            "page": self.page,
            "parent_figure": self.parent_figure,
            "sub_index": self.sub_index,
            "width": self.width,
            "height": self.height,
            "panel_kind": self.panel_kind,
            "bbox_in_parent": list(self.bbox_in_parent),
            "parent_size": list(self.parent_size),
            "is_graphical_abstract": self.is_graphical_abstract,
            "is_captioned_schematic": self.is_captioned_schematic,
            "figure_caption": self.figure_caption[:240],
        }


@dataclass
class VectorCurve:
    """Extracted vector polyline curve from a PDF figure (e.g., XRD / FTIR / TGA / release plot)."""

    curve_id: str
    doc_id: str
    page: int
    points: np.ndarray  # shape (N, 2) float64 [x, y] in PDF coordinates
    stroke_color: tuple[float, float, float] | None
    bbox: tuple[float, float, float, float]  # x0, y0, x1, y1

    def to_meta(self) -> dict[str, Any]:
        return {
            "curve_id": self.curve_id,
            "doc_id": self.doc_id,
            "page": self.page,
            "n_points": int(len(self.points)),
            "stroke_color": [round(c, 3) for c in self.stroke_color] if self.stroke_color else None,
            "bbox": [round(v, 2) for v in self.bbox],
        }


@dataclass
class ExtractedFigureDoc:
    """All raster panels, isolated WB/gel narrow strips, and vector curves extracted from one file."""

    doc_id: str
    source_path: str
    file_type: str
    panels: list[ExtractedPanel] = field(default_factory=list)
    wb_strips: list[Any] = field(default_factory=list)
    vector_curves: list[VectorCurve] = field(default_factory=list)
    raw_image_count: int = 0
    warnings: list[str] = field(default_factory=list)


def decode_image_bytes(raw: bytes) -> np.ndarray | None:
    """Decode raw image bytes (PNG/JPEG/TIFF/BMP/WEBP) to BGR uint8 ndarray."""
    if not raw:
        return None
    arr = np.frombuffer(raw, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is not None:
        return img
    try:
        import io
        from PIL import Image

        pil_img = Image.open(io.BytesIO(raw)).convert("RGB")
        return cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)
    except Exception:
        return None


def read_image_unicode(path: Path) -> np.ndarray | None:
    """Read an image from a path that may contain non-ASCII (Chinese) characters on Windows."""
    try:
        raw = path.read_bytes()
        return decode_image_bytes(raw)
    except Exception:
        return None


def _local_std_map(gray: np.ndarray, ksize: int = 5) -> np.ndarray:
    """Fast box-filter local standard deviation map."""
    f = gray.astype(np.float32)
    m = cv2.boxFilter(f, -1, (ksize, ksize))
    m2 = cv2.boxFilter(f * f, -1, (ksize, ksize))
    return np.sqrt(np.maximum(0.0, m2 - m * m))


def compute_pure_white_mask(img_bgr: np.ndarray, *, gray: np.ndarray | None = None, lstd: np.ndarray | None = None) -> np.ndarray:
    """Return bool mask of pure digital flat-white background pixels (page/chart/margin white)."""
    if gray is None:
        gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    if lstd is None:
        lstd = _local_std_map(gray, 5)
    min_ch = np.minimum(np.minimum(img_bgr[:, :, 0], img_bgr[:, :, 1]), img_bgr[:, :, 2])
    # Pure digital white: all 3 channels >= 244 and nearly zero local variance
    return (min_ch >= 244) & (lstd < 2.2)


def compute_region_photo_stats(img_bgr: np.ndarray) -> dict[str, float]:
    """Compute photographic-vs-graphic discrimination statistics for a panel or cropped overlap box."""
    h, w = img_bgr.shape[:2]
    if h < 12 or w < 12:
        return {
            "pure_white_frac": 1.0,
            "pure_black_frac": 0.0,
            "non_white_halo_frac": 0.0,
            "flat_nonbg_frac": 1.0,
            "tonal_entropy": 0.0,
            "midtone_frac": 0.0,
            "mean_sat": 0.0,
            "gray_std": 0.0,
        }

    # Downscale large images to <= 420px side for millisecond-fast classification
    if max(h, w) > 420:
        sc = 420.0 / float(max(h, w))
        work = cv2.resize(img_bgr, (max(16, int(w * sc)), max(16, int(h * sc))), interpolation=cv2.INTER_AREA)
    else:
        work = img_bgr

    b, g, r = work[:, :, 0], work[:, :, 1], work[:, :, 2]
    min_ch = np.minimum(np.minimum(b, g), r)
    max_ch = np.maximum(np.maximum(b, g), r)
    # Use max-channel luminance for dark-background fluorescence (prevents DAPI blue/RFP red from being crushed by 0.114*B / 0.299*R)
    bg_dark = float(np.percentile(max_ch, 40)) < 48.0
    chroma_mean = float(np.mean(max_ch.astype(np.float32) - min_ch.astype(np.float32)))
    gray = max_ch if (bg_dark and chroma_mean > 10.0) else cv2.cvtColor(work, cv2.COLOR_BGR2GRAY)
    lstd = _local_std_map(gray, 5)

    pure_white = (min_ch >= 244) & (lstd < 2.2)
    pure_black = (max_ch <= 10) & (lstd < 1.8)
    pure_white_frac = float(np.mean(pure_white))
    pure_black_frac = float(np.mean(pure_black))

    # Dilate pure-white mask by 9x9: text letters, axis lines, tick marks, hatched stripes & legends sit INSIDE this halo
    ker = cv2.getStructuringElement(cv2.MORPH_RECT, (9, 9))
    white_halo = cv2.dilate(pure_white.astype(np.uint8), ker) > 0
    non_white_halo_frac = float(np.mean(~white_halo))

    # Flat digital graphics fraction among non-white/non-black pixels (bar fills, CAD, 3D smooth plots, watermarks)
    nonbg = (~pure_white) & (~pure_black)
    n_nonbg = int(np.sum(nonbg))
    if n_nonbg < 25:
        flat_nonbg_frac = 1.0
        tonal_entropy = 0.0
        midtone_frac = 0.0
    else:
        flat_nonbg_frac = float(np.mean(lstd[nonbg] < 1.2))
        # Tonal entropy over 32 grayscale bins on non-background pixels (kills 2-color RETRACTED watermark / logos!)
        hist, _ = np.histogram(gray[nonbg], bins=32, range=(0, 256))
        p = hist.astype(np.float64)
        p = p[p > 0] / float(n_nonbg)
        tonal_entropy = float(-np.sum(p * np.log2(p)))
        midtone_frac = float(np.mean((gray > 28) & (gray < 232)))

    hsv = cv2.cvtColor(work, cv2.COLOR_BGR2HSV)
    mean_sat = float(np.mean(hsv[:, :, 1]))
    gray_std = float(np.std(gray))
    dark_bw_frac = float(np.mean(gray <= 45))
    bright_bw_frac = float(np.mean(gray >= 220))
    nonbg_frac = float(n_nonbg) / max(1.0, float(gray.size))

    return {
        "pure_white_frac": pure_white_frac,
        "pure_black_frac": pure_black_frac,
        "non_white_halo_frac": non_white_halo_frac,
        "flat_nonbg_frac": flat_nonbg_frac,
        "tonal_entropy": tonal_entropy,
        "midtone_frac": midtone_frac,
        "mean_sat": mean_sat,
        "gray_std": gray_std,
        "dark_bw_frac": dark_bw_frac,
        "bright_bw_frac": bright_bw_frac,
        "nonbg_frac": nonbg_frac,
    }


def is_synthetic_watermark_or_icon(img_bgr: np.ndarray) -> bool:
    """Detect non-scientific overlays such as PLoS One full-page 'RETRACTED' red-on-black watermarks."""
    st = compute_region_photo_stats(img_bgr)
    if st["gray_std"] < 4.5:
        return True
    # 2-color / flat graphic overlay (e.g. pure black + solid red RETRACTED text)
    if st["tonal_entropy"] < 1.35 and st["flat_nonbg_frac"] > 0.55:
        return True
    if st["pure_black_frac"] > 0.72 and st["tonal_entropy"] < 1.8:
        return True
    if st["pure_black_frac"] > 0.85 and st["nonbg_frac"] < 0.08:
        return True
    return False


def _is_periodic_hatch_or_grid(gray: np.ndarray) -> bool:
    """Detect synthetic periodic bar-chart fill patterns (stripes, polka dots, checkerboards)
    and graph-paper/HPLC grids via high-pass shift autocorrelation.

    Real microscopy, TEM, histology, and Western blots never exhibit strong global
    pixel-exact periodic repetition at 6..32 px lags.
    """
    h, w = gray.shape[:2]
    if min(h, w) < 40:
        return False
    f = gray.astype(np.float32)
    hp = f - cv2.GaussianBlur(f, (11, 11), 3.0)
    sd = float(np.std(hp))
    if sd < 4.5:
        return False

    def _max_lag_corr(arr: np.ndarray, axis: int) -> float:
        n = arr.shape[axis]
        best = 0.0
        for lag in (6, 8, 10, 12, 14, 16, 18, 20, 24, 28, 32):
            if lag >= n // 2:
                break
            a = arr[:-lag, :] if axis == 0 else arr[:, :-lag]
            b = arr[lag:, :] if axis == 0 else arr[:, lag:]
            sa, sb = float(np.std(a)), float(np.std(b))
            if sa < 3.0 or sb < 3.0:
                continue
            r = float(np.mean((a - a.mean()) * (b - b.mean())) / (sa * sb))
            if r > best:
                best = r
        return best

    rv = _max_lag_corr(hp, axis=0)
    rh = _max_lag_corr(hp, axis=1)
    # Strong hatch/stripe/dot bar pattern (high contrast repeating pattern in either direction)
    if sd >= 14.0 and max(rv, rh) >= 0.52:
        return True
    # Fine graph-paper / HPLC chromatogram grid (periodic along BOTH vertical & horizontal axes)
    if sd >= 4.5 and rv >= 0.48 and rh >= 0.48:
        return True
    return False


def _compute_lap15_frac(img_bgr: np.ndarray) -> float:
    """Fraction of non-white/non-black foreground pixels with tiny 2nd-order Laplacian (<= 1.5)."""
    h, w = img_bgr.shape[:2]
    if min(h, w) < 24:
        return 0.0
    if max(h, w) > 720:
        sc = 720.0 / float(max(h, w))
        work = cv2.resize(img_bgr, (max(24, int(w * sc)), max(24, int(h * sc))), interpolation=cv2.INTER_AREA)
    else:
        work = img_bgr
    b, g, r = work[:, :, 0], work[:, :, 1], work[:, :, 2]
    min_ch = np.minimum(np.minimum(b, g), r)
    max_ch = np.maximum(np.maximum(b, g), r)
    fg = (min_ch < 244) & (max_ch > 40)
    if int(np.sum(fg)) < 200:
        return 0.0
    gray_f = cv2.cvtColor(work, cv2.COLOR_BGR2GRAY).astype(np.float32)
    lap_abs = np.abs(cv2.Laplacian(gray_f, cv2.CV_32F, ksize=3))
    return float(np.mean(lap_abs[fg] <= 1.5))


def is_periodic_ruler_or_bar_graphic(img_bgr: np.ndarray) -> bool:
    """Detect benchtop millimeter rulers (repeating vertical tick marks) and dense periodic bar graphics.

    Distinguishes real biological tissues & Western blots (which have low horizontal tick periodicity)
    from centimeter/millimeter rulers placed next to gross animal/hydrogel specimens.
    """
    h, w = img_bgr.shape[:2]
    if min(h, w) < 22 or w < 48:
        return False
    if max(h, w) > 360:
        sc = 360.0 / float(max(h, w))
        work = cv2.resize(img_bgr, (max(36, int(w * sc)), max(20, int(h * sc))), interpolation=cv2.INTER_AREA)
    else:
        work = img_bgr
    hsv = cv2.cvtColor(work, cv2.COLOR_BGR2HSV)
    if float(np.mean(hsv[:, :, 1])) >= 26.0:
        return False
    gray_f = cv2.cvtColor(work, cv2.COLOR_BGR2GRAY).astype(np.float32)
    gx = float(np.mean(np.abs(np.diff(gray_f, axis=1))))
    gy = float(np.mean(np.abs(np.diff(gray_f, axis=0))))
    if gx < 8.0 or gx < 1.55 * max(0.5, gy):
        return False
    hp = gray_f - cv2.GaussianBlur(gray_f, (9, 9), 2.5)
    if float(np.std(hp)) < 4.5:
        return False
    ww = hp.shape[1]
    max_lag = min(28, ww // 2)
    for lag in range(4, max_lag + 1):
        a = hp[:, :-lag]
        b = hp[:, lag:]
        sa, sb = float(np.std(a)), float(np.std(b))
        if sa < 3.0 or sb < 3.0:
            continue
        r = float(np.mean((a - a.mean()) * (b - b.mean())) / (sa * sb))
        if r >= 0.55:
            return True
    return False


def is_digital_schematic_or_illustration(
    img_bgr: np.ndarray,
    st: dict[str, float] | None = None,
) -> bool:
    """Detect computer-generated biomedical schematics, pastel-gradient Graphical Abstracts
    (BioRender / Illustrator / PPT), vector clip-art flow diagrams, and CAD/FEA contour plots
    via zero-sensor-noise (3x3 median residual) + 2nd-order planar Laplacian smoothness.

    Strictly guards dark-background fluorescence images and white-slide H&E histology panels.
    """
    h, w = img_bgr.shape[:2]
    if min(h, w) < 36:
        return False
    if st is None:
        st = compute_region_photo_stats(img_bgr)

    # Protect dark-background fluorescence / dark RT-PCR gels completely
    if st["pure_black_frac"] >= 0.16 or st["dark_bw_frac"] >= 0.24:
        return False
    # Never classify grayscale/low-saturation microscopy, wound-healing, EM, or WB panels via smoothness alone
    if st["mean_sat"] < 10.0:
        return False

    if max(h, w) > 720:
        sc = 720.0 / float(max(h, w))
        work = cv2.resize(img_bgr, (max(24, int(w * sc)), max(24, int(h * sc))), interpolation=cv2.INTER_AREA)
    else:
        work = img_bgr

    b, g, r = work[:, :, 0], work[:, :, 1], work[:, :, 2]
    min_ch = np.minimum(np.minimum(b, g), r)
    max_ch = np.maximum(np.maximum(b, g), r)
    fg = (min_ch < 244) & (max_ch > 40)
    if int(np.sum(fg)) < 200:
        return False

    med3 = cv2.medianBlur(work, 3)
    med_diff = np.max(np.abs(work.astype(np.int16) - med3.astype(np.int16)), axis=2)
    med0_fg = float(np.mean(med_diff[fg] == 0))
    med1_fg = float(np.mean(med_diff[fg] <= 1))

    gray_f = cv2.cvtColor(work, cv2.COLOR_BGR2GRAY).astype(np.float32)
    lap_abs = np.abs(cv2.Laplacian(gray_f, cv2.CV_32F, ksize=3))
    lap15_fg = float(np.mean(lap_abs[fg] <= 1.5))

    # S1: Pastel-gradient / colored-background schematics, GAs & FEA color contour plots
    if st["mean_sat"] >= 20.0 and st["flat_nonbg_frac"] >= 0.42 and lap15_fg >= 0.33 and med0_fg >= 0.56:
        return True

    # S2: White-background BioRender / Illustrator cut-out clip-art & workflow diagrams
    # (Real white-slide H&E histology has flat_nonbg_frac < 0.03 and lap15_fg < 0.12)
    if (
        st["pure_white_frac"] >= 0.14
        and st["mean_sat"] >= 22.0
        and st["flat_nonbg_frac"] >= 0.15
        and lap15_fg >= 0.20
        and med1_fg >= 0.50
    ):
        return True

    # S3: Low-saturation pastel vector cartoons (e.g. light-beige/gray animal illustrations with near-zero noise)
    if st["mean_sat"] >= 10.0 and st["flat_nonbg_frac"] >= 0.48 and lap15_fg >= 0.45 and med0_fg >= 0.62:
        return True

    return False


def classify_panel_kind(img_bgr: np.ndarray) -> str:
    """Classify panel into 'microscopy_like', 'western_blot_like', 'schematic_or_ga', or 'chart_or_text'."""
    h, w = img_bgr.shape[:2]
    st = compute_region_photo_stats(img_bgr)

    # 1. Reject text strips, legend boxes, bar/line/scatter charts, hatched bars, HPLC plots & 3D white-bg plots
    if st["pure_white_frac"] > 0.36:
        return "chart_or_text"
    if st["non_white_halo_frac"] < 0.42:
        return "chart_or_text"
    # Solid black bar / empty dark rectangle (e.g. black bar chart column)
    if st["pure_black_frac"] > 0.82 and st["nonbg_frac"] < 0.12:
        return "chart_or_text"
    # Bimodal black-and-white hatched / polka-dot / checkerboard grayscale bar chart columns
    if (
        st["mean_sat"] < 14.0
        and st["dark_bw_frac"] >= 0.16
        and st["bright_bw_frac"] >= 0.22
        and (st["dark_bw_frac"] + st["bright_bw_frac"]) >= 0.68
    ):
        return "chart_or_text"
    # Periodic synthetic bar-chart hatch/dot/checkerboard fills & HPLC graph grids (grayscale charts)
    if st["mean_sat"] < 16.0:
        gray_chk = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
        if max(h, w) > 360:
            sc = 360.0 / float(max(h, w))
            gray_chk = cv2.resize(gray_chk, (max(40, int(w * sc)), max(40, int(h * sc))), interpolation=cv2.INTER_AREA)
        if _is_periodic_hatch_or_grid(gray_chk):
            return "chart_or_text"
    # Tightly cropped vertical bar-chart panels (sharp vertical bar edges, minimal horizontal gradient, zero sensor noise)
    if st["pure_white_frac"] >= 0.06 and st["pure_black_frac"] < 0.20 and min(h, w) >= 36:
        w_chk = img_bgr
        if max(h, w) > 480:
            sc = 480.0 / float(max(h, w))
            w_chk = cv2.resize(img_bgr, (max(24, int(w * sc)), max(24, int(h * sc))), interpolation=cv2.INTER_AREA)
        g_chk = cv2.cvtColor(w_chk, cv2.COLOR_BGR2GRAY).astype(np.float32)
        gx_bar = float(np.mean(np.abs(np.diff(g_chk, axis=1))))
        gy_bar = float(np.mean(np.abs(np.diff(g_chk, axis=0))))
        if gx_bar >= 4.0 and gy_bar < 0.36 * max(0.5, gx_bar):
            bc, gc, rc = w_chk[:, :, 0], w_chk[:, :, 1], w_chk[:, :, 2]
            fg_bar = (np.minimum(np.minimum(bc, gc), rc) < 244) & (np.maximum(np.maximum(bc, gc), rc) > 20)
            if int(np.sum(fg_bar)) >= 120:
                med3 = cv2.medianBlur(w_chk, 3)
                md = np.max(np.abs(w_chk.astype(np.int16) - med3.astype(np.int16)), axis=2)
                if float(np.mean(md[fg_bar] == 0)) >= 0.45:
                    return "chart_or_text"
    # Benchtop millimeter ruler crops
    if is_periodic_ruler_or_bar_graphic(img_bgr):
        return "chart_or_text"
    # 2-color synthetic graphics / solid watermarks / journal logos
    if st["tonal_entropy"] < 1.45 and st["flat_nonbg_frac"] > 0.45:
        return "chart_or_text"
    # Computer-rendered flat diagrams / CAD schematics / flat 3-color MIC heatmap grids / colored bar charts
    if st["flat_nonbg_frac"] > 0.62 and st["pure_black_frac"] < 0.35:
        return "chart_or_text"
    # Discrete few-color digital heatmap table / checkerboard grid (e.g. 3-color green/pink/cream MIC tables)
    if st["pure_black_frac"] < 0.25 and st["mean_sat"] > 20.0:
        # Quantize BGR to 4-bit per channel (16^3 bins); real photos span dozens of hues, flat tables sit in <= 4 bins
        q_img = (img_bgr[::2, ::2] >> 4).astype(np.uint16)
        codes = (q_img[:, :, 0] << 8) | (q_img[:, :, 1] << 4) | q_img[:, :, 2]
        _, counts = np.unique(codes, return_counts=True)
        top4_frac = float(np.sum(np.sort(counts)[-4:])) / max(1.0, float(codes.size))
        if top4_frac > 0.78 or (top4_frac > 0.55 and st["flat_nonbg_frac"] > 0.38):
            return "chart_or_text"
    # Bimodal black-and-white line art / text / hatched chart on light background
    if st["midtone_frac"] < 0.14 and st["pure_black_frac"] < 0.45:
        return "chart_or_text"

    # 2. Western blot / electrophoresis gel strip: truly grayscale horizontal strip, soft Gaussian bands (not grainy SEM)
    aspect = w / max(1.0, float(h))
    if (
        st["mean_sat"] < 12.0
        and aspect >= 1.75
        and st["pure_white_frac"] < 0.12
        and st["non_white_halo_frac"] >= 0.72
        and st["gray_std"] > 9.0
        and st["flat_nonbg_frac"] < 0.32
        and st["pure_black_frac"] < 0.18
    ):
        gray_wb = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
        gx = cv2.Sobel(gray_wb.astype(np.float32), cv2.CV_32F, 1, 0, ksize=3)
        gy = cv2.Sobel(gray_wb.astype(np.float32), cv2.CV_32F, 0, 1, ksize=3)
        mean_grad = float(np.mean(np.hypot(gx, gy)))
        # SEM micrographs have very harsh metallic edge texture (mean_grad > 35), whereas WB gels are smooth
        if mean_grad < 32.0:
            return "western_blot_like"

    # 3. Computer-generated biomedical schematics, pastel-gradient Graphical Abstracts & CAD/FEA plots
    if is_digital_schematic_or_illustration(img_bgr, st):
        return "schematic_or_ga"

    return "microscopy_like"


def _trim_white_text_margins(
    img_bgr: np.ndarray,
    *,
    min_keep: int = 72,
) -> tuple[tuple[int, int, int, int], np.ndarray]:
    """Strip pure-white header/footer/side text banners (e.g. 'Sham+SD', 'AE-BCT (ug/ml)', 'Medium')
    that stay attached to a real photographic panel after gutter splitting.

    Returns ((dx, dy, nw, nh), trimmed_bgr).
    """
    h, w = img_bgr.shape[:2]
    if h < min_keep + 20 and w < min_keep + 20:
        return (0, 0, w, h), img_bgr

    min_ch = np.minimum(np.minimum(img_bgr[:, :, 0], img_bgr[:, :, 1]), img_bgr[:, :, 2])
    pw = min_ch >= 244

    row_w = np.mean(pw, axis=1)
    col_w = np.mean(pw, axis=0)

    # Only trim if there is a genuine dense non-white photographic core (at least 35% of rows/cols have < 22% white)
    if float(np.mean(row_w < 0.22)) < 0.35 or float(np.mean(col_w < 0.22)) < 0.35:
        return (0, 0, w, h), img_bgr

    def _find_edge_trim(profile: np.ndarray, total: int, from_start: bool) -> int:
        max_trim = int(total * 0.40)
        seq = profile if from_start else profile[::-1]
        # Walk inward across rows/cols that are white-banner/text-like (>= 0.36 pure white)
        # until we hit a solid photographic run (>= 12 consecutive rows/cols with < 0.22 pure white)
        cut = 0
        idx = 0
        while idx < max_trim:
            if seq[idx] >= 0.36:
                idx += 1
                cut = idx
            else:
                # Check if this is just a short bold text/line band followed by another pure-white gap,
                # OR the real start of the solid photographic panel
                end_check = min(total, idx + 14)
                if (end_check - idx) >= 10 and float(np.mean(seq[idx:end_check] < 0.24)) >= 0.85:
                    break
                # Look ahead up to 28px for a white separator (>= 0.85 pure white) indicating text banner above photo
                ahead = seq[idx : min(max_trim + 12, idx + 28)]
                white_gaps = np.where(ahead >= 0.85)[0]
                if len(white_gaps) > 0:
                    idx = idx + int(white_gaps[0]) + 1
                    cut = idx
                else:
                    break
        return cut

    top = _find_edge_trim(row_w, h, True)
    bot = _find_edge_trim(row_w, h, False)
    left = _find_edge_trim(col_w, w, True)
    right = _find_edge_trim(col_w, w, False)

    y0, y1 = top, h - bot
    x0, x1 = left, w - right
    if (y1 - y0) >= min_keep and (x1 - x0) >= min_keep and (x0 > 2 or y0 > 2 or x1 < w - 2 or y1 < h - 2):
        return (x0, y0, x1 - x0, y1 - y0), img_bgr[y0:y1, x0:x1]
    return (0, 0, w, h), img_bgr


def _find_gutter_cuts(
    profile_uniform: np.ndarray,
    total_len: int,
    min_gutter: int = 3,
    min_segment: int = 80,
) -> list[tuple[int, int]]:
    """Find contiguous non-gutter content intervals from a 1D boolean gutter mask."""
    is_content = ~profile_uniform
    segments: list[tuple[int, int]] = []
    in_seg = False
    start = 0

    n = len(is_content)
    cleaned = is_content.copy()
    i = 0
    while i < n:
        if not cleaned[i]:
            j = i
            while j < n and not cleaned[j]:
                j += 1
            if (j - i) < min_gutter:
                cleaned[i:j] = True
            i = j
        else:
            i += 1

    for idx in range(n):
        if cleaned[idx] and not in_seg:
            in_seg = True
            start = idx
        elif not cleaned[idx] and in_seg:
            in_seg = False
            if (idx - start) >= min_segment:
                segments.append((start, idx))
    if in_seg and (n - start) >= min_segment:
        segments.append((start, n))
    return segments


def _split_dark_bright_modality_seam(
    img_bgr: np.ndarray,
    *,
    min_sub_h: int = 64,
) -> list[tuple[tuple[int, int, int, int], np.ndarray]]:
    """P1: Split vertically stacked dark-fluorescence + brightfield microscopy pairs that touch
    with zero white gap (e.g. GFP on top + phase-contrast brightfield on bottom).
    """
    h, w = img_bgr.shape[:2]
    if h < min_sub_h * 2 or w < 72:
        return [((0, 0, w, h), img_bgr)]

    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)
    row_med = np.median(gray, axis=1)
    # Search interior 32%..68% band for an abrupt full-width dark <-> bright modality step
    y_lo = max(min_sub_h, int(h * 0.32))
    y_hi = min(h - min_sub_h, int(h * 0.68))
    best_y = -1
    best_jump = 0.0
    for y in range(y_lo, y_hi):
        top_m = float(np.median(row_med[max(0, y - 10) : y]))
        bot_m = float(np.median(row_med[y : min(h, y + 10)]))
        jump = abs(bot_m - top_m)
        if jump >= 58.0 and min(top_m, bot_m) < 35.0 and max(top_m, bot_m) > 95.0:
            # Confirm across >= 85% of columns (true horizontal seam, not a single large cell!)
            col_top = np.median(gray[max(0, y - 6) : y, :], axis=0)
            col_bot = np.median(gray[y : min(h, y + 6), :], axis=0)
            sign = 1.0 if bot_m > top_m else -1.0
            persist = float(np.mean((col_bot - col_top) * sign > 35.0))
            if persist >= 0.85 and jump > best_jump:
                best_jump = jump
                best_y = y

    if best_y > 0:
        return [
            ((0, 0, w, best_y), img_bgr[:best_y, :]),
            ((0, best_y, w, h - best_y), img_bgr[best_y:, :]),
        ]
    return [((0, 0, w, h), img_bgr)]


def _split_touching_fluoro_channels(
    img_bgr: np.ndarray,
    *,
    min_sub_dim: int = 72,
) -> list[tuple[tuple[int, int, int, int], np.ndarray]]:
    """Split touching multi-channel dark-fluorescence strips ([DAPI | GFP | RFP | Merge] or [DAPI | CD86])
    separated by 0-2 px dark seams or abrupt channel color jumps so each channel becomes an individual panel.
    """
    h, w = img_bgr.shape[:2]
    aspect = w / max(1.0, float(h))
    if not (aspect >= 1.75 or aspect <= 0.58):
        return [((0, 0, w, h), img_bgr)]

    b, g, r = img_bgr[:, :, 0], img_bgr[:, :, 1], img_bgr[:, :, 2]
    max_ch = np.maximum(np.maximum(b, g), r)
    min_ch = np.minimum(np.minimum(b, g), r)
    if float(np.percentile(min_ch, 50)) > 24.0:
        return [((0, 0, w, h), img_bgr)]
    chroma = float(np.mean(max_ch.astype(np.float32) - min_ch.astype(np.float32)))
    if chroma < 14.0:
        return [((0, 0, w, h), img_bgr)]

    horiz = w >= h
    long_len = w if horiz else h
    short_len = h if horiz else w

    # 1D profiles along long axis: dark divider fraction, white divider fraction, and per-line mean BGR
    dark_line = np.mean(max_ch < 16, axis=0 if horiz else 1)
    white_line = np.mean(min_ch > 235, axis=0 if horiz else 1)
    bgr_prof = np.mean(img_bgr.astype(np.float32), axis=0 if horiz else 1)  # shape (long_len, 3)

    for n_parts in (4, 3, 2):
        sub_len = long_len / float(n_parts)
        if sub_len < min_sub_dim:
            continue
        sub_aspect = sub_len / max(1.0, float(short_len))
        if not (0.42 <= sub_aspect <= 2.35):
            continue

        rad = max(4, int(round(long_len * 0.035)))
        bw = max(12, int(round(sub_len * 0.22)))
        cuts: list[int] = []
        all_valid = True

        for k in range(1, n_parts):
            nom = int(round(k * sub_len))
            lo = max(min_sub_dim // 2, nom - rad)
            hi = min(long_len - min_sub_dim // 2, nom + rad)
            if hi <= lo:
                all_valid = False
                break

            # Candidate seam 1: crisp dark/white 1px divider line
            best_p = nom
            best_line_score = 0.0
            for p in range(lo, hi + 1):
                sc_line = max(float(dark_line[p]), float(white_line[p]))
                if sc_line > best_line_score:
                    best_line_score = sc_line
                    best_p = p

            has_divider = best_line_score >= 0.85

            # Candidate seam 2: abrupt channel/Merge color jump across the seam
            best_jump_p = nom
            best_l1 = 0.0
            best_dom_change = False
            for p in range(lo, hi + 1, max(1, (hi - lo) // 16)):
                lm = np.mean(bgr_prof[max(0, p - bw) : p], axis=0)
                rm = np.mean(bgr_prof[p : min(long_len, p + bw)], axis=0)
                l1 = float(np.sum(np.abs(lm - rm)))
                dom_chg = int(np.argmax(lm)) != int(np.argmax(rm))
                if l1 > best_l1:
                    best_l1 = l1
                    best_jump_p = p
                    best_dom_change = dom_chg

            has_color_jump = (best_l1 >= 30.0) or (best_dom_change and best_l1 >= 18.0)
            if not (has_divider or has_color_jump):
                all_valid = False
                break
            cuts.append(best_p if has_divider else best_jump_p)

        if not all_valid or len(cuts) != n_parts - 1:
            continue

        # Safety check: at least one pair of adjacent sub-panels must exhibit genuine channel color shift
        # (prevents splitting a single wide uniform-color fluorescence panorama)
        bounds = [0] + cuts + [long_len]
        sub_means = [np.mean(bgr_prof[bounds[i] : bounds[i + 1]], axis=0) for i in range(n_parts)]
        has_channel_diff = False
        for i in range(n_parts - 1):
            l1_adj = float(np.sum(np.abs(sub_means[i] - sub_means[i + 1])))
            if int(np.argmax(sub_means[i])) != int(np.argmax(sub_means[i + 1])) or l1_adj >= 22.0:
                has_channel_diff = True
                break
        if not has_channel_diff:
            continue

        out: list[tuple[tuple[int, int, int, int], np.ndarray]] = []
        for i in range(n_parts):
            a, b_idx = bounds[i], bounds[i + 1]
            if (b_idx - a) < min_sub_dim:
                out = []
                break
            if horiz:
                out.append(((a, 0, b_idx - a, h), img_bgr[:, a:b_idx]))
            else:
                out.append(((0, a, w, b_idx - a), img_bgr[a:b_idx, :]))
        if len(out) == n_parts:
            return out

    return [((0, 0, w, h), img_bgr)]


def split_compound_figure(
    img_bgr: np.ndarray,
    *,
    min_panel_size: int = 86,
    max_depth: int = 5,
) -> list[tuple[tuple[int, int, int, int], np.ndarray]]:
    """Recursively split a compound multi-panel figure along uniform white or black gutters (down to 1px fine seams),
    strip outer white text banners, and separate touching dark-fluorescence / brightfield stacks.
    """
    h, w = img_bgr.shape[:2]
    if h < min_panel_size * 2 and w < min_panel_size * 2:
        (dx, dy, nw, nh), trimmed = _trim_white_text_margins(img_bgr, min_keep=min(68, min_panel_size))
        mod_parts = _split_dark_bright_modality_seam(trimmed, min_sub_h=64)
        out_small: list[tuple[tuple[int, int, int, int], np.ndarray]] = []
        for (mx, my, mw, mh), part in mod_parts:
            fl_parts = _split_touching_fluoro_channels(part, min_sub_dim=64)
            for (fx, fy, fw, fh), fimg in fl_parts:
                out_small.append(((dx + mx + fx, dy + my + fy, fw, fh), fimg))
        return out_small

    def _recurse(
        sub: np.ndarray, ox: int, oy: int, depth: int
    ) -> list[tuple[tuple[int, int, int, int], np.ndarray]]:
        sh, sw = sub.shape[:2]
        if depth >= max_depth or (sh < min_panel_size * 2 and sw < min_panel_size * 2):
            return [((ox, oy, sw, sh), sub)]

        gray = cv2.cvtColor(sub, cv2.COLOR_BGR2GRAY)

        # Standard gutters (>=95.5% near-white or >=97.5% near-black)
        row_white = np.mean(gray > 242, axis=1) > 0.955
        row_black = (np.mean(gray < 14, axis=1) > 0.975) & (np.std(gray, axis=1) < 6.0)
        row_gutter = row_white | row_black

        col_white = np.mean(gray > 242, axis=0) > 0.955
        col_black = (np.mean(gray < 14, axis=0) > 0.975) & (np.std(gray, axis=0) < 6.0)
        col_gutter = col_white | col_black

        g_row = max(2, sh // 420)
        g_col = max(2, sw // 420)
        row_segs = _find_gutter_cuts(row_gutter, sh, min_gutter=g_row, min_segment=min_panel_size)
        col_segs = _find_gutter_cuts(col_gutter, sw, min_gutter=g_col, min_segment=min_panel_size)

        # P1: Fallback to razor-thin 1px crisp white/black divider lines (e.g. SEM a1|a2 separated by 1px white line!)
        if len(row_segs) < 2 and len(col_segs) < 2:
            fine_rw = np.mean(gray > 246, axis=1) > 0.98
            fine_rb = (np.mean(gray < 10, axis=1) > 0.985) & (np.std(gray, axis=1) < 4.0)
            fine_cw = np.mean(gray > 246, axis=0) > 0.98
            fine_cb = (np.mean(gray < 10, axis=0) > 0.985) & (np.std(gray, axis=0) < 4.0)
            f_rsegs = _find_gutter_cuts(fine_rw | fine_rb, sh, min_gutter=1, min_segment=min_panel_size)
            f_csegs = _find_gutter_cuts(fine_cw | fine_cb, sw, min_gutter=1, min_segment=min_panel_size)
            if len(f_rsegs) >= 2:
                row_segs = f_rsegs
            if len(f_csegs) >= 2:
                col_segs = f_csegs

        if len(row_segs) >= 2 and len(row_segs) >= len(col_segs):
            out: list[tuple[tuple[int, int, int, int], np.ndarray]] = []
            for y0, y1 in row_segs:
                out.extend(_recurse(sub[y0:y1, :], ox, oy + y0, depth + 1))
            return out
        if len(col_segs) >= 2:
            out = []
            for x0, x1 in col_segs:
                out.extend(_recurse(sub[:, x0:x1], ox + x0, oy, depth + 1))
            return out

        if len(row_segs) == 1 and len(col_segs) == 1:
            y0, y1 = row_segs[0]
            x0, x1 = col_segs[0]
            if (y1 - y0) >= min_panel_size and (x1 - x0) >= min_panel_size:
                if x0 > 5 or y0 > 5 or x1 < sw - 5 or y1 < sh - 5:
                    return _recurse(sub[y0:y1, x0:x1], ox + x0, oy + y0, depth + 1)

        return [((ox, oy, sw, sh), sub)]

    raw_panels = _recurse(img_bgr, 0, 0, 0)
    valid: list[tuple[tuple[int, int, int, int], np.ndarray]] = []
    for (ox, oy, sw, sh), pimg in raw_panels:
        (dx, dy, nw, nh), trimmed = _trim_white_text_margins(pimg, min_keep=min(68, min_panel_size))
        if nh < 64 or nw < 64:
            continue
        # P1: Separate touching dark-fluorescence / brightfield stacked sub-panels (0px gap!)
        mod_parts = _split_dark_bright_modality_seam(trimmed, min_sub_h=64)
        for (mx, my, mw, mh), part_img in mod_parts:
            if mh < 64 or mw < 64:
                continue
            fl_parts = _split_touching_fluoro_channels(part_img, min_sub_dim=64)
            for (fx, fy, fw, fh), f_img in fl_parts:
                if fh < 64 or fw < 64:
                    continue
                # Keep standard min_panel_size for non-split blocks to avoid text fragments
                if len(mod_parts) == 1 and len(fl_parts) == 1 and (fh < min_panel_size or fw < min_panel_size):
                    continue
                gray = cv2.cvtColor(f_img, cv2.COLOR_BGR2GRAY)
                if float(np.std(gray)) < 5.0:
                    continue
                valid.append(((ox + dx + mx + fx, oy + dy + my + fy, fw, fh), f_img))

    return valid if valid else [((0, 0, w, h), img_bgr)]


def build_feature_mask(img_bgr: np.ndarray) -> np.ndarray:
    """Build a uint8 OpenCV keypoint mask (255=keep, 0=ignore) suppressing ALL non-biological annotations:

      1. Outer frame borders (3.5% margin)
      2. Pure-white digital backgrounds + 11px halo (swallows attached text headers, captions, axes, white boxes)
      3. Pure-black solid inter-panel frame lines
      4. Horizontal scale bars (white, black, or vivid yellow/cyan) + text immediately above/below
      5. ALL 4 corner label overlays (a/b/c/d, Ctrl, magnification tags in top-left/right & bottom-left/right)
      6. High-contrast overlaid pure-white/yellow measurement text inside TEM/microscopy panels
    """
    h, w = img_bgr.shape[:2]
    mask = np.full((h, w), 255, dtype=np.uint8)

    # 1. Outer frame border suppression (gentler on small panels to preserve bio texture!)
    is_small = min(h, w) < 220
    mx = max(3 if is_small else 5, int(w * (0.02 if is_small else 0.03)))
    my = max(3 if is_small else 5, int(h * (0.02 if is_small else 0.03)))
    mask[:my, :] = 0
    mask[h - my :, :] = 0
    mask[:, :mx] = 0
    mask[:, w - mx :] = 0

    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    lstd = _local_std_map(gray, 5)
    b, g, r = img_bgr[:, :, 0], img_bgr[:, :, 1], img_bgr[:, :, 2]

    # 2. Pure-white digital background + 11px halo (suppresses black text on white banners/boxes/axes!)
    pure_white = compute_pure_white_mask(img_bgr, gray=gray, lstd=lstd)
    if float(np.mean(pure_white)) > 0.005:
        ker_w = cv2.getStructuringElement(cv2.MORPH_RECT, (11, 11))
        white_halo = cv2.dilate(pure_white.astype(np.uint8), ker_w) > 0
        mask[white_halo] = 0

    # 3. Solid pure-black horizontal/vertical frame divider rows & cols
    pure_black = (np.maximum(np.maximum(b, g), r) <= 8) & (lstd < 1.5)
    black_rows = np.where(np.mean(pure_black, axis=1) > 0.90)[0]
    for ry in black_rows:
        mask[max(0, ry - 5) : min(h, ry + 6), :] = 0
    black_cols = np.where(np.mean(pure_black, axis=0) > 0.90)[0]
    for cx in black_cols:
        mask[:, max(0, cx - 5) : min(w, cx + 6)] = 0

    # 4. Horizontal scale bars in bottom 22% (white, black, or vivid yellow/green overlay bars)
    bot_y = int(h * 0.78)
    bot_gray = gray[bot_y:, :]
    bot_b, bot_g, bot_r = b[bot_y:, :], g[bot_y:, :], r[bot_y:, :]
    bar_candidates = [
        (bot_gray >= 244).astype(np.uint8),
        (bot_gray <= 12).astype(np.uint8),
        ((bot_r >= 200) & (bot_g >= 200) & (bot_b <= 85)).astype(np.uint8),
    ]
    for bin_img in bar_candidates:
        num_labels, _, stats, _ = cv2.connectedComponentsWithStats(bin_img, connectivity=8)
        for lbl in range(1, num_labels):
            cx, cy, cw, ch, _ = stats[lbl]
            if (w * 0.05 <= cw <= w * 0.45) and (2 <= ch <= max(14, int(h * 0.045))) and (cw / max(1, ch) >= 3.5):
                y0 = max(0, bot_y + cy - max(28, int(h * 0.10)))
                y1 = min(h, bot_y + cy + ch + 18)
                x0 = max(0, cx - 22)
                x1 = min(w, cx + cw + 22)
                mask[y0:y1, x0:x1] = 0

    # 5. Corner annotation / panel-letter suppression in ALL 4 corners (a/b/c/d, (a), 50 nm, 60 um)
    ch_c = max(14 if is_small else 18, int(h * (0.11 if is_small else 0.14)))
    cw_c = max(18 if is_small else 24, int(w * (0.15 if is_small else 0.20)))
    # Vivid yellow/cyan/white/black sharp graphic overlay pixels
    overlay_px = (
        ((r >= 244) & (g >= 244) & (b >= 244))
        | ((r <= 12) & (g <= 12) & (b <= 12))
        | ((r >= 210) & (g >= 210) & (b <= 75))
    )
    corners = [
        (0, ch_c, 0, cw_c),               # Top-Left
        (0, ch_c, w - cw_c, w),           # Top-Right
        (h - ch_c, h, 0, cw_c),           # Bottom-Left
        (h - ch_c, h, w - cw_c, w),       # Bottom-Right
    ]
    ker_c = cv2.getStructuringElement(cv2.MORPH_RECT, (9, 9))
    for y0, y1, x0, x1 in corners:
        patch_g = gray[y0:y1, x0:x1]
        patch_ov = overlay_px[y0:y1, x0:x1]
        # Solid label box (e.g. white box with black 'a')
        extreme_frac = float(np.mean((patch_g >= 244) | (patch_g <= 12)))
        if extreme_frac > 0.28 and float(np.std(patch_g)) > 18.0:
            mask[y0:y1, x0:x1] = 0
        elif float(np.mean(patch_ov)) > 0.015:
            # Overlaid bare white/yellow/black letters directly on microscopy corner -> mask dilated glyph region
            ov_dil = cv2.dilate(patch_ov.astype(np.uint8), ker_c) > 0
            mask[y0:y1, x0:x1][ov_dil] = 0

    # 6. Full-width top/bottom 20% white/yellow overlaid typography banners on dark fluorescence panels
    max_ch = np.maximum(np.maximum(b, g), r)
    if float(np.percentile(max_ch, 45)) < 55.0:
        band_h = max(18, int(h * 0.20))
        min_ch = np.minimum(np.minimum(b, g), r)
        banner_ov = (
            ((min_ch >= 210) & ((max_ch.astype(np.int16) - min_ch.astype(np.int16)) <= 35))
            | ((r >= 210) & (g >= 210) & (b <= 75))
        )
        ker_b = cv2.getStructuringElement(cv2.MORPH_RECT, (11, 11))
        for y0, y1 in ((0, band_h), (h - band_h, h)):
            patch_ov = banner_ov[y0:y1, :]
            if float(np.mean(patch_ov)) > 0.004:
                ov_dil = cv2.dilate(patch_ov.astype(np.uint8), ker_b) > 0
                mask[y0:y1, :][ov_dil] = 0

    return mask


def _extract_pdf_vector_curves(page: Any, doc_id: str, page_num: int) -> list[VectorCurve]:
    """Extract nontrivial vector data polylines (e.g. XRD / FTIR / TGA / release spectra) from a PDF page."""
    curves: list[VectorCurve] = []
    try:
        drawings = page.get_drawings() or []
    except Exception:
        return curves

    c_idx = 0
    for d in drawings:
        items = d.get("items") or []
        if len(items) < 18:
            continue
        pts: list[tuple[float, float]] = []
        for it in items:
            op = it[0]
            if op == "l":
                p0, p1 = it[1], it[2]
                if not pts or (abs(pts[-1][0] - p0.x) > 1e-3 or abs(pts[-1][1] - p0.y) > 1e-3):
                    pts.append((float(p0.x), float(p0.y)))
                pts.append((float(p1.x), float(p1.y)))
            elif op == "c":
                p0, p3 = it[1], it[4]
                if not pts:
                    pts.append((float(p0.x), float(p0.y)))
                pts.append((float(p3.x), float(p3.y)))

        if len(pts) < 20:
            continue
        arr = np.asarray(pts, dtype=np.float64)
        arr[:, 1] = -arr[:, 1]
        x0, y0 = float(arr[:, 0].min()), float(arr[:, 1].min())
        x1, y1 = float(arr[:, 0].max()), float(arr[:, 1].max())
        span_x = x1 - x0
        span_y = y1 - y0
        if span_x < 40.0 or span_y < 6.0:
            continue

        dx = np.diff(arr[:, 0])
        pos_frac = float(np.mean(dx >= -0.25))
        neg_frac = float(np.mean(dx <= 0.25))
        if max(pos_frac, neg_frac) < 0.85:
            continue
        if neg_frac > pos_frac:
            arr = arr[::-1]

        ys = arr[:, 1]
        dy = np.diff(ys)
        if float(np.std(dy)) < 1e-4:
            continue
        sign_changes = int(np.sum(np.diff(np.sign(dy[np.abs(dy) > 1e-4])) != 0))
        if sign_changes < 4:
            continue

        c_idx += 1
        sc = d.get("color")
        stroke_rgb = tuple(float(v) for v in sc[:3]) if isinstance(sc, (tuple, list)) and len(sc) >= 3 else None
        curves.append(
            VectorCurve(
                curve_id=f"P{page_num}_Curve{c_idx}",
                doc_id=doc_id,
                page=page_num,
                points=arr,
                stroke_color=stroke_rgb,
                bbox=(x0, -y1, x1, -y0),
            )
        )

    return curves


_CAPTION_START_RE = re.compile(r"^(?:fig(?:ure|\.)?\s*\d+|scheme\s*\d+|graphical\s+abstract)\b", re.IGNORECASE)
_GA_LABEL_RE = re.compile(r"\b(?:graphical\s+abstract|toc\s+graphic|table\s+of\s+contents\s+graphic)\b", re.IGNORECASE)
_SCHEMATIC_LEAD_RE = re.compile(
    r"^(?:scheme\s*\d+|fig(?:ure|\.)?\s*\d+\s*[\.:,-]?\s*(?:a\s+|the\s+)?"
    r"(?:schematic\b|mechanism\b|conceptual\b|workflow\b|flowchart\b|illustration\s+of\b|"
    r"overview\s+of\b|finite\s+element\s+model\b|mechanical\s+simulation\b|computational\s+simulation\b))",
    re.IGNORECASE,
)
_WETLAB_CAPTION_RE = re.compile(
    r"\b(?:staining|microscop|blot|tem|sem|fluorescen|histolog|h&e|immunohistochem|agar|colony)\b",
    re.IGNORECASE,
)


def _extract_pdf_figure_context(
    page: Any,
    page_num: int,
    xref: int,
    blocks: list[Any],
    page_has_abstract: bool,
    page1_had_abstract: bool,
) -> dict[str, Any]:
    """Infer Graphical Abstract placement and whole-figure schematic caption semantics from PDF layout."""
    ctx: dict[str, Any] = {
        "is_graphical_abstract": False,
        "is_captioned_schematic": False,
        "figure_caption": "",
    }
    try:
        rects = page.get_image_rects(xref) or []
    except Exception:
        return ctx
    if not rects:
        return ctx
    r = rects[0]
    if r.width < 40 or r.height < 30:
        return ctx

    page_area = max(1.0, float(page.rect.width * page.rect.height))
    img_area = float(r.width * r.height)

    best_cap = ""
    best_dist = 1e9
    near_ga_label = False

    for b in blocks:
        if len(b) < 5:
            continue
        bx0, by0, bx1, by1 = float(b[0]), float(b[1]), float(b[2]), float(b[3])
        txt = " ".join(str(b[4]).split())
        if not txt:
            continue
        h_overlap = min(bx1, float(r.x1)) - max(bx0, float(r.x0))
        v_gap_below = by0 - float(r.y1)
        v_gap_above = float(r.y0) - by1

        if _GA_LABEL_RE.search(txt):
            if (-25 <= v_gap_below <= 100 or -25 <= v_gap_above <= 100) and h_overlap >= -120:
                near_ga_label = True

        if _CAPTION_START_RE.match(txt):
            if h_overlap >= -40:
                if -12 <= v_gap_below <= 110 and abs(v_gap_below) < best_dist:
                    best_dist = abs(v_gap_below)
                    best_cap = txt
                elif -12 <= v_gap_above <= 70 and abs(v_gap_above) + 15 < best_dist:
                    best_dist = abs(v_gap_above) + 15
                    best_cap = txt

    ctx["figure_caption"] = best_cap

    # 1. Graphical Abstract detection (explicit label OR Page-1/Page-2 Abstract-adjacent uncaptioned figure)
    if near_ga_label or best_cap.lower().startswith("graphical abstract"):
        ctx["is_graphical_abstract"] = True
    elif (
        (page_num == 1 or (page_num == 2 and not page1_had_abstract))
        and page_has_abstract
        and not best_cap
        and img_area < 0.55 * page_area
    ):
        ctx["is_graphical_abstract"] = True

    # 2. Whole-figure schematic caption detection (checks lead title clause BEFORE first '(A)' sub-panel!)
    if best_cap:
        lead_clause = re.split(r"\(\s*[A-Za-z1-9]\s*\)", best_cap, maxsplit=1)[0].strip()
        if _SCHEMATIC_LEAD_RE.match(lead_clause) or best_cap.lower().startswith("scheme "):
            ctx["is_captioned_schematic"] = True
        elif "biorender" in best_cap.lower() and not _WETLAB_CAPTION_RE.search(best_cap):
            ctx["is_captioned_schematic"] = True

    return ctx


def extract_figures_from_file(
    path: Path | str,
    *,
    auto_split: bool = True,
    min_dim: int = 86,
    extract_vectors: bool = True,
    extract_wb_strips: bool = True,
) -> ExtractedFigureDoc:
    """Extract all raster figure panels, narrow WB/RT-PCR strips, and vector spectra curves."""
    from .wb_strip import extract_wb_strips_from_figure

    p = Path(path)
    ext = p.suffix.lower()
    doc_id = p.stem
    result = ExtractedFigureDoc(doc_id=doc_id, source_path=str(p), file_type=ext.lstrip("."))

    if ext == ".pdf":
        import pymupdf

        pdf = pymupdf.open(str(p))
        seen_xrefs: set[int] = set()
        fig_counter = 0
        page1_had_abstract = False
        try:
            for pno in range(len(pdf)):
                page = pdf[pno]
                page_num = pno + 1

                if extract_vectors:
                    result.vector_curves.extend(_extract_pdf_vector_curves(page, doc_id, page_num))

                img_list = page.get_images(full=True) or []
                blocks = page.get_text("blocks") or [] if img_list or page_num == 1 else []
                page_has_abs = any(
                    len(b) >= 5 and re.search(r"\babstract\b", str(b[4]), re.IGNORECASE) for b in blocks
                )
                if page_num == 1:
                    page1_had_abstract = page_has_abs

                for img_info in img_list:
                    xref = int(img_info[0])
                    if xref in seen_xrefs:
                        continue
                    seen_xrefs.add(xref)
                    try:
                        base = pdf.extract_image(xref)
                    except Exception:
                        continue
                    raw = base.get("image")
                    if not raw:
                        continue
                    bgr = decode_image_bytes(raw)
                    if bgr is None:
                        continue
                    h, w = bgr.shape[:2]
                    if h < 18 or w < 100:
                        continue
                    if max(w, h) / max(1, min(w, h)) > 24.0:
                        continue
                    # Skip full-page RETRACTED overlays & 2-color journal logos
                    if is_synthetic_watermark_or_icon(bgr):
                        continue
                    result.raw_image_count += 1
                    fig_counter += 1
                    parent_name = f"P{page_num}_Fig{fig_counter}"
                    fig_ctx = _extract_pdf_figure_context(
                        page, page_num, xref, blocks, page_has_abs, page1_had_abstract
                    )
                    is_ga = bool(fig_ctx["is_graphical_abstract"])
                    is_cap_sch = bool(fig_ctx["is_captioned_schematic"])
                    fig_caption = str(fig_ctx["figure_caption"])

                    # P0: Always extract narrow WB / RT-PCR gel strips before standard min_dim filters them out!
                    # (Skip WB strip extraction on Page-1 Graphical Abstracts only)
                    if extract_wb_strips and not is_ga:
                        result.wb_strips.extend(
                            extract_wb_strips_from_figure(
                                bgr, doc_id=doc_id, source_path=str(p), page=page_num, parent_figure=parent_name
                            )
                        )

                    if h < min_dim or w < min_dim or (max(w, h) / max(1, min(w, h)) > 14.0):
                        continue
                    sub_panels = split_compound_figure(bgr, min_panel_size=min_dim) if auto_split else [((0, 0, w, h), bgr)]
                    for si, (bbox, sub_img) in enumerate(sub_panels, 1):
                        if is_synthetic_watermark_or_icon(sub_img):
                            continue
                        pid = f"{parent_name}_S{si}" if len(sub_panels) > 1 else parent_name
                        if is_ga:
                            p_kind = "schematic_or_ga"
                        elif is_cap_sch:
                            sub_st = compute_region_photo_stats(sub_img)
                            if (
                                sub_st["flat_nonbg_frac"] >= 0.16
                                or sub_st["pure_white_frac"] >= 0.18
                                or (_compute_lap15_frac(sub_img) >= 0.15 and sub_st["mean_sat"] >= 16.0)
                            ):
                                p_kind = "schematic_or_ga"
                            else:
                                p_kind = classify_panel_kind(sub_img)
                        else:
                            p_kind = classify_panel_kind(sub_img)
                        result.panels.append(
                            ExtractedPanel(
                                panel_id=pid,
                                doc_id=doc_id,
                                source_path=str(p),
                                page=page_num,
                                parent_figure=parent_name,
                                sub_index=si,
                                width=sub_img.shape[1],
                                height=sub_img.shape[0],
                                image_bgr=sub_img,
                                panel_kind=p_kind,
                                bbox_in_parent=bbox,
                                parent_size=(w, h),
                                is_graphical_abstract=is_ga,
                                is_captioned_schematic=is_cap_sch,
                                figure_caption=fig_caption,
                            )
                        )
        finally:
            pdf.close()
        return result

    if ext == ".docx":
        fig_counter = 0
        with zipfile.ZipFile(str(p), "r") as zf:
            media = sorted(n for n in zf.namelist() if n.startswith("word/media/"))
            for mname in media:
                if Path(mname).suffix.lower() not in SUPPORTED_IMAGE_EXTS:
                    continue
                bgr = decode_image_bytes(zf.read(mname))
                if bgr is None:
                    continue
                h, w = bgr.shape[:2]
                if h < 18 or w < 100:
                    continue
                if is_synthetic_watermark_or_icon(bgr):
                    continue
                result.raw_image_count += 1
                fig_counter += 1
                parent_name = f"DocxFig{fig_counter}"
                if extract_wb_strips:
                    result.wb_strips.extend(
                        extract_wb_strips_from_figure(
                            bgr, doc_id=doc_id, source_path=str(p), page=None, parent_figure=parent_name
                        )
                    )
                if h < min_dim or w < min_dim:
                    continue
                sub_panels = split_compound_figure(bgr, min_panel_size=min_dim) if auto_split else [((0, 0, w, h), bgr)]
                for si, (bbox, sub_img) in enumerate(sub_panels, 1):
                    if is_synthetic_watermark_or_icon(sub_img):
                        continue
                    pid = f"{parent_name}_S{si}" if len(sub_panels) > 1 else parent_name
                    result.panels.append(
                        ExtractedPanel(
                            panel_id=pid,
                            doc_id=doc_id,
                            source_path=str(p),
                            page=None,
                            parent_figure=parent_name,
                            sub_index=si,
                            width=sub_img.shape[1],
                            height=sub_img.shape[0],
                            image_bgr=sub_img,
                            panel_kind=classify_panel_kind(sub_img),
                            bbox_in_parent=bbox,
                            parent_size=(w, h),
                        )
                    )
        return result

    if ext in SUPPORTED_IMAGE_EXTS:
        bgr = read_image_unicode(p)
        if bgr is None:
            result.warnings.append(f"Failed to decode image: {p.name}")
            return result
        h, w = bgr.shape[:2]
        result.raw_image_count = 1
        if extract_wb_strips:
            result.wb_strips.extend(
                extract_wb_strips_from_figure(
                    bgr, doc_id=doc_id, source_path=str(p), page=None, parent_figure=p.stem
                )
            )
        sub_panels = split_compound_figure(bgr, min_panel_size=min_dim) if auto_split else [((0, 0, w, h), bgr)]
        for si, (bbox, sub_img) in enumerate(sub_panels, 1):
            pid = f"{p.stem}_S{si}" if len(sub_panels) > 1 else p.stem
            result.panels.append(
                ExtractedPanel(
                    panel_id=pid,
                    doc_id=doc_id,
                    source_path=str(p),
                    page=None,
                    parent_figure=p.stem,
                    sub_index=si,
                    width=sub_img.shape[1],
                    height=sub_img.shape[0],
                    image_bgr=sub_img,
                    panel_kind=classify_panel_kind(sub_img),
                    bbox_in_parent=bbox,
                    parent_size=(w, h),
                )
            )
        return result

    raise ValueError(f"Unsupported file type: {ext}")


def collect_input_files(target: Path, recursive: bool = False) -> list[Path]:
    """Collect all supported PDF, DOCX, and image files from a file or folder."""
    if target.is_file():
        return [target] if target.suffix.lower() in SUPPORTED_DOC_EXTS else []
    if target.is_dir():
        pat = "**/*" if recursive else "*"
        return sorted(
            fp
            for fp in target.glob(pat)
            if fp.is_file() and fp.suffix.lower() in SUPPORTED_DOC_EXTS and not fp.name.startswith("~$")
        )
    return []
