import React, { useState } from 'react';
import { FolderOpen, Save, Settings as SettingsIcon } from 'lucide-react';
import type { AppSettings, Lang } from '../types/audit';

export const SettingsPage: React.FC<{
  settings: AppSettings;
  lang: Lang;
  onSave: (next: AppSettings) => void;
  onPickDir: () => Promise<string>;
}> = ({ settings, lang, onSave, onPickDir }) => {
  const [draft, setDraft] = useState(settings);
  const [saved, setSaved] = useState(false);

  return (
    <div className="flex-1 overflow-y-auto p-5">
      <div className="max-w-2xl mx-auto space-y-4">
        <h2 className="text-base font-bold text-slate-900 dark:text-slate-100 flex items-center gap-2">
          <SettingsIcon className="w-4 h-4 text-[#0F2942] dark:text-sky-400" />
          {lang === 'zh' ? '图像取证引擎参数设置' : 'Forensic Engine Settings'}
        </h2>
        <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4 space-y-4 shadow-sm text-xs">
          <div>
            <label className="block font-semibold text-slate-700 dark:text-slate-200 mb-1.5">
              {lang === 'zh' ? '匹配灵敏度 (MAGSAC++ 内点与比率阈值)' : 'Matching Sensitivity'}
            </label>
            <div className="grid grid-cols-3 gap-2">
              {(['relaxed', 'standard', 'strict'] as const).map((lvl) => (
                <button
                  key={lvl}
                  onClick={() => setDraft({ ...draft, sensitivity: lvl })}
                  className={`py-2 rounded-lg border font-semibold ${
                    draft.sensitivity === lvl ? 'bg-[#0F2942] text-white border-[#0F2942]' : 'border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-300'
                  }`}
                >
                  {lvl === 'relaxed' ? (lang === 'zh' ? '宽松 (极低误报)' : 'Relaxed') : lvl === 'standard' ? (lang === 'zh' ? '标准 (推荐)' : 'Standard') : (lang === 'zh' ? '严格 (深挖)' : 'Strict')}
                </button>
              ))}
            </div>
          </div>

          <div className="space-y-2">
            {(
              [
                ['filter_charts', lang === 'zh' ? '自动过滤柱状图、文字角标、图例、机理示意图与首页图文摘要（GA）（强烈推荐）' : 'Filter charts, legends, text headers, schematics & Graphical Abstracts (recommended)'],
                ['filter_smart_fp', lang === 'zh' ? '智能豁免高低倍局部放大框（Zoom Inset）、SEM+EDS 元素面扫及荧光多通道同视野叠合' : 'Smart-exempt zoom-in callout insets, GA reuse & SEM/EDS/fluorescence multi-modal FOVs'],
                ['check_wb_strips', lang === 'zh' ? '开启 P0 窄条状 WB / RT-PCR 凝胶条带密集 NCC 查重（解决低角点 WB 漏检）' : 'Enable P0 narrow WB / RT-PCR strip dense 2D + detail NCC clone check'],
                ['auto_split', lang === 'zh' ? '自动沿分隔线拆分多子图复合拼图（含 1px 细缝与明暗模态切分）' : 'Auto-split compound figures (incl. 1px fine seams & fluorescence/brightfield stacks)'],
                ['check_intra_copymove', lang === 'zh' ? '开启单图内部 Copy-Move 克隆检测' : 'Enable intra-panel Copy-Move cloning check'],
                ['check_wb_retouch', lang === 'zh' ? '开启 WB 竖直拼接缝与零噪点抹平补丁检测' : 'Enable WB vertical splice & erased patch check'],
                ['check_vector_spectra', lang === 'zh' ? '开启 PDF 矢量谱图（XRD/FTIR）平移克隆检测' : 'Enable PDF vector spectra clone detection'],
                ['cross_doc_compare', lang === 'zh' ? '批检多篇 PDF/Word 时额外执行跨文章查重（默认关闭，逐篇独立核查）' : 'Also compare panels across different manuscripts in batch mode'],
                ['recursive', lang === 'zh' ? '批检文件夹时递归子目录' : 'Recursively scan subfolders'],
              ] as const
            ).map(([k, lbl]) => (
              <label key={k} className="flex items-center gap-2 cursor-pointer text-slate-700 dark:text-slate-300">
                <input type="checkbox" checked={draft[k]} onChange={(e) => setDraft({ ...draft, [k]: e.target.checked })} className="accent-[#0F2942]" />
                <span>{lbl}</span>
              </label>
            ))}
          </div>

          <div>
            <label className="block font-semibold text-slate-700 dark:text-slate-200 mb-1">
              {lang === 'zh' ? '默认报告输出目录（留空则保存在输入文件旁）' : 'Default Output Directory'}
            </label>
            <div className="flex gap-2">
              <input value={draft.default_output_dir} onChange={(e) => setDraft({ ...draft, default_output_dir: e.target.value })} className="flex-1 px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 font-mono-code" />
              <button
                onClick={async () => {
                  const p = await onPickDir();
                  if (p) setDraft({ ...draft, default_output_dir: p });
                }}
                className="px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 font-semibold flex items-center gap-1"
              >
                <FolderOpen className="w-3.5 h-3.5" /> {lang === 'zh' ? '浏览' : 'Browse'}
              </button>
            </div>
          </div>

          <div className="flex items-center justify-between pt-2">
            <span className="text-emerald-600 font-semibold">{saved ? (lang === 'zh' ? '✓ 已保存' : '✓ Saved') : ''}</span>
            <button
              onClick={() => {
                onSave(draft);
                setSaved(true);
                setTimeout(() => setSaved(false), 1800);
              }}
              className="px-4 py-2 rounded-lg bg-[#0F2942] hover:bg-[#001428] text-white font-semibold flex items-center gap-1.5"
            >
              <Save className="w-3.5 h-3.5" /> {lang === 'zh' ? '保存设置' : 'Save'}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
