"""Offline unit test suite for FigCloneChecker CV engines, WB forensics, vector spectra & reports."""

from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest

import cv2
import numpy as np
import pymupdf

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from figcheck.extractor import ExtractedFigureDoc, ExtractedPanel, extract_figures_from_file, split_compound_figure
from figcheck.forensics import analyze_wb_and_retouch, detect_vector_spectra_clones, render_forensic_filter
from figcheck.matcher import detect_intra_copy_move, extract_panel_features, match_panel_pair
from figcheck.pipeline import run_pipeline
from figcheck.reporter import build_excel_report, build_word_report


def make_bio_texture(seed: int, size: tuple[int, int] = (360, 360), fluorescence_channel: int | None = None) -> np.ndarray:
    """Synthesize rich, multi-scale microscopy-like cell & tissue texture (copyright-free)."""
    rng = np.random.default_rng(seed)
    h, w = size
    # Multi-scale smooth noise background
    low = cv2.resize(rng.normal(120, 26, (h // 16, w // 16)).astype(np.float32), (w, h), interpolation=cv2.INTER_CUBIC)
    mid = cv2.resize(rng.normal(0, 18, (h // 6, w // 6)).astype(np.float32), (w, h), interpolation=cv2.INTER_CUBIC)
    fine = rng.normal(0, 6, (h, w)).astype(np.float32)

    if fluorescence_channel is not None:
        base = np.clip(rng.normal(12, 4, (h, w)) + np.maximum(0, mid * 0.4), 0, 255).astype(np.uint8)
        canvas = np.zeros((h, w, 3), dtype=np.uint8)
        canvas[:, :, fluorescence_channel] = base
        # Draw realistic glowing cells/nuclei
        for _ in range(55):
            cx, cy = int(rng.integers(20, w - 20)), int(rng.integers(20, h - 20))
            rx, ry = int(rng.integers(5, 16)), int(rng.integers(4, 14))
            ang = float(rng.uniform(0, 180))
            inten = int(rng.integers(110, 245))
            col = [0, 0, 0]
            col[fluorescence_channel] = inten
            cv2.ellipse(canvas, (cx, cy), (rx, ry), ang, 0, 360, tuple(col), -1, cv2.LINE_AA)
            # Inner nucleolus texture
            col_in = [0, 0, 0]
            col_in[fluorescence_channel] = max(40, inten - 70)
            cv2.circle(canvas, (cx + int(rng.integers(-3, 4)), cy + int(rng.integers(-3, 4))), max(2, rx // 3), tuple(col_in), -1, cv2.LINE_AA)
        canvas = cv2.GaussianBlur(canvas, (3, 3), 0.8)
        return canvas

    # H&E / brightfield cell microscopy texture
    gray = np.clip(low + mid + fine + 55, 25, 245).astype(np.uint8)
    bgr = np.stack([
        np.clip(gray * 0.96 + 8, 0, 255).astype(np.uint8),
        np.clip(gray * 0.84, 0, 255).astype(np.uint8),
        np.clip(gray * 0.94 + 10, 0, 255).astype(np.uint8),
    ], axis=2)
    for _ in range(70):
        cx, cy = int(rng.integers(16, w - 16)), int(rng.integers(16, h - 16))
        rx, ry = int(rng.integers(4, 15)), int(rng.integers(4, 13))
        ang = float(rng.uniform(0, 180))
        c_b = int(rng.integers(90, 175))
        c_g = int(rng.integers(35, 95))
        c_r = int(rng.integers(75, 150))
        cv2.ellipse(bgr, (cx, cy), (rx, ry), ang, 0, 360, (c_b, c_g, c_r), -1, cv2.LINE_AA)
        cv2.ellipse(bgr, (cx, cy), (max(2, rx - 3), max(2, ry - 3)), ang, 0, 360, (c_b - 25, c_g - 15, c_r - 20), 1, cv2.LINE_AA)
    return cv2.GaussianBlur(bgr, (3, 3), 0.5)


def add_scale_bar_and_tag(img: np.ndarray, tag: str = "a") -> np.ndarray:
    out = img.copy()
    h, w = out.shape[:2]
    # Identical white scale bar in bottom-right corner
    cv2.rectangle(out, (w - 86, h - 22), (w - 18, h - 15), (255, 255, 255), -1)
    cv2.putText(out, "100 um", (w - 92, h - 28), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (255, 255, 255), 1, cv2.LINE_AA)
    # Top-left label box
    cv2.rectangle(out, (4, 4), (30, 30), (255, 255, 255), -1)
    cv2.putText(out, tag, (10, 23), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (15, 15, 15), 2, cv2.LINE_AA)
    return out


def make_western_blot(seed: int, *, add_splice: bool = False, add_flat_patch: bool = False) -> np.ndarray:
    """Synthesize realistic noisy grayscale Western Blot gel strip."""
    rng = np.random.default_rng(seed)
    h, w = 150, 420
    # Smooth illumination gradient + film grain
    grad_x = np.linspace(212, 224, w, dtype=np.float32)[None, :]
    bg = np.repeat(grad_x, h, axis=0) + rng.normal(0, 5.5, (h, w)).astype(np.float32)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    for lane in range(6):
        cx = 40 + lane * 66 + float(rng.uniform(-3, 3))
        cy = 72 + float(rng.uniform(-4, 4))
        amp = float(rng.uniform(75, 135))
        sx, sy = float(rng.uniform(13, 18)), float(rng.uniform(7, 11))
        band = amp * np.exp(-(((xx - cx) ** 2) / (2 * sx * sx) + ((yy - cy) ** 2) / (2 * sy * sy)))
        bg -= band

    if add_splice:
        # Simulate pasting lanes 3-5 from a brighter exposed blot at x = 205
        bg[:, 205:] = np.clip(bg[:, 205:] - 26.0, 10, 250)

    gel = np.clip(bg, 10, 250).astype(np.uint8)
    if add_flat_patch:
        # Photoshop brush erasing a blot artifact inside noisy gel
        gel[22:58, 115:185] = 216

    return cv2.cvtColor(gel, cv2.COLOR_GRAY2BGR)


class TestFigCloneCore(unittest.TestCase):
    def test_compound_figure_auto_splitting(self) -> None:
        p1 = make_bio_texture(1, (220, 220))
        p2 = make_bio_texture(2, (220, 220))
        p3 = make_bio_texture(3, (220, 220))
        p4 = make_bio_texture(4, (220, 220))
        canvas = np.full((480, 480, 3), 255, dtype=np.uint8)
        canvas[10:230, 10:230] = p1
        canvas[10:230, 250:470] = p2
        canvas[250:470, 10:230] = p3
        canvas[250:470, 250:470] = p4
        panels = split_compound_figure(canvas, min_panel_size=96)
        self.assertEqual(len(panels), 4)

    def test_rootsift_magsac_catches_rot_flip_crop_colorswap(self) -> None:
        base = make_bio_texture(10, (360, 360))
        p_base = ExtractedPanel("Base", "Doc", "", 1, "Fig1", 1, 360, 360, base)
        f_base = extract_panel_features(p_base)

        # 1. Negative independent panel with identical scale bar -> MUST NOT match
        neg = add_scale_bar_and_tag(make_bio_texture(99, (360, 360)), "b")
        f_neg = extract_panel_features(ExtractedPanel("Neg", "Doc", "", 1, "Fig1", 2, 360, 360, neg))
        self.assertIsNone(match_panel_pair(extract_panel_features(ExtractedPanel("BaseBar", "Doc", "", 1, "Fig1", 1, 360, 360, add_scale_bar_and_tag(base, "a"))), f_neg))

        # 2. 90-degree rotation
        rot90 = cv2.rotate(base, cv2.ROTATE_90_CLOCKWISE)
        m_rot = match_panel_pair(f_base, extract_panel_features(ExtractedPanel("Rot90", "Doc", "", 1, "Fig2", 1, 360, 360, rot90)))
        self.assertIsNotNone(m_rot)
        assert m_rot is not None
        self.assertEqual(m_rot["verdict"], "HIGH_CLONE")

        # 3. Horizontal mirror flip
        hflip = cv2.flip(base, 1)
        m_hf = match_panel_pair(f_base, extract_panel_features(ExtractedPanel("HFlip", "Doc", "", 1, "Fig2", 2, 360, 360, hflip)))
        self.assertIsNotNone(m_hf)
        assert m_hf is not None
        self.assertTrue(m_hf["is_flipped"])

        # 4. Fluorescence green -> red channel swap
        fl_g = make_bio_texture(25, (340, 340), fluorescence_channel=1)
        fl_r = np.zeros_like(fl_g)
        fl_r[:, :, 2] = fl_g[:, :, 1]
        m_col = match_panel_pair(
            extract_panel_features(ExtractedPanel("Green", "Doc", "", 1, "F1", 1, 340, 340, fl_g)),
            extract_panel_features(ExtractedPanel("Red", "Doc", "", 1, "F2", 1, 340, 340, fl_r)),
        )
        self.assertIsNotNone(m_col)
        assert m_col is not None
        self.assertEqual(m_col["verdict"], "HIGH_CLONE")

    def test_intra_copymove_and_negative(self) -> None:
        clean = make_bio_texture(33, (440, 440))
        self.assertIsNone(detect_intra_copy_move(extract_panel_features(ExtractedPanel("Clean", "Doc", "", 1, "F1", 1, 440, 440, clean))))

        cloned = clean.copy()
        patch = clean[55:175, 55:175].copy()
        cloned[240:360, 245:365] = patch
        cm = detect_intra_copy_move(extract_panel_features(ExtractedPanel("Cloned", "Doc", "", 1, "F1", 1, 440, 440, cloned)))
        self.assertIsNotNone(cm)
        assert cm is not None
        self.assertEqual(cm["verdict"], "HIGH_CLONE")

    def test_wb_splice_and_flat_patch(self) -> None:
        wb_clean = make_western_blot(51, add_splice=False, add_flat_patch=False)
        r_clean = analyze_wb_and_retouch(ExtractedPanel("WB_Clean", "Doc", "", 1, "F1", 1, 420, 150, wb_clean, "western_blot_like"))
        self.assertEqual(r_clean["status"], "NORMAL")

        wb_bad = make_western_blot(52, add_splice=True, add_flat_patch=True)
        r_bad = analyze_wb_and_retouch(ExtractedPanel("WB_Bad", "Doc", "", 1, "F1", 2, 420, 150, wb_bad, "western_blot_like"))
        self.assertEqual(r_bad["status"], "HIGH_CLONE")
        self.assertGreaterEqual(len(r_bad["splice_seams"]), 1)
        self.assertGreaterEqual(len(r_bad["flat_patches"]), 1)

        # Verify Sherloq forensic filter outputs valid BGR
        for mode in ("clahe", "false_color", "ela", "noise_map", "gradient"):
            vis = render_forensic_filter(wb_bad, mode)
            self.assertEqual(vis.shape, wb_bad.shape)

    def test_pdf_vector_spectra_and_reports_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tdir = Path(td)
            pdf_path = tdir / "spectra_and_figs.pdf"
            pdoc = pymupdf.open()
            pg = pdoc.new_page(width=595, height=842)

            # Embed 2 raster images (1 rotated clone of the other)
            img_a = make_bio_texture(71, (320, 320))
            img_b = cv2.flip(img_a, 1)
            _, ba = cv2.imencode(".png", img_a)
            _, bb = cv2.imencode(".png", img_b)
            pg.insert_image(pymupdf.Rect(50, 60, 250, 260), stream=ba.tobytes())
            pg.insert_image(pymupdf.Rect(300, 60, 500, 260), stream=bb.tobytes())

            # Draw 2 vector XRD spectra where Curve 2 = Curve 1 shifted upward + new color
            rng = np.random.default_rng(77)
            xs = np.linspace(80.0, 510.0, 120)
            y1 = 560.0 - (
                65.0 * np.exp(-((xs - 210.0) / 14.0) ** 2)
                + 45.0 * np.exp(-((xs - 335.0) / 18.0) ** 2)
                + 28.0 * np.exp(-((xs - 420.0) / 10.0) ** 2)
                + rng.normal(0, 2.2, len(xs))
            )
            y2 = y1 - 95.0  # Vertical shift upward in PDF coordinates!

            sh1 = pg.new_shape()
            for k in range(len(xs) - 1):
                sh1.draw_line(pymupdf.Point(float(xs[k]), float(y1[k])), pymupdf.Point(float(xs[k + 1]), float(y1[k + 1])))
            sh1.finish(color=(0.06, 0.16, 0.26), width=1.2)
            sh1.commit()

            sh2 = pg.new_shape()
            for k in range(len(xs) - 1):
                sh2.draw_line(pymupdf.Point(float(xs[k]), float(y2[k])), pymupdf.Point(float(xs[k + 1]), float(y2[k + 1])))
            sh2.finish(color=(0.86, 0.15, 0.15), width=1.2)
            sh2.commit()

            pdoc.save(pdf_path)
            pdoc.close()

            doc = extract_figures_from_file(pdf_path)
            ev_dir = tdir / "evidence"
            res = run_pipeline([doc], evidence_dir=ev_dir)
            self.assertEqual(res["summary"]["cross_panel_count"], 1)
            self.assertEqual(res["summary"]["spectra_clone_count"], 1)
            self.assertEqual(res["summary"]["HIGH_CLONE"], 2)

            out_x = build_excel_report(res, tdir / "out.xlsx")
            out_w = build_word_report(res, tdir / "out.docx")
            self.assertTrue(out_x.exists() and out_x.stat().st_size > 5000)
            self.assertTrue(out_w.exists() and out_w.stat().st_size > 30000)

    def test_v11_anti_overfitting_and_batch_isolation(self) -> None:
        # 1. Identical white header banner ('Sham+SD') glued on top of two independent H&E tissues -> MUST NOT match
        def _with_header(img: np.ndarray, txt: str) -> np.ndarray:
            hdr = np.full((48, img.shape[1], 3), 255, dtype=np.uint8)
            cv2.putText(hdr, txt, (35, 36), cv2.FONT_HERSHEY_SIMPLEX, 1.15, (10, 10, 10), 3, cv2.LINE_AA)
            return np.vstack([hdr, img])

        im_a = _with_header(make_bio_texture(401, (320, 320)), "Sham+SD")
        im_b = _with_header(make_bio_texture(402, (320, 320)), "Sham+SD+CR")
        # 2. Periodic hatched grayscale bar chart column -> MUST be classified chart_or_text
        hatch = np.full((360, 110, 3), 255, dtype=np.uint8)
        for y in range(0, 360, 12):
            cv2.line(hatch, (10, y), (100, y + 10), (15, 15, 15), 4)
        # 3. Legitimate single-channel Red + Red/Green Merge of same FOV in same parent figure -> MUST NOT match
        red_ch = make_bio_texture(403, (340, 340), fluorescence_channel=2)
        green_ch = make_bio_texture(404, (340, 340), fluorescence_channel=1)
        merge_rg = np.maximum(red_ch, green_ch)

        doc1 = ExtractedFigureDoc(
            doc_id="Paper_A",
            source_path="Paper_A.pdf",
            file_type="pdf",
            panels=[
                ExtractedPanel("P1_Fig1_S1", "Paper_A", "Paper_A.pdf", 1, "P1_Fig1", 1, im_a.shape[1], im_a.shape[0], im_a, "microscopy_like"),
                ExtractedPanel("P1_Fig1_S2", "Paper_A", "Paper_A.pdf", 1, "P1_Fig1", 2, im_b.shape[1], im_b.shape[0], im_b, "microscopy_like"),
                ExtractedPanel("P2_Bar", "Paper_A", "Paper_A.pdf", 2, "P2_Bar", 1, 110, 360, hatch, "chart_or_text"),
                ExtractedPanel("P3_Fluoro_Red", "Paper_A", "Paper_A.pdf", 3, "P3_Fluoro", 1, 340, 340, red_ch, "microscopy_like"),
                ExtractedPanel("P3_Fluoro_Merge", "Paper_A", "Paper_A.pdf", 3, "P3_Fluoro", 2, 340, 340, merge_rg, "microscopy_like"),
            ],
            raw_image_count=3,
        )
        # Paper_B reuses a panel from Paper_A; with cross_doc_compare=False (default), Paper_B itself stays isolated & NORMAL
        doc2 = ExtractedFigureDoc(
            doc_id="Paper_B",
            source_path="Paper_B.pdf",
            file_type="pdf",
            panels=[
                ExtractedPanel("P1_Fig1", "Paper_B", "Paper_B.pdf", 1, "P1_Fig1", 1, 340, 340, red_ch.copy(), "microscopy_like"),
            ],
            raw_image_count=1,
        )
        res_iso = run_pipeline([doc1, doc2], filter_charts=True, cross_doc_compare=False)
        self.assertEqual(res_iso["summary"]["total_findings"], 0)
        self.assertEqual(len(res_iso["documents"]), 2)
        self.assertEqual(res_iso["documents"][0]["verdict"], "NORMAL")
        self.assertEqual(res_iso["documents"][1]["verdict"], "NORMAL")

        # When cross_doc_compare=True, cross-paper match is detected and clearly flagged cross_document=True
        res_cross = run_pipeline([doc1, doc2], filter_charts=True, cross_doc_compare=True)
        self.assertGreaterEqual(res_cross["summary"]["cross_doc_findings_count"], 1)
        self.assertTrue(any(f["cross_document"] for f in res_cross["findings"]))

    def test_v12_p0_narrow_wb_and_p1_small_modality_split(self) -> None:
        from figcheck.wb_strip import extract_wb_strips_from_figure, detect_wb_strip_clones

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
            g = np.clip(bg, 0, 255).astype(np.uint8)
            return cv2.cvtColor(g, cv2.COLOR_GRAY2BGR)

        # P0 Test A: 2 independent honest narrow WB strips (same 6-lane spacing) -> MUST NOT match
        s1 = _make_narrow_wb(501, dark_bg=False)
        s2 = _make_narrow_wb(502, dark_bg=False)
        # P0 Test B: Horizontally flipped + brightness shifted clone of s1 inside a stacked compound WB figure!
        s1_flip = np.clip(cv2.flip(s1, 1).astype(np.float32) * 0.92 + 12, 0, 255).astype(np.uint8)
        stack = np.full((180, 440, 3), 255, dtype=np.uint8)
        stack[14:50, 30:410] = s1
        stack[68:104, 30:410] = s2
        stack[122:158, 30:410] = s1_flip
        strips = extract_wb_strips_from_figure(stack, doc_id="WBDoc", source_path="wb.png", page=1, parent_figure="P1_Fig1")
        self.assertEqual(len(strips), 3)
        hits = detect_wb_strip_clones(strips, sensitivity="standard")
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["verdict"], "HIGH_CLONE")
        self.assertIn("MIRROR_H", hits[0]["transform"])

        # P0 Test C: Dark-background RT-PCR agarose gel stack with 180-deg rotated reuse
        g1 = _make_narrow_wb(511, dark_bg=True)
        g2 = _make_narrow_wb(512, dark_bg=True)
        g1_rot = cv2.rotate(g1, cv2.ROTATE_180)
        gstack = np.full((180, 440, 3), 255, dtype=np.uint8)
        gstack[14:50, 30:410] = g1
        gstack[68:104, 30:410] = g2
        gstack[122:158, 30:410] = g1_rot
        gstrips = extract_wb_strips_from_figure(gstack, doc_id="GelDoc", source_path="gel.png", page=1, parent_figure="P2_Fig2")
        self.assertEqual(len(gstrips), 3)
        ghits = detect_wb_strip_clones(gstrips, sensitivity="standard")
        self.assertEqual(len(ghits), 1)
        self.assertEqual(ghits[0]["verdict"], "HIGH_CLONE")

        # P1 Test: Small (120x84) dark GFP stacked directly on warm brightfield (0px gap!) + 1px fine-seam split
        fl_small = make_bio_texture(520, (84, 120), fluorescence_channel=1)
        bf_small = make_bio_texture(521, (84, 120))
        stacked_mod = np.vstack([fl_small, bf_small])
        parts = split_compound_figure(stacked_mod, min_panel_size=86)
        self.assertEqual(len(parts), 2)

        # Verify 2x upsampled small dark-fluoro match catches brightness-shifted copy
        fl_copy = np.clip(fl_small.astype(np.float32) * 1.15, 0, 255).astype(np.uint8)
        m_small = match_panel_pair(
            extract_panel_features(ExtractedPanel("SmallA", "D", "", 1, "F1", 1, 120, 84, fl_small)),
            extract_panel_features(ExtractedPanel("SmallB", "D", "", 1, "F2", 1, 120, 84, fl_copy)),
        )
        self.assertIsNotNone(m_small)
        assert m_small is not None
        self.assertEqual(m_small["verdict"], "HIGH_CLONE")

    def test_v13_zoom_inset_schematic_ga_eds_and_thick_wb(self) -> None:
        from figcheck.extractor import classify_panel_kind
        from figcheck.wb_strip import detect_wb_strip_clones, extract_wb_strips_from_figure

        # 1. Legitimate Overview + Drawn Black ROI Callout Box + 2.3x Zoom Inset below -> MUST NOT match
        ov = make_bio_texture(601, (320, 320))
        x0, y0, x1, y1 = 90, 90, 230, 230
        zoom_im = cv2.resize(ov[y0:y1, x0:x1], (320, 320), interpolation=cv2.INTER_CUBIC)
        ov_boxed = ov.copy()
        cv2.rectangle(ov_boxed, (x0, y0), (x1, y1), (10, 10, 10), 3)
        p_ov = ExtractedPanel("P1_Fig1_S1", "ZoomDoc", "", 1, "P1_Fig1", 1, 320, 320, ov_boxed, "microscopy_like", (20, 20, 320, 320))
        p_zm = ExtractedPanel("P1_Fig1_S2", "ZoomDoc", "", 1, "P1_Fig1", 2, 320, 320, zoom_im, "microscopy_like", (20, 360, 320, 320))
        self.assertIsNone(match_panel_pair(extract_panel_features(p_ov), extract_panel_features(p_zm)))

        # 2. Pastel-gradient BioRender-style mechanism schematic with repeated vector icons -> classified schematic_or_ga (0 CopyMove)
        h, w = 360, 560
        grad_x = np.linspace(0.0, 1.0, w, dtype=np.float32)[None, :]
        bg_b = np.repeat(235.0 - 55.0 * grad_x, h, axis=0)
        bg_g = np.repeat(215.0 - 15.0 * grad_x, h, axis=0)
        bg_r = np.repeat(190.0 + 55.0 * grad_x, h, axis=0)
        sch = np.stack([bg_b, bg_g, bg_r], axis=2).astype(np.uint8)
        for cx in (150, 390):
            cv2.circle(sch, (cx, 180), 55, (140, 185, 235), -1, cv2.LINE_AA)
            cv2.circle(sch, (cx, 180), 55, (60, 80, 110), 2, cv2.LINE_AA)
            cv2.ellipse(sch, (cx - 12, 175), (18, 10), 25, 0, 360, (90, 120, 220), -1, cv2.LINE_AA)
            cv2.ellipse(sch, (cx + 15, 190), (14, 9), -30, 0, 360, (180, 95, 110), -1, cv2.LINE_AA)
        self.assertIn(classify_panel_kind(sch), ("schematic_or_ga", "chart_or_text"))

        # 3. 2-page PDF: Page-1 Graphical Abstract (beside Abstract) repeated as Page-2 Figure 1 Schematic -> 0 alerts
        with tempfile.TemporaryDirectory() as td:
            pdf_p = Path(td) / "ga_repeat.pdf"
            pd = pymupdf.open()
            pg1 = pd.new_page(width=595, height=842)
            pg1.insert_text((50, 120), "Abstract\nThis study develops a hydrogel microsphere for bone regeneration.", fontsize=11)
            _, enc_sch = cv2.imencode(".png", sch)
            pg1.insert_image(pymupdf.Rect(310, 100, 540, 250), stream=enc_sch.tobytes())

            pg2 = pd.new_page(width=595, height=842)
            pg2.insert_image(pymupdf.Rect(80, 80, 515, 360), stream=enc_sch.tobytes())
            pg2.insert_text((80, 385), "Figure 1 Schematic diagram. (A) Illustration of hydrogel fabrication.", fontsize=10)
            pd.save(pdf_p)
            pd.close()

            doc_ga = extract_figures_from_file(pdf_p)
            res_ga = run_pipeline([doc_ga], sensitivity="standard")
            self.assertEqual(res_ga["summary"]["total_findings"], 0)

        # 4. Thick-black-framed (7px) independent WB strips -> MUST NOT false-match on their frames
        def _make_framed_wb(seed: int) -> np.ndarray:
            rng = np.random.default_rng(seed)
            inner = np.full((42, 340), 218.0, dtype=np.float32) + rng.normal(0, 4.0, (42, 340)).astype(np.float32)
            yy, xx = np.mgrid[0:42, 0:340].astype(np.float32)
            for lane in range(5):
                cx = 34 + lane * 68 + float(rng.uniform(-5, 5))
                cy = 21 + float(rng.uniform(-3, 3))
                amp = float(rng.uniform(75, 165))
                inner -= amp * np.exp(-(((xx - cx) ** 2) / (2 * 13.0 ** 2) + ((yy - cy) ** 2) / (2 * 5.0 ** 2)))
            g = np.clip(inner, 0, 255).astype(np.uint8)
            framed = cv2.copyMakeBorder(g, 7, 7, 7, 7, cv2.BORDER_CONSTANT, value=5)
            return cv2.cvtColor(framed, cv2.COLOR_GRAY2BGR)

        wb_stack = np.full((220, 420, 3), 255, dtype=np.uint8)
        wb_stack[14:70, 30:384] = _make_framed_wb(610)
        wb_stack[82:138, 30:384] = _make_framed_wb(611)
        wb_stack[150:206, 30:384] = _make_framed_wb(612)
        strips = extract_wb_strips_from_figure(wb_stack, doc_id="FramedWB", source_path="fwb.png", page=1, parent_figure="P1_Fig1")
        self.assertEqual(len(strips), 3)
        self.assertEqual(len(detect_wb_strip_clones(strips, sensitivity="standard")), 0)

    def test_v14_confluent_fluoro_ruler_banner_and_bleached_wb(self) -> None:
        from figcheck.extractor import is_periodic_ruler_or_bar_graphic, split_compound_figure
        from figcheck.wb_strip import detect_wb_strip_clones, extract_wb_strips_from_figure

        # 1. Confluent 3-channel RGB Merge + white scale bars + touching 0-px [G | B | Merge] strip -> 0 alerts
        g_base = make_bio_texture(701, (220, 220), fluorescence_channel=1)
        b_base = make_bio_texture(702, (220, 220), fluorescence_channel=0)
        r_base = make_bio_texture(703, (220, 220), fluorescence_channel=2)
        # Boost density to mimic confluent monolayer + add crisp white scale bars
        g_ch = np.clip(g_base.astype(np.int32) * 2, 0, 255).astype(np.uint8)
        b_ch = np.clip(b_base.astype(np.int32) * 2, 0, 255).astype(np.uint8)
        merge_ch = np.clip(g_ch.astype(np.int32) + b_ch.astype(np.int32) + r_base.astype(np.int32), 0, 255).astype(np.uint8)
        for im in (g_ch, b_ch, merge_ch):
            cv2.rectangle(im, (150, 196), (208, 204), (255, 255, 255), -1)
        # Touching 0-px horizontal strip should split into 3 sub-panels
        touching_strip = np.hstack([g_ch, b_ch, merge_ch])
        parts = split_compound_figure(touching_strip, min_panel_size=86)
        self.assertEqual(len(parts), 3)
        # And matching Green vs 3-color Merge inside same parent must be exempt
        p_g = ExtractedPanel("P1_F1_S1", "FlDoc", "", 1, "P1_F1", 1, 220, 220, g_ch, "microscopy_like", (0, 0, 220, 220))
        p_m = ExtractedPanel("P1_F1_S3", "FlDoc", "", 1, "P1_F1", 3, 220, 220, merge_ch, "microscopy_like", (440, 0, 220, 220))
        self.assertIsNone(match_panel_pair(extract_panel_features(p_g), extract_panel_features(p_m)))

        # 2. Benchtop millimeter ruler crop -> rejected by periodic ruler guard
        ruler = np.full((64, 300, 3), 215, dtype=np.uint8)
        for x in range(8, 292, 10):
            th = 34 if (x - 8) % 50 == 0 else 20
            cv2.line(ruler, (x, 0), (x, th), (25, 25, 25), 2)
        self.assertTrue(is_periodic_ruler_or_bar_graphic(ruler))

        # 3. Centered white title banner in top 16% of two independent dark fluorescence panels -> 0 alerts
        d1 = make_bio_texture(710, (240, 280), fluorescence_channel=1)
        d2 = make_bio_texture(711, (240, 280), fluorescence_channel=1)
        for im in (d1, d2):
            cv2.putText(im, "MIRI+Col-GSNO", (34, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.85, (255, 255, 255), 2, cv2.LINE_AA)
        m_ban = match_panel_pair(
            extract_panel_features(ExtractedPanel("P1_S1", "BanDoc", "", 1, "F1", 1, 280, 240, d1)),
            extract_panel_features(ExtractedPanel("P2_S1", "BanDoc", "", 2, "F2", 1, 280, 240, d2)),
        )
        self.assertIsNone(m_ban)

        # 4. Silver-gradient "Merge" typography banner must NOT be extracted as a WB strip
        btn = np.zeros((50, 260, 3), dtype=np.uint8)
        for y in range(50):
            v = int(185 + 62 * (y / 49.0))
            btn[y, :] = (v, v, v)
        cv2.putText(btn, "Merge", (62, 42), cv2.FONT_HERSHEY_SIMPLEX, 1.35, (10, 10, 10), 3, cv2.LINE_AA)
        btn_canvas = np.full((120, 340, 3), 255, dtype=np.uint8)
        btn_canvas[35:85, 40:300] = btn
        self.assertEqual(len(extract_wb_strips_from_figure(btn_canvas, doc_id="Btn", source_path="b.png", page=1, parent_figure="P1")), 0)

        # 5. Ultra-clean bleached light-film Bio-Rad WB strips (different proteins) -> 0 false clones
        def _make_bleached_wb(seed: int) -> np.ndarray:
            rng = np.random.default_rng(seed)
            arr = np.full((42, 340), 238.0, dtype=np.float32) + rng.normal(0, 1.1, (42, 340)).astype(np.float32)
            yy, xx = np.mgrid[0:42, 0:340].astype(np.float32)
            for lane in range(5):
                cx = 36 + lane * 66 + float(rng.uniform(-3, 3))
                cy = 21 + float(rng.uniform(-2, 2))
                amp = float(rng.uniform(85, 145))
                arr -= amp * np.exp(-(((xx - cx) ** 2) / (2 * 13.0 ** 2) + ((yy - cy) ** 2) / (2 * 5.0 ** 2)))
            return cv2.cvtColor(np.clip(arr, 0, 255).astype(np.uint8), cv2.COLOR_GRAY2BGR)

        bl_canvas = np.full((210, 420, 3), 255, dtype=np.uint8)
        bl_canvas[16:58, 35:375] = _make_bleached_wb(720)
        bl_canvas[80:122, 35:375] = _make_bleached_wb(721)
        bl_canvas[144:186, 35:375] = _make_bleached_wb(722)
        bl_strips = extract_wb_strips_from_figure(bl_canvas, doc_id="BlWB", source_path="bl.png", page=1, parent_figure="P1")
        self.assertEqual(len(bl_strips), 3)
        self.assertEqual(len(detect_wb_strip_clones(bl_strips, sensitivity="standard")), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
