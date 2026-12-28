import React, { useState } from 'react';
import { Eye, Upload } from 'lucide-react';
import { ForensicViewer } from '../components/ForensicViewer';
import { filterImgUrl } from '../services/api';
import type { AuditResult, FilterMode, Lang } from '../types/audit';

interface SandboxPageProps {
  lang: Lang;
  isRunning: boolean;
  sandboxResult: AuditResult | null;
  onCompareFiles: (files: File[]) => void;
}

export const SandboxPage: React.FC<SandboxPageProps> = ({ lang, isRunning, sandboxResult, onCompareFiles }) => {
  const [dragOver, setDragOver] = useState(false);
  const [filterMode, setFilterMode] = useState<FilterMode>('false_color');

  const finding = sandboxResult?.findings?.[0] || null;
  const firstPanel = sandboxResult?.panels?.[0] || null;

  return (
    <div className="flex-1 flex min-h-0 overflow-hidden">
      <div className="flex-1 flex flex-col p-4 gap-3 overflow-y-auto">
        <div>
          <h2 className="text-base font-bold text-slate-900 dark:text-slate-100 flex items-center gap-2">
            <Eye className="w-4 h-4 text-[#0F2942] dark:text-sky-400" />
            {lang === 'zh' ? '单图照妖镜 / 双图快速比对沙盒' : 'Single-Image WB Inspector & Pair Comparison Sandbox'}
          </h2>
          <p className="text-xs text-slate-500 mt-0.5">
            {lang === 'zh'
              ? '拖入 1 张图片即可运行图内 Copy-Move + 6 种 WB 照妖镜滤镜；同时拖入 2–6 张图片可即时比对旋转/镜像/裁剪/换伪彩复用。'
              : 'Drop 1 image for Copy-Move + 6 Sherloq forensic filters, or 2–6 images for instant RootSIFT+MAGSAC++ comparison.'}
          </p>
        </div>

        <label
          onDragOver={(e) => { e.preventDefault(); setDragOver(true); }}
          onDragLeave={() => setDragOver(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragOver(false);
            const fls = Array.from(e.dataTransfer.files || []);
            if (fls.length) onCompareFiles(fls);
          }}
          className={`rounded-xl border-2 border-dashed p-8 text-center cursor-pointer transition-all ${
            dragOver ? 'border-[#0F2942] bg-sky-50/70' : 'border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 hover:border-[#0F2942]'
          }`}
        >
          <input
            type="file"
            multiple
            accept="image/*"
            className="hidden"
            onChange={(e) => {
              const fls = Array.from(e.target.files || []);
              if (fls.length) onCompareFiles(fls);
            }}
          />
          <Upload className="w-8 h-8 mx-auto text-slate-400 mb-2" />
          <div className="text-sm font-semibold text-slate-700 dark:text-slate-200">
            {isRunning
              ? (lang === 'zh' ? '正在执行 RootSIFT + 照妖镜分析…' : 'Analyzing...')
              : (lang === 'zh' ? '拖拽或点击选择 1 张或多张 PNG / JPG / TIFF 图像' : 'Drop or click to pick 1 or more PNG / JPG / TIFF images')}
          </div>
        </label>

        {firstPanel && (
          <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-3 space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-xs font-bold text-slate-800 dark:text-slate-100">
                {lang === 'zh' ? `实时照妖镜预览：${firstPanel.panel_id}` : `Live Forensic Preview: ${firstPanel.panel_id}`}
              </span>
              <div className="flex flex-wrap gap-1">
                {(['original', 'clahe', 'false_color', 'ela', 'noise_map', 'gradient'] as FilterMode[]).map((m) => (
                  <button
                    key={m}
                    onClick={() => setFilterMode(m)}
                    className={`px-2 py-0.5 rounded text-[10px] font-semibold border ${
                      filterMode === m ? 'bg-[#0F2942] text-white border-[#0F2942]' : 'border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-300'
                    }`}
                  >
                    {m}
                  </button>
                ))}
              </div>
            </div>
            <div className="rounded-lg overflow-hidden bg-slate-950 border border-slate-800">
              <img src={filterImgUrl(firstPanel.panel_file, filterMode)} alt="Sandbox Filter" className="max-h-[380px] mx-auto object-contain" />
            </div>
          </div>
        )}
      </div>

      <ForensicViewer finding={finding} lang={lang} />
    </div>
  );
};
