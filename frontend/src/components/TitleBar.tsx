import React from 'react';
import { Languages, Minus, Moon, Square, Sun, X } from 'lucide-react';
import type { Lang } from '../types/audit';

interface TitleBarProps {
  version: string;
  lang: Lang;
  theme: 'light' | 'dark';
  totalPanels: number;
  totalCurves: number;
  onToggleLang: () => void;
  onToggleTheme: () => void;
  onGoHome: () => void;
  onMinimize: () => void;
  onMaximize: () => void;
  onClose: () => void;
}

export const TitleBar: React.FC<TitleBarProps> = ({
  version,
  lang,
  theme,
  totalPanels,
  totalCurves,
  onToggleLang,
  onToggleTheme,
  onGoHome,
  onMinimize,
  onMaximize,
  onClose,
}) => (
  <header className="h-9 shrink-0 flex items-center justify-between px-3 border-b border-slate-200/80 dark:border-slate-800 bg-[#EFF4FF]/85 dark:bg-slate-900/95 backdrop-blur-md select-none pywebview-drag-region">
    <div className="flex items-center gap-2 pywebview-no-drag">
      <button
        onClick={onGoHome}
        className="flex items-center gap-2 rounded-md px-1.5 py-0.5 hover:bg-white/60 dark:hover:bg-slate-800 transition-colors"
      >
        <img src="./app-icon.png" alt="FigCloneChecker" className="w-5 h-5 rounded-md shadow-sm" />
        <span className="text-xs font-bold tracking-tight text-slate-900 dark:text-slate-100">
          FigCloneChecker
        </span>
      </button>
      <span className="font-mono-code text-[10px] font-semibold px-1.5 py-0.5 rounded bg-[#E5EEFF] dark:bg-slate-800 text-[#0F2942] dark:text-sky-300">
        v{version}
      </span>
      <span className="hidden sm:inline-flex items-center gap-1.5 text-[11px] text-slate-500 dark:text-slate-400 pl-2 border-l border-slate-300/70 dark:border-slate-700">
        <span className="w-1.5 h-1.5 rounded-full bg-emerald-500" />
        {lang === 'zh'
          ? `RootSIFT + MAGSAC++ 离线引擎 · ${totalPanels} 子图 · ${totalCurves} 矢量谱线`
          : `RootSIFT + MAGSAC++ Offline · ${totalPanels} panels · ${totalCurves} curves`}
      </span>
    </div>

    <div className="flex items-center gap-1 pywebview-no-drag">
      <button
        onClick={onToggleLang}
        className="h-7 px-2 rounded-md text-[11px] font-semibold text-slate-600 dark:text-slate-300 hover:bg-white/70 dark:hover:bg-slate-800 flex items-center gap-1"
      >
        <Languages className="w-3.5 h-3.5" />
        {lang === 'zh' ? 'EN' : '中'}
      </button>
      <button
        onClick={onToggleTheme}
        className="h-7 w-7 rounded-md text-slate-600 dark:text-slate-300 hover:bg-white/70 dark:hover:bg-slate-800 flex items-center justify-center"
      >
        {theme === 'dark' ? <Sun className="w-3.5 h-3.5" /> : <Moon className="w-3.5 h-3.5" />}
      </button>
      <div className="h-4 w-px bg-slate-300/70 dark:bg-slate-700 mx-1" />
      <button onClick={onMinimize} className="h-8 w-10 flex items-center justify-center text-slate-600 dark:text-slate-300 hover:bg-slate-200/70 dark:hover:bg-slate-800 rounded">
        <Minus className="w-3.5 h-3.5" />
      </button>
      <button onClick={onMaximize} className="h-8 w-10 flex items-center justify-center text-slate-600 dark:text-slate-300 hover:bg-slate-200/70 dark:hover:bg-slate-800 rounded">
        <Square className="w-3 h-3" />
      </button>
      <button onClick={onClose} className="h-8 w-10 flex items-center justify-center text-slate-600 dark:text-slate-300 hover:bg-red-600 hover:text-white rounded">
        <X className="w-3.5 h-3.5" />
      </button>
    </div>
  </header>
);
