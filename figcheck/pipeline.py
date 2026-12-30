"""Multi-engine figure & spectra integrity orchestrator (v1.2.0).

Runs 6 pure-CPU local engines:
  1. RootSIFT + MAGSAC++ Cross-Panel Duplication Scan (with P1 small-panel 2x upsampling & dim-fluoro boost)
  2. Intra-Panel Copy-Move Forgery Detection (single-image self-cloning)
  3. P0 Dedicated WB / RT-PCR Narrow-Strip Dense 2D + High-Pass Detail NCC Clone Engine
  4. Western Blot Splice Seam & Erased Flat-Patch Retouching Forensics
  5. PDF Vector Spectra Clone Detection (XRD / FTIR / Raman / release curves)
  6. Automatic visual proof & geometrically aligned Overlay Slider frame rendering
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
import time
from typing import Any, Callable, Sequence

from . import __version__
from .extractor import ExtractedFigureDoc, ExtractedPanel, VectorCurve
from .forensics import analyze_wb_and_retouch, detect_vector_spectra_clones
from .matcher import (
    PanelFeatures,
    detect_intra_copy_move,
    extract_panel_features,
    filter_multimodal_grid_pairs,
    match_panel_pair,
)
from .visualizer import (
    _save_bgr_png,
    render_copymove_proof_image,
    render_pair_proof_image,
    render_spectra_proof_image,
    render_warped_overlay_pair,
    render_wb_proof_image,
    render_wb_strip_proof_image,
)
from .wb_strip import WBStrip, detect_wb_strip_clones


def run_pipeline(
    documents: Sequence[ExtractedFigureDoc],
    *,
    sensitivity: str = "standard",
    check_intra_copymove: bool = True,
    check_wb_retouch: bool = True,
    check_wb_strips: bool = True,
    check_vector_spectra: bool = True,
    filter_charts: bool = True,
    filter_smart_fp: bool = True,
    cross_doc_compare: bool = False,
    evidence_dir: Path | None = None,
    progress_cb: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Run full 6-engine figure, WB-strip & spectra integrity audit across one or more ExtractedFigureDocs."""
    t0 = time.time()
    all_panels: list[ExtractedPanel] = [p for doc in documents for p in doc.panels]
    all_wb_strips: list[WBStrip] = [s for doc in documents for s in getattr(doc, "wb_strips", [])]
    all_curves: list[VectorCurve] = [c for doc in documents for c in doc.vector_curves]

    all_standalone_imgs = len(documents) > 1 and all(d.file_type not in ("pdf", "docx") for d in documents)
    effective_cross_doc = bool(cross_doc_compare or all_standalone_imgs)

    analyzable_panels: list[ExtractedPanel] = [
        p for p in all_panels if (not filter_charts) or (p.panel_kind not in ("chart_or_text", "schematic_or_ga"))
    ]
    filtered_out_cnt = len(all_panels) - len(analyzable_panels)
    filtered_schematic_cnt = (
        sum(1 for p in all_panels if p.panel_kind == "schematic_or_ga") if filter_charts else 0
    )

    if progress_cb:
        progress_cb(
            f"Extracting RootSIFT features for {len(analyzable_panels)} photo panel(s) "
            f"(filtered {filtered_out_cnt} charts/schematics/GA) + {len(all_wb_strips)} WB/gel strip(s) across {len(documents)} file(s)..."
        )

    # 1. Extract RootSIFT features once per photographic panel (with P1 2x small-panel upsampling)
    feats: list[PanelFeatures] = []
    for idx, panel in enumerate(analyzable_panels, 1):
        feats.append(extract_panel_features(panel))
        if progress_cb and (idx % 12 == 0 or idx == len(analyzable_panels)):
            progress_cb(f"Feature extraction: {idx}/{len(analyzable_panels)} photographic panel(s) ready.")

    # Export panel & WB-strip PNGs for interactive UI & Sherloq live filter API
    if evidence_dir is not None:
        panels_dir = evidence_dir / "panels"
        panels_dir.mkdir(parents=True, exist_ok=True)
        for idx, p in enumerate(all_panels):
            _save_bgr_png(p.image_bgr, panels_dir / f"panel_{idx:04d}.png")
        if all_wb_strips:
            strips_dir = evidence_dir / "strips"
            strips_dir.mkdir(parents=True, exist_ok=True)
            for idx, st in enumerate(all_wb_strips):
                _save_bgr_png(st.image_bgr, strips_dir / f"strip_{idx:04d}.png")

    panel_file_map = {
        (p.doc_id, p.panel_id): str(evidence_dir / "panels" / f"panel_{idx:04d}.png")
        if evidence_dir is not None
        else ""
        for idx, p in enumerate(all_panels)
    }
    strip_file_map = {
        (s.doc_id, s.strip_id): str(evidence_dir / "strips" / f"strip_{idx:04d}.png")
        if evidence_dir is not None
        else ""
        for idx, s in enumerate(all_wb_strips)
    }

    # 2. Pairwise Cross-Panel RootSIFT + MAGSAC++ Matching
    pair_matches: list[dict[str, Any]] = []
    n_feats = len(feats)
    pair_candidates: list[tuple[int, int]] = []
    for i in range(n_feats):
        for j in range(i + 1, n_feats):
            if (not effective_cross_doc) and (feats[i].panel.doc_id != feats[j].panel.doc_id):
                continue
            pair_candidates.append((i, j))

    if progress_cb and pair_candidates:
        mode_tag = "within + cross-document" if effective_cross_doc else "per-document isolated"
        progress_cb(f"Running RootSIFT + MAGSAC++ screening ({len(pair_candidates)} pair(s), {mode_tag})...")

    raw_pair_hits: list[tuple[int, int, dict[str, Any]]] = []
    suppress_stats: dict[str, int] = {}
    for i, j in pair_candidates:
        res = match_panel_pair(
            feats[i],
            feats[j],
            sensitivity=sensitivity,
            filter_smart_fp=filter_smart_fp,
            suppress_stats=suppress_stats,
        )
        if res is not None:
            raw_pair_hits.append((i, j, res))

    if filter_smart_fp and raw_pair_hits:
        raw_pair_hits, grid_mm_sup = filter_multimodal_grid_pairs(raw_pair_hits, feats)
        if grid_mm_sup > 0:
            suppress_stats["multimodal"] = suppress_stats.get("multimodal", 0) + grid_mm_sup

    for i, j, res in raw_pair_hits:
        res["finding_id"] = f"PAIR_{len(pair_matches) + 1:03d}"
        res["finding_type"] = "CROSS_PANEL_REUSE"
        res["panel_a_file"] = panel_file_map.get((res["doc_a_id"], res["panel_a_id"]), "")
        res["panel_b_file"] = panel_file_map.get((res["doc_b_id"], res["panel_b_id"]), "")
        if evidence_dir is not None:
            pf = evidence_dir / f"{res['finding_id']}_proof.png"
            ba = evidence_dir / f"{res['finding_id']}_base_a.png"
            wb = evidence_dir / f"{res['finding_id']}_warped_b.png"
            render_pair_proof_image(feats[i].panel, feats[j].panel, feats[i].work_scale, feats[j].work_scale, res, pf)
            render_warped_overlay_pair(feats[i].panel, feats[j].panel, feats[i].work_scale, feats[j].work_scale, res, ba, wb)
            res["proof_image"] = str(pf)
            res["overlay_base_a"] = str(ba)
            res["overlay_warped_b"] = str(wb)
        res["summary_en"] = (
            f"{res['panel_a_id']} & {res['panel_b_id']} share cloned photographic content "
            f"({res['transform']}, {res['inliers']} MAGSAC++ inliers, warp NCC={res['warp_ncc']:.3f})."
        )
        res["summary_zh"] = (
            f"子图 {res['panel_a_id']} 与 {res['panel_b_id']} 检出高度复用"
            f"（变换类型：{res['transform']}，MAGSAC++ 几何内点 {res['inliers']} 个，校正后相关系数 NCC={res['warp_ncc']:.3f}）。"
        )
        pair_matches.append(res)

    # 3. Single-Panel Intra Copy-Move Detection
    copymove_alerts: list[dict[str, Any]] = []
    if check_intra_copymove:
        if progress_cb:
            progress_cb(f"Scanning {n_feats} photographic panel(s) for intra-panel Copy-Move cloning...")
        for f in feats:
            cm = detect_intra_copy_move(f, sensitivity=sensitivity)
            if cm is not None:
                cm["finding_id"] = f"CM_{len(copymove_alerts) + 1:03d}"
                cm["finding_type"] = "INTRA_COPY_MOVE"
                cm["panel_file"] = panel_file_map.get((cm["doc_id"], cm["panel_id"]), "")
                if evidence_dir is not None:
                    pf = evidence_dir / f"{cm['finding_id']}_proof.png"
                    render_copymove_proof_image(f.panel, f.work_scale, cm, pf)
                    cm["proof_image"] = str(pf)
                cm["summary_en"] = (
                    f"Intra-panel Copy-Move detected in {cm['panel_id']} "
                    f"({cm['kind']}, {cm['inliers']} inliers, patch NCC={cm['warp_ncc']:.3f}, angle={cm['angle_deg']:+.1f}°)."
                )
                cm["summary_zh"] = (
                    f"子图 {cm['panel_id']} 内部检出区域复制粘贴克隆"
                    f"（{cm['kind']}，内点 {cm['inliers']} 个，区块 NCC={cm['warp_ncc']:.3f}，旋转角 {cm['angle_deg']:+.1f}°）。"
                )
                copymove_alerts.append(cm)

    # 4. P0: Dedicated Narrow WB / RT-PCR Strip Dense 2D + High-Pass Detail NCC Clone Scan
    wb_strip_alerts: list[dict[str, Any]] = []
    if check_wb_strips and len(all_wb_strips) >= 2:
        if progress_cb:
            progress_cb(f"Running P0 WB/RT-PCR narrow-strip dense NCC screening on {len(all_wb_strips)} strip(s)...")
        raw_wb_hits = detect_wb_strip_clones(
            all_wb_strips, sensitivity=sensitivity, cross_doc_compare=effective_cross_doc
        )
        for h in raw_wb_hits:
            ia = int(h.pop("_strip_a_idx"))
            ib = int(h.pop("_strip_b_idx"))
            sa, sb = all_wb_strips[ia], all_wb_strips[ib]
            h["finding_id"] = f"WBS_{len(wb_strip_alerts) + 1:03d}"
            h["finding_type"] = "WB_STRIP_CLONE"
            h["panel_a_file"] = strip_file_map.get((sa.doc_id, sa.strip_id), "")
            h["panel_b_file"] = strip_file_map.get((sb.doc_id, sb.strip_id), "")
            h["summary_en"] = h["note_en"]
            h["summary_zh"] = h["note_zh"]
            if evidence_dir is not None:
                pf = evidence_dir / f"{h['finding_id']}_proof.png"
                ba = evidence_dir / f"{h['finding_id']}_base_a.png"
                wb_p = evidence_dir / f"{h['finding_id']}_warped_b.png"
                render_wb_strip_proof_image(sa, sb, h, pf, base_a_path=ba, warped_b_path=wb_p)
                h["proof_image"] = str(pf)
                h["overlay_base_a"] = str(ba)
                h["overlay_warped_b"] = str(wb_p)
            wb_strip_alerts.append(h)

    # 5. Western Blot Splice & Erased Flat-Patch Forensics
    wb_alerts: list[dict[str, Any]] = []
    if check_wb_retouch:
        if progress_cb:
            progress_cb("Running Western-Blot splice & flat-patch retouching scan...")
        for p in analyzable_panels:
            wb_res = analyze_wb_and_retouch(p)
            wb_res["panel_file"] = panel_file_map.get((p.doc_id, p.panel_id), "")
            if wb_res["status"] != "NORMAL":
                wb_res["finding_id"] = f"WB_{len(wb_alerts) + 1:03d}"
                wb_res["finding_type"] = "WB_SPLICE_OR_RETOUCH"
                wb_res["verdict"] = wb_res["status"]
                wb_res["confidence"] = 90 if wb_res["status"] == "HIGH_CLONE" else 76
                wb_res["summary_en"] = wb_res["note_en"]
                wb_res["summary_zh"] = wb_res["note_zh"]
                if evidence_dir is not None:
                    pf = evidence_dir / f"{wb_res['finding_id']}_proof.png"
                    render_wb_proof_image(p, wb_res, pf)
                    wb_res["proof_image"] = str(pf)
                wb_alerts.append(wb_res)

    # 6. PDF Vector Spectra Clone Detection (XRD / FTIR / Raman / TGA)
    spectra_alerts: list[dict[str, Any]] = []
    if check_vector_spectra and len(all_curves) >= 2:
        if progress_cb:
            progress_cb(f"Scanning {len(all_curves)} extracted PDF vector curve(s) for shifted/scaled spectra clones...")
        raw_specs = detect_vector_spectra_clones(
            all_curves, sensitivity=sensitivity, cross_doc_compare=effective_cross_doc
        )
        for sp in raw_specs:
            sp["finding_id"] = f"SPEC_{len(spectra_alerts) + 1:03d}"
            sp["finding_type"] = "VECTOR_SPECTRA_CLONE"
            sp["summary_en"] = sp["note_en"]
            sp["summary_zh"] = sp["note_zh"]
            if evidence_dir is not None:
                pf = evidence_dir / f"{sp['finding_id']}_proof.png"
                render_spectra_proof_image(sp, pf)
                sp["proof_image"] = str(pf)
            spectra_alerts.append(sp)

    # Unified Findings Feed
    findings: list[dict[str, Any]] = []
    for m in pair_matches:
        findings.append({
            "finding_id": m["finding_id"],
            "finding_type": "CROSS_PANEL_REUSE",
            "doc_id": m["doc_a_id"],
            "doc_b_id": m["doc_b_id"],
            "cross_document": bool(m["cross_document"]),
            "title": f"{m['panel_a_id']} ↔ {m['panel_b_id']}",
            "doc_label": m["doc_a_id"] if not m["cross_document"] else f"{m['doc_a_id']} ↔ {m['doc_b_id']}",
            "transform_or_kind": m["transform"],
            "metric_text": f"Inliers={m['inliers']} · NCC={m['warp_ncc']:.3f}",
            "confidence": m["confidence"],
            "verdict": m["verdict"],
            "summary_en": m["summary_en"],
            "summary_zh": m["summary_zh"],
            "proof_image": m.get("proof_image", ""),
            "overlay_base_a": m.get("overlay_base_a", ""),
            "overlay_warped_b": m.get("overlay_warped_b", ""),
            "panel_a_file": m.get("panel_a_file", ""),
            "panel_b_file": m.get("panel_b_file", ""),
            "detail": m,
        })

    for wbs in wb_strip_alerts:
        findings.append({
            "finding_id": wbs["finding_id"],
            "finding_type": "WB_STRIP_CLONE",
            "doc_id": wbs["doc_a_id"],
            "doc_b_id": wbs["doc_b_id"],
            "cross_document": bool(wbs["cross_document"]),
            "title": f"{wbs['strip_a_id']} ↔ {wbs['strip_b_id']}",
            "doc_label": wbs["doc_a_id"] if not wbs["cross_document"] else f"{wbs['doc_a_id']} ↔ {wbs['doc_b_id']}",
            "transform_or_kind": wbs["transform"],
            "metric_text": f"NCC={wbs['ncc_raw']:.3f} · Detail={wbs['ncc_detail']:.3f}",
            "confidence": wbs["confidence"],
            "verdict": wbs["verdict"],
            "summary_en": wbs["summary_en"],
            "summary_zh": wbs["summary_zh"],
            "proof_image": wbs.get("proof_image", ""),
            "overlay_base_a": wbs.get("overlay_base_a", ""),
            "overlay_warped_b": wbs.get("overlay_warped_b", ""),
            "panel_a_file": wbs.get("panel_a_file", ""),
            "panel_b_file": wbs.get("panel_b_file", ""),
            "detail": wbs,
        })

    for cm in copymove_alerts:
        findings.append({
            "finding_id": cm["finding_id"],
            "finding_type": "INTRA_COPY_MOVE",
            "doc_id": cm["doc_id"],
            "doc_b_id": cm["doc_id"],
            "cross_document": False,
            "title": f"{cm['panel_id']} (Internal)",
            "doc_label": cm["doc_id"],
            "transform_or_kind": cm["kind"],
            "metric_text": f"Inliers={cm['inliers']} · NCC={cm['warp_ncc']:.3f}",
            "confidence": cm["confidence"],
            "verdict": cm["verdict"],
            "summary_en": cm["summary_en"],
            "summary_zh": cm["summary_zh"],
            "proof_image": cm.get("proof_image", ""),
            "panel_a_file": cm.get("panel_file", ""),
            "detail": cm,
        })

    for wb in wb_alerts:
        findings.append({
            "finding_id": wb["finding_id"],
            "finding_type": "WB_SPLICE_OR_RETOUCH",
            "doc_id": wb["doc_id"],
            "doc_b_id": wb["doc_id"],
            "cross_document": False,
            "title": f"{wb['panel_id']} (WB/Retouch)",
            "doc_label": wb["doc_id"],
            "transform_or_kind": f"Seams={len(wb['splice_seams'])}, Flat={len(wb['flat_patches'])}",
            "metric_text": f"Noise={wb['bg_median_noise']:.1f} · ELA={wb['ela_p99']:.1f}",
            "confidence": wb["confidence"],
            "verdict": wb["verdict"],
            "summary_en": wb["summary_en"],
            "summary_zh": wb["summary_zh"],
            "proof_image": wb.get("proof_image", ""),
            "panel_a_file": wb.get("panel_file", ""),
            "detail": wb,
        })

    for sp in spectra_alerts:
        findings.append({
            "finding_id": sp["finding_id"],
            "finding_type": "VECTOR_SPECTRA_CLONE",
            "doc_id": sp["doc_a_id"],
            "doc_b_id": sp["doc_b_id"],
            "cross_document": bool(sp.get("cross_document", False)),
            "title": f"{sp['curve_a_id']} ↔ {sp['curve_b_id']}",
            "doc_label": sp["doc_a_id"] if not sp.get("cross_document") else f"{sp['doc_a_id']} ↔ {sp['doc_b_id']}",
            "transform_or_kind": sp["kind"],
            "metric_text": f"r={sp['shape_r']:.4f} · Detrend={sp['detrended_ncc']:.3f}",
            "confidence": sp["confidence"],
            "verdict": sp["verdict"],
            "summary_en": sp["summary_en"],
            "summary_zh": sp["summary_zh"],
            "proof_image": sp.get("proof_image", ""),
            "detail": sp,
        })

    verdict_rank = {"HIGH_CLONE": 3, "SUSPICIOUS_MATCH": 2, "SUSPICIOUS_RETOUCH": 1, "NORMAL": 0}
    findings.sort(key=lambda f: (-verdict_rank.get(f["verdict"], 0), -f["confidence"]))

    high_cnt = sum(1 for f in findings if f["verdict"] == "HIGH_CLONE")
    susp_cnt = sum(1 for f in findings if f["verdict"] in ("SUSPICIOUS_MATCH", "SUSPICIOUS_RETOUCH"))
    cross_doc_cnt = sum(1 for f in findings if f.get("cross_document"))
    overall_verdict = "HIGH_CLONE" if high_cnt > 0 else ("SUSPICIOUS" if susp_cnt > 0 else "NORMAL")
    elapsed = round(time.time() - t0, 3)

    doc_summaries: list[dict[str, Any]] = []
    for d in documents:
        doc_findings = [f for f in findings if (f["doc_id"] == d.doc_id or f.get("doc_b_id") == d.doc_id)]
        d_high = sum(1 for f in doc_findings if f["verdict"] == "HIGH_CLONE")
        d_susp = sum(1 for f in doc_findings if f["verdict"] in ("SUSPICIOUS_MATCH", "SUSPICIOUS_RETOUCH"))
        d_photo = sum(1 for p in d.panels if p.panel_kind not in ("chart_or_text", "schematic_or_ga"))
        d_chart = len(d.panels) - d_photo
        d_schematic = sum(1 for p in d.panels if p.panel_kind == "schematic_or_ga")
        d_strips = len(getattr(d, "wb_strips", []))
        d_verdict = "HIGH_CLONE" if d_high > 0 else ("SUSPICIOUS" if d_susp > 0 else "NORMAL")
        fname = Path(d.source_path).name if d.source_path and not d.source_path.startswith("<") else d.doc_id
        doc_summaries.append({
            "doc_id": d.doc_id,
            "file_name": fname,
            "source_path": d.source_path,
            "file_type": d.file_type,
            "raw_image_count": d.raw_image_count,
            "panel_count": len(d.panels),
            "photo_panel_count": d_photo,
            "filtered_chart_count": d_chart,
            "filtered_schematic_count": d_schematic,
            "wb_strip_count": d_strips,
            "vector_curve_count": len(d.vector_curves),
            "findings_count": len(doc_findings),
            "high_clone_count": d_high,
            "suspicious_count": d_susp,
            "cross_panel_count": sum(1 for f in doc_findings if f["finding_type"] == "CROSS_PANEL_REUSE"),
            "wb_strip_clone_count": sum(1 for f in doc_findings if f["finding_type"] == "WB_STRIP_CLONE"),
            "copymove_count": sum(1 for f in doc_findings if f["finding_type"] == "INTRA_COPY_MOVE"),
            "wb_retouch_count": sum(1 for f in doc_findings if f["finding_type"] == "WB_SPLICE_OR_RETOUCH"),
            "spectra_clone_count": sum(1 for f in doc_findings if f["finding_type"] == "VECTOR_SPECTRA_CLONE"),
            "verdict": d_verdict,
            "warnings": d.warnings,
        })

    panels_meta = []
    for p in all_panels:
        meta = p.to_meta()
        meta["panel_file"] = panel_file_map.get((p.doc_id, p.panel_id), "")
        panels_meta.append(meta)

    summary = {
        "version": __version__,
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "total_docs": len(documents),
        "total_panels": len(all_panels),
        "photo_panels": len(analyzable_panels),
        "filtered_chart_panels": filtered_out_cnt,
        "filtered_schematic_panels": filtered_schematic_cnt,
        "suppressed_zoom_count": suppress_stats.get("zoom_inset", 0),
        "suppressed_multimodal_count": suppress_stats.get("multimodal", 0),
        "suppressed_ga_reuse_count": suppress_stats.get("ga_reuse", 0),
        "total_wb_strips": len(all_wb_strips),
        "total_vector_curves": len(all_curves),
        "total_findings": len(findings),
        "HIGH_CLONE": high_cnt,
        "SUSPICIOUS": susp_cnt,
        "cross_panel_count": len(pair_matches),
        "wb_strip_clone_count": len(wb_strip_alerts),
        "cross_doc_findings_count": cross_doc_cnt,
        "copymove_count": len(copymove_alerts),
        "wb_retouch_count": len(wb_alerts),
        "spectra_clone_count": len(spectra_alerts),
        "overall_verdict": overall_verdict,
        "elapsed_sec": elapsed,
        "sensitivity": sensitivity,
        "filter_charts": filter_charts,
        "filter_smart_fp": filter_smart_fp,
        "cross_doc_compare": effective_cross_doc,
    }

    if progress_cb:
        progress_cb(
            f"Completed: {summary['photo_panels']} photo panels, {summary['total_wb_strips']} WB/gel strips, "
            f"{summary['total_vector_curves']} curves -> {summary['total_findings']} alert(s) "
            f"(High={high_cnt}, Suspicious={susp_cnt}) in {elapsed:.2f}s."
        )

    return {
        "summary": summary,
        "documents": doc_summaries,
        "panels": panels_meta,
        "findings": findings,
        "pair_matches": pair_matches,
        "wb_strip_alerts": wb_strip_alerts,
        "copymove_alerts": copymove_alerts,
        "wb_alerts": wb_alerts,
        "spectra_alerts": spectra_alerts,
    }
