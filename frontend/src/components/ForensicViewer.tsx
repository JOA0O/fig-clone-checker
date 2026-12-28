import React, { useState } from 'react';
import { Columns2, Eye, Layers, ShieldAlert, Sliders } from 'lucide-react';
import { filterImgUrl, imgUrl } from '../services/api';
import type { FilterMode, FindingItem, Lang } from '../types/audit';
import { VerdictBadge } from './VerdictBadge';

interface ForensicViewerProps {
  finding: FindingItem | null;
  lang: Lang;
}

const FILTER_BTNS: Array<{ id: FilterMode; zh: string; en: string }> = [
  { id: 'original', zh: '原图', en: 'Original' },
  { id: 'clahe', zh: 'CLAHE 高反差', en: 'CLAHE' },
  { id: 'false_color', zh: 'Inferno 伪彩', en: 'Inferno' },
  { id: 'ela', zh: 'ELA 误差水平', en: 'ELA' },
  { id: 'noise_map', zh: '噪声方差热图', en: 'Noise Map' },
  { id: 'gradient', zh: '竖直拼接梯度', en: 'Seam Grad' },
];

export const ForensicViewer: React.FC<ForensicViewerProps> = ({ finding, lang }) => {
  const [viewMode, setViewMode] = useState<'proof' | 'overlay' | 'filters'>('proof');
  const [overlayStyle, setOverlayStyle] = useState<'opacity' | 'wipe'>('opacity');
  const [sliderVal, setSliderVal] = useState(50);
  const [filterMode, setFilterMode] = useState<FilterMode>('false_color');
  const [filterTarget, setFilterTarget] = useState<'a' | 'b'>('a');

  if (!finding) {
    return (
      <aside className="w-[460px] shrink-0 border-l border-slate-200/80 dark:border-slate-800 bg-white dark:bg-slate-900 flex items-center justify-center p-6 text-center text-xs text-slate-400">
        {lang === 'zh'
          ? '选中左侧任意取证条目，即可查看红框特征连线图、几何校正叠合滑块与 WB 照妖镜滤镜。'
          : 'Select any finding to inspect red-box match proofs, warped overlay slider, and Sherloq forensic filters.'}
      </aside>
    );
  }

  const hasOverlay = Boolean(finding.overlay_base_a && finding.overlay_warped_b);
  const hasFilterImg = Boolean(finding.panel_a_file);
  const activeMode =
    viewMode === 'overlay' && !hasOverlay
      ? 'proof'
      : viewMode === 'filters' && !hasFilterImg
        ? 'proof'
        : viewMode;

  const activeFilterPath = filterTarget === 'b' && finding.panel_b_file ? finding.panel_b_file : finding.panel_a_file;

  return (
    <aside className="w-[465px] shrink-0 border-l border-slate-200/80 dark:border-slate-800 bg-slate-50/70 dark:bg-slate-900/95 flex flex-col min-h-0">
      {/* Header */}
      <div className="p-3.5 border-b border-slate-200/80 dark:border-slate-800 bg-white dark:bg-slate-900 shrink-0">
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0">
            <div className="text-[10px] font-mono-code font-semibold uppercase text-slate-400">
              {finding.finding_id} · {finding.finding_type}
            </div>
            <h3 className="text-sm font-bold text-slate-900 dark:text-slate-100 truncate mt-0.5">
              {finding.title}
            </h3>
          </div>
          <VerdictBadge verdict={finding.verdict} lang={lang} />
        </div>

        <div className="mt-2 flex flex-wrap items-center gap-2 text-[11px] font-mono-code text-slate-600 dark:text-slate-300">
          <span className="px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800">{finding.transform_or_kind}</span>
          <span>{finding.metric_text}</span>
          <span className="font-bold text-red-600 dark:text-red-400">{finding.confidence}%</span>
        </div>

        {/* Interactive Mode Switcher */}
        <div className="mt-2.5 grid grid-cols-3 gap-1 p-0.5 rounded-lg bg-slate-100 dark:bg-slate-800 text-[11px]">
          <button
            onClick={() => setViewMode('proof')}
            className={`py-1.5 rounded-md font-semibold flex items-center justify-center gap-1 transition-colors ${
              activeMode === 'proof'
                ? 'bg-white dark:bg-slate-700 text-[#0F2942] dark:text-sky-300 shadow-sm'
                : 'text-slate-500 hover:text-slate-800'
            }`}
          >
            <Eye className="w-3.5 h-3.5" />
            {lang === 'zh' ? '红框铁证' : 'Match Proof'}
          </button>
          <button
            disabled={!hasOverlay}
            onClick={() => setViewMode('overlay')}
            className={`py-1.5 rounded-md font-semibold flex items-center justify-center gap-1 transition-colors disabled:opacity-35 ${
              activeMode === 'overlay'
                ? 'bg-white dark:bg-slate-700 text-[#0F2942] dark:text-sky-300 shadow-sm'
                : 'text-slate-500 hover:text-slate-800'
            }`}
          >
            <Layers className="w-3.5 h-3.5" />
            {lang === 'zh' ? '叠合滑块' : 'Overlay'}
          </button>
          <button
            disabled={!hasFilterImg}
            onClick={() => setViewMode('filters')}
            className={`py-1.5 rounded-md font-semibold flex items-center justify-center gap-1 transition-colors disabled:opacity-35 ${
              activeMode === 'filters'
                ? 'bg-white dark:bg-slate-700 text-[#0F2942] dark:text-sky-300 shadow-sm'
                : 'text-slate-500 hover:text-slate-800'
            }`}
          >
            <Sliders className="w-3.5 h-3.5" />
            {lang === 'zh' ? 'WB照妖镜' : 'Filters'}
          </button>
        </div>
      </div>

      {/* Scrollable Viewer Canvas */}
      <div className="flex-1 overflow-y-auto p-3 space-y-3">
        {/* Mode 1: Proof Plate */}
        {activeMode === 'proof' && finding.proof_image && (
          <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-950 p-2 shadow-sm">
            <img
              src={imgUrl(finding.proof_image)}
              alt="Forensic Proof"
              className="w-full h-auto rounded object-contain bg-slate-950"
            />
          </div>
        )}

        {/* Mode 2: Geometrically Registered Interactive Overlay & Curtain Wiper */}
        {activeMode === 'overlay' && hasOverlay && (
          <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-3 space-y-2.5 shadow-sm">
            <div className="flex items-center justify-between text-[11px]">
              <span className="font-bold text-slate-800 dark:text-slate-100">
                {lang === 'zh' ? 'MAGSAC++ 几何校正像素级叠合核验' : 'MAGSAC++ Registered Pixel Overlay'}
              </span>
              <div className="inline-flex rounded bg-slate-100 dark:bg-slate-800 p-0.5 text-[10px]">
                <button
                  onClick={() => setOverlayStyle('opacity')}
                  className={`px-2 py-0.5 rounded font-semibold ${
                    overlayStyle === 'opacity' ? 'bg-white dark:bg-slate-700 text-[#0F2942] dark:text-sky-300 shadow-sm' : 'text-slate-500'
                  }`}
                >
                  {lang === 'zh' ? '透明度叠合' : 'Opacity'}
                </button>
                <button
                  onClick={() => setOverlayStyle('wipe')}
                  className={`px-2 py-0.5 rounded font-semibold flex items-center gap-1 ${
                    overlayStyle === 'wipe' ? 'bg-white dark:bg-slate-700 text-[#0F2942] dark:text-sky-300 shadow-sm' : 'text-slate-500'
                  }`}
                >
                  <Columns2 className="w-3 h-3" />
                  {lang === 'zh' ? '卷帘对比' : 'Split Wipe'}
                </button>
              </div>
            </div>

            <div className="relative w-full overflow-hidden rounded-lg bg-slate-950 border border-slate-800 select-none">
              <img
                src={imgUrl(finding.overlay_base_a)}
                alt="Base Panel A"
                className="w-full h-auto block"
              />
              <img
                src={imgUrl(finding.overlay_warped_b)}
                alt="Warped Panel B"
                className="absolute inset-0 w-full h-full object-contain pointer-events-none"
                style={
                  overlayStyle === 'opacity'
                    ? { opacity: sliderVal / 100 }
                    : { clipPath: `inset(0 ${100 - sliderVal}% 0 0)` }
                }
              />
              {overlayStyle === 'wipe' && (
                <div
                  className="absolute top-0 bottom-0 w-0.5 bg-emerald-400 shadow pointer-events-none"
                  style={{ left: `${sliderVal}%` }}
                />
              )}
            </div>

            <div className="space-y-1">
              <div className="flex items-center justify-between text-[10px] font-mono-code text-slate-500">
                <span>Panel A (0%)</span>
                <span className="font-bold text-[#0F2942] dark:text-sky-300">{sliderVal}%</span>
                <span>Warped Panel B (100%)</span>
              </div>
              <input
                type="range"
                min={0}
                max={100}
                value={sliderVal}
                onChange={(e) => setSliderVal(Number(e.target.value))}
                className="w-full accent-[#0F2942] cursor-pointer"
              />
              <div className="flex justify-center gap-2 pt-1">
                {[0, 50, 100].map((v) => (
                  <button
                    key={v}
                    onClick={() => setSliderVal(v)}
                    className="px-2.5 py-0.5 rounded border border-slate-200 dark:border-slate-700 text-[10px] font-mono-code hover:bg-slate-100 dark:hover:bg-slate-800"
                  >
                    {v === 0 ? 'Only A' : v === 50 ? '50/50 Blend' : 'Only B (Warped)'}
                  </button>
                ))}
              </div>
            </div>
          </div>
        )}

        {/* Mode 3: Sherloq-Style Forensic Filters */}
        {activeMode === 'filters' && activeFilterPath && (
          <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-3 space-y-2.5 shadow-sm">
            <div className="flex items-center justify-between">
              <span className="text-[11px] font-bold text-slate-800 dark:text-slate-100">
                {lang === 'zh' ? 'Sherloq 风格“照妖镜”实时滤镜' : 'Sherloq-Style Live Forensic Filters'}
              </span>
              {finding.panel_b_file && (
                <div className="inline-flex rounded bg-slate-100 dark:bg-slate-800 p-0.5 text-[10px]">
                  <button
                    onClick={() => setFilterTarget('a')}
                    className={`px-2 py-0.5 rounded font-semibold ${filterTarget === 'a' ? 'bg-white dark:bg-slate-700 text-[#0F2942] dark:text-sky-300' : 'text-slate-500'}`}
                  >
                    Panel A
                  </button>
                  <button
                    onClick={() => setFilterTarget('b')}
                    className={`px-2 py-0.5 rounded font-semibold ${filterTarget === 'b' ? 'bg-white dark:bg-slate-700 text-[#0F2942] dark:text-sky-300' : 'text-slate-500'}`}
                  >
                    Panel B
                  </button>
                </div>
              )}
            </div>

            <div className="flex flex-wrap gap-1">
              {FILTER_BTNS.map((fb) => (
                <button
                  key={fb.id}
                  onClick={() => setFilterMode(fb.id)}
                  className={`px-2 py-1 rounded-md text-[10px] font-semibold border transition-colors ${
                    filterMode === fb.id
                      ? 'bg-[#0F2942] text-white border-[#0F2942]'
                      : 'border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-300 hover:bg-slate-50 dark:hover:bg-slate-800'
                  }`}
                >
                  {lang === 'zh' ? fb.zh : fb.en}
                </button>
              ))}
            </div>

            <div className="rounded-lg overflow-hidden bg-slate-950 border border-slate-800">
              <img
                src={filterImgUrl(activeFilterPath, filterMode)}
                alt={`Forensic ${filterMode}`}
                className="w-full h-auto block"
              />
            </div>
          </div>
        )}

        {/* Narrative Evidence Card */}
        <div
          className={`rounded-lg border p-3 text-xs space-y-1.5 ${
            finding.verdict === 'HIGH_CLONE'
              ? 'bg-red-50/80 dark:bg-red-950/35 border-red-200 dark:border-red-900 text-red-900 dark:text-red-200'
              : 'bg-amber-50/80 dark:bg-amber-950/35 border-amber-200 dark:border-amber-900 text-amber-900 dark:text-amber-200'
          }`}
        >
          <div className="flex items-center gap-1.5 font-bold">
            <ShieldAlert className="w-3.5 h-3.5 shrink-0" />
            {lang === 'zh' ? '取证判定与核验建议' : 'Forensic Verdict & Verification Note'}
          </div>
          <p className="text-[11px] leading-relaxed">{lang === 'zh' ? finding.summary_zh : finding.summary_en}</p>
          <p className="text-[10px] opacity-80 leading-relaxed">
            {lang === 'zh'
              ? '建议：点击上方「叠合滑块」拖动 0%↔100% 目视核验几何重合度，或对照原始未裁剪显微图/WB 全膜确认是否为误放图或拼接。'
              : 'Tip: Use the Overlay slider above for pixel-level confirmation and verify against original uncropped microscopy / raw gel files.'}
          </p>
        </div>
      </div>
    </aside>
  );
};
