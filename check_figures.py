#!/usr/bin/env python3
"""FigCloneChecker CLI — Offline Biomedical Image & PDF Vector Spectra Duplication Forensics.

Examples:
  python check_figures.py "manuscript.pdf"
  python check_figures.py "author_papers_folder" -o "./fig_audit_out" --recursive
  python check_figures.py "panel_a.png" "panel_b.png" --no-split
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from figcheck import __version__
from figcheck.extractor import SUPPORTED_DOC_EXTS, collect_input_files, extract_figures_from_file
from figcheck.pipeline import run_pipeline
from figcheck.reporter import build_excel_report, build_word_report


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="check_figures.py",
        description="FigCloneChecker — Offline Biomedical Image & Vector Spectra Duplication Forensics Tool",
    )
    p.add_argument("inputs", nargs="+", help="One or more files or folders (PDF, DOCX, PNG, JPG, TIFF, BMP, WEBP)")
    p.add_argument("-o", "--output", default="", help="Output directory (defaults to ./fig_audit_out)")
    p.add_argument("-r", "--recursive", action="store_true", help="Recursively scan subfolders")
    p.add_argument("--no-split", action="store_true", help="Disable automatic compound-figure sub-panel splitting")
    p.add_argument("--no-copymove", action="store_true", help="Skip intra-panel Copy-Move cloning detection")
    p.add_argument("--no-wb", action="store_true", help="Skip Western-Blot splice & flat-patch retouching scan")
    p.add_argument("--no-wb-strips", action="store_true", help="Skip P0 narrow WB/RT-PCR strip dense NCC matching")
    p.add_argument("--no-spectra", action="store_true", help="Skip PDF vector spectra clone detection")
    p.add_argument("--include-charts", action="store_true", help="Do not filter out chart/text/schematic/GA panels during keypoint matching")
    p.add_argument("--no-smart-fp", action="store_true", help="Disable smart exemptions for zoom-in callout insets, GA reuse & SEM/EDS/fluoro multi-modal grids")
    p.add_argument("--cross-doc", action="store_true", help="Also compare panels across different PDF/DOCX manuscripts")
    p.add_argument("--sensitivity", choices=["relaxed", "standard", "strict"], default="standard")
    p.add_argument("--json-only", action="store_true", help="Export JSON only (skip Excel & Word reports)")
    p.add_argument("--version", action="version", version=f"FigCloneChecker v{__version__}")
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    files: list[Path] = []
    first_target: Path | None = None
    for raw_in in args.inputs:
        t = Path(raw_in).resolve()
        if not t.exists():
            print(f"[ERROR] Input not found: {t}", file=sys.stderr)
            return 1
        if first_target is None:
            first_target = t
        files.extend(collect_input_files(t, recursive=args.recursive))

    # Deduplicate preserving order
    seen: set[Path] = set()
    uniq_files: list[Path] = []
    for f in files:
        if f not in seen:
            seen.add(f)
            uniq_files.append(f)

    if not uniq_files:
        print(f"[ERROR] No supported files ({', '.join(sorted(SUPPORTED_DOC_EXTS))}) found.", file=sys.stderr)
        return 1

    assert first_target is not None
    default_out = (first_target.parent if first_target.is_file() else first_target) / "fig_audit_out"
    out_dir = Path(args.output).resolve() if args.output else default_out
    out_dir.mkdir(parents=True, exist_ok=True)
    ev_dir = out_dir / "evidence"

    docs = []
    for fp in uniq_files:
        print(f"[Extract] {fp.name} ...")
        docs.append(
            extract_figures_from_file(
                fp,
                auto_split=not args.no_split,
                extract_vectors=not args.no_spectra,
            )
        )

    result = run_pipeline(
        docs,
        sensitivity=args.sensitivity,
        check_intra_copymove=not args.no_copymove,
        check_wb_retouch=not args.no_wb,
        check_wb_strips=not args.no_wb_strips,
        check_vector_spectra=not args.no_spectra,
        filter_charts=not args.include_charts,
        filter_smart_fp=not args.no_smart_fp,
        cross_doc_compare=args.cross_doc,
        evidence_dir=ev_dir,
        progress_cb=lambda m: print(f"[Audit] {m}"),
    )

    json_path = out_dir / "图像与谱图复用取证明细.json"
    json_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[Saved] JSON  : {json_path}")

    if not args.json_only:
        xlsx_path = build_excel_report(result, out_dir / "科研图像复用与克隆检测明细表.xlsx")
        docx_path = build_word_report(result, out_dir / "科研图像复用与克隆统计取证报告.docx")
        print(f"[Saved] Excel : {xlsx_path}")
        print(f"[Saved] Word  : {docx_path}")

    s = result["summary"]
    print(
        f"\nSummary: docs={s['total_docs']} | panels={s['total_panels']} | curves={s['total_vector_curves']} | "
        f"findings={s['total_findings']} (HIGH={s['HIGH_CLONE']}, SUSP={s['SUSPICIOUS']}) | {s['elapsed_sec']}s"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
