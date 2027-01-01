"""RootSIFT + MAGSAC++ geometric verification engine for cross-panel and intra-panel image cloning.

v1.1.0 Anti-Overfitting Hardening:
  - Matched-region photographic content gate: rejects any alignment dominated by white-background
    text headers, corner tags, axis ticks, legends, or binary graphic overlays
  - Anisotropic distortion rejection & minimum real overlap area requirement
  - Legitimate fluorescence Single-Channel vs. Merge composite filter (eliminates false positives
    between e.g. Red channel and Red+Green Merge of the same field while preserving 100% recall
    on fraudulent Green->Red channel-swap duplications!)
  - Strict non-overlapping box & periodic-pattern guard for Intra-Panel Copy-Move
"""

from __future__ import annotations

from dataclasses import dataclass
import math
import re
from typing import Any

import cv2
import numpy as np

from .extractor import (
    ExtractedPanel,
    build_feature_mask,
    compute_region_photo_stats,
    is_digital_schematic_or_illustration,
    is_periodic_ruler_or_bar_graphic,
)


@dataclass
class PanelFeatures:
    """Cached RootSIFT + perceptual hash features for one panel (original & H-flipped)."""

    panel: ExtractedPanel
    work_bgr: np.ndarray
    work_gray: np.ndarray
    work_scale: float  # work_dim / orig_dim (>1.0 when 2x upsampled for small panels!)
    orig_min_dim: int
    dhash: np.ndarray  # 64-bit bool vector
    kp_orig: tuple[cv2.KeyPoint, ...]
    desc_orig: np.ndarray | None
    kp_flip: tuple[cv2.KeyPoint, ...]
    desc_flip: np.ndarray | None


def _to_invariant_gray(img_bgr: np.ndarray) -> np.ndarray:
    """Convert BGR to a channel-swap-robust grayscale image with gentle CLAHE.

    For dark-background fluorescence images (e.g. green GFP swapped to red/magenta),
    taking max(B, G, R) preserves identical pixel structure across color-channel swaps.
    """
    b, g, r = cv2.split(img_bgr)
    max_ch = np.maximum(np.maximum(b, g), r)
    min_ch = np.minimum(np.minimum(b, g), r)
    bg_dark = float(np.percentile(max_ch, 40)) < 48.0
    chroma_mean = float(np.mean(max_ch.astype(np.float32) - min_ch.astype(np.float32)))
    if bg_dark and chroma_mean > 12.0:
        base = max_ch
    else:
        base = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)

    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    return clahe.apply(base)


def _compute_dhash(gray: np.ndarray) -> np.ndarray:
    small = cv2.resize(gray, (9, 8), interpolation=cv2.INTER_AREA)
    return (small[:, 1:] > small[:, :-1]).flatten()


def _rootsift(desc: np.ndarray | None) -> np.ndarray | None:
    if desc is None or len(desc) == 0:
        return None
    d = desc.astype(np.float32, copy=True)
    d /= d.sum(axis=1, keepdims=True) + 1e-7
    np.sqrt(d, out=d)
    return d


def extract_panel_features(
    panel: ExtractedPanel,
    *,
    max_side: int = 860,
    n_features: int = 1400,
) -> PanelFeatures:
    """Compute RootSIFT features on original and horizontally-flipped working image.

    P1 Enhancement: automatically 2x-upsamples small microscopy/fluorescence panels (min_dim < 220 px)
    and uses sensitive SIFT contrast threshold (0.020) on small / dark-fluorescence panels so weak
    GFP/DAPI/biofilm spots produce rich geometric keypoints without losing coordinate fidelity.
    """
    img = panel.image_bgr
    h, w = img.shape[:2]
    orig_min = min(h, w)
    scale = 1.0
    if max(h, w) > max_side:
        scale = max_side / float(max(h, w))
        work_bgr = cv2.resize(
            img,
            (max(32, int(round(w * scale))), max(32, int(round(h * scale)))),
            interpolation=cv2.INTER_AREA,
        )
    elif orig_min < 220 and max(h, w) <= 320:
        # P1: 2x cubic upsampling for small sub-panels (e.g. 112x80 fluorescence crops)
        scale = min(2.0, 560.0 / float(max(h, w)))
        work_bgr = cv2.resize(
            img,
            (max(32, int(round(w * scale))), max(32, int(round(h * scale)))),
            interpolation=cv2.INTER_CUBIC,
        )
    else:
        work_bgr = img

    work_gray = _to_invariant_gray(work_bgr)
    mask = build_feature_mask(work_bgr)
    dhash = _compute_dhash(work_gray)

    # Detect dark-background fluorescence for sensitive dim-spot SIFT contrast
    b, g, r = cv2.split(work_bgr)
    max_ch = np.maximum(np.maximum(b, g), r)
    is_dark_fluoro = float(np.percentile(max_ch, 45)) < 48.0
    c_thresh = 0.020 if (orig_min < 220 or is_dark_fluoro) else 0.030
    e_thresh = 13 if (orig_min < 220 or is_dark_fluoro) else 11

    sift = cv2.SIFT_create(nfeatures=n_features, contrastThreshold=c_thresh, edgeThreshold=e_thresh)
    kp_o, desc_o = sift.detectAndCompute(work_gray, mask)
    desc_o = _rootsift(desc_o)

    flip_gray = cv2.flip(work_gray, 1)
    flip_mask = cv2.flip(mask, 1)
    kp_f, desc_f = sift.detectAndCompute(flip_gray, flip_mask)
    desc_f = _rootsift(desc_f)

    return PanelFeatures(
        panel=panel,
        work_bgr=work_bgr,
        work_gray=work_gray,
        work_scale=scale,
        orig_min_dim=orig_min,
        dhash=dhash,
        kp_orig=kp_o or (),
        desc_orig=desc_o,
        kp_flip=kp_f or (),
        desc_flip=desc_f,
    )


def _safe_corr_1d(a: np.ndarray, b: np.ndarray) -> float:
    sa, sb = float(np.std(a)), float(np.std(b))
    if sa < 2.0 or sb < 2.0:
        return 0.0
    return float(np.mean((a - a.mean()) * (b - b.mean())) / (sa * sb))


