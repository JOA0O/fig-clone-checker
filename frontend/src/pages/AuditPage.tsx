import React, { useMemo, useState } from 'react';
import {
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  FileSpreadsheet,
  FileText,
  FolderOpen,
  GitCompareArrows,
  Play,
  Search,
  Upload,
} from 'lucide-react';
import { ForensicViewer } from '../components/ForensicViewer';
import { VerdictBadge } from '../components/VerdictBadge';
import type { AppSettings, AuditResult, DocumentSummary, FindingItem, Lang } from '../types/audit';

type ToggleKey =
  | 'auto_split'
  | 'check_intra_copymove'
  | 'check_wb_retouch'
  | 'check_wb_strips'
  | 'check_vector_spectra'
  | 'filter_charts'
  | 'filter_smart_fp'
  | 'cross_doc_compare'
  | 'recursive';

interface AuditPageProps {
  isDemoData: boolean;
  inputPath: string;
  settings: AppSettings;
  isRunning: boolean;
  auditResult: AuditResult | null;
  selectedDocId: string | null;
  selectedFindingId: string | null;
  lang: Lang;
  onChangeInputPath: (v: string) => void;
  onToggleSetting: (key: ToggleKey) => void;
  onPickFile: () => void;
  onPickFolder: () => void;
  onDropFiles: (files: File[]) => void;
  onRunAudit: () => void;
  onSelectDoc: (docId: string) => void;
  onSelectFinding: (id: string) => void;
  onOpenPath: (path: string) => void;
}

