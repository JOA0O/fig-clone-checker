import React, { useMemo, useState } from 'react';
import { ChevronLeft, ChevronRight, Grid } from 'lucide-react';
import { filterImgUrl, imgUrl } from '../services/api';
import type { DocumentSummary, FilterMode, Lang, PanelMeta } from '../types/audit';

interface GalleryPageProps {
  documents: DocumentSummary[];
  panels: PanelMeta[];
  selectedDocId: string | null;
  onSelectDoc: (docId: string) => void;
  lang: Lang;
}

export const GalleryPage: React.FC<GalleryPageProps> = ({
  documents,
  panels,
  selectedDocId,
  onSelectDoc,
  lang,
}) => {
  const [showCharts, setShowCharts] = useState(false);
  const [selected, setSelected] = useState<PanelMeta | null>(null);
  const [mode, setMode] = useState<FilterMode>('clahe');

  const isBatch = documents.length > 1;
  const activeDoc = useMemo(() => {
    if (!documents.length) return null;
    return documents.find((d) => d.doc_id === selectedDocId) || documents[0];
  }, [documents, selectedDocId]);

  const activeIdx = activeDoc ? documents.findIndex((d) => d.doc_id === activeDoc.doc_id) : -1;

  const docPanels = useMemo(() => {
    const scoped = isBatch && activeDoc ? panels.filter((p) => p.doc_id === activeDoc.doc_id) : panels;
    return showCharts ? scoped : scoped.filter((p) => p.panel_kind !== 'chart_or_text' && p.panel_kind !== 'schematic_or_ga');
  }, [panels, isBatch, activeDoc, showCharts]);

  const currentSelected = useMemo(() => {
    if (selected && docPanels.some((p) => p.doc_id === selected.doc_id && p.panel_id === selected.panel_id)) {
      return selected;
    }
    return docPanels[0] || null;
  }, [selected, docPanels]);

  return (
    <div className="flex-1 flex min-h-0 overflow-hidden">
      <div className="flex-1 flex flex-col min-w-0 overflow-hidden">
        {isBatch && activeDoc && (
          <div className="px-4 py-2.5 border-b border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 flex flex-wrap items-center justify-between gap-2 shrink-0">
            <div className="flex items-center gap-2 min-w-0">
              <span className="px-2 py-0.5 rounded bg-[#0F2942] text-white text-[10px] font-bold">
                {activeIdx + 1} / {documents.length}
              </span>
              <span className="text-xs font-bold truncate text-slate-800 dark:text-slate-100">
                {activeDoc.file_name || activeDoc.doc_id}
              </span>
            </div>
            <div className="flex items-center gap-1.5">
              <button
                disabled={activeIdx <= 0}
                onClick={() => onSelectDoc(documents[activeIdx - 1].doc_id)}
                className="px-2 py-1 rounded border border-slate-200 dark:border-slate-700 text-[11px] font-semibold disabled:opacity-35 flex items-center gap-0.5"
              >
                <ChevronLeft className="w-3.5 h-3.5" /> {lang === 'zh' ? '上一篇' : 'Prev'}
              </button>
              <button
                disabled={activeIdx >= documents.length - 1}
                onClick={() => onSelectDoc(documents[activeIdx + 1].doc_id)}
                className="px-2 py-1 rounded border border-slate-200 dark:border-slate-700 text-[11px] font-semibold disabled:opacity-35 flex items-center gap-0.5"
              >
                {lang === 'zh' ? '下一篇' : 'Next'} <ChevronRight className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>
        )}

        <div className="flex-1 overflow-y-auto p-4">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-base font-bold text-slate-900 dark:text-slate-100 flex items-center gap-2">
              <Grid className="w-4 h-4 text-[#0F2942] dark:text-sky-400" />
              {lang === 'zh' ? `本篇拆分子图画廊 (${docPanels.length})` : `Extracted Panels (${docPanels.length})`}
            </h2>
            <button
              onClick={() => setShowCharts((v) => !v)}
              className={`px-2.5 py-1 rounded-md text-[11px] font-semibold border ${
                showCharts
                  ? 'bg-[#0F2942] text-white border-[#0F2942]'
                  : 'border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-300'
              }`}
            >
              {showCharts
                ? (lang === 'zh' ? '已显示图表/示意图/GA（点击隐藏）' : 'Showing Charts/GA (Click to Hide)')
                : (lang === 'zh' ? '仅看实拍图（点击显示已过滤图表/GA）' : 'Photo Only (Show Filtered Charts/GA)')}
            </button>
          </div>

          <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-3">
            {docPanels.map((p) => (
              <button
                key={`${p.doc_id}-${p.panel_id}`}
                onClick={() => setSelected(p)}
                className={`text-left rounded-lg border overflow-hidden bg-white dark:bg-slate-900 transition-all hover:shadow-md ${
                  currentSelected?.panel_id === p.panel_id && currentSelected?.doc_id === p.doc_id
                    ? 'border-[#0F2942] ring-2 ring-[#0F2942]/20'
                    : 'border-slate-200 dark:border-slate-800'
                }`}
              >
                <div className="h-32 bg-slate-950 flex items-center justify-center overflow-hidden">
                  {p.panel_file && <img src={imgUrl(p.panel_file)} alt={p.panel_id} className="max-h-full max-w-full object-contain" />}
                </div>
                <div className="p-2">
                  <div className="text-xs font-bold truncate text-slate-800 dark:text-slate-100">{p.panel_id}</div>
                  <div className="text-[10px] font-mono-code text-slate-400">
                    {p.width}×{p.height} · {p.panel_kind}
                  </div>
                </div>
              </button>
            ))}
          </div>
        </div>
      </div>

      <aside className="w-[420px] shrink-0 border-l border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-3.5 flex flex-col gap-3 overflow-y-auto">
        {currentSelected ? (
          <>
            <div>
              <div className="text-[10px] font-mono-code text-slate-400">{currentSelected.doc_id} · {currentSelected.width}×{currentSelected.height}</div>
              <h3 className="text-sm font-bold text-slate-900 dark:text-slate-100">{currentSelected.panel_id}</h3>
            </div>
            <div className="flex flex-wrap gap-1">
              {(['original', 'clahe', 'false_color', 'ela', 'noise_map', 'gradient'] as FilterMode[]).map((m) => (
                <button
                  key={m}
                  onClick={() => setMode(m)}
                  className={`px-2 py-1 rounded text-[10px] font-semibold border ${
                    mode === m ? 'bg-[#0F2942] text-white border-[#0F2942]' : 'border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-300'
                  }`}
                >
                  {m}
                </button>
              ))}
            </div>
            <div className="rounded-lg overflow-hidden bg-slate-950 border border-slate-800">
              <img src={filterImgUrl(currentSelected.panel_file, mode)} alt={currentSelected.panel_id} className="w-full h-auto block" />
            </div>
          </>
        ) : (
          <div className="text-xs text-slate-400 m-auto">{lang === 'zh' ? '点击左侧任意子图开启照妖镜检视。' : 'Select any panel to inspect.'}</div>
        )}
      </aside>
    </div>
  );
};