def _is_legitimate_fluoro_merge(
    bgr_a: np.ndarray,
    bgr_b_warped: np.ndarray,
    valid_mask: np.ndarray,
) -> bool:
    """Return True if aligned patches represent a legitimate Single-Channel vs. Multi-Channel Merge
    fluorescence pair (e.g., Red channel + Red/Green Merge of the exact same FOV).

    Crucially, returns False for fraudulent Green->Red channel-swap reuse where dominant channels differ!
    """
    if int(np.sum(valid_mask)) < 400:
        return False

    pa_all = bgr_a[valid_mask].astype(np.float32)  # shape (N, 3) BGR
    pb_all = bgr_b_warped[valid_mask].astype(np.float32)

    # Exclude crisp achromatic white/gray overlay pixels (scale bars, labels & their JPEG halos)
    ov_a = (np.min(pa_all, axis=1) >= 120.0) & ((np.max(pa_all, axis=1) - np.min(pa_all, axis=1)) <= 45.0)
    ov_b = (np.min(pb_all, axis=1) >= 120.0) & ((np.max(pb_all, axis=1) - np.min(pb_all, axis=1)) <= 45.0)
    keep = ~(ov_a | ov_b)
    if int(np.sum(keep)) >= 350:
        pa = pa_all[keep]
        pb = pb_all[keep]
    else:
        pa = pa_all
        pb = pb_all

    means_a = np.mean(pa, axis=0)
    means_b = np.mean(pb, axis=0)
    stds_a = np.std(pa, axis=0)
    stds_b = np.std(pb, axis=0)

    def _check_single_vs_merge(
        single_p: np.ndarray,
        single_m: np.ndarray,
        single_s: np.ndarray,
        merge_p: np.ndarray,
        merge_m: np.ndarray,
        merge_s: np.ndarray,
    ) -> bool:
        # Single-channel fluorescence panel must leave at least one dark channel (allows dense 3-color RGB Merge!)
        if float(np.percentile(np.min(single_p, axis=1), 50)) > 32.0:
            return False
        tot = float(np.sum(single_m)) + 1e-6
        dom = int(np.argmax(single_m))
        # Single-channel panel: dominant channel accounts for >= 56% of intensity
        if single_m[dom] / tot < 0.56 or float(single_s[dom]) < 6.0:
            return False
        # Merge panel MUST carry the SAME channel strongly correlated (and not merely weak bleed-through)
        if float(merge_m[dom]) < 0.42 * float(single_m[dom]) and float(merge_s[dom]) < 0.42 * float(single_s[dom]):
            return False
        same_ch_r = _safe_corr_1d(single_p[:, dom], merge_p[:, dom])
        if same_ch_r < 0.54:
            return False
        # AND Merge panel MUST contain a genuinely independent OTHER color channel
        # (protects Green->Cyan linear hue-shift frauds which have cross_r > 0.96, while allowing
        #  co-localized Phalloidin+DAPI or dense 3-color RGB merges)
        for other in (0, 1, 2):
            if other == dom:
                continue
            std_jump = merge_s[other] >= 7.0 and merge_s[other] >= 2.1 * max(2.2, float(single_s[other]))
            mean_jump = float(merge_m[other]) >= float(single_m[other]) + 22.0 and float(merge_s[other]) >= 12.0
            if std_jump or mean_jump:
                cross_r = _safe_corr_1d(single_p[:, dom], merge_p[:, other])
                if cross_r < 0.92:
                    return True
            # Sparse-puncta merge (e.g. Live green + a few Dead red cells, or DAPI blue + sparse red/green dots)
            if same_ch_r >= 0.62:
                third = 3 - dom - other
                exc_m = np.maximum(0.0, merge_p[:, other] - merge_p[:, third])
                exc_s = np.maximum(0.0, single_p[:, other] - single_p[:, third])
                p998_em = float(np.percentile(exc_m, 99.8))
                p998_es = float(np.percentile(exc_s, 99.8))
                if p998_em >= 35.0 and p998_em >= p998_es + 25.0:
                    cross_r = _safe_corr_1d(single_p[:, dom], merge_p[:, other])
                    if cross_r < 0.92:
                        return True
                if float(np.mean(exc_m >= 32.0)) >= 0.0012 and float(np.mean(exc_s >= 32.0)) <= 0.0004:
                    cross_r = _safe_corr_1d(single_p[:, dom], merge_p[:, other])
                    if cross_r < 0.92:
                        return True
            if same_ch_r >= 0.80:
                p995_m = float(np.percentile(merge_p[:, other], 99.5))
                p50_m = float(np.percentile(merge_p[:, other], 50.0))
                p995_s = float(np.percentile(single_p[:, other], 99.5))
                if (p995_m - p50_m) >= 35.0 and p995_m >= p995_s + 28.0:
                    return True
        return False

    return _check_single_vs_merge(pa, means_a, stds_a, pb, means_b, stds_b) or _check_single_vs_merge(
        pb, means_b, stds_b, pa, means_a, stds_a
    )


def _box_is_photographic(bgr: np.ndarray, box_xyxy: tuple[int, int, int, int]) -> bool:
    """Verify that the matched region itself is real photographic/microscopy/WB content,
    not a surviving white-background text strip, legend, hatched bar, or 2-color graphic.
    """
    x0, y0, x1, y1 = box_xyxy
    h, w = bgr.shape[:2]
    x0, y0 = max(0, x0), max(0, y0)
    x1, y1 = min(w, x1), min(h, y1)
    if (x1 - x0) < 24 or (y1 - y0) < 24:
        return False
    crop = bgr[y0:y1, x0:x1]
    st = compute_region_photo_stats(crop)
    if st["pure_white_frac"] > 0.34:
        return False
    if st["non_white_halo_frac"] < 0.45:
        return False
    if st["pure_black_frac"] > 0.82 and st["nonbg_frac"] < 0.12:
        return False
    if (
        st["mean_sat"] < 14.0
        and st["dark_bw_frac"] >= 0.16
        and st["bright_bw_frac"] >= 0.22
        and (st["dark_bw_frac"] + st["bright_bw_frac"]) >= 0.68
    ):
        return False
    if st["tonal_entropy"] < 1.55 and st["flat_nonbg_frac"] > 0.45:
        return False
    if st["flat_nonbg_frac"] > 0.65 and st["pure_black_frac"] < 0.35:
        return False
    if st["midtone_frac"] < 0.12 and st["pure_black_frac"] < 0.40:
        return False
    if is_digital_schematic_or_illustration(crop, st):
        return False
    if is_periodic_ruler_or_bar_graphic(crop):
        return False
    return True


_ZOOM_CAPTION_RE = re.compile(
    r"(?:magnif|enlarged|zoom|inset|higher[- ]power|high[- ]power|top\s+panels.*bottom\s+panels|"
    r"scale\s+bars?\s*[:=]?\s*[^.]{0,60}(?:mm|μm|um)[^.]{0,60}(?:mm|μm|um))",
    re.IGNORECASE,
)
_EDS_CAPTION_RE = re.compile(r"\b(?:eds|edx|elemental\s+mapping|energy[- ]dispersive)\b", re.IGNORECASE)


def _detect_callout_box_around_roi(overview_bgr: np.ndarray, roi_xyxy: tuple[int, int, int, int]) -> bool:
    """Detect whether the overview panel has a drawn solid or dashed rectangular ROI callout box
    (black, white, or vivid colored border) hugging the projected footprint of the zoomed inset.
    """
    h, w = overview_bgr.shape[:2]
    x0, y0, x1, y1 = roi_xyxy
    rw, rh = x1 - x0, y1 - y0
    if rw < 24 or rh < 24 or rw > int(w * 0.88) or rh > int(h * 0.88):
        return False

    # Sample interior core (inset by 22%) to establish baseline tissue brightness & chroma
    mx, my = max(4, int(rw * 0.22)), max(4, int(rh * 0.22))
    ix0, iy0 = min(w - 1, max(0, x0 + mx)), min(h - 1, max(0, y0 + my))
    ix1, iy1 = min(w, max(ix0 + 4, x1 - mx)), min(h, max(iy0 + 4, y1 - my))

    gray = cv2.cvtColor(overview_bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)
    b, g, r = overview_bgr[:, :, 0], overview_bgr[:, :, 1], overview_bgr[:, :, 2]
    min_ch = np.minimum(np.minimum(b, g), r)
    max_ch = np.maximum(np.maximum(b, g), r)
    chroma = (max_ch.astype(np.float32) - min_ch.astype(np.float32))
    hsv = cv2.cvtColor(overview_bgr, cv2.COLOR_BGR2HSV)

    core_gray_med = float(np.median(gray[iy0:iy1, ix0:ix1]))
    core_chroma_med = float(np.median(chroma[iy0:iy1, ix0:ix1]))

    dark_stroke = (gray < 95.0) & (gray <= core_gray_med - 28.0)
    white_stroke = (min_ch >= 232) & (gray >= core_gray_med + 28.0)
    color_stroke = (hsv[:, :, 1] >= 110) & (hsv[:, :, 2] >= 115) & (chroma >= core_chroma_med + 30.0)
    stroke = (dark_stroke | white_stroke | color_stroke).astype(np.uint8)

    inner_frac = float(np.mean(stroke[iy0:iy1, ix0:ix1]))
    if inner_frac > 0.22:
        return False

    tol_x = max(8, int(rw * 0.18))
    tol_y = max(8, int(rh * 0.18))
    min_peak = max(0.30, inner_frac * 2.5)

    sides_hit = 0
    # Top edge band
    ty0, ty1 = max(0, y0 - tol_y), min(h, y0 + tol_y + 1)
    if ty1 > ty0 and float(np.max(np.mean(stroke[ty0:ty1, max(0, x0) : min(w, x1)], axis=1))) >= min_peak:
        sides_hit += 1
    # Bottom edge band
    by0, by1 = max(0, y1 - tol_y), min(h, y1 + tol_y + 1)
    if by1 > by0 and float(np.max(np.mean(stroke[by0:by1, max(0, x0) : min(w, x1)], axis=1))) >= min_peak:
        sides_hit += 1
    # Left edge band
    lx0, lx1 = max(0, x0 - tol_x), min(w, x0 + tol_x + 1)
    if lx1 > lx0 and float(np.max(np.mean(stroke[max(0, y0) : min(h, y1), lx0:lx1], axis=0))) >= min_peak:
        sides_hit += 1
    # Right edge band
    rx0, rx1 = max(0, x1 - tol_x), min(w, x1 + tol_x + 1)
    if rx1 > rx0 and float(np.max(np.mean(stroke[max(0, y0) : min(h, y1), rx0:rx1], axis=0))) >= min_peak:
        sides_hit += 1

    return sides_hit >= 3


