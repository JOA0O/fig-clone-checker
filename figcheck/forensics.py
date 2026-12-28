"""Western Blot splice/retouching forensics (Sherloq-style) & PDF vector spectra clone detector.

v1.1.0 Anti-FP Hardening:
  - Runs WB gel-splice & erased-patch checks strictly on true continuous-tone grayscale blots
    (never on bar charts, HPLC chromatograms, or framed multi-blot stacks!)
  - Requires BOTH flanks of a vertical splice seam to have noisy mid-tone gel background AND a true
    persistent step shift across flanks (eliminates 1-2px box borders and chart bar edges completely)
"""

from __future__ import annotations

from typing import Any, Sequence

import cv2
import numpy as np

from .extractor import ExtractedPanel, VectorCurve, compute_region_photo_stats


def compute_ela_map(img_bgr: np.ndarray, quality: int = 90) -> tuple[np.ndarray, float]:
    """Compute Error Level Analysis (ELA) heatmap and 99th-percentile residual score."""
    ok, enc = cv2.imencode(".jpg", img_bgr, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
    if not ok:
        zeros = np.zeros_like(img_bgr)
        return zeros, 0.0
    recomp = cv2.imdecode(enc, cv2.IMREAD_COLOR)
    diff = np.abs(img_bgr.astype(np.float32) - recomp.astype(np.float32))
    mag = np.mean(diff, axis=2)
    p99 = float(np.percentile(mag, 99))
    vis = np.clip(diff * 14.0, 0, 255).astype(np.uint8)
    return vis, round(p99, 3)


def compute_noise_variance_map(gray: np.ndarray, ksize: int = 9) -> np.ndarray:
    """Compute local rolling standard deviation map (reveals erased/smoothed background patches)."""
    f = gray.astype(np.float32)
    mean = cv2.boxFilter(f, -1, (ksize, ksize))
    sq_mean = cv2.boxFilter(f * f, -1, (ksize, ksize))
    var = np.maximum(0.0, sq_mean - mean * mean)
    return np.sqrt(var)


def render_forensic_filter(img_bgr: np.ndarray, mode: str) -> np.ndarray:
    """Render a Sherloq-style forensic inspection view of an image.

    Modes: 'original', 'clahe', 'false_color', 'ela', 'noise_map', 'gradient'
    """
    if mode == "original":
        return img_bgr
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    if mode == "clahe":
        clahe = cv2.createCLAHE(clipLimit=5.5, tileGridSize=(8, 8))
        enh = clahe.apply(gray)
        return cv2.cvtColor(enh, cv2.COLOR_GRAY2BGR)
    if mode == "false_color":
        clahe = cv2.createCLAHE(clipLimit=4.0, tileGridSize=(8, 8))
        enh = clahe.apply(gray)
        return cv2.applyColorMap(enh, cv2.COLORMAP_INFERNO)
    if mode == "ela":
        ela_vis, _ = compute_ela_map(img_bgr, quality=90)
        return ela_vis
    if mode == "noise_map":
        nmap = compute_noise_variance_map(gray, ksize=9)
        norm = np.clip((nmap / max(1.0, float(np.percentile(nmap, 98)))) * 255.0, 0, 255).astype(np.uint8)
        return cv2.applyColorMap(norm, cv2.COLORMAP_VIRIDIS)
    if mode == "gradient":
        gx = np.abs(cv2.Sobel(gray.astype(np.float32), cv2.CV_32F, 1, 0, ksize=3))
        norm = np.clip((gx / max(1.0, float(np.percentile(gx, 99)))) * 255.0, 0, 255).astype(np.uint8)
        return cv2.applyColorMap(norm, cv2.COLORMAP_MAGMA)
    return img_bgr


def analyze_wb_and_retouch(panel: ExtractedPanel) -> dict[str, Any]:
    """Screen a true grayscale Western-Blot panel for vertical splice seams and erased flat patches."""
    img = panel.image_bgr
    h, w = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

    # Strictly restrict automated gel-splice/retouch alerts to true western_blot_like continuous grayscale panels
    if panel.panel_kind != "western_blot_like" or min(h, w) < 64:
        return {
            "panel_id": panel.panel_id,
            "doc_id": panel.doc_id,
            "page": panel.page,
            "panel_kind": panel.panel_kind,
            "applicable": False,
            "splice_seams": [],
            "flat_patches": [],
            "ela_p99": 0.0,
            "status": "NORMAL",
            "note_en": "Non-WB panel skipped by gel-splice filter.",
            "note_zh": "非 WB 灰度条带子图跳过条带拼接与抹平检测。",
        }

    st = compute_region_photo_stats(img)
    if st["pure_white_frac"] > 0.12 or st["non_white_halo_frac"] < 0.72:
        return {
            "panel_id": panel.panel_id,
            "doc_id": panel.doc_id,
            "page": panel.page,
            "panel_kind": panel.panel_kind,
            "applicable": False,
            "splice_seams": [],
            "flat_patches": [],
            "ela_p99": 0.0,
            "status": "NORMAL",
            "note_en": "Panel contains significant white margins/frames; skipped by gel-splice filter.",
            "note_zh": "子图含显著纯白留白或图框，跳过 WB 自动拼接缝检测（仍可在右侧使用照妖镜手动检视）。",
        }

    _, ela_p99 = compute_ela_map(img, quality=90)
    noise_map = compute_noise_variance_map(gray, ksize=9)
    my, mx = max(8, int(h * 0.08)), max(10, int(w * 0.08))
    if (h - 2 * my) < 36 or (w - 2 * mx) < 50:
        return {
            "panel_id": panel.panel_id,
            "doc_id": panel.doc_id,
            "page": panel.page,
            "panel_kind": panel.panel_kind,
            "applicable": False,
            "splice_seams": [],
            "flat_patches": [],
            "ela_p99": ela_p99,
            "status": "NORMAL",
            "note_en": "Panel interior too small for WB seam check.",
            "note_zh": "有效检测区域过小，跳过 WB 拼接缝检测。",
        }

    inner_gray = gray[my : h - my, mx : w - mx]
    inner_noise = noise_map[my : h - my, mx : w - mx]
    ih, iw = inner_gray.shape[:2]

    # 1. Vertical Splice Seam Detector (requires noisy mid-tone gel on BOTH flanks + genuine step shift!)
    splice_seams: list[dict[str, Any]] = []
    if iw >= 64 and ih >= 40:
        col_diff = np.abs(np.diff(inner_gray.astype(np.float32), axis=1))
        col_signed = np.diff(inner_gray.astype(np.float32), axis=1)
        col_med = np.median(col_diff, axis=0)
        global_med = float(np.median(col_med))
        global_mad = float(np.median(np.abs(col_med - global_med))) * 1.4826
        noise_floor = max(0.85, global_mad)

        for x in range(10, len(col_med) - 10):
            local_nb = np.concatenate([col_med[max(0, x - 9) : max(0, x - 2)], col_med[min(len(col_med), x + 3) : min(len(col_med), x + 10)]])
            nb_med = float(np.median(local_nb)) if len(local_nb) > 0 else global_med
            jump = float(col_med[x])
            z_seam = (jump - nb_med) / noise_floor
            left_med = float(col_med[x - 2])
            right_med = float(col_med[x + 2])
            sharp_ratio = jump / max(0.6, 0.5 * (left_med + right_med))

            col_s = col_signed[:, x]
            pos_persist = float(np.mean(col_s > max(3.0, nb_med * 1.5)))
            neg_persist = float(np.mean(col_s < -max(3.0, nb_med * 1.5)))
            persistence = max(pos_persist, neg_persist)

            if not (z_seam >= 7.5 and sharp_ratio >= 3.0 and persistence >= 0.68 and jump >= 6.5):
                continue

            # Flank verification: BOTH left and right 8px flanks must be real mid-tone noisy gel
            # AND show a persistent intensity step (kills 1-2px box borders, plot axes, and black bar edges!)
            left_flank = inner_gray[:, max(0, x - 9) : max(1, x - 2)].astype(np.float32)
            right_flank = inner_gray[:, min(iw - 1, x + 3) : min(iw, x + 10)].astype(np.float32)
            lf_med, rf_med = float(np.median(left_flank)), float(np.median(right_flank))
            if not (42.0 <= lf_med <= 238.0 and 42.0 <= rf_med <= 238.0):
                continue
            # Must NOT have pure white margin or pure black bar on either side
            if float(np.mean(left_flank > 245)) > 0.08 or float(np.mean(right_flank > 245)) > 0.08:
                continue
            if float(np.mean(left_flank < 15)) > 0.12 or float(np.mean(right_flank < 15)) > 0.12:
                continue
            # Persistent true background step between flanks (not a thin border line returning to same gray!)
            if abs(rf_med - lf_med) < 7.5:
                continue
            # Both flanks must carry real film/gel background texture noise
            lf_noise = float(np.median(inner_noise[:, max(0, x - 9) : max(1, x - 2)]))
            rf_noise = float(np.median(inner_noise[:, min(iw - 1, x + 3) : min(iw, x + 10)]))
            if min(lf_noise, rf_noise) < 1.3:
                continue

            x_full = x + mx
            if splice_seams and abs(x_full - splice_seams[-1]["x"]) <= 8:
                if z_seam > splice_seams[-1]["z_score"]:
                    splice_seams[-1] = {
                        "x": int(x_full),
                        "z_score": round(z_seam, 2),
                        "jump": round(jump, 2),
                        "persistence": round(persistence, 3),
                    }
            else:
                splice_seams.append({
                    "x": int(x_full),
                    "z_score": round(z_seam, 2),
                    "jump": round(jump, 2),
                    "persistence": round(persistence, 3),
                })

    # 2. Erased / Smoothed Dead-Flat Background Patch Detector inside noisy gel
    flat_patches: list[dict[str, Any]] = []
    med_noise = float(np.median(inner_noise))
    if med_noise >= 2.5:
        flat_mask = ((inner_noise < 0.20) & (inner_gray > 25) & (inner_gray < 242)).astype(np.uint8)
        n_lbl, _, stats, _ = cv2.connectedComponentsWithStats(flat_mask, connectivity=8)
        inner_area = float(ih * iw)
        for lbl in range(1, n_lbl):
            px, py, pw, ph, area = stats[lbl]
            frac = area / max(1.0, inner_area)
            if frac >= 0.018 and pw >= 20 and ph >= 15:
                flat_patches.append({
                    "box": [int(px + mx), int(py + my), int(px + mx + pw), int(py + my + ph)],
                    "area_pct": round(frac * 100.0, 2),
                    "bg_median_noise": round(med_noise, 2),
                })

    if splice_seams and flat_patches:
        status = "HIGH_CLONE"
        note_en = f"Detected {len(splice_seams)} vertical splice seam(s) AND {len(flat_patches)} erased flat background patch(es) inside noisy gel (median noise={med_noise:.1f})."
        note_zh = f"检出 {len(splice_seams)} 处贯穿性竖直拼接缝及 {len(flat_patches)} 处异常抹平背景补丁（背景中位噪声={med_noise:.1f}），请用照妖镜核查原始未裁剪膜。"
    elif splice_seams or flat_patches:
        status = "SUSPICIOUS_RETOUCH"
        if splice_seams:
            note_en = f"Detected {len(splice_seams)} abrupt vertical lane discontinuity(ies) (max Z={max(s['z_score'] for s in splice_seams):.1f}, persistence={max(s['persistence'] for s in splice_seams):.0%})."
            note_zh = f"检出 {len(splice_seams)} 处锐利竖直拼接缝（最大 Z={max(s['z_score'] for s in splice_seams):.1f}，贯通高度 {max(s['persistence'] for s in splice_seams):.0%}），建议对照原始完整 WB 膜核验。"
        else:
            note_en = f"Detected {len(flat_patches)} abnormally flat retouched patch(es) ({flat_patches[0]['area_pct']:.1f}% area) inside noisy background."
            note_zh = f"在含噪声背景中检出 {len(flat_patches)} 处零噪点平滑补丁（占比 {flat_patches[0]['area_pct']:.1f}%），疑似局部擦除或覆盖涂抹。"
    else:
        status = "NORMAL"
        note_en = f"No hard vertical splice seams or dead-flat retouching patches detected (median noise={med_noise:.1f}, ELA p99={ela_p99:.1f})."
        note_zh = f"未检出贯穿性拼接缝或异常抹平背景补丁（背景中位噪声={med_noise:.1f}，ELA p99={ela_p99:.1f}）。"

    return {
        "panel_id": panel.panel_id,
        "doc_id": panel.doc_id,
        "page": panel.page,
        "panel_kind": panel.panel_kind,
        "applicable": True,
        "is_grayscale_like": True,
        "bg_median_noise": round(med_noise, 3),
        "ela_p99": ela_p99,
        "splice_seams": splice_seams[:10],
        "flat_patches": flat_patches[:10],
        "status": status,
        "note_en": note_en,
        "note_zh": note_zh,
    }


# ---------------------------------------------------------------------------
# PDF Vector Spectra / Curve Clone Detection (XRD / FTIR / Raman / TGA)
# ---------------------------------------------------------------------------

def _resample_curve(points: np.ndarray, n_grid: int = 256) -> np.ndarray:
    """Resample curve y(x) onto uniform normalized x-grid [0, 1]."""
    xs = points[:, 0]
    ys = points[:, 1]
    order = np.argsort(xs)
    xs = xs[order]
    ys = ys[order]
    span = float(xs[-1] - xs[0])
    if span <= 1e-9:
        return np.zeros(n_grid, dtype=np.float64)
    xn = (xs - xs[0]) / span
    grid = np.linspace(0.0, 1.0, n_grid)
    return np.interp(grid, xn, ys)


def _detrend_highpass(y: np.ndarray, win: int = 15) -> np.ndarray:
    kernel = np.ones(win, dtype=np.float64) / float(win)
    pad = win // 2
    padded = np.pad(y, pad, mode="edge")
    smooth = np.convolve(padded, kernel, mode="valid")[: len(y)]
    return y - smooth


def _safe_corr(a: np.ndarray, b: np.ndarray) -> float:
    sa, sb = float(np.std(a)), float(np.std(b))
    if sa < 1e-9 or sb < 1e-9:
        return 0.0
    return float(np.mean((a - a.mean()) * (b - b.mean())) / (sa * sb))


def detect_vector_spectra_clones(
    curves: Sequence[VectorCurve],
    *,
    sensitivity: str = "standard",
    cross_doc_compare: bool = False,
) -> list[dict[str, Any]]:
    """Detect duplicated, vertically shifted, or linearly rescaled vector curves (XRD/FTIR/Raman)."""
    n = len(curves)
    if n < 2:
        return []

    resampled = [_resample_curve(c.points, 256) for c in curves]
    detrended = [_detrend_highpass(y, win=15) for y in resampled]

    r_thresh_hi = {"strict": 0.975, "standard": 0.985, "relaxed": 0.992}.get(sensitivity, 0.985)
    r_thresh_det = {"strict": 0.80, "standard": 0.85, "relaxed": 0.90}.get(sensitivity, 0.85)

    alerts: list[dict[str, Any]] = []
    for i in range(n):
        for j in range(i + 1, n):
            ci, cj = curves[i], curves[j]
            if (not cross_doc_compare) and (ci.doc_id != cj.doc_id):
                continue
            yi, yj = resampled[i], resampled[j]
            di, dj = detrended[i], detrended[j]

            shape_r = _safe_corr(yi, yj)
            detrend_r = _safe_corr(di, dj)

            if shape_r < 0.93 and detrend_r < r_thresh_det:
                continue

            si, sj = float(np.std(yi)), float(np.std(yj))
            scale_a = (sj / si) if si > 1e-9 else 1.0
            shift_b = float(np.mean(yj) - scale_a * np.mean(yi))

            hi_energy_i = float(np.std(di) / max(1e-9, si))
            hi_energy_j = float(np.std(dj) / max(1e-9, sj))
            if shape_r < r_thresh_hi and min(hi_energy_i, hi_energy_j) < 0.02:
                continue

            if shape_r >= r_thresh_hi or (shape_r >= 0.94 and detrend_r >= r_thresh_det) or detrend_r >= 0.92:
                kind = "SHIFTED_SPECTRUM_CLONE" if abs(scale_a - 1.0) <= 0.06 else "SCALED_SHIFTED_SPECTRUM_CLONE"
                verdict = "HIGH_CLONE" if (shape_r >= 0.985 or detrend_r >= 0.90) else "SUSPICIOUS_MATCH"
                confidence = min(99, int(round(max(shape_r, detrend_r) * 100)))
                alerts.append({
                    "curve_a_id": ci.curve_id,
                    "curve_b_id": cj.curve_id,
                    "doc_a_id": ci.doc_id,
                    "doc_b_id": cj.doc_id,
                    "cross_document": ci.doc_id != cj.doc_id,
                    "page_a": ci.page,
                    "page_b": cj.page,
                    "kind": kind,
                    "verdict": verdict,
                    "shape_r": round(shape_r, 5),
                    "detrended_ncc": round(detrend_r, 5),
                    "scale_ratio": round(scale_a, 3),
                    "vertical_shift_pt": round(shift_b, 2),
                    "confidence": confidence,
                    "series_a": [round(float(v), 4) for v in ((yi - yi.min()) / max(1e-9, float(yi.max() - yi.min())))[::2]],
                    "series_b": [round(float(v), 4) for v in ((yj - yj.min()) / max(1e-9, float(yj.max() - yj.min())))[::2]],
                    "note_en": (
                        f"Vector curves {ci.curve_id} & {cj.curve_id} exhibit cloned profile "
                        f"(shape r={shape_r:.4f}, detrended noise NCC={detrend_r:.4f}, scale={scale_a:.2f}x, shift={shift_b:+.1f}pt)."
                    ),
                    "note_zh": (
                        f"PDF 矢量曲线 {ci.curve_id} 与 {cj.curve_id} 高度同源克隆"
                        f"（形态相关 r={shape_r:.4f}，去基线高频噪声 NCC={detrend_r:.4f}，纵向缩放 {scale_a:.2f}x，平移 {shift_b:+.1f}pt）。"
                    ),
                })

    alerts.sort(key=lambda a: (-a["confidence"], -a["detrended_ncc"]))
    return alerts
