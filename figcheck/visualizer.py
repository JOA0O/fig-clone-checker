"""Visual forensic proof renderer: red-box keypoint matches, warped overlay frames, WB strips & spectra charts."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .extractor import ExtractedPanel
from .forensics import render_forensic_filter


def _save_bgr_png(img_bgr: np.ndarray, out_path: Path) -> Path:
    """Unicode-safe PNG save on Windows (cv2.imwrite fails on Chinese paths)."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    ok, buf = cv2.imencode(".png", img_bgr)
    if ok:
        out_path.write_bytes(buf.tobytes())
    return out_path


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    cands = (
        ["C:/Windows/Fonts/segoeuib.ttf", "C:/Windows/Fonts/arialbd.ttf"]
        if bold
        else ["C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/arial.ttf"]
    )
    for fp in cands:
        if Path(fp).exists():
            try:
                return ImageFont.truetype(fp, size=size)
            except Exception:
                pass
    return ImageFont.load_default()


def _resize_to_height(img: np.ndarray, target_h: int) -> tuple[np.ndarray, float]:
    h, w = img.shape[:2]
    if h == target_h:
        return img.copy(), 1.0
    scale = target_h / float(max(1, h))
    new_w = max(24, int(round(w * scale)))
    interp = cv2.INTER_AREA if scale < 1.0 else cv2.INTER_LINEAR
    return cv2.resize(img, (new_w, target_h), interpolation=interp), scale