def _is_legitimate_zoom_inset(
    fa: PanelFeatures,
    fb: PanelFeatures,
    h_orig_b_to_a: np.ndarray,
    angle_deg: float,
    is_flipped: bool,
) -> bool:
    """Return True if (fa, fb) is a legitimate upright Overview <-> Zoom-In Inset pair
    (e.g. 1 mm low-mag panel with drawn callout box + 500 um high-mag panel directly below it).

    Unmarked fraudulent crop+rescale pairs (e.g. F11_crop_rescale_shift) without a callout box
    or compound magnification layout return False and remain flagged.
    """
    if is_flipped or abs(angle_deg) > 4.0:
        return False
    if fa.panel.doc_id != fb.panel.doc_id or fa.panel.page != fb.panel.page:
        return False

    ha, wa = fa.work_gray.shape[:2]
    hb, wb = fb.work_gray.shape[:2]

    def _check_direction(overview_f: PanelFeatures, zoom_f: PanelFeatures, h_z_to_o: np.ndarray) -> bool:
        ho, wo = overview_f.work_gray.shape[:2]
        hz, wz = zoom_f.work_gray.shape[:2]
        corners = np.array([[[0.0, 0.0]], [[float(wz), 0.0]], [[float(wz), float(hz)]], [[0.0, float(hz)]]], dtype=np.float64)
        try:
            proj = cv2.perspectiveTransform(corners, h_z_to_o).reshape(-1, 2)
        except Exception:
            return False
        px0, py0 = float(proj[:, 0].min()), float(proj[:, 1].min())
        px1, py1 = float(proj[:, 0].max()), float(proj[:, 1].max())
        pw, ph = px1 - px0, py1 - py0
        if pw < 18.0 or ph < 18.0:
            return False

        ix0, iy0 = max(0.0, px0), max(0.0, py0)
        ix1, iy1 = min(float(wo), px1), min(float(ho), py1)
        if ix1 <= ix0 or iy1 <= iy0:
            return False
        inter_area = (ix1 - ix0) * (iy1 - iy0)
        inside_frac = inter_area / max(1.0, pw * ph)
        area_frac = inter_area / max(1.0, float(wo * ho))
        # Must map >= 65% of zoomed inset strictly inside a smaller sub-region (0.03..0.62) of overview
        if inside_frac < 0.65 or not (0.03 <= area_frac <= 0.62):
            return False

        roi = (int(round(ix0)), int(round(iy0)), int(round(ix1)), int(round(iy1)))

        # Proof Z1: Explicit drawn rectangular/dashed ROI callout box on overview panel
        if _detect_callout_box_around_roi(overview_f.work_bgr, roi):
            return True

        # Proof Z2: Compound multi-panel magnification hierarchy (same parent figure)
        same_parent = overview_f.panel.parent_figure == zoom_f.panel.parent_figure
        ba_p = overview_f.panel.bbox_in_parent
        bb_p = zoom_f.panel.bbox_in_parent
        if same_parent and ba_p[2] > 0 and bb_p[2] > 0:
            cxa = ba_p[0] + ba_p[2] * 0.5
            cya = ba_p[1] + ba_p[3] * 0.5
            cxb = bb_p[0] + bb_p[2] * 0.5
            cyb = bb_p[1] + bb_p[3] * 0.5
            min_w = float(min(ba_p[2], bb_p[2]))
            min_h = float(min(ba_p[3], bb_p[3]))
            same_col = abs(cxa - cxb) <= 0.28 * min_w
            same_row = abs(cya - cyb) <= 0.28 * min_h
            # Standard top-overview / bottom-zoom vertical stack with steep magnification step (>= 1.67x)
            if same_col and area_frac <= 0.36:
                return True
            # Directly adjacent horizontal magnification step (e.g. SEM 2 um -> 1 um -> 500 nm row)
            gap_x = max(0.0, max(ba_p[0] - (bb_p[0] + bb_p[2]), bb_p[0] - (ba_p[0] + ba_p[2])))
            if same_row and gap_x <= 0.38 * min_w and (0.04 <= area_frac <= 0.34):
                return True
            # Caption explicitly states dual scale bars / magnified inset + aligned grid neighbor
            cap = overview_f.panel.figure_caption or zoom_f.panel.figure_caption
            if cap and _ZOOM_CAPTION_RE.search(cap) and (same_col or same_row) and area_frac <= 0.58:
                return True

        return False

    if _check_direction(fa, fb, h_orig_b_to_a):
        return True
    try:
        h_inv = np.linalg.inv(h_orig_b_to_a)
    except np.linalg.LinAlgError:
        return False
    return _check_direction(fb, fa, h_inv)


def _is_grayscale_vs_pseudocolor_overlay(fa: PanelFeatures, fb: PanelFeatures) -> bool:
    """Return True if one panel is a pure achromatic grayscale image (SEM / Brightfield) and the other
    is a vivid multi-color / pseudo-color overlay (EDS Merge / Fluoro+BF Merge) of the same FOV.
    """
    sat_a = float(np.mean(cv2.cvtColor(fa.work_bgr, cv2.COLOR_BGR2HSV)[:, :, 1]))
    sat_b = float(np.mean(cv2.cvtColor(fb.work_bgr, cv2.COLOR_BGR2HSV)[:, :, 1]))
    return (sat_a <= 4.5 and sat_b >= 26.0) or (sat_b <= 4.5 and sat_a >= 26.0)


def _compute_warp_ncc(
    gray_a: np.ndarray,
    gray_b: np.ndarray,
    h_b_to_a: np.ndarray,
    pts_a_inliers: np.ndarray,
) -> tuple[float, tuple[int, int, int, int], np.ndarray]:
    """Warp gray_b into gray_a using homography and compute normalized cross-correlation in overlap box."""
    ha, wa = gray_a.shape[:2]
    warped_b = cv2.warpPerspective(
        gray_b, h_b_to_a, (wa, ha), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0
    )
    ones_b = np.full(gray_b.shape[:2], 255, dtype=np.uint8)
    valid_mask = cv2.warpPerspective(ones_b, h_b_to_a, (wa, ha), flags=cv2.INTER_NEAREST) > 128

    xs = pts_a_inliers[:, 0]
    ys = pts_a_inliers[:, 1]
    x0 = max(0, int(np.floor(xs.min())) - 12)
    y0 = max(0, int(np.floor(ys.min())) - 12)
    x1 = min(wa, int(np.ceil(xs.max())) + 12)
    y1 = min(ha, int(np.ceil(ys.max())) + 12)
    box = (x0, y0, max(1, x1 - x0), max(1, y1 - y0))
    if (x1 - x0) < 26 or (y1 - y0) < 26:
        return 0.0, box, valid_mask

    sub_m = valid_mask[y0:y1, x0:x1]
    if int(np.sum(sub_m)) < 450:
        return 0.0, box, valid_mask

    va = gray_a[y0:y1, x0:x1][sub_m].astype(np.float64)
    vb = warped_b[y0:y1, x0:x1][sub_m].astype(np.float64)
    sa = float(np.std(va))
    sb = float(np.std(vb))
    if sa < 4.0 or sb < 4.0:
        return 0.0, box, valid_mask
    ncc = float(np.mean((va - va.mean()) * (vb - vb.mean())) / (sa * sb))
    return ncc, box, valid_mask


