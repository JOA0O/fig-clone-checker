import type { AppSettings, AuditResult, FilterMode, HistoryItem } from '../types/audit';

declare global {
  interface Window {
    pywebview?: {
      api?: {
        minimize?: () => Promise<void>;
        toggle_maximize?: () => Promise<boolean>;
        close?: () => Promise<void>;
        pick_file?: () => Promise<string>;
        pick_folder?: () => Promise<string>;
      };
    };
  }
}

async function reqJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  const data = await res.json();
  if (!res.ok) throw new Error(data?.error || `HTTP ${res.status}`);
  return data as T;
}

export const imgUrl = (path?: string) => (path ? `/api/image?path=${encodeURIComponent(path)}` : '');
export const filterImgUrl = (path?: string, mode: FilterMode = 'original') =>
  path ? `/api/filter-image?path=${encodeURIComponent(path)}&mode=${mode}` : '';

export const desktopApi = {
  async bootstrap(): Promise<{
    version: string;
    initial_path: string;
    settings: AppSettings;
    history: HistoryItem[];
    demo_result: AuditResult;
    supported_exts: string[];
  }> {
    return reqJson('/api/bootstrap');
  },

  async saveSettings(s: Partial<AppSettings>): Promise<AppSettings> {
    return reqJson('/api/settings', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(s),
    });
  },

  async uploadFiles(files: File[]): Promise<{ path: string; files: string[] }> {
    const fd = new FormData();
    files.forEach((f) => fd.append('files', f));
    return reqJson('/api/upload', { method: 'POST', body: fd });
  },

  async runBatch(payload: Record<string, unknown>): Promise<{ job_id: string }> {
    return reqJson('/api/run/batch', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
  },

  async getJob(jobId: string): Promise<{
    job_id: string;
    status: 'running' | 'done' | 'error';
    logs: string[];
    result: AuditResult | null;
    error: string | null;
  }> {
    return reqJson(`/api/job/${jobId}`);
  },

  async runCompare(files: File[]): Promise<{ result: AuditResult }> {
    const fd = new FormData();
    files.forEach((f) => fd.append('files', f));
    return reqJson('/api/run/compare', { method: 'POST', body: fd });
  },

  async getHistory(): Promise<{ items: HistoryItem[] }> {
    return reqJson('/api/history');
  },

  async loadHistory(jsonPath: string): Promise<{ result: AuditResult }> {
    return reqJson('/api/history/load', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ json_path: jsonPath }),
    });
  },

  async openPath(path: string): Promise<void> {
    await reqJson('/api/open-path', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ path }),
    });
  },

  async pickFile(): Promise<string> {
    return (await window.pywebview?.api?.pick_file?.()) || '';
  },

  async pickFolder(): Promise<string> {
    return (await window.pywebview?.api?.pick_folder?.()) || '';
  },

  async windowMinimize(): Promise<void> {
    await window.pywebview?.api?.minimize?.();
  },
  async windowToggleMaximize(): Promise<void> {
    await window.pywebview?.api?.toggle_maximize?.();
  },
  async windowClose(): Promise<void> {
    await window.pywebview?.api?.close?.();
  },
};