def render_pair_proof_image(
    panel_a: ExtractedPanel,
    panel_b: ExtractedPanel,
    work_scale_a: float,
    work_scale_b: float,
    match: dict[str, Any],
    out_path: Path,
    target_h: int = 380,
) -> Path:
    """Render side-by-side annotated proof image with red overlap boxes & MAGSAC++ inlier lines."""
    disp_a, sa = _resize_to_height(panel_a.image_bgr, target_h)
    disp_b, sb = _resize_to_height(panel_b.image_bgr, target_h)

    # Working coords -> display coords factor
    fa = sa / max(1e-6, work_scale_a)
    fb = sb / max(1e-6, work_scale_b)

    gap = 48
    hdr_h = 46
    pad = 16
    wa, wb = disp_a.shape[1], disp_b.shape[1]
    canvas_w = pad * 2 + wa + gap + wb
    canvas_h = hdr_h + target_h + pad * 2

    canvas = np.full((canvas_h, canvas_w, 3), 248, dtype=np.uint8)
    # Header navy bar
    canvas[:hdr_h, :] = (66, 41, 15)  # BGR for #0F2942

    x_a0 = pad
    y_0 = hdr_h + pad
    x_b0 = pad + wa + gap
    canvas[y_0 : y_0 + target_h, x_a0 : x_a0 + wa] = disp_a
    canvas[y_0 : y_0 + target_h, x_b0 : x_b0 + wb] = disp_b

    # Draw crimson bounding boxes
    ba = match.get("box_a") or []
    bb = match.get("box_b") or []
    if len(ba) == 4:
        p1 = (int(x_a0 + ba[0] * fa), int(y_0 + ba[1] * fa))
        p2 = (int(x_a0 + ba[2] * fa), int(y_0 + ba[3] * fa))
        cv2.rectangle(canvas, p1, p2, (38, 38, 220), 3)
    if len(bb) == 4:
        p1 = (int(x_b0 + bb[0] * fb), int(y_0 + bb[1] * fb))
        p2 = (int(x_b0 + bb[2] * fb), int(y_0 + bb[3] * fb))
        cv2.rectangle(canvas, p1, p2, (38, 38, 220), 3)

    # Draw up to 24 clean inlier match lines
    pts_a = match.get("inlier_pts_a") or []
    pts_b = match.get("inlier_pts_b") or []
    step = max(1, len(pts_a) // 24)
    overlay = canvas.copy()
    for idx in range(0, min(len(pts_a), len(pts_b)), step):
        pa = (int(x_a0 + pts_a[idx][0] * fa), int(y_0 + pts_a[idx][1] * fa))
        pb = (int(x_b0 + pts_b[idx][0] * fb), int(y_0 + pts_b[idx][1] * fb))
        cv2.line(overlay, pa, pb, (105, 150, 5), 1, cv2.LINE_AA)
        cv2.circle(overlay, pa, 3, (11, 158, 245), -1, cv2.LINE_AA)
        cv2.circle(overlay, pb, 3, (11, 158, 245), -1, cv2.LINE_AA)
    cv2.addWeighted(overlay, 0.72, canvas, 0.28, 0.0, dst=canvas)

    # Render crisp text header via Pillow
    pil_img = Image.fromarray(cv2.cvtColor(canvas, cv2.COLOR_BGR2RGB))
    draw = ImageDraw.Draw(pil_img)
    ft = _load_font(16, bold=True)
    fs = _load_font(13, bold=False)
    title = f"{panel_a.panel_id}  vs  {panel_b.panel_id}   |   {match.get('transform', '')}"
    meta = f"MAGSAC++ Inliers: {match.get('inliers', 0)}  |  Warp NCC: {match.get('warp_ncc', 0):.3f}  |  Conf: {match.get('confidence', 0)}%"
    draw.text((16, 6), title[:95], fill=(255, 255, 255), font=ft)
    draw.text((16, 26), meta, fill=(186, 230, 253), font=fs)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    pil_img.save(str(out_path), format="PNG")
    return out_path


def render_warped_overlay_pair(
    panel_a: ExtractedPanel,
    panel_b: ExtractedPanel,
    work_scale_a: float,
    work_scale_b: float,
    match: dict[str, Any],
    base_a_path: Path,
    warped_b_path: Path,
) -> tuple[Path, Path]:
    """Generate geometrically aligned (Panel A, Warped Panel B) PNG pair for interactive opacity/wipe slider."""
    # Resize A & B to exact working dimensions matching homography_b_to_a
    ha, wa = panel_a.image_bgr.shape[:2]
    hb, wb = panel_b.image_bgr.shape[:2]
    w_a = max(32, int(round(wa * work_scale_a)))
    h_a = max(32, int(round(ha * work_scale_a)))
    w_b = max(32, int(round(wb * work_scale_b)))
    h_b = max(32, int(round(hb * work_scale_b)))

    img_a_w = cv2.resize(panel_a.image_bgr, (w_a, h_a), interpolation=cv2.INTER_AREA) if work_scale_a < 1.0 else panel_a.image_bgr.copy()
    img_b_w = cv2.resize(panel_b.image_bgr, (w_b, h_b), interpolation=cv2.INTER_AREA) if work_scale_b < 1.0 else panel_b.image_bgr.copy()

    h_mat = np.asarray(match.get("homography_b_to_a"), dtype=np.float64)
    if h_mat.shape == (3, 3):
        warped_b = cv2.warpPerspective(img_b_w, h_mat, (w_a, h_a), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(15, 23, 42))
    else:
        warped_b = cv2.resize(img_b_w, (w_a, h_a), interpolation=cv2.INTER_AREA)

    _save_bgr_png(img_a_w, base_a_path)
    _save_bgr_png(warped_b, warped_b_path)
    return base_a_path, warped_b_path


def render_copymove_proof_image(
    panel: ExtractedPanel,
    work_scale: float,
    cm: dict[str, Any],
    out_path: Path,
    target_h: int = 420,
) -> Path:
    """Render annotated single-panel Copy-Move proof with Source (green) & Clone (red) boxes + lines."""
    disp, s = _resize_to_height(panel.image_bgr, target_h)
    f = s / max(1e-6, work_scale)
    hdr_h = 46
    pad = 16
    w = disp.shape[1]
    canvas = np.full((hdr_h + target_h + pad * 2, w + pad * 2, 3), 248, dtype=np.uint8)
    canvas[:hdr_h, :] = (66, 41, 15)
    canvas[hdr_h + pad : hdr_h + pad + target_h, pad : pad + w] = disp

    sb = cm.get("src_box") or []
    db = cm.get("dst_box") or []
    if len(sb) == 4:
        cv2.rectangle(canvas, (int(pad + sb[0] * f), int(hdr_h + pad + sb[1] * f)), (int(pad + sb[2] * f), int(hdr_h + pad + sb[3] * f)), (105, 150, 5), 3)
    if len(db) == 4:
        cv2.rectangle(canvas, (int(pad + db[0] * f), int(hdr_h + pad + db[1] * f)), (int(pad + db[2] * f), int(hdr_h + pad + db[3] * f)), (38, 38, 220), 3)

    pts_s = cm.get("inlier_pts_src") or []
    pts_d = cm.get("inlier_pts_dst") or []
    step = max(1, len(pts_s) // 20)
    for idx in range(0, min(len(pts_s), len(pts_d)), step):
        p1 = (int(pad + pts_s[idx][0] * f), int(hdr_h + pad + pts_s[idx][1] * f))
        p2 = (int(pad + pts_d[idx][0] * f), int(hdr_h + pad + pts_d[idx][1] * f))
        cv2.line(canvas, p1, p2, (11, 158, 245), 1, cv2.LINE_AA)
        cv2.circle(canvas, p1, 3, (105, 150, 5), -1, cv2.LINE_AA)
        cv2.circle(canvas, p2, 3, (38, 38, 220), -1, cv2.LINE_AA)

    pil_img = Image.fromarray(cv2.cvtColor(canvas, cv2.COLOR_BGR2RGB))
    draw = ImageDraw.Draw(pil_img)
    draw.text((16, 6), f"Intra-Panel Copy-Move: {panel.panel_id} ({cm.get('kind', '')})"[:86], fill=(255, 255, 255), font=_load_font(15, bold=True))
    draw.text((16, 26), f"Inliers: {cm.get('inliers', 0)} | Patch NCC: {cm.get('warp_ncc', 0):.3f} | Angle: {cm.get('angle_deg', 0):+.1f}°", fill=(186, 230, 253), font=_load_font(12))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    pil_img.save(str(out_path), format="PNG")
    return out_path


def render_wb_proof_image(
    panel: ExtractedPanel,
    wb_info: dict[str, Any],
    out_path: Path,
    target_h: int = 260,
) -> Path:
    """Render 3-strip Sherloq-style WB Forensic Plate: Annotated Original | CLAHE Contrast | Inferno False-Color."""
    orig = panel.image_bgr.copy()
    h, w = orig.shape[:2]
    # Mark vertical splice seams & flat patches
    for seam in wb_info.get("splice_seams") or []:
        x = int(seam["x"])
        cv2.line(orig, (x, 0), (x, h - 1), (38, 38, 220), 2)
    for fp in wb_info.get("flat_patches") or []:
        bx = fp["box"]
        cv2.rectangle(orig, (bx[0], bx[1]), (bx[2], bx[3]), (6, 119, 217), 2)

    clahe = render_forensic_filter(panel.image_bgr, "clahe")
    inferno = render_forensic_filter(panel.image_bgr, "false_color")

    d1, _ = _resize_to_height(orig, target_h)
    d2, _ = _resize_to_height(clahe, target_h)
    d3, _ = _resize_to_height(inferno, target_h)

    gap = 12
    pad = 14
    hdr_h = 44
    lbl_h = 22
    tw = d1.shape[1] + d2.shape[1] + d3.shape[1] + gap * 2 + pad * 2
    th = hdr_h + lbl_h + target_h + pad * 2
    canvas = np.full((th, tw, 3), 248, dtype=np.uint8)
    canvas[:hdr_h, :] = (66, 41, 15)

    x1 = pad
    x2 = x1 + d1.shape[1] + gap
    x3 = x2 + d2.shape[1] + gap
    y0 = hdr_h + lbl_h + pad // 2
    canvas[y0 : y0 + target_h, x1 : x1 + d1.shape[1]] = d1
    canvas[y0 : y0 + target_h, x2 : x2 + d2.shape[1]] = d2
    canvas[y0 : y0 + target_h, x3 : x3 + d3.shape[1]] = d3

    pil_img = Image.fromarray(cv2.cvtColor(canvas, cv2.COLOR_BGR2RGB))
    draw = ImageDraw.Draw(pil_img)
    draw.text((14, 11), f"WB / Retouch Forensic Plate: {panel.panel_id}  [{wb_info.get('status', '')}]"[:90], fill=(255, 255, 255), font=_load_font(15, bold=True))
    fl = _load_font(12, bold=True)
    draw.text((x1, hdr_h + 6), "Original + Seam/Patch Markers", fill=(15, 41, 66), font=fl)
    draw.text((x2, hdr_h + 6), "CLAHE Forensic Contrast", fill=(15, 41, 66), font=fl)
    draw.text((x3, hdr_h + 6), "Inferno False-Color Inspection", fill=(15, 41, 66), font=fl)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    pil_img.save(str(out_path), format="PNG")
    return out_path


def render_spectra_proof_image(spec: dict[str, Any], out_path: Path) -> Path:
    """Render normalized vector spectrum clone overlay chart using Pillow."""
    w, h = 1100, 420
    img = Image.new("RGB", (w, h), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    navy = (15, 41, 66)
    crimson = (220, 38, 38)
    slate = (100, 116, 139)

    draw.rectangle([0, 0, w, 54], fill=navy)
    draw.text(
        (22, 10),
        f"PDF Vector Spectra Clone: {spec['curve_a_id']} vs {spec['curve_b_id']}  [{spec['kind']}]",
        fill=(255, 255, 255),
        font=_load_font(17, bold=True),
    )
    draw.text(
        (22, 32),
        f"Shape Pearson r = {spec['shape_r']:.4f}  |  Detrended Noise NCC = {spec['detrended_ncc']:.4f}  |  Scale = {spec['scale_ratio']:.2f}x  |  Shift = {spec['vertical_shift_pt']:+.1f}pt",
        fill=(186, 230, 253),
        font=_load_font(13),
    )

    sa = spec.get("series_a") or []
    sb = spec.get("series_b") or []
    x0, y0, x1, y1 = 64, 82, w - 34, h - 46
    draw.rectangle([x0, y0, x1, y1], fill=(250, 252, 255), outline=(203, 213, 225), width=1)
    for frac in (0.25, 0.5, 0.75):
        yy = y1 - frac * (y1 - y0)
        draw.line([(x0, yy), (x1, yy)], fill=(226, 232, 240), width=1)

    def _to_pts(series: list[float], y_offset_px: float = 0.0) -> list[tuple[float, float]]:
        n = max(2, len(series))
        pts = []
        for i, v in enumerate(series):
            px = x0 + (i / (n - 1)) * (x1 - x0)
            py = y1 - 14 - float(v) * (y1 - y0 - 28) + y_offset_px
            pts.append((px, py))
        return pts

    if len(sa) >= 2:
        draw.line(_to_pts(sa, 0.0), fill=navy, width=3)
    if len(sb) >= 2:
        # Slight 3px offset so identical curves remain visually distinguishable
        draw.line(_to_pts(sb, -3.0), fill=crimson, width=2)

    draw.text((x1 - 240, y0 + 10), f"— {spec['curve_a_id']} (Normalized)", fill=navy, font=_load_font(13, bold=True))
    draw.text((x1 - 240, y0 + 30), f"— {spec['curve_b_id']} (+3px visual offset)", fill=crimson, font=_load_font(13, bold=True))
    draw.text((64, h - 28), "Normalized x-axis [0.0 -> 1.0]  |  FigCloneChecker Vector Spectra Forensics", fill=slate, font=_load_font(12))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(str(out_path), format="PNG")
    return out_path


def _align_wb_strip_b_to_a(strip_a_bgr: np.ndarray, strip_b_bgr: np.ndarray, match: dict[str, Any], target_h: int = 110) -> tuple[np.ndarray, np.ndarray]:
    """Produce geometrically aligned (Strip A, Transformed Strip B) BGR images for proof & interactive overlay slider."""
    ha, wa = strip_a_bgr.shape[:2]
    new_w = max(240, min(920, int(round(wa * (target_h / float(max(1, ha)))))))
    disp_a = cv2.resize(strip_a_bgr, (new_w, target_h), interpolation=cv2.INTER_CUBIC if ha < target_h else cv2.INTER_AREA)

    b_tf = strip_b_bgr.copy()
    fc = match.get("flip_code", "EXACT_REUSE")
    if fc == "MIRROR_H":
        b_tf = cv2.flip(b_tf, 1)
    elif fc == "MIRROR_V":
        b_tf = cv2.flip(b_tf, 0)
    elif fc == "ROTATED_180":
        b_tf = cv2.rotate(b_tf, cv2.ROTATE_180)
    if match.get("inverted"):
        b_tf = 255 - b_tf

    if match.get("mode") == "FULL_STRIP":
        disp_b = cv2.resize(b_tf, (new_w, target_h), interpolation=cv2.INTER_CUBIC if b_tf.shape[0] < target_h else cv2.INTER_AREA)
        # Apply sub-strip registration shift scaled from norm_h=44 -> target_h
        scale_f = target_h / 44.0
        dx = float(match.get("shift_x", 0)) * scale_f
        dy = float(match.get("shift_y", 0)) * scale_f
        m_shift = np.array([[1.0, 0.0, dx], [0.0, 1.0, dy]], dtype=np.float32)
        warped_b = cv2.warpAffine(disp_b, m_shift, (new_w, target_h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(15, 23, 42))
        return disp_a, warped_b

    # Partial multi-lane splice: align Strip B proportionally to height and shift matched crop onto Strip A
    hb, wb = b_tf.shape[:2]
    bw_scaled = max(120, int(round(wb * (target_h / float(max(1, hb))))))
    b_scaled = cv2.resize(b_tf, (bw_scaled, target_h), interpolation=cv2.INTER_CUBIC if hb < target_h else cv2.INTER_AREA)
    scale_f = target_h / 44.0
    dx = float(match.get("shift_x", 0)) * scale_f
    dy = float(match.get("shift_y", 0)) * scale_f
    m_shift = np.array([[1.0, 0.0, dx], [0.0, 1.0, dy]], dtype=np.float32)
    warped_b = cv2.warpAffine(b_scaled, m_shift, (new_w, target_h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(15, 23, 42))
    return disp_a, warped_b


def render_wb_strip_proof_image(
    strip_a: Any,
    strip_b: Any,
    match: dict[str, Any],
    out_path: Path,
    base_a_path: Path | None = None,
    warped_b_path: Path | None = None,
) -> Path:
    """Render 3-row WB/RT-PCR Strip Clone Forensic Plate: Strip A | Aligned Strip B | Inferno Abs-Diff Map,
    plus export aligned (base_a, warped_b) PNGs for interactive Overlay Slider & Split-Curtain Wiper.
    """
    disp_a, warped_b = _align_wb_strip_b_to_a(strip_a.image_bgr, strip_b.image_bgr, match, target_h=110)
    if base_a_path is not None:
        _save_bgr_png(disp_a, base_a_path)
    if warped_b_path is not None:
        _save_bgr_png(warped_b, warped_b_path)

    h, w = disp_a.shape[:2]
    ga = cv2.cvtColor(disp_a, cv2.COLOR_BGR2GRAY).astype(np.float32)
    gb = cv2.cvtColor(warped_b, cv2.COLOR_BGR2GRAY).astype(np.float32)
    # Normalize intensity before diff so brightness-tweaked clones still show dark-blue zero-error bands
    ga_n = (ga - ga.mean()) / max(1.0, float(ga.std()))
    gb_n = (gb - gb.mean()) / max(1.0, float(gb.std()))
    diff_u8 = np.clip(np.abs(ga_n - gb_n) * 95.0, 0, 255).astype(np.uint8)
    diff_vis = cv2.applyColorMap(diff_u8, cv2.COLORMAP_INFERNO)

    # Draw red overlap boxes on disp_a and warped_b
    ba_draw = disp_a.copy()
    bb_draw = warped_b.copy()
    box_a = match.get("box_a_norm") or []
    if len(box_a) == 4:
        sf = h / 44.0
        p1 = (max(1, int(box_a[0] * sf)), max(1, int(box_a[1] * sf)))
        p2 = (min(w - 2, int(box_a[2] * sf)), min(h - 2, int(box_a[3] * sf)))
        cv2.rectangle(ba_draw, p1, p2, (38, 38, 220), 2)
        cv2.rectangle(bb_draw, p1, p2, (38, 38, 220), 2)

    hdr_h = 48
    lbl_h = 22
    pad = 16
    gap = 10
    canvas_w = max(620, w + pad * 2)
    canvas_h = hdr_h + pad + 3 * (lbl_h + h) + 2 * gap + pad
    canvas = np.full((canvas_h, canvas_w, 3), 248, dtype=np.uint8)
    canvas[:hdr_h, :] = (66, 41, 15)

    x0 = (canvas_w - w) // 2
    y1 = hdr_h + pad + lbl_h
    y2 = y1 + h + gap + lbl_h
    y3 = y2 + h + gap + lbl_h
    canvas[y1 : y1 + h, x0 : x0 + w] = ba_draw
    canvas[y2 : y2 + h, x0 : x0 + w] = bb_draw
    canvas[y3 : y3 + h, x0 : x0 + w] = diff_vis

    pil_img = Image.fromarray(cv2.cvtColor(canvas, cv2.COLOR_BGR2RGB))
    draw = ImageDraw.Draw(pil_img)
    draw.text(
        (16, 6),
        f"WB / Gel Strip Clone: {strip_a.strip_id}  vs  {strip_b.strip_id}   |   {match.get('transform', '')}"[:94],
        fill=(255, 255, 255),
        font=_load_font(15, bold=True),
    )
    draw.text(
        (16, 26),
        f"Dense 2D NCC: {match.get('ncc_raw', 0):.3f}  |  Band-Contour & Grain Detail NCC: {match.get('ncc_detail', 0):.3f}  |  Conf: {match.get('confidence', 0)}%",
        fill=(186, 230, 253),
        font=_load_font(12),
    )
    fl = _load_font(12, bold=True)
    draw.text((x0, y1 - lbl_h + 3), f"1. Reference Strip A: {strip_a.strip_id} ({strip_a.width}×{strip_a.height}px)", fill=(15, 41, 66), font=fl)
    draw.text((x0, y2 - lbl_h + 3), f"2. Registered Strip B: {strip_b.strip_id} ({match.get('transform', '')})", fill=(185, 28, 28), font=fl)
    draw.text((x0, y3 - lbl_h + 3), "3. Normalized Pixel Abs-Diff Heatmap (Darker = Identical Pixel Profile)", fill=(15, 41, 66), font=fl)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    pil_img.save(str(out_path), format="PNG")
    return out_path