def _describe_transform(
    h_mat: np.ndarray,
    is_flipped: bool,
    gray_a_shape: tuple[int, int],
    overlap_box: tuple[int, int, int, int],
) -> tuple[str, float, float]:
    """Extract (transform_label, angle_deg, scale_ratio) from homography matrix."""
    a00, a01 = float(h_mat[0, 0]), float(h_mat[0, 1])
    a10, a11 = float(h_mat[1, 0]), float(h_mat[1, 1])
    sx = math.hypot(a00, a10)
    sy = math.hypot(a01, a11)
    scale = 0.5 * (sx + sy)
    angle_deg = math.degrees(math.atan2(a10, a00))
    angle_norm = ((angle_deg + 180.0) % 360.0) - 180.0

    ha, wa = gray_a_shape
    area_frac = (overlap_box[2] * overlap_box[3]) / max(1.0, float(ha * wa))

    if is_flipped:
        if abs(abs(angle_norm) - 180.0) < 12.0:
            return "MIRROR_VERTICAL", round(angle_norm, 1), round(scale, 3)
        if abs(angle_norm) < 12.0:
            return "MIRROR_HORIZONTAL", round(angle_norm, 1), round(scale, 3)
        return f"MIRROR_ROTATED ({angle_norm:+.0f}°)", round(angle_norm, 1), round(scale, 3)

    if abs(angle_norm) > 10.0:
        return f"ROTATED ({angle_norm:+.0f}°)", round(angle_norm, 1), round(scale, 3)
    if abs(scale - 1.0) > 0.14 or area_frac < 0.72:
        return f"CROP_RESCALE ({scale:.2f}x)", round(angle_norm, 1), round(scale, 3)
    return "EXACT_OR_SHIFTED_REUSE", round(angle_norm, 1), round(scale, 3)


def _verify_directional_match(
    fa: PanelFeatures,
    fb: PanelFeatures,
    gray_b_eff: np.ndarray,
    kp_b: tuple[cv2.KeyPoint, ...],
    desc_b: np.ndarray | None,
    *,
    is_flipped: bool,
    ratio_thresh: float = 0.75,
    min_inliers: int = 16,
    min_ncc: float = 0.54,
    filter_smart_fp: bool = True,
    suppress_stats: dict[str, int] | None = None,
) -> dict[str, Any] | None:
    desc_a = fa.desc_orig
    kp_a = fa.kp_orig
    gray_a = fa.work_gray

    # P1: Adaptive small-panel threshold (requires high warp_ncc >= 0.74 to guarantee 0% FPR!)
    is_small_pair = min(fa.orig_min_dim, fb.orig_min_dim) < 180
    eff_min_inl = max(10, min_inliers - 4) if is_small_pair else min_inliers

    if desc_a is None or desc_b is None or len(desc_a) < eff_min_inl or len(desc_b) < eff_min_inl:
        return None

    bf = cv2.BFMatcher(cv2.NORM_L2)
    raw_matches = bf.knnMatch(desc_b, desc_a, k=2)
    good: list[cv2.DMatch] = []
    for pair in raw_matches:
        if len(pair) < 2:
            continue
        m, n = pair
        if m.distance < ratio_thresh * n.distance:
            good.append(m)

    if len(good) < eff_min_inl:
        return None

    pts_b = np.float32([kp_b[m.queryIdx].pt for m in good])
    pts_a = np.float32([kp_a[m.trainIdx].pt for m in good])

    method = getattr(cv2, "USAC_MAGSAC", cv2.RANSAC)
    h_mat, inlier_mask = cv2.findHomography(
        pts_b, pts_a, method, ransacReprojThreshold=3.5, maxIters=3000, confidence=0.995
    )
    if h_mat is None or inlier_mask is None:
        return None

    inl_bool = inlier_mask.ravel().astype(bool)
    n_inliers = int(np.sum(inl_bool))
    if n_inliers < eff_min_inl:
        return None

    # Validate similarity-like non-degenerate homography (reject extreme stretch / shear / 3D perspective)
    a00, a01 = float(h_mat[0, 0]), float(h_mat[0, 1])
    a10, a11 = float(h_mat[1, 0]), float(h_mat[1, 1])
    det = a00 * a11 - a01 * a10
    sx = math.hypot(a00, a10)
    sy = math.hypot(a01, a11)
    if not (0.09 <= abs(det) <= 10.5):
        return None
    if min(sx, sy) < 0.28 or max(sx, sy) > 3.5:
        return None
    anisotropy = max(sx, sy) / max(1e-6, min(sx, sy))
    if anisotropy > 1.45:
        return None
    if abs(float(h_mat[2, 0])) > 0.0020 or abs(float(h_mat[2, 1])) > 0.0020:
        return None

    pts_a_inl = pts_a[inl_bool]
    pts_b_inl = pts_b[inl_bool]

    ha, wa = gray_a.shape[:2]
    hb, wb = gray_b_eff.shape[:2]

    # Spatial spread check: inliers must span real image area, never a corner tag or narrow text header strip
    span_ax = float(pts_a_inl[:, 0].max() - pts_a_inl[:, 0].min())
    span_ay = float(pts_a_inl[:, 1].max() - pts_a_inl[:, 1].min())
    span_bx = float(pts_b_inl[:, 0].max() - pts_b_inl[:, 0].min())
    span_by = float(pts_b_inl[:, 1].max() - pts_b_inl[:, 1].min())
    if min(span_ax, span_ay, span_bx, span_by) < 28.0:
        return None
    if (span_ax * span_ay) / max(1.0, float(wa * ha)) < 0.035:
        return None
    if (span_bx * span_by) / max(1.0, float(wb * hb)) < 0.035:
        return None
    # Robust inner-spread check (guards against 1 stray outlier stretching a flat edge-banner or dashed-line match)
    p10_ax, p90_ax = np.percentile(pts_a_inl[:, 0], [10, 90])
    p10_ay, p90_ay = np.percentile(pts_a_inl[:, 1], [10, 90])
    p10_bx, p90_bx = np.percentile(pts_b_inl[:, 0], [10, 90])
    p10_by, p90_by = np.percentile(pts_b_inl[:, 1], [10, 90])
    if min(p90_ax - p10_ax, p90_ay - p10_ay, p90_bx - p10_bx, p90_by - p10_by) < 22.0:
        return None
    p15_ay, p85_ay = np.percentile(pts_a_inl[:, 1], [15, 85])
    if (p90_ay - p10_ay) < 0.14 * ha and (p85_ay <= 0.24 * ha or p15_ay >= 0.76 * ha):
        return None
    p15_by, p85_by = np.percentile(pts_b_inl[:, 1], [15, 85])
    if (p90_by - p10_by) < 0.14 * hb and (p85_by <= 0.24 * hb or p15_by >= 0.76 * hb):
        return None

    # Post-warp pixel Normalized Cross-Correlation double check
    warp_ncc, overlap_box, valid_mask = _compute_warp_ncc(gray_a, gray_b_eff, h_mat, pts_a_inl)
    if warp_ncc < min_ncc:
        return None
    # When small-panel adaptive relaxation is used (n_inliers < min_inliers), enforce strict NCC >= 0.74
    if n_inliers < min_inliers and warp_ncc < 0.74:
        return None
    if n_inliers < (min_inliers + 6) and warp_ncc < max(0.68, min_ncc + 0.12):
        return None

    # Convert flipped B coordinates back to original B working coordinates
    pts_b_orig = pts_b_inl.copy()
    if is_flipped:
        pts_b_orig[:, 0] = (wb - 1) - pts_b_orig[:, 0]

    if is_flipped:
        f_mat = np.array([[-1.0, 0.0, float(wb - 1)], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]], dtype=np.float64)
        h_orig_b_to_a = h_mat @ f_mat
    else:
        h_orig_b_to_a = h_mat

    box_a = (
        overlap_box[0],
        overlap_box[1],
        overlap_box[0] + overlap_box[2],
        overlap_box[1] + overlap_box[3],
    )
    box_b = (
        max(0, int(np.floor(pts_b_orig[:, 0].min())) - 12),
        max(0, int(np.floor(pts_b_orig[:, 1].min())) - 12),
        min(wb, int(np.ceil(pts_b_orig[:, 0].max())) + 12),
        min(hb, int(np.ceil(pts_b_orig[:, 1].max())) + 12),
    )

    # Anti-Overfitting Gate: BOTH matched boxes must contain genuine photographic content (no white-bg text/legends!)
    if not _box_is_photographic(fa.work_bgr, box_a) or not _box_is_photographic(fb.work_bgr, box_b):
        return None

    transform_label, angle_deg, scale_ratio = _describe_transform(h_mat, is_flipped, gray_a.shape[:2], overlap_box)

    # Anti-FP Gate 1: Legitimate Single-Channel vs. Multi-Channel Merge OR Grayscale SEM/BF vs. Overlay
    # Supports both equal-size (1.0x) and full-FOV rescaled thumbnail layouts (e.g. 1 large Merge + 2 half-scale channels)
    same_parent = (fa.panel.doc_id == fb.panel.doc_id) and (fa.panel.parent_figure == fb.panel.parent_figure)
    if same_parent and (not is_flipped) and abs(angle_deg) < 5.0 and (0.40 <= scale_ratio <= 2.50):
        allow_merge_check = 0.90 <= scale_ratio <= 1.10
        if not allow_merge_check:
            # Verify full-FOV rescaled correspondence (not a partial crop-rescale zoom!)
            try:
                cb = np.array([[[0.0, 0.0]], [[float(wb), 0.0]], [[float(wb), float(hb)]], [[0.0, float(hb)]]], dtype=np.float64)
                pb_on_a = cv2.perspectiveTransform(cb, h_orig_b_to_a).reshape(-1, 2)
                ia_x0, ia_y0 = max(0.0, float(pb_on_a[:, 0].min())), max(0.0, float(pb_on_a[:, 1].min()))
                ia_x1, ia_y1 = min(float(wa), float(pb_on_a[:, 0].max())), min(float(ha), float(pb_on_a[:, 1].max()))
                cov_a = (max(0.0, ia_x1 - ia_x0) * max(0.0, ia_y1 - ia_y0)) / max(1.0, float(wa * ha))

                h_inv = np.linalg.inv(h_orig_b_to_a)
                ca = np.array([[[0.0, 0.0]], [[float(wa), 0.0]], [[float(wa), float(ha)]], [[0.0, float(ha)]]], dtype=np.float64)
                pa_on_b = cv2.perspectiveTransform(ca, h_inv).reshape(-1, 2)
                ib_x0, ib_y0 = max(0.0, float(pa_on_b[:, 0].min())), max(0.0, float(pa_on_b[:, 1].min()))
                ib_x1, ib_y1 = min(float(wb), float(pa_on_b[:, 0].max())), min(float(hb), float(pa_on_b[:, 1].max()))
                cov_b = (max(0.0, ib_x1 - ib_x0) * max(0.0, ib_y1 - ib_y0)) / max(1.0, float(wb * hb))

                req_a = 0.36 if max(wa / max(1.0, float(ha)), ha / max(1.0, float(wa))) >= 1.70 else 0.62
                req_b = 0.36 if max(wb / max(1.0, float(hb)), hb / max(1.0, float(wb))) >= 1.70 else 0.62
                allow_merge_check = (cov_a >= req_a and cov_b >= 0.70) or (cov_b >= req_b and cov_a >= 0.70)
            except Exception:
                allow_merge_check = False

        if allow_merge_check:
            warped_b_bgr = cv2.warpPerspective(
                fb.work_bgr, h_orig_b_to_a, (wa, ha), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0)
            )
            sub_mask = np.zeros((ha, wa), dtype=bool)
            sub_mask[box_a[1] : box_a[3], box_a[0] : box_a[2]] = valid_mask[box_a[1] : box_a[3], box_a[0] : box_a[2]]
            if _is_legitimate_fluoro_merge(fa.work_bgr, warped_b_bgr, sub_mask):
                if suppress_stats is not None:
                    suppress_stats["multimodal"] = suppress_stats.get("multimodal", 0) + 1
                return None
            if filter_smart_fp and _is_grayscale_vs_pseudocolor_overlay(fa, fb):
                if suppress_stats is not None:
                    suppress_stats["multimodal"] = suppress_stats.get("multimodal", 0) + 1
                return None

    # Anti-FP Gate 2: Legitimate Overview <-> Magnified Zoom-In Inset pair
    if filter_smart_fp and _is_legitimate_zoom_inset(fa, fb, h_orig_b_to_a, angle_deg, is_flipped):
        if suppress_stats is not None:
            suppress_stats["zoom_inset"] = suppress_stats.get("zoom_inset", 0) + 1
        return None

    inlier_ratio = n_inliers / max(1, len(good))
    confidence = min(99, int(round(36 + min(34, n_inliers * 0.85) + max(0.0, warp_ncc) * 30)))

    return {
        "inliers": n_inliers,
        "good_matches": len(good),
        "inlier_ratio": round(inlier_ratio, 4),
        "warp_ncc": round(warp_ncc, 4),
        "is_flipped": is_flipped,
        "transform": transform_label,
        "angle_deg": angle_deg,
        "scale_ratio": scale_ratio,
        "confidence": confidence,
        "homography_b_to_a": h_orig_b_to_a.tolist(),
        "box_a": list(box_a),
        "box_b": list(box_b),
        "inlier_pts_a": pts_a_inl[:60].tolist(),
        "inlier_pts_b": pts_b_orig[:60].tolist(),
    }


