#!/usr/bin/env python3
"""FigClone-Bench-26 — Public, 100% offline, copyright-free 26-case image & spectra forensics benchmark.

Inspired by `phillipecardenuto/rsiil` synthetic compound-figure benchmarking:
  - 11 Authentic Negative Controls (MUST return NORMAL -> 0.0% FPR):
      F01..F06, F19: Core microscopy, fluorescence, WB, compound PDF, XRD, similar cells, narrow WBs
      F23: Overview histology with drawn ROI callout box + 2.3x magnified inset directly below
      F24: Pastel-gradient mechanism schematic containing repeated vector icons (0 Copy-Move FP)
      F25: 2-page PDF with Page-1 Graphical Abstract repeated as Page-2 Figure 1 Schematic
      F26: Same-FOV SEM + EDS elemental maps (Merge, C, O) + thick-black-framed WB stack
  - 15 True-Positive Forgery Scenarios (MUST be caught):
      F07..F18, F20..F22: Exact, rotated, flipped, unmarked crop+rescale, color-swap, Copy-Move,
                          WB splice, XRD/FTIR vector clones, narrow WB/RT-PCR, small dim fluoro
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import time
from typing import Any

import cv2
import numpy as np
import pymupdf

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from figcheck.extractor import ExtractedFigureDoc, ExtractedPanel, extract_figures_from_file
from figcheck.pipeline import run_pipeline
from tests.test_core import add_scale_bar_and_tag, make_bio_texture, make_western_blot


def _rotate_crop_keep(img: np.ndarray, angle_deg: float) -> np.ndarray:
    """Rotate image around center and crop interior square without black borders."""
    h, w = img.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2.0, h / 2.0), angle_deg, 1.0)
    rot = cv2.warpAffine(img, m, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT)
    margin = int(min(h, w) * 0.14)
    return rot[margin : h - margin, margin : w - margin]


def _make_xrd_curve(xs: np.ndarray, peaks: list[tuple[float, float, float]], noise_seed: int, base_y: float) -> np.ndarray:
    rng = np.random.default_rng(noise_seed)
    y = np.full_like(xs, base_y, dtype=np.float64)
    for center, amp, width in peaks:
        y -= amp * np.exp(-((xs - center) / width) ** 2)
    y += rng.normal(0, 2.0, len(xs))
    return y


def _draw_curve(page: Any, xs: np.ndarray, ys: np.ndarray, color: tuple[float, float, float]) -> None:
    sh = page.new_shape()
    for k in range(len(xs) - 1):
        sh.draw_line(pymupdf.Point(float(xs[k]), float(ys[k])), pymupdf.Point(float(xs[k + 1]), float(ys[k + 1])))
    sh.finish(color=color, width=1.2)
    sh.commit()


def _make_narrow_wb(seed: int, dark_bg: bool = False) -> np.ndarray:
    rng = np.random.default_rng(seed)
    h, w = 36, 380
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    bg = (
        np.full((h, w), 14.0, dtype=np.float32) + rng.normal(0, 3.0, (h, w)).astype(np.float32)
        if dark_bg
        else np.full((h, w), 218.0, dtype=np.float32) + rng.normal(0, 4.5, (h, w)).astype(np.float32)
    )
    for lane in range(6):
        cx = 36 + lane * 60 + float(rng.uniform(-4, 4))
        cy = 18 + float(rng.uniform(-2.5, 2.5))
        amp = float(rng.uniform(85, 165))
        sx, sy = float(rng.uniform(10, 16)), float(rng.uniform(4.0, 6.5))
        blob = amp * np.exp(-(((xx - cx) ** 2) / (2 * sx * sx) + ((yy - cy) ** 2) / (2 * sy * sy)))
        bg = (bg + blob) if dark_bg else (bg - blob)
    return cv2.cvtColor(np.clip(bg, 0, 255).astype(np.uint8), cv2.COLOR_GRAY2BGR)


def _make_doc_from_panels(doc_id: str, imgs: list[tuple[str, np.ndarray, str]]) -> ExtractedFigureDoc:
    panels = [
        ExtractedPanel(pid, doc_id, "<synthetic>", 1, pid, idx, im.shape[1], im.shape[0], im, kind)
        for idx, (pid, im, kind) in enumerate(imgs, 1)
    ]
    return ExtractedFigureDoc(doc_id=doc_id, source_path="<synthetic>", file_type="png", panels=panels, raw_image_count=len(panels))


def _build_cases(tdir: Path) -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []

    # --- 6 AUTHENTIC NEGATIVE CONTROLS ---
    # F01: 4 independent microscopy panels with identical 100 um scale bars & a/b/c/d tags
    cases.append({
        "id": "F01_auth_microscopy_bars",
        "category": "Authentic (Scale-Bar Mask Guard)",
        "expected_anomaly": False,
        "doc": _make_doc_from_panels("F01", [
            (f"Fig1_{ch}", add_scale_bar_and_tag(make_bio_texture(100 + i, (340, 340)), ch), "microscopy_like")
            for i, ch in enumerate(["a", "b", "c", "d"])
        ]),
    })

    # F02: 3 independent fluorescence panels
    cases.append({
        "id": "F02_auth_fluorescence",
        "category": "Authentic (Fluorescence Panels)",
        "expected_anomaly": False,
        "doc": _make_doc_from_panels("F02", [
            ("Fluoro_A", make_bio_texture(110, (340, 340), fluorescence_channel=1), "microscopy_like"),
            ("Fluoro_B", make_bio_texture(111, (340, 340), fluorescence_channel=2), "microscopy_like"),
            ("Fluoro_C", make_bio_texture(112, (340, 340), fluorescence_channel=0), "microscopy_like"),
        ]),
    })

    # F03: Authentic Western Blot
    cases.append({
        "id": "F03_auth_western_blot",
        "category": "Authentic (Clean Western Blot)",
        "expected_anomaly": False,
        "doc": _make_doc_from_panels("F03", [
            ("WB_Actin", make_western_blot(120, add_splice=False, add_flat_patch=False), "western_blot_like"),
            ("WB_Target", make_western_blot(121, add_splice=False, add_flat_patch=False), "western_blot_like"),
        ]),
    })

    # F04: Authentic compound 4-panel PDF figure
    p4_pdf = tdir / "F04_compound.pdf"
    canvas = np.full((520, 520, 3), 255, dtype=np.uint8)
    coords = [(12, 12), (12, 268), (268, 12), (268, 268)]
    for idx, (y0, x0) in enumerate(coords):
        canvas[y0 : y0 + 240, x0 : x0 + 240] = make_bio_texture(130 + idx, (240, 240))
    _, png_b = cv2.imencode(".png", canvas)
    pd = pymupdf.open()
    pg = pd.new_page()
    pg.insert_image(pymupdf.Rect(50, 50, 530, 530), stream=png_b.tobytes())
    pd.save(p4_pdf)
    pd.close()
    cases.append({
        "id": "F04_auth_compound_pdf",
        "category": "Authentic (Compound PDF Split)",
        "expected_anomaly": False,
        "doc": extract_figures_from_file(p4_pdf),
    })

    # F05: Authentic multi-curve XRD vector PDF (4 distinct materials + axes box)
    p5_pdf = tdir / "F05_auth_xrd.pdf"
    pd = pymupdf.open()
    pg = pd.new_page(width=595, height=842)
    # Draw plot axes frame
    pg.draw_rect(pymupdf.Rect(70, 120, 520, 620), color=(0, 0, 0), width=1.0)
    xs = np.linspace(80.0, 510.0, 130)
    peak_sets = [
        [(160, 60, 12), (290, 45, 16), (410, 30, 10)],
        [(195, 55, 18), (345, 70, 11), (460, 40, 14)],
        [(130, 50, 15), (245, 65, 9), (380, 50, 20)],
        [(220, 48, 10), (315, 38, 12), (440, 72, 13)],
    ]
    colors = [(0.1, 0.2, 0.5), (0.8, 0.1, 0.1), (0.05, 0.55, 0.35), (0.5, 0.2, 0.6)]
    for k in range(4):
        ys = _make_xrd_curve(xs, peak_sets[k], 140 + k, 580.0 - k * 110.0)
        _draw_curve(pg, xs, ys, colors[k])
    pd.save(p5_pdf)
    pd.close()
    cases.append({
        "id": "F05_auth_xrd_spectra",
        "category": "Authentic (4 Distinct XRD Curves)",
        "expected_anomaly": False,
        "doc": extract_figures_from_file(p5_pdf),
    })

    # F06: Two independent dense cell clusters (tests MAGSAC++ geometric gate)
    cases.append({
        "id": "F06_auth_similar_texture",
        "category": "Authentic (Similar Cell Texture)",
        "expected_anomaly": False,
        "doc": _make_doc_from_panels("F06", [
            ("Cells_Ctrl", make_bio_texture(150, (380, 380)), "microscopy_like"),
            ("Cells_Treat", make_bio_texture(151, (380, 380)), "microscopy_like"),
        ]),
    })

    # --- 12 TRUE-POSITIVE FORGERY SCENARIOS ---
    # F07: Exact duplicate reuse
    im7 = make_bio_texture(201, (340, 340))
    cases.append({
        "id": "F07_exact_duplicate",
        "category": "Forgery (Exact Reuse)",
        "expected_anomaly": True,
        "doc": _make_doc_from_panels("F07", [("Fig1A", im7, "microscopy_like"), ("Fig3B", im7.copy(), "microscopy_like")]),
    })

    # F08: Arbitrary-angle (37°) rotated reuse
    im8 = make_bio_texture(202, (380, 380))
    cases.append({
        "id": "F08_rotated_37deg",
        "category": "Forgery (Rotated 37° Reuse)",
        "expected_anomaly": True,
        "doc": _make_doc_from_panels("F08", [("Fig1A", im8, "microscopy_like"), ("Fig2C", _rotate_crop_keep(im8, 37.0), "microscopy_like")]),
    })

    # F09: Horizontal mirror flip
    im9 = make_bio_texture(203, (350, 350))
    cases.append({
        "id": "F09_mirror_horizontal",
        "category": "Forgery (Horizontal Flip)",
        "expected_anomaly": True,
        "doc": _make_doc_from_panels("F09", [("Ctrl", im9, "microscopy_like"), ("Treat", cv2.flip(im9, 1), "microscopy_like")]),
    })

    # F10: Vertical mirror flip
    im10 = make_bio_texture(204, (350, 350))
    cases.append({
        "id": "F10_mirror_vertical",
        "category": "Forgery (Vertical Flip)",
        "expected_anomaly": True,
        "doc": _make_doc_from_panels("F10", [("Day1", im10, "microscopy_like"), ("Day7", cv2.flip(im10, 0), "microscopy_like")]),
    })

    # F11: Local 65% crop + 1.3x rescale + shift
    im11 = make_bio_texture(205, (400, 400))
    crop11 = cv2.resize(im11[50:310, 70:330], (338, 338), interpolation=cv2.INTER_CUBIC)
    cases.append({
        "id": "F11_crop_rescale_shift",
        "category": "Forgery (Crop + 1.3x Zoom)",
        "expected_anomaly": True,
        "doc": _make_doc_from_panels("F11", [("Overview", im11, "microscopy_like"), ("ZoomGroup", crop11, "microscopy_like")]),
    })

    # F12: Fluorescence green -> red channel swap + brightness boost
    im12_g = make_bio_texture(206, (350, 350), fluorescence_channel=1)
    im12_r = np.zeros_like(im12_g)
    im12_r[:, :, 2] = np.clip(im12_g[:, :, 1].astype(np.float32) * 1.18 + 10, 0, 255).astype(np.uint8)
    cases.append({
        "id": "F12_fluoro_color_swap",
        "category": "Forgery (Fluorescence Color Swap)",
        "expected_anomaly": True,
        "doc": _make_doc_from_panels("F12", [("GFP_Green", im12_g, "microscopy_like"), ("RFP_Red", im12_r, "microscopy_like")]),
    })

    # F13: Intra-panel translated Copy-Move
    im13 = make_bio_texture(207, (440, 440))
    im13_cm = im13.copy()
    im13_cm[245:375, 250:380] = im13[45:175, 50:180]
    cases.append({
        "id": "F13_intra_copymove_shift",
        "category": "Forgery (Intra Copy-Move Shift)",
        "expected_anomaly": True,
        "doc": _make_doc_from_panels("F13", [("Micro_Panel", im13_cm, "microscopy_like")]),
    })

    # F14: Intra-panel rotated (28°) Copy-Move
    im14 = make_bio_texture(208, (460, 460))
    im14_cm = im14.copy()
    src_patch = im14[30:190, 30:190].copy()
    rot_patch = _rotate_crop_keep(src_patch, 28.0)
    rh, rw = rot_patch.shape[:2]
    im14_cm[260 : 260 + rh, 270 : 270 + rw] = rot_patch
    cases.append({
        "id": "F14_intra_copymove_rot",
        "category": "Forgery (Intra Copy-Move Rotated)",
        "expected_anomaly": True,
        "doc": _make_doc_from_panels("F14", [("Micro_RotCM", im14_cm, "microscopy_like")]),
    })

    # F15: Western Blot vertical splice seam + flat background patch
    wb15 = make_western_blot(209, add_splice=True, add_flat_patch=True)
    cases.append({
        "id": "F15_wb_splice_retouch",
        "category": "Forgery (WB Splice + Flat Patch)",
        "expected_anomaly": True,
        "doc": _make_doc_from_panels("F15", [("WB_Edited", wb15, "western_blot_like")]),
    })

    # F16: PDF vector XRD spectrum vertical-shift clone
    p16_pdf = tdir / "F16_xrd_shift.pdf"
    pd = pymupdf.open()
    pg = pd.new_page(width=595, height=842)
    y_a = _make_xrd_curve(xs, [(180, 65, 13), (310, 50, 15), (435, 38, 11)], 210, 560.0)
    y_b = y_a - 110.0  # Exact vertical shift + new color
    y_c = _make_xrd_curve(xs, [(145, 55, 14), (270, 62, 12), (390, 42, 16)], 211, 330.0)
    _draw_curve(pg, xs, y_a, (0.06, 0.16, 0.26))
    _draw_curve(pg, xs, y_b, (0.86, 0.15, 0.15))
    _draw_curve(pg, xs, y_c, (0.05, 0.55, 0.35))
    pd.save(p16_pdf)
    pd.close()
    cases.append({
        "id": "F16_xrd_shifted_clone",
        "category": "Forgery (XRD Shifted Vector Clone)",
        "expected_anomaly": True,
        "doc": extract_figures_from_file(p16_pdf),
    })

    # F17: PDF vector FTIR spectrum linear-rescale (1.3x) + shift clone
    p17_pdf = tdir / "F17_ftir_scaled.pdf"
    pd = pymupdf.open()
    pg = pd.new_page(width=595, height=842)
    y_base = _make_xrd_curve(xs, [(160, 45, 11), (265, 58, 16), (370, 35, 10), (455, 52, 12)], 212, 560.0)
    y_scaled = 360.0 + (y_base - 560.0) * 1.32
    _draw_curve(pg, xs, y_base, (0.1, 0.25, 0.6))
    _draw_curve(pg, xs, y_scaled, (0.8, 0.3, 0.05))
    pd.save(p17_pdf)
    pd.close()
    cases.append({
        "id": "F17_ftir_scaled_clone",
        "category": "Forgery (FTIR Scaled Vector Clone)",
        "expected_anomaly": True,
        "doc": extract_figures_from_file(p17_pdf),
    })

    # F18: End-to-End 2-page PDF manuscript (clean Fig 1 + tampered Fig 2 reusing rotated/flipped panel + shifted XRD)
    p18_pdf = tdir / "F18_manuscript.pdf"
    pd = pymupdf.open()
    pg1 = pd.new_page(width=595, height=842)

    m1 = make_bio_texture(220, (260, 260))
    m2 = make_bio_texture(221, (260, 260))
    m3 = make_bio_texture(222, (260, 260))
    m4 = make_bio_texture(223, (260, 260))
    fig1 = np.full((550, 550, 3), 255, dtype=np.uint8)
    fig1[10:270, 10:270] = m1
    fig1[10:270, 280:540] = m2
    fig1[280:540, 10:270] = m3
    fig1[280:540, 280:540] = m4
    _, b1 = cv2.imencode(".png", fig1)
    pg1.insert_image(pymupdf.Rect(50, 60, 540, 550), stream=b1.tobytes())

    # Page 2: Figure 2 reuses horizontally flipped + rotated m2 alongside a fresh panel + shifted XRD pair
    pg2 = pd.new_page(width=595, height=842)
    m_fresh = make_bio_texture(224, (260, 260))
    m2_forged = cv2.flip(cv2.rotate(m2, cv2.ROTATE_90_CLOCKWISE), 1)
    fig2 = np.full((280, 550, 3), 255, dtype=np.uint8)
    fig2[10:270, 10:270] = m_fresh
    fig2[10:270, 280:540] = m2_forged
    _, b2 = cv2.imencode(".png", fig2)
    pg2.insert_image(pymupdf.Rect(50, 60, 540, 310), stream=b2.tobytes())

    yx1 = _make_xrd_curve(xs, [(175, 58, 13), (320, 66, 15), (440, 40, 10)], 225, 680.0)
    yx2 = yx1 - 100.0
    _draw_curve(pg2, xs, yx1, (0.06, 0.16, 0.26))
    _draw_curve(pg2, xs, yx2, (0.85, 0.12, 0.12))
    pd.save(p18_pdf)
    pd.close()

    cases.append({
        "id": "F18_e2e_2page_pdf",
        "category": "End-to-End PDF (Cross-Page + XRD)",
        "expected_anomaly": True,
        "doc": extract_figures_from_file(p18_pdf),
        "e2e_check": True,
    })

    # --- P0 + P1 BENCHMARK EXPANSION (F19–F22) ---
    # F19: Authentic Negative Control — 3 independent honest narrow WB loading controls (380x36 px) -> MUST be NORMAL!
    p19_png = tdir / "F19_auth_narrow_wb.png"
    st19 = np.full((180, 440, 3), 255, dtype=np.uint8)
    st19[14:50, 30:410] = _make_narrow_wb(240, dark_bg=False)
    st19[68:104, 30:410] = _make_narrow_wb(241, dark_bg=False)
    st19[122:158, 30:410] = _make_narrow_wb(242, dark_bg=False)
    cv2.imwrite(str(p19_png), st19)
    cases.append({
        "id": "F19_auth_narrow_wb_stack",
        "category": "Authentic (3 Independent Narrow WBs)",
        "expected_anomaly": False,
        "doc": extract_figures_from_file(p19_png),
    })

    # F20: P0 Forgery — Stacked narrow WB figure with H-flipped & brightness-tweaked loading control reuse
    p20_png = tdir / "F20_narrow_wb_hflip.png"
    wb_a = _make_narrow_wb(250, dark_bg=False)
    wb_b = _make_narrow_wb(251, dark_bg=False)
    wb_clone = np.clip(cv2.flip(wb_a, 1).astype(np.float32) * 0.90 + 16, 0, 255).astype(np.uint8)
    st20 = np.full((180, 440, 3), 255, dtype=np.uint8)
    st20[14:50, 30:410] = wb_a
    st20[68:104, 30:410] = wb_b
    st20[122:158, 30:410] = wb_clone
    cv2.imwrite(str(p20_png), st20)
    cases.append({
        "id": "F20_p0_narrow_wb_clone",
        "category": "Forgery (P0 Narrow WB H-Flip)",
        "expected_anomaly": True,
        "doc": extract_figures_from_file(p20_png),
    })

    # F21: P0 Forgery — Dark-background RT-PCR agarose gel stack with 180°-rotated strip reuse
    p21_png = tdir / "F21_rtpcr_gel_rot180.png"
    g_a = _make_narrow_wb(260, dark_bg=True)
    g_b = _make_narrow_wb(261, dark_bg=True)
    g_clone = cv2.rotate(g_a, cv2.ROTATE_180)
    st21 = np.full((180, 440, 3), 255, dtype=np.uint8)
    st21[14:50, 30:410] = g_a
    st21[68:104, 30:410] = g_b
    st21[122:158, 30:410] = g_clone
    cv2.imwrite(str(p21_png), st21)
    cases.append({
        "id": "F21_p0_rtpcr_gel_rot180",
        "category": "Forgery (P0 RT-PCR Gel Rot-180)",
        "expected_anomaly": True,
        "doc": extract_figures_from_file(p21_png),
    })

    # F22: P1 Forgery — Small 120x84 dark GFP stacked on brightfield (0px gap!) + 1px fine-seam compound split
    p22_png = tdir / "F22_small_fluoro_1px.png"
    fl_s1 = make_bio_texture(270, (84, 120), fluorescence_channel=1)
    bf_s1 = make_bio_texture(271, (84, 120))
    bf_s2 = make_bio_texture(272, (84, 120))
    col1 = np.vstack([fl_s1, bf_s1])
    col2 = np.vstack([cv2.flip(fl_s1, 1), bf_s2])
    # 1px razor-thin white divider between col1 & col2!
    seam1px = np.full((col1.shape[0], 1, 3), 255, dtype=np.uint8)
    cv2.imwrite(str(p22_png), np.hstack([col1, seam1px, col2]))
    cases.append({
        "id": "F22_p1_small_fluoro_1px",
        "category": "Forgery (P1 Small Fluoro + 1px Seam)",
        "expected_anomaly": True,
        "doc": extract_figures_from_file(p22_png),
    })

    # --- v1.3.0 ANTI-FP NEGATIVE CONTROLS (F23–F26) ---
    # F23: Authentic Overview (with drawn ROI callout box) + 2.3x magnified inset directly below in same compound figure
    p23_png = tdir / "F23_auth_zoom_callout.png"
    ov23 = make_bio_texture(280, (280, 280))
    zm23 = cv2.resize(ov23[75:195, 80:200], (280, 280), interpolation=cv2.INTER_CUBIC)
    ov23_box = ov23.copy()
    cv2.rectangle(ov23_box, (80, 75), (200, 195), (12, 12, 12), 3)
    c23 = np.full((600, 320, 3), 255, dtype=np.uint8)
    c23[12:292, 20:300] = ov23_box
    c23[308:588, 20:300] = zm23
    cv2.imwrite(str(p23_png), c23)
    cases.append({
        "id": "F23_auth_zoom_inset_callout",
        "category": "Authentic (Zoom-In Callout Inset)",
        "expected_anomaly": False,
        "doc": extract_figures_from_file(p23_png),
    })

    # F24: Authentic pastel-gradient mechanism schematic containing repeated vector icons (must NOT trigger Copy-Move!)
    p24_png = tdir / "F24_auth_pastel_schematic.png"
    sh24, sw24 = 380, 620
    gx24 = np.linspace(0.0, 1.0, sw24, dtype=np.float32)[None, :]
    sch24 = np.stack([
        np.repeat(236.0 - 52.0 * gx24, sh24, axis=0),
        np.repeat(216.0 - 16.0 * gx24, sh24, axis=0),
        np.repeat(188.0 + 58.0 * gx24, sh24, axis=0),
    ], axis=2).astype(np.uint8)
    for cx in (160, 440):
        cv2.circle(sch24, (cx, 190), 58, (145, 190, 238), -1, cv2.LINE_AA)
        cv2.circle(sch24, (cx, 190), 58, (55, 75, 105), 2, cv2.LINE_AA)
        cv2.ellipse(sch24, (cx - 14, 182), (18, 11), 25, 0, 360, (85, 125, 225), -1, cv2.LINE_AA)
        cv2.ellipse(sch24, (cx + 16, 196), (15, 9), -30, 0, 360, (185, 95, 115), -1, cv2.LINE_AA)
    cv2.imwrite(str(p24_png), sch24)
    cases.append({
        "id": "F24_auth_pastel_schematic_icons",
        "category": "Authentic (Pastel Mechanism Schematic)",
        "expected_anomaly": False,
        "doc": extract_figures_from_file(p24_png),
    })

    # F25: Authentic 2-page PDF with Page-1 Graphical Abstract (beside Abstract) repeated as Page-2 Figure 1 Schematic
    p25_pdf = tdir / "F25_auth_ga_repeat.pdf"
    pd25 = pymupdf.open()
    pg25_1 = pd25.new_page(width=595, height=842)
    pg25_1.insert_text((50, 110), "Abstract\nBioactive microspheres accelerate osteogenesis and angiogenesis.", fontsize=11)
    _, enc25 = cv2.imencode(".png", sch24)
    pg25_1.insert_image(pymupdf.Rect(310, 100, 545, 245), stream=enc25.tobytes())
    pg25_2 = pd25.new_page(width=595, height=842)
    pg25_2.insert_image(pymupdf.Rect(75, 70, 520, 345), stream=enc25.tobytes())
    pg25_2.insert_text((75, 370), "Figure 1 Schematic diagram. (A) Fabrication and therapeutic mechanism.", fontsize=10)
    pd25.save(p25_pdf)
    pd25.close()
    cases.append({
        "id": "F25_auth_ga_cross_page_pdf",
        "category": "Authentic (Page-1 GA <-> Fig1 Schematic)",
        "expected_anomaly": False,
        "doc": extract_figures_from_file(p25_pdf),
    })

    # F26: Authentic Same-FOV SEM + EDS Elemental Mapping (SEM, Merge, C red, O cyan) + thick-black-framed WB stack
    p26_png = tdir / "F26_auth_sem_eds_wb.png"
    base_sem_bgr = make_bio_texture(290, (220, 220))
    sem_g = cv2.cvtColor(base_sem_bgr, cv2.COLOR_BGR2GRAY)
    sem_panel = cv2.cvtColor(sem_g, cv2.COLOR_GRAY2BGR)
    eds_c = np.zeros((220, 220, 3), dtype=np.uint8)
    eds_c[:, :, 2] = sem_g  # pure red C map
    eds_o = np.zeros((220, 220, 3), dtype=np.uint8)
    eds_o[:, :, 0] = sem_g  # pure cyan O map
    eds_o[:, :, 1] = sem_g
    eds_merge = np.stack([
        np.clip(sem_g * 0.5 + 35, 0, 255).astype(np.uint8),
        np.clip(sem_g * 0.75, 0, 255).astype(np.uint8),
        np.clip(sem_g * 0.95, 0, 255).astype(np.uint8),
    ], axis=2)

    def _framed_wb(seed: int) -> np.ndarray:
        raw = cv2.cvtColor(_make_narrow_wb(seed, dark_bg=False), cv2.COLOR_BGR2GRAY)
        return cv2.cvtColor(cv2.copyMakeBorder(raw, 7, 7, 7, 7, cv2.BORDER_CONSTANT, value=6), cv2.COLOR_GRAY2BGR)

    c26 = np.full((660, 500, 3), 255, dtype=np.uint8)
    c26[14:234, 20:240] = eds_merge
    c26[14:234, 260:480] = eds_c
    c26[248:468, 20:240] = sem_panel
    c26[248:468, 260:480] = eds_o
    c26[492:542, 50:444] = _framed_wb(291)
    c26[554:604, 50:444] = _framed_wb(292)
    cv2.imwrite(str(p26_png), c26)
    cases.append({
        "id": "F26_auth_sem_eds_and_framed_wb",
        "category": "Authentic (SEM+EDS + Thick-Framed WBs)",
        "expected_anomaly": False,
        "doc": extract_figures_from_file(p26_png),
    })

    # --- v1.4.0 REAL-PROOF HARDENING NEGATIVE CONTROLS (F27–F30) ---
    # F27: Authentic confluent 3-channel RGB fluorescence triad + white scale bars + touching 0-px strip
    p27_png = tdir / "F27_auth_confluent_fluoro_triad.png"
    fg27 = np.clip(make_bio_texture(301, (220, 220), fluorescence_channel=1).astype(np.int32) * 2, 0, 255).astype(np.uint8)
    fb27 = np.clip(make_bio_texture(302, (220, 220), fluorescence_channel=0).astype(np.int32) * 2, 0, 255).astype(np.uint8)
    fr27 = make_bio_texture(303, (220, 220), fluorescence_channel=2)
    fm27 = np.clip(fg27.astype(np.int32) + fb27.astype(np.int32) + fr27.astype(np.int32), 0, 255).astype(np.uint8)
    for im in (fg27, fb27, fm27):
        cv2.rectangle(im, (148, 196), (208, 204), (255, 255, 255), -1)
    cv2.imwrite(str(p27_png), np.hstack([fg27, fb27, fm27]))
    cases.append({
        "id": "F27_auth_confluent_fluoro_triad",
        "category": "Authentic (Confluent RGB Triad + 0px Seam)",
        "expected_anomaly": False,
        "doc": extract_figures_from_file(p27_png),
    })

    # F28: Authentic dark fluorescence panels sharing centered white top title banner + benchtop mm ruler
    p28_png = tdir / "F28_auth_banner_and_ruler.png"
    b28_1 = make_bio_texture(310, (240, 280), fluorescence_channel=1)
    b28_2 = make_bio_texture(311, (240, 280), fluorescence_channel=1)
    for im in (b28_1, b28_2):
        cv2.putText(im, "Control+Hydrogel", (24, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2, cv2.LINE_AA)
    ruler28 = np.full((64, 580, 3), 215, dtype=np.uint8)
    for rx in range(8, 572, 10):
        th = 34 if (rx - 8) % 50 == 0 else 20
        cv2.line(ruler28, (rx, 0), (rx, th), (25, 25, 25), 2)
    c28 = np.full((350, 620, 3), 255, dtype=np.uint8)
    c28[12:252, 16:296] = b28_1
    c28[12:252, 324:604] = b28_2
    c28[272:336, 20:600] = ruler28
    cv2.imwrite(str(p28_png), c28)
    cases.append({
        "id": "F28_auth_banner_and_ruler",
        "category": "Authentic (Top White Banner + mm Ruler)",
        "expected_anomaly": False,
        "doc": extract_figures_from_file(p28_png),
    })

    # F29: Authentic horizontal adjacent SEM magnification step (2 um -> 1 um) + silver-gradient "Merge" buttons
    p29_png = tdir / "F29_auth_horiz_sem_and_buttons.png"
    sem29_low = make_bio_texture(320, (240, 240))
    sem29_hi = cv2.resize(sem29_low[60:170, 65:175], (240, 240), interpolation=cv2.INTER_CUBIC)
    btn29 = np.zeros((48, 240, 3), dtype=np.uint8)
    for by in range(48):
        vv = int(185 + 62 * (by / 47.0))
        btn29[by, :] = (vv, vv, vv)
    cv2.putText(btn29, "Merge", (52, 40), cv2.FONT_HERSHEY_SIMPLEX, 1.3, (10, 10, 10), 3, cv2.LINE_AA)
    c29 = np.full((340, 540, 3), 255, dtype=np.uint8)
    c29[12:60, 16:256] = btn29
    c29[12:60, 284:524] = btn29
    c29[76:316, 16:256] = sem29_low
    c29[76:316, 276:516] = sem29_hi
    cv2.imwrite(str(p29_png), c29)
    cases.append({
        "id": "F29_auth_horiz_sem_and_buttons",
        "category": "Authentic (Horiz SEM Zoom + UI Buttons)",
        "expected_anomaly": False,
        "doc": extract_figures_from_file(p29_png),
    })

    # F30: Authentic 3 independent overexposed/bleached light-film Bio-Rad WB strips
    p30_png = tdir / "F30_auth_bleached_wb_stack.png"
    def _bleached_wb(seed: int) -> np.ndarray:
        rng = np.random.default_rng(seed)
        arr = np.full((42, 340), 238.0, dtype=np.float32) + rng.normal(0, 1.1, (42, 340)).astype(np.float32)
        yy, xx = np.mgrid[0:42, 0:340].astype(np.float32)
        for lane in range(5):
            cx = 36 + lane * 66 + float(rng.uniform(-3, 3))
            cy = 21 + float(rng.uniform(-2, 2))
            amp = float(rng.uniform(85, 145))
            arr -= amp * np.exp(-(((xx - cx) ** 2) / (2 * 13.0 ** 2) + ((yy - cy) ** 2) / (2 * 5.0 ** 2)))
        return cv2.cvtColor(np.clip(arr, 0, 255).astype(np.uint8), cv2.COLOR_GRAY2BGR)

    c30 = np.full((210, 420, 3), 255, dtype=np.uint8)
    c30[16:58, 35:375] = _bleached_wb(330)
    c30[80:122, 35:375] = _bleached_wb(331)
    c30[144:186, 35:375] = _bleached_wb(332)
    cv2.imwrite(str(p30_png), c30)
    cases.append({
        "id": "F30_auth_bleached_wb_stack",
        "category": "Authentic (Bleached Clean Bio-Rad WBs)",
        "expected_anomaly": False,
        "doc": extract_figures_from_file(p30_png),
    })

    return cases


def main() -> int:
    t0 = time.time()
    rows_out: list[dict[str, Any]] = []
    passed = 0

    with tempfile.TemporaryDirectory() as td:
        cases = _build_cases(Path(td))
        for c in cases:
            res = run_pipeline([c["doc"]], sensitivity="standard")
            s = res["summary"]
            has_anom = s["total_findings"] > 0
            if c.get("e2e_check"):
                ok = (s["cross_panel_count"] == 1) and (s["spectra_clone_count"] == 1) and (s["total_findings"] == 2)
            else:
                ok = (has_anom == c["expected_anomaly"])

            if ok:
                passed += 1
            rows_out.append({
                "id": c["id"],
                "category": c["category"],
                "expected": "ANOMALY" if c["expected_anomaly"] else "NORMAL",
                "observed": s["overall_verdict"],
                "findings": s["total_findings"],
                "cross_panel": s["cross_panel_count"],
                "wb_strip": s.get("wb_strip_clone_count", 0),
                "copymove": s["copymove_count"],
                "wb": s["wb_retouch_count"],
                "spectra": s["spectra_clone_count"],
                "passed": ok,
                "elapsed_sec": s["elapsed_sec"],
            })

    total = len(rows_out)
    auth = [r for r in rows_out if r["expected"] == "NORMAL"]
    forg = [r for r in rows_out if r["expected"] == "ANOMALY"]
    fp = sum(1 for r in auth if r["findings"] > 0)
    tp = sum(1 for r in forg if r["passed"])
    fn = len(forg) - tp
    prec = tp / (tp + fp) if (tp + fp) > 0 else 1.0
    rec = tp / (tp + fn) if (tp + fn) > 0 else 1.0
    fpr = fp / len(auth) if auth else 0.0
    elapsed = round(time.time() - t0, 2)

    report = {
        "benchmark": "FigClone-Bench-30",
        "total_cases": total,
        "exact_passed": passed,
        "accuracy": round(passed / total, 4),
        "precision": round(prec, 4),
        "recall": round(rec, 4),
        "authentic_fpr": round(fpr, 4),
        "elapsed_sec": elapsed,
        "cases": rows_out,
    }
    out_json = Path(__file__).resolve().parent / "benchmark_results.json"
    out_json.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"\n=== FigClone-Bench-30 ({elapsed:.2f}s) ===")
    for r in rows_out:
        mark = "PASS" if r["passed"] else "FAIL"
        print(
            f"  [{mark}] {r['id']:26s} | exp={r['expected']:7s} | got={r['observed']:10s} | "
            f"alerts={r['findings']} (pair={r['cross_panel']}, wbs={r['wb_strip']}, cm={r['copymove']}, wb={r['wb']}, spec={r['spectra']})"
        )
    print(
        f"\nResult: {passed}/{total} ({passed / total * 100:.1f}%) | "
        f"Precision={prec * 100:.1f}% | Recall={rec * 100:.1f}% | Authentic FPR={fpr * 100:.1f}%"
    )
    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
