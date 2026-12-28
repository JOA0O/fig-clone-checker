import React from 'react';
import { Clock, FolderOpen, RotateCcw } from 'lucide-react';
import type { HistoryItem, Lang } from '../types/audit';

export const HistoryPage: React.FC<{
  history: HistoryItem[];
  lang: Lang;
  onLoad: (it: HistoryItem) => void;
  onOpen: (path: string) => void;
}> = ({ history, lang, onLoad, onOpen }) => (
  <div className="flex-1 overflow-y-auto p-5">
    <div className="max-w-5xl mx-auto space-y-4">
      <h2 className="text-base font-bold text-slate-900 dark:text-slate-100 flex items-center gap-2">
        <Clock className="w-4 h-4 text-[#0F2942] dark:text-sky-400" />
        {lang === 'zh' ? '历史查重记录' : 'Local Scan History'}
      </h2>
      <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 overflow-hidden shadow-sm">
        <table className="w-full text-left border-collapse text-xs">
          <thead className="bg-slate-50 dark:bg-slate-800/80 border-b border-slate-200 dark:border-slate-700 text-[10px] uppercase text-slate-500">
            <tr>
              <th className="py-2.5 px-3">{lang === 'zh' ? '时间' : 'Time'}</th>
              <th className="py-2.5 px-3">{lang === 'zh' ? '输入文件/目录' : 'Input'}</th>
              <th className="py-2.5 px-2 text-right">{lang === 'zh' ? '子图/曲线' : 'Panels/Curves'}</th>
              <th className="py-2.5 px-2 text-right text-red-600">{lang === 'zh' ? '高危' : 'High'}</th>
              <th className="py-2.5 px-2 text-right text-amber-600">{lang === 'zh' ? '疑似' : 'Susp'}</th>
              <th className="py-2.5 px-3 text-right">{lang === 'zh' ? '操作' : 'Actions'}</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
            {history.map((h) => (
              <tr key={h.id} className="hover:bg-slate-50 dark:hover:bg-slate-800/50">
                <td className="py-2.5 px-3 font-mono-code text-slate-500">{h.timestamp}</td>
                <td className="py-2.5 px-3">
                  <div className="font-semibold text-slate-800 dark:text-slate-100">{h.input_name}</div>
                  <div className="text-[10px] font-mono-code text-slate-400 truncate max-w-xs">{h.input_path}</div>
                </td>
                <td className="py-2.5 px-2 text-right font-mono-code">{h.total_panels} / {h.total_vector_curves}</td>
                <td className="py-2.5 px-2 text-right font-mono-code font-bold text-red-600">{h.HIGH_CLONE}</td>
                <td className="py-2.5 px-2 text-right font-mono-code font-bold text-amber-600">{h.SUSPICIOUS}</td>
                <td className="py-2.5 px-3 text-right space-x-1.5 whitespace-nowrap">
                  {h.outputs?.json_path && (
                    <button onClick={() => onLoad(h)} className="inline-flex items-center gap-1 px-2 py-1 rounded bg-[#E5EEFF] text-[#0F2942] font-semibold">
                      <RotateCcw className="w-3 h-3" /> {lang === 'zh' ? '载入' : 'Load'}
                    </button>
                  )}
                  {h.outputs?.output_dir && (
                    <button onClick={() => onOpen(h.outputs!.output_dir!)} className="inline-flex items-center gap-1 px-2 py-1 rounded border border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-300">
                      <FolderOpen className="w-3 h-3" /> {lang === 'zh' ? '目录' : 'Open'}
                    </button>
                  )}
                </td>
              </tr>
            ))}
            {history.length === 0 && (
              <tr><td colSpan={6} className="py-10 text-center text-slate-400">{lang === 'zh' ? '暂无本地历史记录。' : 'No history yet.'}</td></tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  </div>
);