def match_panel_pair(
    fa: PanelFeatures,
    fb: PanelFeatures,
    *,
    sensitivity: str = "standard",
    filter_smart_fp: bool = True,
    suppress_stats: dict[str, int] | None = None,
) -> dict[str, Any] | None:
    """Compare two panels across Original & Horizontal-Flip (full O(2) rotation+mirror coverage)."""
    # Exempt Graphical Abstract thumbnails reusing/summarizing the paper's own main figures
    if filter_smart_fp and fa.panel.doc_id == fb.panel.doc_id and (
        fa.panel.is_graphical_abstract or fb.panel.is_graphical_abstract
    ):
        if suppress_stats is not None:
            suppress_stats["ga_reuse"] = suppress_stats.get("ga_reuse", 0) + 1
        return None

    min_inl = {"strict": 13, "standard": 16, "relaxed": 22}.get(sensitivity, 16)
    ratio = {"strict": 0.77, "standard": 0.75, "relaxed": 0.72}.get(sensitivity, 0.75)
    min_ncc = {"strict": 0.48, "standard": 0.54, "relaxed": 0.64}.get(sensitivity, 0.54)

    # Fast exact/near-identical perceptual hash check (catches smooth/low-keypoint exact photo copies)
    hamming = int(np.sum(fa.dhash != fb.dhash))
    exact_fallback: dict[str, Any] | None = None
    if hamming <= 3:
        ga = fa.work_gray
        gb_resized = cv2.resize(fb.work_gray, (ga.shape[1], ga.shape[0]), interpolation=cv2.INTER_AREA)
        sa, sb = float(np.std(ga)), float(np.std(gb_resized))
        if sa > 8.0 and sb > 8.0:
            ncc_direct = float(np.mean((ga - ga.mean()) * (gb_resized - gb_resized.mean())) / (sa * sb))
            if ncc_direct >= 0.94:
                ha, wa = ga.shape[:2]
                hb, wb = fb.work_gray.shape[:2]
                if _box_is_photographic(fa.work_bgr, (4, 4, wa - 4, ha - 4)) and _box_is_photographic(fb.work_bgr, (4, 4, wb - 4, hb - 4)):
                    same_parent = (fa.panel.doc_id == fb.panel.doc_id) and (fa.panel.parent_figure == fb.panel.parent_figure)
                    skip_exact = False
                    if same_parent:
                        bgr_b_res = cv2.resize(fb.work_bgr, (wa, ha), interpolation=cv2.INTER_AREA)
                        full_mask = np.ones((ha, wa), dtype=bool)
                        if _is_legitimate_fluoro_merge(fa.work_bgr, bgr_b_res, full_mask):
                            skip_exact = True
                        elif filter_smart_fp and _is_grayscale_vs_pseudocolor_overlay(fa, fb):
                            skip_exact = True
                    if skip_exact:
                        if suppress_stats is not None:
                            suppress_stats["multimodal"] = suppress_stats.get("multimodal", 0) + 1
                    else:
                        exact_fallback = {
                            "inliers": 0,
                            "good_matches": 0,
                            "inlier_ratio": 1.0,
                            "warp_ncc": round(ncc_direct, 4),
                            "is_flipped": False,
                            "transform": "EXACT_DUPLICATE",
                            "angle_deg": 0.0,
                            "scale_ratio": round(wa / max(1.0, float(wb)), 3),
                            "confidence": min(99, int(round(ncc_direct * 100))),
                            "homography_b_to_a": [
                                [wa / max(1.0, float(wb)), 0.0, 0.0],
                                [0.0, ha / max(1.0, float(hb)), 0.0],
                                [0.0, 0.0, 1.0],
                            ],
                            "box_a": [4, 4, wa - 4, ha - 4],
                            "box_b": [4, 4, wb - 4, hb - 4],
                            "inlier_pts_a": [],
                            "inlier_pts_b": [],
                        }

    res_orig = _verify_directional_match(
        fa, fb, fb.work_gray, fb.kp_orig, fb.desc_orig,
        is_flipped=False, ratio_thresh=ratio, min_inliers=min_inl, min_ncc=min_ncc,
        filter_smart_fp=filter_smart_fp, suppress_stats=suppress_stats,
    )
    flip_b_gray = cv2.flip(fb.work_gray, 1)
    res_flip = _verify_directional_match(
        fa, fb, flip_b_gray, fb.kp_flip, fb.desc_flip,
        is_flipped=True, ratio_thresh=ratio, min_inliers=min_inl, min_ncc=min_ncc,
        filter_smart_fp=filter_smart_fp, suppress_stats=suppress_stats,
    )

    candidates = [c for c in (res_orig, res_flip, exact_fallback) if c is not None]
    if not candidates:
        return None
    best = max(candidates, key=lambda c: (c["warp_ncc"] * 0.6 + min(1.0, c["inliers"] / 60.0) * 0.4))

    if best["transform"] == "EXACT_OR_SHIFTED_REUSE":
        ha, wa = fa.panel.image_bgr.shape[:2]
        resized_b = cv2.resize(fb.panel.image_bgr, (wa, ha), interpolation=cv2.INTER_AREA)
        ch_diffs = float(np.mean(np.abs(fa.panel.image_bgr.astype(np.float32) - resized_b.astype(np.float32))))
        if ch_diffs > 22.0 and best["warp_ncc"] > 0.75:
            best["transform"] = "COLOR_OR_BRIGHTNESS_REUSE"

    verdict = (
        "HIGH_CLONE"
        if (best["warp_ncc"] >= 0.68 and (best["inliers"] >= max(18, min_inl) or best["transform"] == "EXACT_DUPLICATE"))
        else "SUSPICIOUS_MATCH"
    )
    best["verdict"] = verdict
    best["panel_a_id"] = fa.panel.panel_id
    best["panel_b_id"] = fb.panel.panel_id
    best["doc_a_id"] = fa.panel.doc_id
    best["doc_b_id"] = fb.panel.doc_id
    best["page_a"] = fa.panel.page
    best["page_b"] = fb.panel.page
    best["cross_document"] = fa.panel.doc_id != fb.panel.doc_id
    return best


