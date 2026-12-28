import React from 'react';
import { BookOpen, Clock, Eye, Grid, ScanSearch, Settings } from 'lucide-react';
import type { Lang, NavTab } from '../types/audit';

interface MicaSidebarProps {
  activeTab: NavTab;
  onSelectTab: (tab: NavTab) => void;
  lang: Lang;
  historyCount: number;
  panelCount: number;
}

const ENGINES = [
  { key: 'rs', zh: 'RootSIFT + MAGSAC++ (小图2x)', en: 'RootSIFT + MAGSAC++ (2x)' },
  { key: 'wbs', zh: 'P0 WB/RT-PCR 窄条带 NCC', en: 'P0 WB/Gel Strip NCC' },
  { key: 'o2', zh: 'O(2) 旋转/镜像/荧光伪彩', en: 'Rotation / Flip / Color' },
  { key: 'cm', zh: '图内 Copy-Move 克隆', en: 'Intra Copy-Move' },
  { key: 'wb', zh: 'WB 拼接缝 & 6路照妖镜', en: 'WB Splice & ELA/CLAHE' },
  { key: 'sp', zh: 'PDF 矢量谱图 NCC', en: 'PDF Vector Spectra NCC' },
];

export const MicaSidebar: React.FC<MicaSidebarProps> = ({
  activeTab,
  onSelectTab,
  lang,
  historyCount,
  panelCount,
}) => {
  const nav: Array<{ id: NavTab; icon: React.ReactNode; zh: string; en: string; badge?: number }> = [
    { id: 'audit', icon: <ScanSearch className="w-4 h-4" />, zh: '论文图像查重', en: 'Manuscript Scan' },
    { id: 'sandbox', icon: <Eye className="w-4 h-4" />, zh: '单图/双图照妖镜', en: 'Quick Inspector' },
    { id: 'gallery', icon: <Grid className="w-4 h-4" />, zh: '拆分子图画廊', en: 'Panels Gallery', badge: panelCount || undefined },
    { id: 'history', icon: <Clock className="w-4 h-4" />, zh: '历史检测记录', en: 'History', badge: historyCount || undefined },
    { id: 'methods', icon: <BookOpen className="w-4 h-4" />, zh: '开源算法与基准', en: 'Methods & Bench' },
    { id: 'settings', icon: <Settings className="w-4 h-4" />, zh: '引擎参数设置', en: 'Settings' },
  ];

  return (
    <aside className="w-[224px] shrink-0 mica-sidebar border-r border-slate-200/80 dark:border-slate-800 flex flex-col justify-between p-2.5 select-none">
      <div>
        <div className="px-2.5 pt-1 pb-2 text-[10px] font-semibold uppercase tracking-wider text-slate-400">
          {lang === 'zh' ? '图像取证工作区' : 'Figure Forensics'}
        </div>
        <nav className="space-y-1">
          {nav.map((item) => {
            const active = activeTab === item.id;
            return (
              <button
                key={item.id}
                onClick={() => onSelectTab(item.id)}
                className={`relative w-full flex items-center justify-between px-3 py-2 rounded-lg text-[13px] font-medium transition-all ${
                  active
                    ? 'bg-[#E5EEFF] dark:bg-sky-950/60 text-[#0F2942] dark:text-sky-200 font-semibold shadow-sm'
                    : 'text-slate-600 dark:text-slate-300 hover:bg-white/60 dark:hover:bg-slate-800/60'
                }`}
              >
                {active && <span className="absolute left-0 top-1.5 bottom-1.5 w-[3px] rounded-r bg-[#0F2942] dark:bg-sky-400" />}
                <span className="flex items-center gap-2.5">
                  {item.icon}
                  <span>{lang === 'zh' ? item.zh : item.en}</span>
                </span>
                {item.badge !== undefined && (
                  <span className="font-mono-code text-[10px] px-1.5 py-0.5 rounded-full bg-white/80 dark:bg-slate-800 text-slate-600 dark:text-slate-300">
                    {item.badge}
                  </span>
                )}
              </button>
            );
          })}
        </nav>
      </div>

      <div className="rounded-lg bg-white/80 dark:bg-slate-900/75 border border-slate-200/80 dark:border-slate-800 p-2.5 shadow-sm">
        <div className="flex items-center justify-between mb-2">
          <span className="text-[10px] font-semibold uppercase tracking-wider text-slate-500">
            {lang === 'zh' ? '五大本地引擎' : '5 Local Engines'}
          </span>
          <span className="text-[10px] font-semibold text-emerald-600 dark:text-emerald-400">CPU</span>
        </div>
        <div className="space-y-1.5">
          {ENGINES.map((e) => (
            <div key={e.key} className="flex items-center gap-2 text-[11px] text-slate-600 dark:text-slate-300">
              <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 shrink-0" />
              <span className="truncate">{lang === 'zh' ? e.zh : e.en}</span>
            </div>
          ))}
        </div>
        <div className="mt-2.5 pt-2 border-t border-slate-200/70 dark:border-slate-800 text-[10px] text-slate-400">
          {lang === 'zh' ? '纯本地 CPU 运算 · 零显卡零上传' : '100% local CPU · zero upload'}
        </div>
      </div>
    </aside>
  );
};
