"""Generate 5-sheet color-coded Excel (.xlsx) and illustrated Word (.docx) figure forensics reports."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
import re
from typing import Any

import docx
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Pt, RGBColor
import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

ILLEGAL_XML_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

VERDICT_STYLE = {
    "HIGH_CLONE": ("FFC7CE", "9C0006"),
    "SUSPICIOUS_MATCH": ("FFE699", "806000"),
    "SUSPICIOUS_RETOUCH": ("D9E1F2", "1F4E79"),
    "SUSPICIOUS": ("FFE699", "806000"),
    "NORMAL": ("E2EFDA", "375623"),
}

HEADER_FILL = PatternFill("solid", fgColor="0F2942")
HEADER_FONT = Font(name="Microsoft YaHei", size=10, bold=True, color="FFFFFF")
BODY_FONT = Font(name="Microsoft YaHei", size=9.5, color="1F1F1F")
THIN_SIDE = Side(style="thin", color="D9D9D9")
CELL_BORDER = Border(left=THIN_SIDE, right=THIN_SIDE, top=THIN_SIDE, bottom=THIN_SIDE)


def _clean_cell(val: Any) -> Any:
    return ILLEGAL_XML_RE.sub("", val) if isinstance(val, str) else val


def _append_safe(ws: Any, values: list[Any]) -> None:
    ws.append([_clean_cell(v) for v in values])


def _apply_verdict(cell: Any, verdict: str) -> None:
    bg, fg = VERDICT_STYLE.get(verdict, ("FFFFFF", "1F1F1F"))
    cell.fill = PatternFill("solid", fgColor=bg)
    cell.font = Font(name="Microsoft YaHei", size=9.5, bold=True, color=fg)
    cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)


def _style_sheet(ws: Any, col_widths: list[int]) -> None:
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    for idx, w in enumerate(col_widths, 1):
        ws.column_dimensions[get_column_letter(idx)].width = w
    for row_idx, row in enumerate(ws.iter_rows(min_row=1, max_row=ws.max_row), 1):
        if row_idx == 1:
            ws.row_dimensions[row_idx].height = 26
            for cell in row:
                cell.fill = HEADER_FILL
                cell.font = HEADER_FONT
                cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
                cell.border = CELL_BORDER
        else:
            for cell in row:
                cell.font = BODY_FONT
                cell.alignment = Alignment(vertical="top", wrap_text=True)
                cell.border = CELL_BORDER


def build_excel_report(result: dict[str, Any], out_path: Path) -> Path:
    """Create a 5-sheet color-coded forensic audit Excel workbook."""
    wb = openpyxl.Workbook()
    s = result.get("summary") or {}
    docs = result.get("documents") or []
    findings = result.get("findings") or []
    wb_alerts = result.get("wb_alerts") or []
    spec_alerts = result.get("spectra_alerts") or []
    panels = result.get("panels") or []

    # Sheet 1: 检测总览
    ws1 = wb.active
    ws1.title = "检测总览"
    _append_safe(ws1, ["核查指标", "数值", "说明"])
    _append_safe(ws1, ["检测时间", s.get("generated_at", datetime.now().strftime("%Y-%m-%d %H:%M:%S")), "RootSIFT + MAGSAC++ + 图内 Copy-Move + WB 照妖镜 + PDF 矢量谱图克隆"])
    _append_safe(ws1, ["核查文档/图片数", s.get("total_docs", 0), "支持 PDF / DOCX / PNG / JPG / TIFF / BMP / WEBP"])
    _append_safe(
        ws1,
        [
            "提取并拆分子图总数",
            s.get("total_panels", 0),
            (
                f"实拍/显微/条带图 {s.get('photo_panels', s.get('total_panels', 0))} 个，"
                f"已过滤图表/示意图/GA {s.get('filtered_chart_panels', 0)} 个"
                f"（其中机理示意图/GA {s.get('filtered_schematic_panels', 0)} 个），"
                f"智能豁免局部放大 {s.get('suppressed_zoom_count', 0)} 组、多通道/EDS同视野 {s.get('suppressed_multimodal_count', 0)} 组"
            ),
        ],
    )
    _append_safe(ws1, ["提取 WB/凝胶窄条带数", s.get("total_wb_strips", 0), "P0 专用窄条带通道（支持 15–135 px 高单条蛋白/RT-PCR 凝胶复用查重）"])
    _append_safe(ws1, ["提取 PDF 矢量曲线数", s.get("total_vector_curves", 0), "用于 XRD / FTIR / Raman / 释药曲线平移克隆查重"])
    _append_safe(ws1, ["高危复用/克隆 (HIGH_CLONE)", s.get("HIGH_CLONE", 0), "通过 MAGSAC++ 几何一致性与像素级 NCC 双重核验"])
    _append_safe(ws1, ["疑似异常/修图线索 (SUSPICIOUS)", s.get("SUSPICIOUS", 0), "建议结合桌面端叠合滑块与 WB 照妖镜人工复核"])
    _append_safe(ws1, ["跨子图复用数", s.get("cross_panel_count", 0), "含旋转、镜像翻转、裁剪缩放、调亮/换荧光伪彩"])
    _append_safe(ws1, ["WB/凝胶窄条带复用数", s.get("wb_strip_clone_count", 0), "密集 2D NCC + 高频条带轮廓双门控（含翻转/180°/局部泳道复用）"])
    _append_safe(ws1, ["单图内 Copy-Move 克隆数", s.get("copymove_count", 0), "单张子图内部局部平移或旋转粘贴复制"])
    _append_safe(ws1, ["WB 拼接缝/抹平线索数", s.get("wb_retouch_count", 0), "灰度条带图竖直断层或零噪点抹平补丁"])
    _append_safe(ws1, ["矢量谱图克隆数", s.get("spectra_clone_count", 0), "PDF 矢量曲线平移或线性缩放复用"])
    _append_safe(ws1, ["总耗时 (秒)", s.get("elapsed_sec", 0), f"灵敏度模式：{s.get('sensitivity', 'standard')}"])

    ws1.append([])
    _append_safe(ws1, ["论文/文件名", "格式", "实拍子图", "过滤图表", "异常总数", "高危数", "疑似数", "单篇判定", "来源路径"])
    hdr2 = ws1.max_row
    for d in docs:
        _append_safe(ws1, [
            d.get("file_name") or d["doc_id"],
            d["file_type"],
            d.get("photo_panel_count", d["panel_count"]),
            d.get("filtered_chart_count", 0),
            d.get("findings_count", 0),
            d.get("high_clone_count", 0),
            d.get("suspicious_count", 0),
            d.get("verdict", "NORMAL"),
            d["source_path"],
        ])
        _apply_verdict(ws1.cell(row=ws1.max_row, column=8), d.get("verdict", "NORMAL"))
    _style_sheet(ws1, [32, 10, 11, 11, 10, 10, 10, 16, 46])
    for c in ws1[hdr2]:
        c.fill = HEADER_FILL
        c.font = HEADER_FONT
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    # Sheet 2: 综合异常与图对复用明细
    ws2 = wb.create_sheet("图像复用与克隆明细")
    _append_safe(ws2, ["证据编号", "异常类别", "涉及对象", "所属文档", "变换/特征", "关键指标", "置信度", "风险判定", "中文说明", "取证图路径"])
    for f in findings:
        _append_safe(ws2, [
            f["finding_id"], f["finding_type"], f["title"], f["doc_label"], f["transform_or_kind"],
            f["metric_text"], f"{f['confidence']}%", f["verdict"], f["summary_zh"], f.get("proof_image", ""),
        ])
        _apply_verdict(ws2.cell(row=ws2.max_row, column=8), f["verdict"])
    if ws2.max_row == 1:
        _append_safe(ws2, ["—", "ALL_CLEAR", "—", "—", "—", "—", "—", "NORMAL", "未检出图像复用、Copy-Move 克隆、WB 拼接缝或矢量谱图克隆异常。", ""])
        _apply_verdict(ws2.cell(row=ws2.max_row, column=8), "NORMAL")
    _style_sheet(ws2, [12, 22, 26, 22, 24, 24, 10, 18, 50, 36])

    # Sheet 3: WB 拼接与修图线索
    ws3 = wb.create_sheet("WB拼接与修图线索")
    _append_safe(ws3, ["证据编号", "文档", "子图编号", "页码", "拼接缝数", "抹平补丁数", "背景中位噪声", "ELA p99", "判定", "说明"])
    for w in wb_alerts:
        _append_safe(ws3, [
            w["finding_id"], w["doc_id"], w["panel_id"], w.get("page") or "",
            len(w["splice_seams"]), len(w["flat_patches"]), w["bg_median_noise"], w["ela_p99"],
            w["verdict"], w["note_zh"],
        ])
        _apply_verdict(ws3.cell(row=ws3.max_row, column=9), w["verdict"])
    if ws3.max_row == 1:
        _append_safe(ws3, ["—", "—", "—", "", 0, 0, "", "", "NORMAL", "未检出 WB 竖直拼接缝或抹平补丁。"])
        _apply_verdict(ws3.cell(row=ws3.max_row, column=9), "NORMAL")
    _style_sheet(ws3, [12, 20, 20, 7, 10, 12, 14, 10, 18, 52])

    # Sheet 4: PDF 矢量谱图克隆
    ws4 = wb.create_sheet("矢量谱图克隆明细")
    _append_safe(ws4, ["证据编号", "曲线 A", "曲线 B", "页码", "克隆类型", "形态相关 r", "去基线噪声 NCC", "纵向缩放", "平移(pt)", "判定", "说明"])
    for sp in spec_alerts:
        _append_safe(ws4, [
            sp["finding_id"], sp["curve_a_id"], sp["curve_b_id"], f"P{sp['page_a']}/P{sp['page_b']}",
            sp["kind"], sp["shape_r"], sp["detrended_ncc"], f"{sp['scale_ratio']:.2f}x", sp["vertical_shift_pt"],
            sp["verdict"], sp["note_zh"],
        ])
        _apply_verdict(ws4.cell(row=ws4.max_row, column=10), sp["verdict"])
    if ws4.max_row == 1:
        _append_safe(ws4, ["—", "—", "—", "", "—", "", "", "", "", "NORMAL", "未检出 PDF 矢量曲线平移或缩放克隆。"])
        _apply_verdict(ws4.cell(row=ws4.max_row, column=10), "NORMAL")
    _style_sheet(ws4, [12, 16, 16, 10, 26, 12, 16, 10, 10, 16, 48])

    # Sheet 5: 提取子图清册
    ws5 = wb.create_sheet("提取子图清册")
    _append_safe(ws5, ["文档编号", "子图编号", "所属大图", "页码", "宽 (px)", "高 (px)", "启发式类型", "父图内坐标 [x,y,w,h]"])
    for p in panels:
        _append_safe(ws5, [
            p["doc_id"], p["panel_id"], p["parent_figure"], p.get("page") or "",
            p["width"], p["height"], p["panel_kind"], str(p["bbox_in_parent"]),
        ])
    _style_sheet(ws5, [22, 22, 20, 8, 10, 10, 20, 24])

    out_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(out_path))
    return out_path


def _set_cell_shading(cell: Any, fill_hex: str) -> None:
    shd = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>')
    cell._tc.get_or_add_tcPr().append(shd)


def _set_table_borders(table: Any) -> None:
    tblPr = table._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), "single")
        el.set(qn("w:sz"), "4")
        el.set(qn("w:space"), "0")
        el.set(qn("w:color"), "CBD5E1")
        borders.append(el)
    tblPr.append(borders)


def build_word_report(result: dict[str, Any], out_path: Path) -> Path:
    """Generate a structured Word (.docx) forensic report with embedded red-box proof images."""
    doc = docx.Document()
    s = result.get("summary") or {}
    findings = result.get("findings") or []

    for sec in doc.sections:
        sec.top_margin = Cm(2.0)
        sec.bottom_margin = Cm(2.0)
        sec.left_margin = Cm(2.2)
        sec.right_margin = Cm(2.2)

    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "微软雅黑")
    normal.font.size = Pt(10.5)
    normal.font.color.rgb = RGBColor(0x1E, 0x29, 0x3B)

    p_t = doc.add_paragraph()
    p_t.alignment = WD_ALIGN_PARAGRAPH.CENTER
    rt = p_t.add_run("科研论文图像复用与谱图克隆取证自检报告")
    rt.bold = True
    rt.font.size = Pt(17)
    rt.font.color.rgb = RGBColor(0x0F, 0x29, 0x42)

    p_s = doc.add_paragraph()
    p_s.alignment = WD_ALIGN_PARAGRAPH.CENTER
    rs = p_s.add_run(
        f"FigCloneChecker v{s.get('version', '1.3.0')}  |  生成时间：{s.get('generated_at', '')}  |  RootSIFT + MAGSAC++ + WB 窄条带 NCC + 放大框/示意图/多模态智能豁免"
    )
    rs.font.size = Pt(9.2)
    rs.font.color.rgb = RGBColor(0x64, 0x74, 0x8B)

    p_disc = doc.add_paragraph()
    rd = p_disc.add_run(
        "【学术合规声明】本报告所有红框连线、拼接缝提示与矢量曲线相关系数均属于辅助初筛与投稿前自检信号，"
        "不直接等同于学术不端认定。任何预警均须对照原始未裁剪显微底图、原始 WB 曝光全膜及仪器原始谱图文件进行人工复核。"
    )
    rd.font.size = Pt(9)
    rd.font.color.rgb = RGBColor(0x47, 0x55, 0x69)

    h1 = doc.add_paragraph()
    rh1 = h1.add_run("一、检测概览")
    rh1.bold = True
    rh1.font.size = Pt(13)
    rh1.font.color.rgb = RGBColor(0x0F, 0x29, 0x42)

    tbl = doc.add_table(rows=1, cols=4)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_table_borders(tbl)
    for i, ht in enumerate(["扫描对象", "数量", "异常分类", "检出数"]):
        c = tbl.rows[0].cells[i]
        _set_cell_shading(c, "0F2942")
        p = c.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = p.add_run(ht)
        r.bold = True
        r.font.size = Pt(9.5)
        r.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)

    sum_rows = [
        ("核查文档/图片数", str(s.get("total_docs", 0)), "跨子图复用 (旋转/翻转/缩放/换色)", str(s.get("cross_panel_count", 0))),
        ("拆分子图 / WB条带", f"{s.get('photo_panels', s.get('total_panels', 0))} / {s.get('total_wb_strips', 0)}", "WB/凝胶窄条带复用 (P0 密集 NCC)", str(s.get("wb_strip_clone_count", 0))),
        ("PDF 矢量曲线数", str(s.get("total_vector_curves", 0)), "单图 Copy-Move / WB 拼接缝", f"{s.get('copymove_count', 0)} / {s.get('wb_retouch_count', 0)}"),
        ("总耗时 (秒)", f"{s.get('elapsed_sec', 0):.2f} s", "PDF 矢量谱图平移/缩放克隆", str(s.get("spectra_clone_count", 0))),
    ]
    for rv in sum_rows:
        rc = tbl.add_row().cells
        for i, val in enumerate(rv):
            p = rc[i].paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER if i in (1, 3) else WD_ALIGN_PARAGRAPH.LEFT
            r = p.add_run(val)
            r.font.size = Pt(9.5)
            if i == 3 and val != "0":
                r.bold = True
                r.font.color.rgb = RGBColor(0xDC, 0x26, 0x26)

    h2 = doc.add_paragraph()
    h2.paragraph_format.space_before = Pt(10)
    rh2 = h2.add_run("二、按论文逐篇取证证据图册")
    rh2.bold = True
    rh2.font.size = Pt(13)
    rh2.font.color.rgb = RGBColor(0x0F, 0x29, 0x42)

    docs_list = result.get("documents") or []
    if not findings:
        p_ok = doc.add_paragraph()
        p_ok.add_run("本次检测未发现图像跨子图复用、单图 Copy-Move 克隆、WB 拼接缝或 PDF 矢量谱图克隆异常。").font.size = Pt(10)
    else:
        embedded_total = 0
        for d_idx, d_info in enumerate(docs_list, 1):
            d_id = d_info["doc_id"]
            d_name = d_info.get("file_name") or d_id
            d_findings = [f for f in findings if f.get("doc_id") == d_id and not f.get("cross_document")]
            if len(docs_list) > 1:
                p_doc = doc.add_paragraph()
                p_doc.paragraph_format.space_before = Pt(10)
                r_doc = p_doc.add_run(
                    f"2.{d_idx} {d_name}  —  {d_info.get('verdict', 'NORMAL')} "
                    f"（实拍子图 {d_info.get('photo_panel_count', d_info['panel_count'])}，异常 {len(d_findings)} 条）"
                )
                r_doc.bold = True
                r_doc.font.size = Pt(11.5)
                r_doc.font.color.rgb = RGBColor(0x0F, 0x29, 0x42)
                if not d_findings:
                    p_cl = doc.add_paragraph()
                    p_cl.add_run("本篇论文未检出图像复用或篡改异常。").font.size = Pt(9.5)
                    continue
            for idx, f in enumerate(d_findings[:8], 1):
                if embedded_total >= 24:
                    break
                ph = doc.add_paragraph()
                ph.paragraph_format.space_before = Pt(6)
                r_ph = ph.add_run(f"[{f['finding_id']}] {f['title']}  —  {f['verdict']} ({f['confidence']}%)")
                r_ph.bold = True
                r_ph.font.size = Pt(10.5)
                r_ph.font.color.rgb = RGBColor(0xDC, 0x26, 0x26) if f["verdict"] == "HIGH_CLONE" else RGBColor(0xB4, 0x53, 0x09)

                pd = doc.add_paragraph()
                pd.add_run(f"证据摘要：{f['summary_zh']}").font.size = Pt(9.5)

                pf = Path(f.get("proof_image") or "")
                if pf.exists() and pf.is_file():
                    pi = doc.add_paragraph()
                    pi.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    pi.add_run().add_picture(str(pf), width=Cm(15.8))
                    embedded_total += 1

        cross_f = [f for f in findings if f.get("cross_document")]
        if cross_f:
            p_cr = doc.add_paragraph()
            p_cr.paragraph_format.space_before = Pt(10)
            r_cr = p_cr.add_run(f"跨论文图像复用线索（共 {len(cross_f)} 条）")
            r_cr.bold = True
            r_cr.font.size = Pt(11.5)
            r_cr.font.color.rgb = RGBColor(0xDC, 0x26, 0x26)
            for f in cross_f[:8]:
                ph = doc.add_paragraph()
                ph.add_run(f"[{f['finding_id']}] {f['doc_label']} · {f['title']} — {f['summary_zh']}").font.size = Pt(9.5)
                pf = Path(f.get("proof_image") or "")
                if pf.exists() and pf.is_file():
                    pi = doc.add_paragraph()
                    pi.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    pi.add_run().add_picture(str(pf), width=Cm(15.8))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out_path))
    return out_path