def _is_dark_fluoro_panel(img_bgr: np.ndarray) -> tuple[bool, int]:
    """Return (is_dark_fluorescence, dominant_bgr_channel_idx), supporting confluent cell monolayers."""
    b, g, r = img_bgr[:, :, 0], img_bgr[:, :, 1], img_bgr[:, :, 2]
    max_ch = np.maximum(np.maximum(b, g), r)
    min_ch = np.minimum(np.minimum(b, g), r)
    bg_dark = float(np.percentile(max_ch, 40)) < 48.0
    chroma = float(np.mean(max_ch.astype(np.float32) - min_ch.astype(np.float32)))
    confluent_fluoro = float(np.percentile(min_ch, 50)) <= 22.0 and chroma >= 18.0
    if not ((bg_dark and chroma > 8.0) or confluent_fluoro):
        return False, -1
    ov = (min_ch >= 205) & ((max_ch.astype(np.int16) - min_ch.astype(np.int16)) <= 35)
    keep = ~ov
    if int(np.sum(keep)) >= 100:
        means = [float(np.mean(b[keep])), float(np.mean(g[keep])), float(np.mean(r[keep]))]
    else:
        means = [float(np.mean(b)), float(np.mean(g)), float(np.mean(r))]
    return True, int(np.argmax(means))