export const AuditPage: React.FC<AuditPageProps> = ({
  isDemoData,
  inputPath,
  settings,
  isRunning,
  auditResult,
  selectedDocId,
  selectedFindingId,
  lang,
  onChangeInputPath,
  onToggleSetting,
  onPickFile,
  onPickFolder,
  onDropFiles,
  onRunAudit,
  onSelectDoc,
  onSelectFinding,
  onOpenPath,
}) => {
  const [dragOver, setDragOver] = useState(false);
  const [typeFilter, setTypeFilter] = useState('ALL');
  const [query, setQuery] = useState('');
  const [onlyFlaggedDocs, setOnlyFlaggedDocs] = useState(false);

  const documents: DocumentSummary[] = auditResult?.documents || [];
  const allFindings = auditResult?.findings || [];
  const s = auditResult?.summary;
  const outputs = auditResult?.outputs;
  const isBatch = documents.length > 1;
  const isCrossDocView = selectedDocId === '__CROSS_DOC__';

  const crossDocFindings = useMemo(() => allFindings.filter((f) => Boolean(f.cross_document)), [allFindings]);

  const visibleDocs = useMemo(() => {
    if (!onlyFlaggedDocs) return documents;
    return documents.filter((d) => (d.findings_count ?? 0) > 0);
  }, [documents, onlyFlaggedDocs]);

  const activeDoc: DocumentSummary | null = useMemo(() => {
    if (!documents.length || isCrossDocView) return null;
    return documents.find((d) => d.doc_id === selectedDocId) || documents[0];
  }, [documents, selectedDocId, isCrossDocView]);

  const activeDocIdx = useMemo(() => {
    if (!activeDoc) return -1;
    return visibleDocs.findIndex((d) => d.doc_id === activeDoc.doc_id);
  }, [visibleDocs, activeDoc]);

  // Findings strictly scoped to ONE paper at a time (or Cross-Paper view when explicitly clicked)
  const scopedFindings = useMemo(() => {
    if (!isBatch) return allFindings;
    if (isCrossDocView) return crossDocFindings;
    if (!activeDoc) return [];
    return allFindings.filter((f) => !f.cross_document && (f.doc_id || f.doc_label) === activeDoc.doc_id);
  }, [allFindings, crossDocFindings, isBatch, isCrossDocView, activeDoc]);

  const filtered = useMemo(() => {
    return scopedFindings.filter((f) => {
      if (typeFilter !== 'ALL' && f.finding_type !== typeFilter) return false;
      if (query.trim()) {
        const q = query.toLowerCase();
        if (!`${f.finding_id} ${f.title} ${f.transform_or_kind} ${f.summary_zh} ${f.summary_en}`.toLowerCase().includes(q)) return false;
      }
      return true;
    });
  }, [scopedFindings, typeFilter, query]);

  const selected: FindingItem | null = useMemo(() => {
    if (!scopedFindings.length) return null;
    return scopedFindings.find((f) => f.finding_id === selectedFindingId) || filtered[0] || scopedFindings[0];
  }, [scopedFindings, filtered, selectedFindingId]);

  const goPrevDoc = () => {
    if (activeDocIdx > 0) {
      setTypeFilter('ALL');
      onSelectDoc(visibleDocs[activeDocIdx - 1].doc_id);
    }
  };

  const goNextDoc = () => {
    if (activeDocIdx >= 0 && activeDocIdx < visibleDocs.length - 1) {
      setTypeFilter('ALL');
      onSelectDoc(visibleDocs[activeDocIdx + 1].doc_id);
    }
  };

  // KPIs scoped to the currently active paper (never cluttered across 10 papers!)
  const kpiPanels = isBatch && activeDoc
    ? (activeDoc.photo_panel_count ?? activeDoc.panel_count)
    : (s?.photo_panels ?? s?.total_panels ?? 0);
  const kpiFilteredCharts = isBatch && activeDoc
    ? (activeDoc.filtered_chart_count ?? 0)
    : (s?.filtered_chart_panels ?? 0);
  const kpiWbStrips = isBatch && activeDoc
    ? (activeDoc.wb_strip_count ?? 0)
    : (s?.total_wb_strips ?? 0);
  const kpiCurves = isBatch && activeDoc ? activeDoc.vector_curve_count : (s?.total_vector_curves ?? 0);
  const kpiCross = scopedFindings.filter((f) => f.finding_type === 'CROSS_PANEL_REUSE').length;
  const kpiWbClone = scopedFindings.filter((f) => f.finding_type === 'WB_STRIP_CLONE').length;
  const kpiCm = scopedFindings.filter((f) => f.finding_type === 'INTRA_COPY_MOVE').length;
  const kpiWb = scopedFindings.filter((f) => f.finding_type === 'WB_SPLICE_OR_RETOUCH').length;
  const kpiSpec = scopedFindings.filter((f) => f.finding_type === 'VECTOR_SPECTRA_CLONE').length;

  const kpiSuppressed =
    (s?.suppressed_zoom_count ?? 0) + (s?.suppressed_multimodal_count ?? 0) + (s?.suppressed_ga_reuse_count ?? 0);

  const kpis = [
    {
      label: lang === 'zh' ? '实拍子图 / WB条带' : 'Photo / WB Strips',
      val: `${kpiPanels} / ${kpiWbStrips}`,
      sub: lang === 'zh'
        ? `滤图表/示意图 ${kpiFilteredCharts} · 豁免 ${kpiSuppressed} · 曲线 ${kpiCurves}`
        : `${kpiFilteredCharts} charts/GA · ${kpiSuppressed} exempt · ${kpiCurves} curves`,
      cls: 'text-[#0F2942] dark:text-sky-300',
      ft: 'ALL',
    },
    {
      label: lang === 'zh' ? '跨子图复用' : 'Cross-Panel Reuse',
      val: `${kpiCross}`,
      sub: lang === 'zh' ? '含小图2x/旋转/翻转/换伪彩' : 'Small-2x / Rot / Flip / Color',
      cls: kpiCross > 0 ? 'text-red-600 dark:text-red-400' : 'text-emerald-600 dark:text-emerald-400',
      ft: 'CROSS_PANEL_REUSE',
    },
    {
      label: lang === 'zh' ? 'WB条带 / 图内克隆' : 'WB Clone / Copy-Move',
      val: `${kpiWbClone + kpiCm}`,
      sub: `${kpiWbClone} WB条带 · ${kpiCm} Copy-Move`,
      cls: (kpiWbClone + kpiCm) > 0 ? 'text-red-600 dark:text-red-400' : 'text-emerald-600 dark:text-emerald-400',
      ft: kpiWbClone > 0 ? 'WB_STRIP_CLONE' : 'INTRA_COPY_MOVE',
    },
    {
      label: lang === 'zh' ? 'WB拼接 / 矢量谱图' : 'WB Splice / Spectra',
      val: `${kpiWb + kpiSpec}`,
      sub: `${kpiWb} WB修图 · ${kpiSpec} 谱图`,
      cls: (kpiWb + kpiSpec) > 0 ? 'text-violet-600 dark:text-violet-400' : 'text-emerald-600 dark:text-emerald-400',
      ft: kpiSpec > 0 ? 'VECTOR_SPECTRA_CLONE' : 'WB_SPLICE_OR_RETOUCH',
    },
  ];

  const flaggedDocsCount = documents.filter((d) => (d.findings_count ?? 0) > 0).length;

  return (
    <div className="flex-1 flex min-h-0 overflow-hidden">
      <div className="flex-1 flex flex-col min-w-0 p-3.5 gap-2.5 overflow-hidden">
        {/* Dropzone & Controls */}
        <div
          onDragOver={(e) => { e.preventDefault(); setDragOver(true); }}
          onDragLeave={() => setDragOver(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragOver(false);
            const fls = Array.from(e.dataTransfer.files || []);
            if (fls.length) onDropFiles(fls);
          }}
          className={`rounded-lg border p-3 bg-white dark:bg-slate-900 shrink-0 transition-all ${
            dragOver ? 'border-[#0F2942] bg-sky-50/70 ring-2 ring-sky-200' : 'border-slate-200/80 dark:border-slate-800 shadow-sm'
          }`}
        >
          <div className="flex flex-wrap items-center gap-2">
            <div className="flex-1 min-w-[220px] flex items-center gap-2 px-2.5 h-9 rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50/70 dark:bg-slate-950/60">
              <Upload className="w-4 h-4 text-slate-400 shrink-0" />
              <input
                value={inputPath}
                onChange={(e) => onChangeInputPath(e.target.value)}
                placeholder={lang === 'zh' ? '拖入论文 PDF / DOCX / 图片，或批量论文文件夹（自动逐篇展示）…' : 'Drop PDF, DOCX, images, or batch paper folder...'}
                className="w-full bg-transparent text-xs font-mono-code text-slate-800 dark:text-slate-100 placeholder:text-slate-400 focus:outline-none"
              />
            </div>
            <button onClick={onPickFile} className="h-9 px-3 rounded-lg border border-slate-200 dark:border-slate-700 bg-[#E5EEFF]/70 dark:bg-slate-800 text-[#0F2942] dark:text-slate-100 text-xs font-semibold hover:bg-[#D1E4FF]">
              {lang === 'zh' ? '选文件' : 'File'}
            </button>
            <button onClick={onPickFolder} className="h-9 px-3 rounded-lg border border-slate-200 dark:border-slate-700 bg-[#E5EEFF]/70 dark:bg-slate-800 text-[#0F2942] dark:text-slate-100 text-xs font-semibold hover:bg-[#D1E4FF]">
              {lang === 'zh' ? '选目录' : 'Folder'}
            </button>
            <button
              disabled={isRunning || !inputPath.trim()}
              onClick={onRunAudit}
              className="h-9 px-4 rounded-lg bg-[#0F2942] hover:bg-[#001428] disabled:opacity-45 text-white text-xs font-semibold flex items-center gap-1.5 shadow-sm"
            >
              <Play className="w-3.5 h-3.5 fill-current" />
              {isRunning ? (lang === 'zh' ? '扫描中…' : 'Scanning...') : (lang === 'zh' ? '开始图像查重' : 'Run Figure Scan')}
            </button>
          </div>

          <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-1.5">
              {(
                [
                  ['filter_charts', lang === 'zh' ? '屏蔽图表/示意图/GA' : 'Skip Charts/Schematics/GA'],
                  ['filter_smart_fp', lang === 'zh' ? '豁免放大框/多通道' : 'Skip Zoom/Multi-Modal'],
                  ['check_wb_strips', lang === 'zh' ? 'WB窄条带查重' : 'WB Strip NCC'],
                  ['auto_split', lang === 'zh' ? '自动拆分子图' : 'Auto-Split'],
                  ['check_intra_copymove', lang === 'zh' ? '图内Copy-Move' : 'Copy-Move'],
                  ['check_wb_retouch', lang === 'zh' ? 'WB拼接/抹平' : 'WB Splice'],
                  ['check_vector_spectra', lang === 'zh' ? 'PDF矢量谱图' : 'Spectra'],
                  ['cross_doc_compare', lang === 'zh' ? '跨文章查重' : 'Cross-Paper'],
                ] as const
              ).map(([k, lbl]) => (
                <button
                  key={k}
                  onClick={() => onToggleSetting(k)}
                  className={`px-2 py-0.5 rounded-full text-[11px] font-medium border transition-colors ${
                    settings[k]
                      ? 'bg-[#E5EEFF] dark:bg-sky-950/60 border-[#0F2942]/25 text-[#0F2942] dark:text-sky-200'
                      : 'bg-slate-50 dark:bg-slate-800/60 border-slate-200 dark:border-slate-700 text-slate-500'
                  }`}
                >
                  {settings[k] ? '✓ ' : ''}
                  {lbl}
                </button>
              ))}
              {isDemoData && (
                <span className="text-[10px] text-amber-700 dark:text-amber-300 bg-amber-50 dark:bg-amber-950/40 border border-amber-200 px-2 py-0.5 rounded-full">
                  {lang === 'zh' ? '内置演示' : 'Demo'}
                </span>
              )}
            </div>

            {outputs?.output_dir && (
              <div className="flex items-center gap-1.5">
                {outputs.excel_path && (
                  <button onClick={() => onOpenPath(outputs.excel_path!)} className="px-2.5 py-1 rounded-md border border-emerald-200 bg-emerald-50 text-emerald-800 text-[11px] font-semibold flex items-center gap-1">
                    <FileSpreadsheet className="w-3.5 h-3.5" /> Excel
                  </button>
                )}
                {outputs.word_path && (
                  <button onClick={() => onOpenPath(outputs.word_path!)} className="px-2.5 py-1 rounded-md border border-sky-200 bg-sky-50 text-sky-800 text-[11px] font-semibold flex items-center gap-1">
                    <FileText className="w-3.5 h-3.5" /> Word
                  </button>
                )}
                <button onClick={() => onOpenPath(outputs.output_dir!)} className="px-2.5 py-1 rounded-md border border-slate-200 bg-white dark:bg-slate-800 text-slate-700 dark:text-slate-200 text-[11px] font-semibold flex items-center gap-1">
                  <FolderOpen className="w-3.5 h-3.5" /> {lang === 'zh' ? '目录' : 'Folder'}
                </button>
              </div>
            )}
          </div>
        </div>

        {/* Batch Mode: Dedicated Paper-by-Paper Navigator (One Paper at a Time!) */}
        {isBatch && (
          <div className="rounded-lg border border-slate-200/90 dark:border-slate-800 bg-white dark:bg-slate-900 p-2.5 shrink-0 shadow-sm space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2 min-w-0">
                <span className="px-2 py-0.5 rounded bg-[#0F2942] text-white text-[10px] font-bold shrink-0">
                  {isCrossDocView
                    ? (lang === 'zh' ? '跨篇比对' : 'Cross-Paper')
                    : (lang === 'zh'
                        ? `逐篇核查 · 第 ${Math.max(1, activeDocIdx + 1)} / ${visibleDocs.length} 篇`
                        : `Paper ${Math.max(1, activeDocIdx + 1)} / ${visibleDocs.length}`)}
                </span>
                <span className="text-xs font-bold text-slate-900 dark:text-slate-100 truncate" title={activeDoc?.file_name || activeDoc?.doc_id}>
                  {isCrossDocView
                    ? (lang === 'zh' ? `跨文章图像复用线索（共 ${crossDocFindings.length} 条）` : `Cross-Document Matches (${crossDocFindings.length})`)
                    : (activeDoc?.file_name || activeDoc?.doc_id)}
                </span>
                {!isCrossDocView && activeDoc?.verdict && (
                  <VerdictBadge verdict={activeDoc.verdict} lang={lang} compact />
                )}
              </div>

              <div className="flex items-center gap-1.5 shrink-0">
                <button
                  onClick={() => {
                    const next = !onlyFlaggedDocs;
                    setOnlyFlaggedDocs(next);
                    if (next) {
                      const firstFlag = documents.find((d) => (d.findings_count ?? 0) > 0);
                      if (firstFlag) onSelectDoc(firstFlag.doc_id);
                    }
                  }}
                  className={`px-2 py-1 rounded text-[11px] font-semibold border transition-colors ${
                    onlyFlaggedDocs
                      ? 'bg-red-50 border-red-200 text-red-700 dark:bg-red-950/50 dark:border-red-800 dark:text-red-300'
                      : 'border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-300 hover:bg-slate-50 dark:hover:bg-slate-800'
                  }`}
                >
                  {onlyFlaggedDocs
                    ? (lang === 'zh' ? `仅看异常 (${flaggedDocsCount})` : `Flagged Only (${flaggedDocsCount})`)
                    : (lang === 'zh' ? `全部 ${documents.length} 篇 (${flaggedDocsCount} 篇异常)` : `All ${documents.length} (${flaggedDocsCount} flagged)`)}
                </button>

                {crossDocFindings.length > 0 && (
                  <button
                    onClick={() => { setTypeFilter('ALL'); onSelectDoc('__CROSS_DOC__'); }}
                    className={`px-2 py-1 rounded text-[11px] font-semibold border flex items-center gap-1 ${
                      isCrossDocView
                        ? 'bg-red-600 text-white border-red-600'
                        : 'border-red-200 bg-red-50 text-red-700 hover:bg-red-100'
                    }`}
                  >
                    <GitCompareArrows className="w-3 h-3" />
                    {lang === 'zh' ? `跨篇 (${crossDocFindings.length})` : `Cross (${crossDocFindings.length})`}
                  </button>
                )}

                <div className="inline-flex items-center rounded-md border border-slate-200 dark:border-slate-700 overflow-hidden">
                  <button
                    disabled={isCrossDocView || activeDocIdx <= 0}
                    onClick={goPrevDoc}
                    className="px-2 py-1 text-[11px] font-semibold text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 disabled:opacity-35 flex items-center gap-0.5"
                  >
                    <ChevronLeft className="w-3.5 h-3.5" />
                    {lang === 'zh' ? '上一篇' : 'Prev'}
                  </button>
                  <span className="w-px h-4 bg-slate-200 dark:bg-slate-700" />
                  <button
                    disabled={isCrossDocView || activeDocIdx < 0 || activeDocIdx >= visibleDocs.length - 1}
                    onClick={goNextDoc}
                    className="px-2 py-1 text-[11px] font-semibold text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 disabled:opacity-35 flex items-center gap-0.5"
                  >
                    {lang === 'zh' ? '下一篇' : 'Next'}
                    <ChevronRight className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
            </div>

            {/* Horizontally Scrollable Clean Paper Strip */}
            <div className="flex items-center gap-1.5 overflow-x-auto pb-0.5">
              {visibleDocs.map((d, idx) => {
                const isSel = !isCrossDocView && activeDoc?.doc_id === d.doc_id;
                const hi = d.high_clone_count ?? 0;
                const su = d.suspicious_count ?? 0;
                const tot = d.findings_count ?? 0;
                return (
                  <button
                    key={d.doc_id}
                    onClick={() => { setTypeFilter('ALL'); onSelectDoc(d.doc_id); }}
                    title={d.file_name || d.doc_id}
                    className={`shrink-0 w-[188px] text-left px-2.5 py-1.5 rounded-md border transition-all ${
                      isSel
                        ? 'bg-[#E5EEFF] dark:bg-sky-950/70 border-[#0F2942] dark:border-sky-400 shadow-sm'
                        : 'bg-slate-50/70 dark:bg-slate-800/40 border-slate-200/80 dark:border-slate-700/80 hover:bg-slate-100 dark:hover:bg-slate-800'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-1.5">
                      <span className="text-[10px] font-mono-code font-bold text-slate-400">
                        #{String(idx + 1).padStart(2, '0')}
                      </span>
                      {hi > 0 ? (
                        <span className="px-1.5 py-0.2 rounded-full bg-red-100 dark:bg-red-950 text-red-700 dark:text-red-300 text-[10px] font-bold">
                          {hi} {lang === 'zh' ? '高危' : 'High'}
                        </span>
                      ) : su > 0 ? (
                        <span className="px-1.5 py-0.2 rounded-full bg-amber-100 dark:bg-amber-950 text-amber-700 dark:text-amber-300 text-[10px] font-bold">
                          {su} {lang === 'zh' ? '疑似' : 'Susp'}
                        </span>
                      ) : (
                        <span className="px-1.5 py-0.2 rounded-full bg-emerald-100 dark:bg-emerald-950 text-emerald-700 dark:text-emerald-300 text-[10px] font-bold">
                          ✓ {lang === 'zh' ? '正常' : 'Clean'}
                        </span>
                      )}
                    </div>
                    <div className="mt-0.5 text-[11px] font-semibold text-slate-800 dark:text-slate-100 truncate">
                      {d.file_name || d.doc_id}
                    </div>
                    <div className="text-[10px] font-mono-code text-slate-400 truncate">
                      {lang === 'zh'
                        ? `实拍 ${d.photo_panel_count ?? d.panel_count} · 线索 ${tot}`
                        : `Photo ${d.photo_panel_count ?? d.panel_count} · Alert ${tot}`}
                    </div>
                  </button>
                );
              })}
            </div>
          </div>
        )}

        {/* 4 Scoped KPI Cards */}
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-2 shrink-0">
          {kpis.map((k) => (
            <button
              key={k.label}
              onClick={() => setTypeFilter(typeFilter === k.ft ? 'ALL' : k.ft)}
              className={`text-left rounded-lg border p-2.5 bg-white dark:bg-slate-900 transition-all ${
                typeFilter === k.ft && k.ft !== 'ALL' ? 'border-[#0F2942] ring-1 ring-[#0F2942]/20' : 'border-slate-200/80 dark:border-slate-800'
              }`}
            >
              <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">{k.label}</div>
              <div className={`mt-0.5 text-xl font-bold font-mono-code ${k.cls}`}>{k.val}</div>
              <div className="mt-0.5 text-[10.5px] text-slate-500 truncate">{k.sub}</div>
            </button>
          ))}
        </div>

        {/* Findings Table (Scoped Cleanly to Active Paper!) */}
        <div className="flex-1 min-h-0 rounded-lg border border-slate-200/80 dark:border-slate-800 bg-white dark:bg-slate-900 flex flex-col overflow-hidden shadow-sm">
          <div className="px-3 py-2 border-b border-slate-200/80 dark:border-slate-800 flex flex-wrap items-center justify-between gap-2 shrink-0">
            <div className="flex items-center gap-1 flex-wrap">
              {(
                [
                  ['ALL', lang === 'zh' ? `本篇全部 (${scopedFindings.length})` : `All (${scopedFindings.length})`],
                  ['CROSS_PANEL_REUSE', lang === 'zh' ? `跨图复用 (${kpiCross})` : `Cross-Panel (${kpiCross})`],
                  ['WB_STRIP_CLONE', lang === 'zh' ? `WB条带 (${kpiWbClone})` : `WB Strip (${kpiWbClone})`],
                  ['INTRA_COPY_MOVE', lang === 'zh' ? `图内克隆 (${kpiCm})` : `Copy-Move (${kpiCm})`],
                  ['WB_SPLICE_OR_RETOUCH', lang === 'zh' ? `WB修图 (${kpiWb})` : `WB Splice (${kpiWb})`],
                  ['VECTOR_SPECTRA_CLONE', lang === 'zh' ? `矢量谱图 (${kpiSpec})` : `Spectra (${kpiSpec})`],
                ] as const
              ).map(([code, lbl]) => (
                <button
                  key={code}
                  onClick={() => setTypeFilter(code)}
                  className={`px-2 py-1 rounded-md text-[11px] font-semibold ${
                    typeFilter === code ? 'bg-[#0F2942] text-white' : 'text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800'
                  }`}
                >
                  {lbl}
                </button>
              ))}
            </div>
            <div className="flex items-center gap-1.5 px-2.5 h-7 rounded-md border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-950">
              <Search className="w-3.5 h-3.5 text-slate-400" />
              <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder={lang === 'zh' ? '筛选图号/变换…' : 'Filter...'} className="bg-transparent text-xs w-32 focus:outline-none" />
            </div>
          </div>

          <div className="flex-1 overflow-auto">
            {scopedFindings.length === 0 ? (
              <div className="h-full flex flex-col items-center justify-center p-8 text-center gap-2.5">
                <CheckCircle2 className="w-9 h-9 text-emerald-500" />
                <div className="text-sm font-bold text-slate-800 dark:text-slate-100">
                  {lang === 'zh' ? '本篇论文未检出图像复用或篡改异常' : 'Clean — No Image or Spectra Clones Detected in This Paper'}
                </div>
                <p className="text-xs text-slate-500 max-w-md">
                  {activeDoc
                    ? (lang === 'zh'
                        ? `《${activeDoc.file_name || activeDoc.doc_id}》共核查 ${activeDoc.photo_panel_count ?? activeDoc.panel_count} 张显微/条带实拍子图（已自动屏蔽 ${activeDoc.filtered_chart_count ?? 0} 个图表与文字角标），均未触发高危或疑似预警。`
                        : `Scanned ${activeDoc.photo_panel_count ?? activeDoc.panel_count} photographic panels (${activeDoc.filtered_chart_count ?? 0} charts/labels skipped) with zero alerts.`)
                    : ''}
                </p>
                {isBatch && activeDocIdx >= 0 && activeDocIdx < visibleDocs.length - 1 && (
                  <button
                    onClick={goNextDoc}
                    className="mt-1 px-3.5 py-1.5 rounded-lg bg-[#0F2942] hover:bg-[#001428] text-white text-xs font-semibold flex items-center gap-1"
                  >
                    {lang === 'zh' ? '查看下一篇论文' : 'Next Paper'} <ChevronRight className="w-3.5 h-3.5" />
                  </button>
                )}
              </div>
            ) : (
              <table className="w-full text-left border-collapse">
                <thead className="sticky top-0 z-10 bg-slate-50/95 dark:bg-slate-800/95 border-b border-slate-200 dark:border-slate-700 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                  <tr>
                    <th className="py-2 px-3">{lang === 'zh' ? '涉及对象' : 'Target'}</th>
                    <th className="py-2 px-2">{lang === 'zh' ? '变换/类型' : 'Transform'}</th>
                    <th className="py-2 px-2">{lang === 'zh' ? '核心指标' : 'Metrics'}</th>
                    <th className="py-2 px-2 text-right">{lang === 'zh' ? '置信' : 'Conf'}</th>
                    <th className="py-2 px-3">{lang === 'zh' ? '判定' : 'Verdict'}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800 text-xs">
                  {filtered.map((f) => {
                    const active = selected?.finding_id === f.finding_id;
                    return (
                      <tr
                        key={f.finding_id}
                        onClick={() => onSelectFinding(f.finding_id)}
                        className={`cursor-pointer transition-colors ${
                          active ? 'bg-[#D1E4FF]/45 dark:bg-sky-950/50 border-l-2 border-l-[#0F2942]' : 'hover:bg-slate-50 dark:hover:bg-slate-800/50'
                        }`}
                      >
                        <td className="py-2.5 px-3 max-w-[215px]">
                          <div className="font-semibold text-slate-900 dark:text-slate-100 truncate">{f.title}</div>
                          <div className="text-[10px] text-slate-400 truncate">
                            {f.finding_id}{f.cross_document ? ` · ${f.doc_label}` : ''}
                          </div>
                        </td>
                        <td className="py-2.5 px-2 font-mono-code text-[11px] text-slate-700 dark:text-slate-300">
                          {f.transform_or_kind}
                        </td>
                        <td className="py-2.5 px-2 font-mono-code text-[11px] text-slate-500">{f.metric_text}</td>
                        <td className="py-2.5 px-2 text-right font-mono-code font-bold text-slate-800 dark:text-slate-200">
                          {f.confidence}%
                        </td>
                        <td className="py-2.5 px-3">
                          <VerdictBadge verdict={f.verdict} lang={lang} compact />
                        </td>
                      </tr>
                    );
                  })}
                  {filtered.length === 0 && (
                    <tr>
                      <td colSpan={5} className="py-10 text-center text-xs text-slate-400">
                        {lang === 'zh' ? '当前筛选条件下无匹配记录。' : 'No matching findings under this filter.'}
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            )}
          </div>
        </div>
      </div>

      <ForensicViewer finding={selected} lang={lang} />
    </div>
  );
};
