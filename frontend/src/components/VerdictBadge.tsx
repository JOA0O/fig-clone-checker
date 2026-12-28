import React from 'react';
import type { Lang } from '../types/audit';

const MAP: Record<string, { bg: string; text: string; dot: string; zh: string; en: string }> = {
  HIGH_CLONE: {
    bg: 'bg-red-50 dark:bg-red-950/60 border-red-200 dark:border-red-900',
    text: 'text-red-800 dark:text-red-300',
    dot: 'bg-red-600',
    zh: '高危复用/克隆',
    en: 'High Clone',
  },
  SUSPICIOUS_MATCH: {
    bg: 'bg-amber-50 dark:bg-amber-950/60 border-amber-200 dark:border-amber-900',
    text: 'text-amber-800 dark:text-amber-300',
    dot: 'bg-amber-500',
    zh: '疑似复用',
    en: 'Suspicious Match',
  },
  SUSPICIOUS_RETOUCH: {
    bg: 'bg-blue-50 dark:bg-blue-950/60 border-blue-200 dark:border-blue-900',
    text: 'text-blue-800 dark:text-blue-300',
    dot: 'bg-blue-600',
    zh: '疑似修图/拼接',
    en: 'Suspicious Retouch',
  },
  NORMAL: {
    bg: 'bg-emerald-50 dark:bg-emerald-950/60 border-emerald-200 dark:border-emerald-900',
    text: 'text-emerald-800 dark:text-emerald-300',
    dot: 'bg-emerald-600',
    zh: '未见异常',
    en: 'Clean',
  },
};

export const VerdictBadge: React.FC<{ verdict: string; lang: Lang; compact?: boolean }> = ({
  verdict,
  lang,
  compact = false,
}) => {
  const s = MAP[verdict] || MAP.NORMAL;
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border font-semibold whitespace-nowrap ${s.bg} ${s.text} ${
        compact ? 'px-2 py-0.5 text-[10px]' : 'px-2.5 py-0.5 text-[11px]'
      }`}
    >
      <span className={`w-1.5 h-1.5 rounded-full ${s.dot}`} />
      {lang === 'zh' ? s.zh : s.en}
    </span>
  );
};