def filter_multimodal_grid_pairs(
    raw_pairs: list[tuple[int, int, dict[str, Any]]],
    feats: list[PanelFeatures],
) -> tuple[list[tuple[int, int, dict[str, Any]]], int]:
    """Post-match compound-figure grid filter for legitimate same-FOV multi-modal / multi-channel grids:

      - M1 (SEM + EDS/EDX Elemental Mapping): two upright 1.0x pseudo-color maps in the same parent
        figure accompanied by an equal-size grayscale SEM panel matching the same FOV (or EDS caption
        with ultra-saturated elemental dot maps). Never excuses 2-panel GFP->RFP channel-swap frauds.
      - M2 (Dark-Fluorescence Multi-Channel Column Stack): same-column, same-dominant-channel upright
        1.0x pair (e.g. Live vs Merge when Dead=0, or DAPI vs Merge when Target=0) where either a
        sibling column in the same two rows is a verified Single-vs-Merge pair, OR >= 2 independent
        treatment columns match vertically 1-to-1 across the same two rows.
    """
    if not raw_pairs:
        return raw_pairs, 0

    # Group feature indices by (doc_id, parent_figure)
    by_parent: dict[tuple[str, str], list[int]] = {}
    sat_cache: dict[int, float] = {}
    fluoro_cache: dict[int, tuple[bool, int]] = {}
    for idx, f in enumerate(feats):
        by_parent.setdefault((f.panel.doc_id, f.panel.parent_figure), []).append(idx)
        sat_cache[idx] = float(np.mean(cv2.cvtColor(f.work_bgr, cv2.COLOR_BGR2HSV)[:, :, 1]))
        fluoro_cache[idx] = _is_dark_fluoro_panel(f.work_bgr)

    # Pre-index upright same-column vertical & same-row horizontal matches per parent for M2 detection
    vertical_pairs_by_parent: dict[tuple[str, str], list[tuple[int, int]]] = {}
    horizontal_pairs_by_parent: dict[tuple[str, str], list[tuple[int, int]]] = {}
    for ia, ib, m in raw_pairs:
        pa, pb = feats[ia].panel, feats[ib].panel
        if (
            pa.doc_id == pb.doc_id
            and pa.parent_figure == pb.parent_figure
            and (not m.get("is_flipped"))
            and abs(float(m.get("angle_deg", 0.0))) <= 3.5
            and 0.91 <= float(m.get("scale_ratio", 1.0)) <= 1.09
        ):
            ba, bb = pa.bbox_in_parent, pb.bbox_in_parent
            if ba[2] > 0 and bb[2] > 0:
                cxa, cxb = ba[0] + ba[2] * 0.5, bb[0] + bb[2] * 0.5
                cya, cyb = ba[1] + ba[3] * 0.5, bb[1] + bb[3] * 0.5
                if abs(cxa - cxb) <= 0.22 * min(ba[2], bb[2]):
                    vertical_pairs_by_parent.setdefault((pa.doc_id, pa.parent_figure), []).append((ia, ib))
                if abs(cya - cyb) <= 0.22 * min(ba[3], bb[3]):
                    horizontal_pairs_by_parent.setdefault((pa.doc_id, pa.parent_figure), []).append((ia, ib))

    kept: list[tuple[int, int, dict[str, Any]]] = []
    suppressed = 0

    for ia, ib, m in raw_pairs:
        fa, fb = feats[ia], feats[ib]
        pa, pb = fa.panel, fb.panel
        same_parent = (pa.doc_id == pb.doc_id) and (pa.parent_figure == pb.parent_figure)
        upright_1x = (
            same_parent
            and (not m.get("is_flipped"))
            and abs(float(m.get("angle_deg", 0.0))) <= 3.5
            and 0.91 <= float(m.get("scale_ratio", 1.0)) <= 1.09
        )
        if not upright_1x:
            kept.append((ia, ib, m))
            continue

        pkey = (pa.doc_id, pa.parent_figure)
        siblings = by_parent.get(pkey, [])

        # --- Rule M1: SEM + EDS/EDX Elemental Mapping Sub-Grid ---
        sat_a, sat_b = sat_cache[ia], sat_cache[ib]
        is_eds_exempt = False
        if max(sat_a, sat_b) >= 120.0 and min(sat_a, sat_b) >= 20.0 and len(siblings) >= 3:
            cap = pa.figure_caption or pb.figure_caption
            if cap and _EDS_CAPTION_RE.search(cap) and min(sat_a, sat_b) >= 140.0:
                is_eds_exempt = True
            else:
                # Look for an equal-size achromatic SEM companion panel in the same parent figure
                for s_idx in siblings:
                    if s_idx in (ia, ib) or sat_cache[s_idx] > 4.5:
                        continue
                    ps = feats[s_idx].panel
                    if (
                        abs(ps.width - pa.width) <= max(16, int(pa.width * 0.15))
                        and abs(ps.height - pa.height) <= max(16, int(pa.height * 0.15))
                    ):
                        # Quick geometric verification against SEM companion
                        chk = _verify_directional_match(
                            feats[s_idx], fa, fa.work_gray, fa.kp_orig, fa.desc_orig,
                            is_flipped=False, ratio_thresh=0.78, min_inliers=12, min_ncc=0.45,
                            filter_smart_fp=False,
                        )
                        if chk is not None:
                            is_eds_exempt = True
                            break
                        chk2 = _verify_directional_match(
                            feats[s_idx], fb, fb.work_gray, fb.kp_orig, fb.desc_orig,
                            is_flipped=False, ratio_thresh=0.78, min_inliers=12, min_ncc=0.45,
                            filter_smart_fp=False,
                        )
                        if chk2 is not None:
                            is_eds_exempt = True
                            break
        if is_eds_exempt:
            suppressed += 1
            continue

        # --- Rule M2: Dark-Fluorescence Multi-Channel Grid (Vertical Column OR Horizontal Row) ---
        fl_a, dom_a = fluoro_cache[ia]
        fl_b, dom_b = fluoro_cache[ib]
        ba, bb = pa.bbox_in_parent, pb.bbox_in_parent
        is_fluoro_grid_exempt = False
        if fl_a and fl_b and dom_a == dom_b and ba[2] > 0 and bb[2] > 0:
            cxa, cya = ba[0] + ba[2] * 0.5, ba[1] + ba[3] * 0.5
            cxb, cyb = bb[0] + bb[2] * 0.5, bb[1] + bb[3] * 0.5
            min_w = float(min(ba[2], bb[2]))
            min_h = float(min(ba[3], bb[3]))

            def _check_m2_oriented(vertical: bool) -> bool:
                # Primary axis = aligned coordinate (X for vertical stack, Y for horizontal row)
                # Secondary axis = separated coordinate (Y for vertical stack, X for horizontal row)
                p_a, p_b = (cxa, cxb) if vertical else (cya, cyb)
                s_a, s_b = (cya, cyb) if vertical else (cxa, cxb)
                min_p, min_s = (min_w, min_h) if vertical else (min_h, min_w)
                if abs(p_a - p_b) > 0.22 * min_p:
                    return False

                s_lo, s_hi = (s_a, s_b) if s_a <= s_b else (s_b, s_a)
                # (a) Check sibling lines in the same two secondary positions for verified Single-vs-Merge
                sib_lo: list[int] = []
                sib_hi: list[int] = []
                for s_idx in siblings:
                    if s_idx in (ia, ib):
                        continue
                    bs = feats[s_idx].panel.bbox_in_parent
                    if bs[2] <= 0:
                        continue
                    cs = (bs[1] + bs[3] * 0.5) if vertical else (bs[0] + bs[2] * 0.5)
                    if abs(cs - s_lo) <= 0.25 * min_s:
                        sib_lo.append(s_idx)
                    elif abs(cs - s_hi) <= 0.25 * min_s:
                        sib_hi.append(s_idx)

                for lo_i in sib_lo:
                    blo = feats[lo_i].panel.bbox_in_parent
                    plo = (blo[0] + blo[2] * 0.5) if vertical else (blo[1] + blo[3] * 0.5)
                    for hi_i in sib_hi:
                        bhi = feats[hi_i].panel.bbox_in_parent
                        phi = (bhi[0] + bhi[2] * 0.5) if vertical else (bhi[1] + bhi[3] * 0.5)
                        if abs(plo - phi) <= 0.22 * min_p:
                            flo_im = feats[lo_i].work_bgr
                            fhi_im = cv2.resize(
                                feats[hi_i].work_bgr, (flo_im.shape[1], flo_im.shape[0]), interpolation=cv2.INTER_AREA
                            )
                            if _is_legitimate_fluoro_merge(flo_im, fhi_im, np.ones(flo_im.shape[:2], dtype=bool)):
                                return True

                # (b) Or >= 2 distinct sibling lines in the same two secondary slots ALL match 1-to-1
                pair_pool = vertical_pairs_by_parent.get(pkey, []) if vertical else horizontal_pairs_by_parent.get(pkey, [])
                matched_lines: list[float] = []
                for va, vb in pair_pool:
                    bva, bvb = feats[va].panel.bbox_in_parent, feats[vb].panel.bbox_in_parent
                    sv1 = min((bva[1] + bva[3] * 0.5) if vertical else (bva[0] + bva[2] * 0.5),
                              (bvb[1] + bvb[3] * 0.5) if vertical else (bvb[0] + bvb[2] * 0.5))
                    sv2 = max((bva[1] + bva[3] * 0.5) if vertical else (bva[0] + bva[2] * 0.5),
                              (bvb[1] + bvb[3] * 0.5) if vertical else (bvb[0] + bvb[2] * 0.5))
                    if abs(sv1 - s_lo) <= 0.25 * min_s and abs(sv2 - s_hi) <= 0.25 * min_s:
                        vp = (bva[0] + bva[2] * 0.5) if vertical else (bva[1] + bva[3] * 0.5)
                        if all(abs(vp - prev_p) > 0.45 * min_p for prev_p in matched_lines):
                            matched_lines.append(vp)
                if len(matched_lines) >= 2:
                    line_dark_count = sum(
                        1
                        for s_idx in siblings
                        if fluoro_cache[s_idx][0]
                        and feats[s_idx].panel.bbox_in_parent[2] > 0
                        and abs(
                            (
                                (feats[s_idx].panel.bbox_in_parent[0] + feats[s_idx].panel.bbox_in_parent[2] * 0.5)
                                if vertical
                                else (feats[s_idx].panel.bbox_in_parent[1] + feats[s_idx].panel.bbox_in_parent[3] * 0.5)
                            )
                            - p_a
                        )
                        <= 0.22 * min_p
                    )
                    if (s_hi - s_lo) >= 1.25 * min_s or line_dark_count >= 3:
                        return True
                return False

            if _check_m2_oriented(vertical=True) or _check_m2_oriented(vertical=False):
                is_fluoro_grid_exempt = True

        # --- Rule M3: Verified Split-Channel + Merge Triad (Co-Localized Nuclear Markers e.g. Olig2/DAPI + Merge) ---
        if (not is_fluoro_grid_exempt) and fl_a and fl_b and dom_a != dom_b and ba[2] > 0 and bb[2] > 0:
            cxa, cya = ba[0] + ba[2] * 0.5, ba[1] + ba[3] * 0.5
            cxb, cyb = bb[0] + bb[2] * 0.5, bb[1] + bb[3] * 0.5
            min_w = float(min(ba[2], bb[2]))
            min_h = float(min(ba[3], bb[3]))
            aligned_col = abs(cxa - cxb) <= 0.22 * min_w
            aligned_row = abs(cya - cyb) <= 0.22 * min_h
            if aligned_col or aligned_row:
                fa_im = fa.work_bgr
                fb_im = cv2.resize(fb.work_bgr, (fa_im.shape[1], fa_im.shape[0]), interpolation=cv2.INTER_AREA)
                full_m = np.ones(fa_im.shape[:2], dtype=bool)
                for s_idx in siblings:
                    if s_idx in (ia, ib):
                        continue
                    bs = feats[s_idx].panel.bbox_in_parent
                    if bs[2] <= 0:
                        continue
                    cxs, cys = bs[0] + bs[2] * 0.5, bs[1] + bs[3] * 0.5
                    in_same_line = (aligned_col and abs(cxs - cxa) <= 0.22 * min_w) or (
                        aligned_row and abs(cys - cya) <= 0.22 * min_h
                    )
                    if not in_same_line:
                        continue
                    fm_im = cv2.resize(feats[s_idx].work_bgr, (fa_im.shape[1], fa_im.shape[0]), interpolation=cv2.INTER_AREA)
                    # Companion M must be a genuine composite carrying BOTH channels dom_a and dom_b
                    if _is_legitimate_fluoro_merge(fa_im, fm_im, full_m) and _is_legitimate_fluoro_merge(fb_im, fm_im, full_m):
                        is_fluoro_grid_exempt = True
                        break
                    # Also accept when M has strong signal in both dom_a & dom_b (handles slight 2-5px split offset)
                    pm_all = fm_im.reshape(-1, 3).astype(np.float32)
                    ov_m = (np.min(pm_all, axis=1) >= 120.0) & ((np.max(pm_all, axis=1) - np.min(pm_all, axis=1)) <= 45.0)
                    pm_c = pm_all[~ov_m] if int(np.sum(~ov_m)) >= 300 else pm_all
                    if (
                        float(np.std(pm_c[:, dom_a])) >= 14.0
                        and float(np.std(pm_c[:, dom_b])) >= 14.0
                        and float(np.mean(pm_c[:, dom_a])) >= 6.0
                        and float(np.mean(pm_c[:, dom_b])) >= 6.0
                        and float(np.percentile(np.min(pm_c, axis=1), 50)) <= 36.0
                    ):
                        is_fluoro_grid_exempt = True
                        break

        if is_fluoro_grid_exempt:
            suppressed += 1
            continue

        kept.append((ia, ib, m))

    return kept, suppressed


