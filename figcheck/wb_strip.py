"""P0 Engine: Dedicated Western Blot & RT-PCR Agarose Gel Narrow-Strip Extractor & Dense NCC Matcher.

Extracts isolated single-protein Western blot strips (both light-film dark-band WBs and dark-bg
chemiluminescence/RT-PCR agarose gel rows, heights 15–135 px) directly from compound biomedical
figures via morphological solid-rectangle isolation (erasing adjacent text labels, axes & hairlines),
then screens pairs via Dense 2D Template NCC + High-Pass Band-Contour/Film-Grain Detail NCC across:
  - Exact / shifted / brightness-adjusted reuse
  - Horizontal flip, vertical flip, 180° rotation, and inverted polarity
  - Partial multi-lane sliding crop splice (3+ lanes copied between strips)
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence

import cv2
import numpy as np


@dataclass
class WBStrip:
    """One isolated single-protein Western blot or RT-PCR agarose gel horizontal strip."""

    strip_id: str
    doc_id: str
    source_path: str
    page: int | None
    parent_figure: str
    width: int
    height: int
    gray: np.ndarray        # Clean interior grayscale uint8 (H, W)
    image_bgr: np.ndarray   # Clean interior BGR uint8 (H, W, 3)
    polarity: str           # "dark_bands" (light bg) or "bright_bands" (dark bg)
    bbox_in_parent: tuple[int, int, int, int]  # x, y, w, h

    def to_meta(self) -> dict[str, Any]:
        return {
            "strip_id": self.strip_id,
            "doc_id": self.doc_id,
            "page": self.page,
            "parent_figure": self.parent_figure,
            "width": self.width,
            "height": self.height,
            "polarity": self.polarity,
            "bbox_in_parent": list(self.bbox_in_parent),
        }


def _find_1d_segments(gutter_mask: np.ndarray, min_gutter: int, min_seg: int) -> list[tuple[int, int]]:
    n = len(gutter_mask)
    content = ~gutter_mask
    i = 0
    while i < n:
        if not content[i]:
            j = i
            while j < n and not content[j]:
                j += 1
            if (j - i) < min_gutter:
                content[i:j] = True
            i = j
        else:
            i += 1
    segs: list[tuple[int, int]] = []
    in_s = False
    st = 0
    for idx in range(n):
        if content[idx] and not in_s:
            in_s = True
            st = idx
        elif not content[idx] and in_s:
            in_s = False
            if (idx - st) >= min_seg:
                segs.append((st, idx))
    if in_s and (n - st) >= min_seg:
        segs.append((st, n))
    return segs


def _trim_strip_frame(img_bgr: np.ndarray) -> tuple[tuple[int, int, int, int], np.ndarray]:
    """Trim outer pure-white margins and thick solid black rectangular box frames around light-film WB strips."""
    h, w = img_bgr.shape[:2]
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    y0, y1, x0, x1 = 0, h, 0, w
    while y0 < y1 - 12 and float(np.mean(gray[y0, x0:x1] > 242)) > 0.85:
        y0 += 1
    while y1 > y0 + 12 and float(np.mean(gray[y1 - 1, x0:x1] > 242)) > 0.85:
        y1 -= 1
    while x0 < x1 - 40 and float(np.mean(gray[y0:y1, x0] > 242)) > 0.85:
        x0 += 1
    while x1 > x0 + 40 and float(np.mean(gray[y0:y1, x1 - 1] > 242)) > 0.85:
        x1 -= 1

    # Lookahead box-frame jump on light-film WBs (skips 1-2px anti-aliased gray halo outside thick black borders)
    sub = gray[y0:y1, x0:x1]
    sh, sw = sub.shape[:2]
    if sh >= 18 and sw >= 90 and float(np.median(sub[:, sw // 3 : 2 * sw // 3])) > 95.0:
        main_x0 = int(sw * 0.28)
        max_yt = min(sh // 3, max(7, int(sh * 0.24)))
        top_d = [dy for dy in range(max_yt) if float(np.mean(sub[dy, main_x0:] < 105)) > 0.75]
        bot_d = [dy for dy in range(max_yt) if float(np.mean(sub[sh - 1 - dy, main_x0:] < 105)) > 0.75]
        if top_d:
            y0 += top_d[-1] + 2
        if bot_d:
            y1 -= bot_d[-1] + 2
        left_d = [dx for dx in range(int(sw * 0.30)) if float(np.mean(sub[:, dx] < 105)) > 0.75]
        right_d = [dx for dx in range(int(sw * 0.14)) if float(np.mean(sub[:, sw - 1 - dx] < 105)) > 0.75]
        if left_d and (sw - (left_d[-1] + 2)) >= 110:
            x0 += left_d[-1] + 2
        if right_d and ((x1 - x0) - (right_d[-1] + 2)) >= 110:
            x1 -= right_d[-1] + 2
        for _ in range(3):
            if (y1 - y0) > 15 and float(np.mean(gray[y0, x0:x1] > 240)) > 0.82:
                y0 += 1
            if (y1 - y0) > 15 and float(np.mean(gray[y1 - 1, x0:x1] > 240)) > 0.82:
                y1 -= 1
            if (x1 - x0) > 80 and float(np.mean(gray[y0:y1, x0] > 240)) > 0.82:
                x0 += 1
            if (x1 - x0) > 80 and float(np.mean(gray[y0:y1, x1 - 1] > 240)) > 0.82:
                x1 -= 1

    return (x0, y0, max(1, x1 - x0), max(1, y1 - y0)), img_bgr[y0:y1, x0:x1]


def _validate_wb_strip(img_bgr: np.ndarray) -> tuple[bool, str, np.ndarray]:
    """Validate whether a narrow horizontal crop is genuinely a single WB or RT-PCR gel strip."""
    h, w = img_bgr.shape[:2]
    if not (22 <= h <= 135 and w >= 150):
        return False, "", np.empty((0, 0), dtype=np.uint8)
    aspect = w / float(h)
    if aspect < 2.4 or aspect > 34.0:
        return False, "", np.empty((0, 0), dtype=np.uint8)

    # 1. Truly grayscale (rejects colored charts, legends, fluorescence)
    hsv = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2HSV)
    if float(np.mean(hsv[:, :, 1])) > 14.0:
        return False, "", np.empty((0, 0), dtype=np.uint8)

    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    by = min(2, max(1, h // 12))
    bx = min(4, max(2, w // 40))
    inner = gray[by : h - by, bx : w - bx]
    ih, iw = inner.shape[:2]
    if ih < 16 or iw < 120:
        return False, "", np.empty((0, 0), dtype=np.uint8)

    # Reject unsplit multi-strip blocks containing an internal full-width pure-white horizontal gap
    if float(np.max(np.mean(inner > 246, axis=1))) > 0.92:
        return False, "", np.empty((0, 0), dtype=np.uint8)

    p05, p50, p95 = np.percentile(inner, [5, 50, 95])
    polarity = "bright_bands" if p50 < 105.0 else "dark_bands"

    # Reject white-background text lines, axis labels, bar-chart strips & solid black horizontal bars
    if polarity == "dark_bands":
        if float(np.mean(inner >= 250)) > 0.55 or float(np.mean(inner >= 242)) > 0.68:
            return False, "", np.empty((0, 0), dtype=np.uint8)
        # Real light-film WB strips never have > 45% solid pure-black ink (< 20)
        if float(np.mean(inner < 20)) > 0.45:
            return False, "", np.empty((0, 0), dtype=np.uint8)
        # Reject crisp typography banners on gradient boxes (e.g. "Merge" header buttons: sharp black ink jumps straight to white)
        dark_ink = inner < 35
        if int(np.sum(dark_ink)) >= 20:
            ker_ink = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
            dil_max = cv2.dilate(inner, ker_ink)
            if float(np.mean(dil_max[dark_ink] >= 165)) >= 0.45:
                return False, "", np.empty((0, 0), dtype=np.uint8)
    else:
        if float(np.mean(inner >= 246)) > 0.25:
            return False, "", np.empty((0, 0), dtype=np.uint8)
        # Reject solid digital schematic / black bar fills with > 72% flat constant dark gray
        f_in = inner.astype(np.float32)
        m3 = cv2.boxFilter(f_in, -1, (3, 3))
        m32 = cv2.boxFilter(f_in * f_in, -1, (3, 3))
        lstd3 = np.sqrt(np.maximum(0.0, m32 - m3 * m3))
        non_zero_dark = (inner > 12) & (inner < 245)
        if int(np.sum(non_zero_dark)) > int(inner.size * 0.40) and float(np.mean(lstd3[non_zero_dark] < 0.9)) > 0.72:
            return False, "", np.empty((0, 0), dtype=np.uint8)

    # Must have real band signal contrast (reject blank/uniform boxes)
    sd = float(np.std(inner))
    if sd < 8.5 or (p95 - p05) < 34.0:
        return False, "", np.empty((0, 0), dtype=np.uint8)

    # Reject crisp binary text/barcode/hatch patterns & benchtop millimeter rulers
    gx = np.abs(np.diff(inner.astype(np.float32), axis=1))
    gy = np.abs(np.diff(inner.astype(np.float32), axis=0))
    mean_gx, mean_gy = float(np.mean(gx)), float(np.mean(gy))
    if mean_gx > 28.0 or (mean_gx > 14.5 and mean_gx > mean_gy * 1.45):
        return False, "", np.empty((0, 0), dtype=np.uint8)
    if mean_gx >= 8.0 and mean_gx >= 1.55 * max(0.5, mean_gy):
        work_r = inner.astype(np.float32)
        if work_r.shape[1] > 360:
            sc = 360.0 / float(work_r.shape[1])
            work_r = cv2.resize(work_r, (360, max(16, int(work_r.shape[0] * sc))), interpolation=cv2.INTER_AREA)
        hp_r = work_r - cv2.GaussianBlur(work_r, (9, 9), 2.5)
        if float(np.std(hp_r)) >= 4.5:
            ww = hp_r.shape[1]
            for lag in range(4, min(28, ww // 2) + 1):
                a_r, b_r = hp_r[:, :-lag], hp_r[:, lag:]
                sa_r, sb_r = float(np.std(a_r)), float(np.std(b_r))
                if sa_r >= 3.0 and sb_r >= 3.0:
                    if float(np.mean((a_r - a_r.mean()) * (b_r - b_r.mean())) / (sa_r * sb_r)) >= 0.55:
                        return False, "", np.empty((0, 0), dtype=np.uint8)

    # Real lane variation along X in central band zone (reject flat vertical gradients & uniform black bars)
    core = inner[max(0, int(ih * 0.15)) : min(ih, int(ih * 0.85)), :].astype(np.float32)
    if float(np.std(np.mean(core, axis=0))) < 5.5:
        return False, "", np.empty((0, 0), dtype=np.uint8)

    # Require non-trivial intermediate tonal transition pixels (smooth optical blur, not 2-color digital art)
    mid = inner[(inner > 12) & (inner < 245)]
    if len(mid) < max(45, int(inner.size * 0.04)):
        return False, "", np.empty((0, 0), dtype=np.uint8)

    return True, polarity, gray


def extract_wb_strips_from_figure(
    img_bgr: np.ndarray,
    *,
    doc_id: str,
    source_path: str,
    page: int | None,
    parent_figure: str,
) -> list[WBStrip]:
    """Isolate single-protein Western blot & RT-PCR gel strips directly from any compound figure.

    Uses morphological solid-rectangle opening (15x7) to erase adjacent text labels, plot axes,
    and thin vertical divider hairlines while keeping both light-film and dark-bg gel strips intact.
    """
    h, w = img_bgr.shape[:2]
    if h < 16 or w < 100:
        return []

    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    min_ch = np.minimum(np.minimum(img_bgr[:, :, 0], img_bgr[:, :, 1]), img_bgr[:, :, 2])

    # Foreground = non-pure-white film/gel + enclosed glowing white bands inside dark gels
    non_white = (min_ch < 246).astype(np.uint8)
    dark = (gray < 85).astype(np.uint8)
    dark_closed = cv2.morphologyEx(dark, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (11, 11)))
    fg = np.maximum(non_white, dark_closed)

    # Opening (15x7) cleanly erases text letters, thin axes, hairlines & vertical lane dividers
    opened = cv2.morphologyEx(fg, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (15, 7)))
    n_lbl, _, stats, _ = cv2.connectedComponentsWithStats(opened, connectivity=8)

    strips: list[WBStrip] = []
    seen_boxes: set[tuple[int, int, int, int]] = set()

    for lbl in range(1, n_lbl):
        cx, cy, cw, ch, area = stats[lbl]
        if cw < 100 or ch < 15:
            continue
        if area / float(max(1, cw * ch)) < 0.65:
            continue

        crop = img_bgr[cy : cy + ch, cx : cx + cw]
        if float(np.mean(cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)[:, :, 1])) > 16.0:
            continue

        # If stacked multi-row gel block (e.g. 8 touching RT-PCR rows or 2-4 touching WB boxes), split rows!
        sub_boxes: list[tuple[int, int, int, int]] = []
        if ch > 45 and cw / float(ch) < 8.5:
            cg = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
            is_dark_stack = float(np.median(cg)) < 105.0
            row_white = np.mean(cg > 238, axis=1) > 0.86
            if is_dark_stack:
                # Dark agarose gel stacks separate along thin light/gray horizontal lines (NOT dark rows!)
                row_bright = (np.mean(cg > 155, axis=1) > 0.85) & (np.std(cg, axis=1) < 42.0)
                gutter = row_white | row_bright
            else:
                # Light-film WB stacks separate along white gaps OR thin 1px black frame lines
                row_dark_div = (np.mean(cg < 48, axis=1) > 0.88) & (np.std(cg, axis=1) < 20.0)
                gutter = row_white | row_dark_div
            segs = _find_1d_segments(gutter, min_gutter=1, min_seg=15)
            if len(segs) >= 2:
                for y0, y1 in segs:
                    sub_boxes.append((cx, cy + y0, cw, y1 - y0))
            else:
                sub_boxes.append((cx, cy, cw, ch))
        else:
            sub_boxes.append((cx, cy, cw, ch))

        for bx, by, bw, bh in sub_boxes:
            sub = img_bgr[by : by + bh, bx : bx + bw]
            (tx, ty, tw, th), trimmed = _trim_strip_frame(sub)
            key = (bx + tx, by + ty, tw, th)
            if key in seen_boxes:
                continue
            ok, pol, g = _validate_wb_strip(trimmed)
            if ok:
                seen_boxes.add(key)
                strips.append(
                    WBStrip(
                        strip_id=f"{parent_figure}_WB{len(strips) + 1}",
                        doc_id=doc_id,
                        source_path=source_path,
                        page=page,
                        parent_figure=parent_figure,
                        width=trimmed.shape[1],
                        height=trimmed.shape[0],
                        gray=g,
                        image_bgr=trimmed,
                        polarity=pol,
                        bbox_in_parent=key,
                    )
                )

    return strips


# ---------------------------------------------------------------------------
# Dense 2D Normalized Cross-Correlation + High-Pass Band-Contour WB Matcher
# ---------------------------------------------------------------------------

def _prep_strip_norm(gray: np.ndarray, target_h: int = 44) -> tuple[np.ndarray, np.ndarray]:
    """Normalize a WB strip to fixed height (trimming 2px border) and return (raw_f32, highpass_f32)."""
    h, w = gray.shape[:2]
    by = min(2, max(1, h // 12))
    bx = min(3, max(1, w // 50))
    inner = gray[by : h - by, bx : w - bx]
    ih, iw = inner.shape[:2]
    new_w = max(48, int(round(iw * (target_h / float(max(1, ih))))))
    interp = cv2.INTER_AREA if ih > target_h else cv2.INTER_CUBIC
    norm = cv2.resize(inner, (new_w, target_h), interpolation=interp).astype(np.float32)
    blur = cv2.GaussianBlur(norm, (9, 9), 2.4)
    hp = norm - blur
    return norm, hp


def _ncc_2d(a: np.ndarray, b: np.ndarray) -> float:
    sa, sb = float(np.std(a)), float(np.std(b))
    if sa < 1.5 or sb < 1.5:
        return 0.0
    return float(np.mean((a - a.mean()) * (b - b.mean())) / (sa * sb))


def _bg_ncc_2d(a: np.ndarray, b: np.ndarray) -> float:
    """Compute NCC on top 25% + bottom 25% membrane background bands (separates clean bleached blots from real clones)."""
    bh = max(5, a.shape[0] // 4)
    ba = np.vstack([a[:bh, :], a[-bh:, :]])
    bb = np.vstack([b[:bh, :], b[-bh:, :]])
    return _ncc_2d(ba, bb)


def _is_bleached_light_strip(norm_s: np.ndarray, hp_s: np.ndarray, polarity: str) -> bool:
    """Detect overexposed/bleached or ultra-smooth light-film Bio-Rad WB strips with minimal membrane grain."""
    if polarity != "dark_bands":
        return False
    p80 = float(np.percentile(norm_s, 80))
    if p80 < 190.0:
        return False
    bh = max(5, norm_s.shape[0] // 4)
    hp_bg = np.vstack([hp_s[:bh, :], hp_s[-bh:, :]])
    sd_bg = float(np.std(hp_bg))
    return (sd_bg < 2.3) or (p80 >= 225.0 and sd_bg < 2.8)


def _count_band_peaks(norm_strip: np.ndarray, polarity: str) -> int:
    """Estimate number of distinct lane bands across the strip width (guards against 1-band false clones)."""
    h, w = norm_strip.shape[:2]
    core = norm_strip[int(h * 0.2) : int(h * 0.8), :]
    prof = np.mean(core, axis=0)
    if polarity == "dark_bands":
        prof = -prof
    k = max(3, (w // 40) | 1)
    sm = cv2.GaussianBlur(prof.reshape(1, -1).astype(np.float32), (k, 1), 0).ravel()
    lo, hi = float(np.percentile(sm, 15)), float(np.percentile(sm, 95))
    if (hi - lo) < 12.0:
        return 0
    thresh = lo + 0.35 * (hi - lo)
    above = sm > thresh
    peaks = 0
    in_pk = False
    for v in above:
        if v and not in_pk:
            peaks += 1
            in_pk = True
        elif not v:
            in_pk = False
    return peaks


def _compare_two_wb_strips(
    sa: WBStrip,
    na: np.ndarray,
    hpa: np.ndarray,
    sb: WBStrip,
    nb: np.ndarray,
    hpb: np.ndarray,
    *,
    raw_full_thresh: float = 0.88,
    hp_full_thresh: float = 0.68,
    raw_part_thresh: float = 0.92,
    hp_part_thresh: float = 0.74,
) -> dict[str, Any] | None:
    """Compare two WB/RT-PCR strips across Full-Strip (Orig, H-Flip, V-Flip, Rot-180) and Multi-Lane Crops."""
    same_pol = sa.polarity == sb.polarity
    ha, wa = na.shape[:2]
    gxa = cv2.Sobel(na, cv2.CV_32F, 1, 0, ksize=3)
    both_bleached = _is_bleached_light_strip(na, hpa, sa.polarity) and _is_bleached_light_strip(nb, hpb, sb.polarity)

    best: dict[str, Any] | None = None

    def _try_register(cand_b: np.ndarray, cand_hpb: np.ndarray, t_label: str, is_inv: bool = False) -> None:
        nonlocal best
        w_ratio = wa / float(max(1, cand_b.shape[1]))
        if 0.72 <= w_ratio <= 1.38:
            b_res = cv2.resize(cand_b, (wa, ha), interpolation=cv2.INTER_LINEAR)
            hpb_res = cv2.resize(cand_hpb, (wa, ha), interpolation=cv2.INTER_LINEAR)
            py, px = 3, max(4, min(14, wa // 20))
            if (ha - 2 * py) >= 24 and (wa - 2 * px) >= 40:
                tpl = b_res[py : ha - py, px : wa - px]
                res_m = cv2.matchTemplate(na, tpl, cv2.TM_CCOEFF_NORMED)
                _, max_v, _, max_loc = cv2.minMaxLoc(res_m)
                ox, oy = int(max_loc[0]), int(max_loc[1])
                th, tw = tpl.shape[:2]
                hp_r = _ncc_2d(hpa[oy : oy + th, ox : ox + tw], hpb_res[py : ha - py, px : wa - px])
                req_raw = raw_full_thresh + (0.04 if is_inv else 0.0)
                req_hp = hp_full_thresh + (0.06 if is_inv else 0.0)
                if max_v >= req_raw and hp_r >= req_hp:
                    if both_bleached:
                        gxb_res = cv2.Sobel(b_res, cv2.CV_32F, 1, 0, ksize=3)
                        r_gx = _ncc_2d(gxa[oy : oy + th, ox : ox + tw], gxb_res[py : ha - py, px : wa - px])
                        r_bg = _bg_ncc_2d(na[oy : oy + th, ox : ox + tw], tpl)
                        if max_v < 0.965 or hp_r < 0.79 or r_gx < 0.90 or r_bg < 0.92:
                            pass
                        else:
                            score = 0.55 * float(max_v) + 0.45 * float(hp_r)
                            if best is None or score > best["score"]:
                                best = {
                                    "score": score,
                                    "mode": "FULL_STRIP",
                                    "transform": f"WB_{t_label}" + ("_INVERTED" if is_inv else ""),
                                    "ncc_raw": round(float(max_v), 4),
                                    "ncc_detail": round(float(hp_r), 4),
                                    "box_a_norm": [ox, oy, ox + tw, oy + th],
                                    "box_b_norm": [px, py, wa - px, ha - py],
                                    "aligned_w": wa,
                                    "aligned_h": ha,
                                    "flip_code": t_label,
                                    "inverted": is_inv,
                                    "shift_x": ox - px,
                                    "shift_y": oy - py,
                                }
                    else:
                        score = 0.55 * float(max_v) + 0.45 * float(hp_r)
                        if best is None or score > best["score"]:
                            best = {
                                "score": score,
                                "mode": "FULL_STRIP",
                                "transform": f"WB_{t_label}" + ("_INVERTED" if is_inv else ""),
                                "ncc_raw": round(float(max_v), 4),
                                "ncc_detail": round(float(hp_r), 4),
                                "box_a_norm": [ox, oy, ox + tw, oy + th],
                                "box_b_norm": [px, py, wa - px, ha - py],
                                "aligned_w": wa,
                                "aligned_h": ha,
                                "flip_code": t_label,
                                "inverted": is_inv,
                                "shift_x": ox - px,
                                "shift_y": oy - py,
                            }

        # Partial multi-lane sliding crop (requires >= 3 distinct bands on BOTH windows & strong horizontal edge NCC!)
        # Skip partial sliding crops on overexposed/bleached grainless light-film blots (indistinguishable 3-blob matches)
        if is_inv or both_bleached:
            return
        shorter_w = min(wa, cand_b.shape[1])
        win_w = max(120, int(shorter_w * 0.55))
        if win_w < wa - 8 and win_w <= cand_b.shape[1]:
            py = 3
            th = ha - 2 * py
            if th < 24:
                return
            gxb_cand = cv2.Sobel(cand_b, cv2.CV_32F, 1, 0, ksize=3)
            starts = sorted({0, max(0, (cand_b.shape[1] - win_w) // 2), max(0, cand_b.shape[1] - win_w)})
            for sx in starts:
                sub_b = cand_b[py : ha - py, sx : sx + win_w]
                sub_hpb = cand_hpb[py : ha - py, sx : sx + win_w]
                if _count_band_peaks(sub_b, sb.polarity) < 3:
                    continue
                res_m = cv2.matchTemplate(na, sub_b, cv2.TM_CCOEFF_NORMED)
                _, max_v, _, max_loc = cv2.minMaxLoc(res_m)
                if max_v < raw_part_thresh:
                    continue
                ox, oy = int(max_loc[0]), int(max_loc[1])
                sub_a = na[oy : oy + th, ox : ox + win_w]
                if _count_band_peaks(sub_a, sa.polarity) < 3:
                    continue
                hp_r = _ncc_2d(hpa[oy : oy + th, ox : ox + win_w], sub_hpb)
                if hp_r < hp_part_thresh:
                    continue
                r_gx = _ncc_2d(gxa[oy : oy + th, ox : ox + win_w], gxb_cand[py : ha - py, sx : sx + win_w])
                if r_gx < 0.64:
                    continue
                if both_bleached:
                    r_bg = _bg_ncc_2d(sub_a, sub_b)
                    if max_v < 0.965 or hp_r < 0.79 or r_gx < 0.90 or r_bg < 0.92:
                        continue
                score = 0.52 * float(max_v) + 0.48 * float(hp_r) - 0.02
                if best is None or score > best["score"]:
                    best = {
                        "score": score,
                        "mode": "PARTIAL_LANE_SPLICE",
                        "transform": f"WB_PARTIAL_{t_label}",
                        "ncc_raw": round(float(max_v), 4),
                        "ncc_detail": round(float(hp_r), 4),
                        "box_a_norm": [ox, oy, ox + win_w, oy + th],
                        "box_b_norm": [sx, py, sx + win_w, ha - py],
                        "aligned_w": cand_b.shape[1],
                        "aligned_h": ha,
                        "flip_code": t_label,
                        "inverted": False,
                        "shift_x": ox - sx,
                        "shift_y": oy - py,
                    }

    transforms = [
        ("EXACT_REUSE", nb, hpb),
        ("MIRROR_H", cv2.flip(nb, 1), cv2.flip(hpb, 1)),
        ("MIRROR_V", cv2.flip(nb, 0), cv2.flip(hpb, 0)),
        ("ROTATED_180", cv2.rotate(nb, cv2.ROTATE_180), cv2.rotate(hpb, cv2.ROTATE_180)),
    ]
    for lbl, tb, thpb in transforms:
        if same_pol:
            _try_register(tb, thpb, lbl, is_inv=False)
        else:
            _try_register(255.0 - tb, -thpb, lbl, is_inv=True)

    if best is None:
        return None

    # Require genuine multi-lane band structure (>= 3 lanes) so 1-2 smear boxes never false-trigger
    if _count_band_peaks(na, sa.polarity) < 3 or _count_band_peaks(nb, sb.polarity) < 3:
        return None

    verdict = "HIGH_CLONE" if (best["ncc_raw"] >= 0.91 and best["ncc_detail"] >= 0.72) else "SUSPICIOUS_MATCH"
    conf = min(99, int(round(best["ncc_raw"] * 55 + best["ncc_detail"] * 45)))

    return {
        "strip_a_id": sa.strip_id,
        "strip_b_id": sb.strip_id,
        "doc_a_id": sa.doc_id,
        "doc_b_id": sb.doc_id,
        "page_a": sa.page,
        "page_b": sb.page,
        "cross_document": sa.doc_id != sb.doc_id,
        "mode": best["mode"],
        "transform": best["transform"],
        "flip_code": best["flip_code"],
        "inverted": best["inverted"],
        "shift_x": best["shift_x"],
        "shift_y": best["shift_y"],
        "ncc_raw": best["ncc_raw"],
        "ncc_detail": best["ncc_detail"],
        "confidence": conf,
        "verdict": verdict,
        "box_a_norm": best["box_a_norm"],
        "box_b_norm": best["box_b_norm"],
        "note_en": (
            f"WB/Gel strips {sa.strip_id} & {sb.strip_id} exhibit dense pixel-level reuse "
            f"({best['transform']}, Raw NCC={best['ncc_raw']:.3f}, Contour/Grain Detail NCC={best['ncc_detail']:.3f})."
        ),
        "note_zh": (
            f"WB/凝胶窄条带 {sa.strip_id} 与 {sb.strip_id} 检出密集像素级高度复用"
            f"（{best['transform']}，整体相关 NCC={best['ncc_raw']:.3f}，条带轮廓与膜噪点高频相关={best['ncc_detail']:.3f}）。"
        ),
    }


def detect_wb_strip_clones(
    strips: Sequence[WBStrip],
    *,
    sensitivity: str = "standard",
    cross_doc_compare: bool = False,
) -> list[dict[str, Any]]:
    """Compare extracted WB/RT-PCR narrow strips pairwise using dense 2D + high-pass detail NCC."""
    n = len(strips)
    if n < 2:
        return []

    raw_full = {"strict": 0.85, "standard": 0.88, "relaxed": 0.92}.get(sensitivity, 0.88)
    hp_full = {"strict": 0.62, "standard": 0.68, "relaxed": 0.75}.get(sensitivity, 0.68)
    raw_part = {"strict": 0.89, "standard": 0.92, "relaxed": 0.95}.get(sensitivity, 0.92)
    hp_part = {"strict": 0.70, "standard": 0.75, "relaxed": 0.82}.get(sensitivity, 0.75)

    prepped = [_prep_strip_norm(s.gray, target_h=44) for s in strips]
    alerts: list[dict[str, Any]] = []

    for i in range(n):
        for j in range(i + 1, n):
            if (not cross_doc_compare) and (strips[i].doc_id != strips[j].doc_id):
                continue
            m = _compare_two_wb_strips(
                strips[i], prepped[i][0], prepped[i][1],
                strips[j], prepped[j][0], prepped[j][1],
                raw_full_thresh=raw_full,
                hp_full_thresh=hp_full,
                raw_part_thresh=raw_part,
                hp_part_thresh=hp_part,
            )
            if m is not None:
                m["_strip_a_idx"] = i
                m["_strip_b_idx"] = j
                alerts.append(m)

    alerts.sort(key=lambda a: (-a["confidence"], -a["ncc_detail"]))
    return alerts
