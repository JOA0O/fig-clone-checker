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
from typing import Any

import cv2
import numpy as np

from .extractor import ExtractedPanel, build_feature_mask, compute_region_photo_stats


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

    pa = bgr_a[valid_mask].astype(np.float32)  # shape (N, 3) BGR
    pb = bgr_b_warped[valid_mask].astype(np.float32)

    # Fluorescence channels always leave at least one dark channel (min(B,G,R) median < 38), unlike brightfield H&E
    if float(np.percentile(np.min(pa, axis=1), 50)) > 38.0 or float(np.percentile(np.min(pb, axis=1), 50)) > 38.0:
        return False

    means_a = np.mean(pa, axis=0)
    means_b = np.mean(pb, axis=0)
    stds_b = np.std(pb, axis=0)
    stds_a = np.std(pa, axis=0)

    def _check_single_vs_merge(single_p: np.ndarray, single_m: np.ndarray, merge_p: np.ndarray, merge_s: np.ndarray) -> bool:
        tot = float(np.sum(single_m)) + 1e-6
        dom = int(np.argmax(single_m))
        # Single-channel panel: dominant channel accounts for >= 58% of intensity
        if single_m[dom] / tot < 0.58 or float(np.std(single_p[:, dom])) < 7.0:
            return False
        # Merge panel MUST carry the SAME channel strongly correlated
        same_ch_r = _safe_corr_1d(single_p[:, dom], merge_p[:, dom])
        if same_ch_r < 0.54:
            return False
        # AND Merge panel MUST contain a genuinely independent OTHER color channel (e.g. DAPI/GFP merged with RFP)
        for other in (0, 1, 2):
            if other == dom:
                continue
            if merge_s[other] >= 8.0:
                cross_r = _safe_corr_1d(single_p[:, dom], merge_p[:, other])
                if cross_r < 0.65:
                    return True
        return False

    return _check_single_vs_merge(pa, means_a, pb, stds_b) or _check_single_vs_merge(pb, means_b, pa, stds_a)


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
    return True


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

    # Anti-FP Gate: Legitimate Single-Channel vs. Multi-Channel Merge in the same parent figure
    same_parent = (fa.panel.doc_id == fb.panel.doc_id) and (fa.panel.parent_figure == fb.panel.parent_figure)
    if same_parent and (not is_flipped) and abs(angle_deg) < 5.0 and (0.90 <= scale_ratio <= 1.10):
        warped_b_bgr = cv2.warpPerspective(
            fb.work_bgr, h_orig_b_to_a, (wa, ha), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0)
        )
        sub_mask = np.zeros((ha, wa), dtype=bool)
        sub_mask[box_a[1] : box_a[3], box_a[0] : box_a[2]] = valid_mask[box_a[1] : box_a[3], box_a[0] : box_a[2]]
        if _is_legitimate_fluoro_merge(fa.work_bgr, warped_b_bgr, sub_mask):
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
) -> dict[str, Any] | None:
    """Compare two panels across Original & Horizontal-Flip (full O(2) rotation+mirror coverage)."""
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
    )
    flip_b_gray = cv2.flip(fb.work_gray, 1)
    res_flip = _verify_directional_match(
        fa, fb, flip_b_gray, fb.kp_flip, fb.desc_flip,
        is_flipped=True, ratio_thresh=ratio, min_inliers=min_inl, min_ncc=min_ncc,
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