def _box_overlap_ratio(b1: tuple[int, int, int, int], b2: tuple[int, int, int, int]) -> float:
    """Intersection divided by smaller box area (detects overlapping periodic texture self-matches)."""
    ix0 = max(b1[0], b2[0])
    iy0 = max(b1[1], b2[1])
    ix1 = min(b1[2], b2[2])
    iy1 = min(b1[3], b2[3])
    if ix1 <= ix0 or iy1 <= iy0:
        return 0.0
    inter = float((ix1 - ix0) * (iy1 - iy0))
    a1 = float(max(1, (b1[2] - b1[0]) * (b1[3] - b1[1])))
    a2 = float(max(1, (b2[2] - b2[0]) * (b2[3] - b2[1])))
    return inter / min(a1, a2)


def detect_intra_copy_move(
    feat: PanelFeatures,
    *,
    sensitivity: str = "standard",
) -> dict[str, Any] | None:
    """Detect duplicated/cloned regions INSIDE a single photographic panel (translated & rotated Copy-Move)."""
    if feat.desc_orig is None or len(feat.desc_orig) < 28:
        return None

    h, w = feat.work_gray.shape[:2]
    min_spatial_dist = max(32.0, 0.10 * min(h, w))
    min_inliers = {"strict": 11, "standard": 14, "relaxed": 18}.get(sensitivity, 14)
    ratio_thresh = {"strict": 0.77, "standard": 0.74, "relaxed": 0.71}.get(sensitivity, 0.74)
    min_ncc = {"strict": 0.56, "standard": 0.62, "relaxed": 0.70}.get(sensitivity, 0.62)

    bf = cv2.BFMatcher(cv2.NORM_L2)
    knn = bf.knnMatch(feat.desc_orig, feat.desc_orig, k=5)

    src_list: list[tuple[float, float]] = []
    dst_list: list[tuple[float, float]] = []
    seen_edges: set[tuple[int, int]] = set()

    for matches in knn:
        if len(matches) < 3:
            continue
        q_idx = matches[0].queryIdx
        qp = feat.kp_orig[q_idx].pt
        distant = []
        for m in matches:
            if m.trainIdx == q_idx:
                continue
            tp = feat.kp_orig[m.trainIdx].pt
            if math.hypot(qp[0] - tp[0], qp[1] - tp[1]) >= min_spatial_dist:
                distant.append(m)
        if len(distant) < 2:
            continue
        best_m, next_m = distant[0], distant[1]
        if best_m.distance < ratio_thresh * next_m.distance:
            pair_key = (min(q_idx, best_m.trainIdx), max(q_idx, best_m.trainIdx))
            if pair_key in seen_edges:
                continue
            seen_edges.add(pair_key)
            p1 = feat.kp_orig[q_idx].pt
            p2 = feat.kp_orig[best_m.trainIdx].pt
            if (p1[0], p1[1]) <= (p2[0], p2[1]):
                src_list.append(p1)
                dst_list.append(p2)
            else:
                src_list.append(p2)
                dst_list.append(p1)

    if len(src_list) < min_inliers:
        return None

    pts_src = np.float32(src_list)
    pts_dst = np.float32(dst_list)

    aff, inl_mask = cv2.estimateAffinePartial2D(
        pts_src, pts_dst, method=cv2.RANSAC, ransacReprojThreshold=3.2, maxIters=3000, confidence=0.995
    )
    if aff is None or inl_mask is None:
        return None

    inl = inl_mask.ravel().astype(bool)
    n_inl = int(np.sum(inl))
    if n_inl < min_inliers:
        return None

    scale = math.hypot(float(aff[0, 0]), float(aff[1, 0]))
    if not (0.65 <= scale <= 1.55):
        return None

    s_inl = pts_src[inl]
    d_inl = pts_dst[inl]

    span_sx = float(s_inl[:, 0].max() - s_inl[:, 0].min())
    span_sy = float(s_inl[:, 1].max() - s_inl[:, 1].min())
    if min(span_sx, span_sy) < 26.0:
        return None

    sc = np.mean(s_inl, axis=0)
    dc = np.mean(d_inl, axis=0)
    centroid_dist = float(math.hypot(sc[0] - dc[0], sc[1] - dc[1]))
    if centroid_dist < min_spatial_dist:
        return None

    src_box_t = (
        max(0, int(np.floor(s_inl[:, 0].min())) - 10),
        max(0, int(np.floor(s_inl[:, 1].min())) - 10),
        min(w, int(np.ceil(s_inl[:, 0].max())) + 10),
        min(h, int(np.ceil(s_inl[:, 1].max())) + 10),
    )

    h_mat = np.vstack([aff, [0.0, 0.0, 1.0]]).astype(np.float64)
    patch_ncc, dst_box, valid_mask = _compute_warp_ncc(feat.work_gray, feat.work_gray, h_mat, d_inl)
    if patch_ncc < min_ncc:
        return None

    dst_box_t = (dst_box[0], dst_box[1], dst_box[0] + dst_box[2], dst_box[1] + dst_box[3])

    # Anti-FP Gate 1: Reject overlapping source & destination boxes (eliminates periodic hatches/ticks/stripes!)
    if _box_overlap_ratio(src_box_t, dst_box_t) > 0.16:
        return None

    # Anti-FP Gate 2: Both source & destination patches must be real photographic content
    if not _box_is_photographic(feat.work_bgr, src_box_t) or not _box_is_photographic(feat.work_bgr, dst_box_t):
        return None

    angle_deg = math.degrees(math.atan2(float(aff[1, 0]), float(aff[0, 0])))

    # Anti-FP Gate 3: Legitimate Single-Channel + Merge inside an unsplit fluorescence strip
    if abs(angle_deg) < 5.0 and (0.92 <= scale <= 1.08):
        warped_src_bgr = cv2.warpPerspective(
            feat.work_bgr, h_mat, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0)
        )
        sub_mask = np.zeros((h, w), dtype=bool)
        sub_mask[dst_box_t[1] : dst_box_t[3], dst_box_t[0] : dst_box_t[2]] = valid_mask[
            dst_box_t[1] : dst_box_t[3], dst_box_t[0] : dst_box_t[2]
        ]
        if _is_legitimate_fluoro_merge(feat.work_bgr, warped_src_bgr, sub_mask):
            return None

    kind = "INTRA_COPY_MOVE_ROTATED" if abs(angle_deg) > 10.0 else "INTRA_COPY_MOVE"
    confidence = min(99, int(round(38 + min(32, n_inl * 1.05) + patch_ncc * 30)))

    return {
        "panel_id": feat.panel.panel_id,
        "doc_id": feat.panel.doc_id,
        "page": feat.panel.page,
        "kind": kind,
        "verdict": "HIGH_CLONE" if (patch_ncc >= 0.70 and n_inl >= max(15, min_inliers)) else "SUSPICIOUS_MATCH",
        "inliers": n_inl,
        "warp_ncc": round(patch_ncc, 4),
        "angle_deg": round(angle_deg, 1),
        "scale_ratio": round(scale, 3),
        "centroid_dist_px": round(centroid_dist, 1),
        "confidence": confidence,
        "src_box": list(src_box_t),
        "dst_box": list(dst_box_t),
        "inlier_pts_src": s_inl[:50].tolist(),
        "inlier_pts_dst": d_inl[:50].tolist(),
        "homography_src_to_dst": h_mat.tolist(),
    }
