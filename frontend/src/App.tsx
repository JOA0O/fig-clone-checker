import React, { useEffect, useRef, useState } from 'react';
import { ChevronDown, ChevronUp, Terminal } from 'lucide-react';
import { MicaSidebar } from './components/MicaSidebar';
import { TitleBar } from './components/TitleBar';
import { AuditPage } from './pages/AuditPage';
import { GalleryPage } from './pages/GalleryPage';
import { HistoryPage } from './pages/HistoryPage';
import { MethodsPage } from './pages/MethodsPage';
import { SandboxPage } from './pages/SandboxPage';
import { SettingsPage } from './pages/SettingsPage';
import { desktopApi } from './services/api';
import type { AppSettings, AuditResult, HistoryItem, Lang, NavTab } from './types/audit';

const DEFAULT_SETTINGS: AppSettings = {
  sensitivity: 'standard',
  auto_split: true,
  check_intra_copymove: true,
  check_wb_retouch: true,
  check_wb_strips: true,
  check_vector_spectra: true,
  filter_charts: true,
  filter_smart_fp: true,
  cross_doc_compare: false,
  recursive: false,
  default_output_dir: '',
};

type ToggleableSettingKey =
  | 'auto_split'
  | 'check_intra_copymove'
  | 'check_wb_retouch'
  | 'check_wb_strips'
  | 'check_vector_spectra'
  | 'filter_charts'
  | 'filter_smart_fp'
  | 'cross_doc_compare'
  | 'recursive';

export const App: React.FC = () => {
  const [activeTab, setActiveTab] = useState<NavTab>('audit');
  const [lang, setLang] = useState<Lang>('zh');
  const [theme, setTheme] = useState<'light' | 'dark'>('light');
  const [version, setVersion] = useState('1.3.0');
  const [settings, setSettings] = useState<AppSettings>(DEFAULT_SETTINGS);
  const [history, setHistory] = useState<HistoryItem[]>([]);

  const [inputPath, setInputPath] = useState('');
  const [isDemoData, setIsDemoData] = useState(true);
  const [auditResult, setAuditResult] = useState<AuditResult | null>(null);
  const [selectedDocId, setSelectedDocId] = useState<string | null>(null);
  const [selectedFindingId, setSelectedFindingId] = useState<string | null>(null);
  const [sandboxResult, setSandboxResult] = useState<AuditResult | null>(null);

  const [isRunning, setIsRunning] = useState(false);
  const [logs, setLogs] = useState<string[]>(['[Ready] FigCloneChecker v1.3.0 pure-CPU 6-Engine (Zoom-Inset / Schematic-GA / SEM-EDS Anti-FP) initialized.']);
  const [logOpen, setLogOpen] = useState(false);
  const [statusMsg, setStatusMsg] = useState('就绪 · 拖入单篇或批量论文 PDF / DOCX / 图片目录，支持逐篇清晰核查');
  const pollRef = useRef<number | null>(null);

  useEffect(() => {
    document.documentElement.classList.toggle('dark', theme === 'dark');
  }, [theme]);

  const applyLoadedResult = (res: AuditResult, isDemo: boolean) => {
    setAuditResult(res);
    setIsDemoData(isDemo);
    const firstDoc = res.documents?.[0]?.doc_id || null;
    setSelectedDocId(firstDoc);
    const firstFinding = firstDoc
      ? res.findings.find((f) => (f.doc_id || f.doc_label) === firstDoc && !f.cross_document) || res.findings[0]
      : res.findings[0];
    setSelectedFindingId(firstFinding?.finding_id || null);
  };

  useEffect(() => {
    desktopApi
      .bootstrap()
      .then((b) => {
        setVersion(b.version);
        setSettings({ ...DEFAULT_SETTINGS, ...b.settings });
        setHistory(b.history);
        if (b.initial_path) setInputPath(b.initial_path);
        if (b.demo_result) {
          applyLoadedResult(b.demo_result, true);
        }
      })
      .catch((e) => setLogs((p) => [...p, `[Bootstrap Error] ${String(e)}`]));
    return () => {
      if (pollRef.current) window.clearInterval(pollRef.current);
    };
  }, []);

  const addLog = (m: string) => setLogs((p) => [...p.slice(-200), m]);

  const handleSaveSettings = async (next: AppSettings) => {
    setSettings(next);
    try {
      setSettings({ ...DEFAULT_SETTINGS, ...(await desktopApi.saveSettings(next)) });
    } catch (e) {
      addLog(`[Settings Error] ${String(e)}`);
    }
  };

  const handleToggleSetting = (key: ToggleableSettingKey) => {
    void handleSaveSettings({ ...settings, [key]: !settings[key] });
  };

  const handleSelectDoc = (docId: string) => {
    setSelectedDocId(docId);
    if (!auditResult) return;
    const match =
      docId === '__CROSS_DOC__'
        ? auditResult.findings.find((f) => f.cross_document)
        : auditResult.findings.find((f) => (f.doc_id || f.doc_label) === docId && !f.cross_document);
    setSelectedFindingId(match?.finding_id || null);
  };

  const handleDropFiles = async (files: File[]) => {
    try {
      const r = await desktopApi.uploadFiles(files);
      setInputPath(r.path);
      addLog(`[Upload] Loaded ${files.length} file(s) -> ${r.path}`);
      setStatusMsg(lang === 'zh' ? `已载入 ${files.length} 个文件，点击「开始图像查重」` : `Loaded ${files.length} file(s). Click Run.`);
    } catch (e) {
      addLog(`[Upload Error] ${String(e)}`);
    }
  };

  const handleRunAudit = async () => {
    if (!inputPath.trim() || isRunning) return;
    setIsRunning(true);
    setLogOpen(true);
    setStatusMsg(lang === 'zh' ? '正在逐篇提取实拍子图并执行 RootSIFT + MAGSAC++ 防过拟合查重…' : 'Extracting photographic panels & running RootSIFT + MAGSAC++...');
    try {
      const { job_id } = await desktopApi.runBatch({
        input_path: inputPath.trim(),
        ...settings,
      });
      if (pollRef.current) window.clearInterval(pollRef.current);
      pollRef.current = window.setInterval(async () => {
        try {
          const job = await desktopApi.getJob(job_id);
          if (job.logs?.length) setLogs(job.logs);
          if (job.status === 'done' && job.result) {
            if (pollRef.current) window.clearInterval(pollRef.current);
            applyLoadedResult(job.result, false);
            setIsRunning(false);
            const sm = job.result.summary;
            setStatusMsg(
              lang === 'zh'
                ? `完成：${sm.total_docs} 篇文档 · ${sm.photo_panels ?? sm.total_panels} 实拍图（已过滤 ${sm.filtered_chart_panels ?? 0} 个图表/角标）· ${sm.total_findings} 条线索（${sm.elapsed_sec}s）`
                : `Done: ${sm.total_docs} docs · ${sm.photo_panels ?? sm.total_panels} photo panels (${sm.filtered_chart_panels ?? 0} charts filtered) · ${sm.total_findings} alert(s) (${sm.elapsed_sec}s)`,
            );
            setHistory((await desktopApi.getHistory()).items);
          } else if (job.status === 'error') {
            if (pollRef.current) window.clearInterval(pollRef.current);
            setIsRunning(false);
            setStatusMsg(`Error: ${job.error}`);
          }
        } catch (pe) {
          if (pollRef.current) window.clearInterval(pollRef.current);
          setIsRunning(false);
          addLog(`[Poll Error] ${String(pe)}`);
        }
      }, 200);
    } catch (e) {
      setIsRunning(false);
      addLog(`[Run Error] ${String(e)}`);
    }
  };

  const handleCompareSandbox = async (files: File[]) => {
    setIsRunning(true);
    try {
      const r = await desktopApi.runCompare(files);
      setSandboxResult(r.result);
      addLog(`[Sandbox] Analyzed ${files.length} image(s) -> ${r.result.summary.total_findings} alert(s)`);
    } catch (e) {
      addLog(`[Sandbox Error] ${String(e)}`);
    } finally {
      setIsRunning(false);
    }
  };

  const handleLoadHistory = async (it: HistoryItem) => {
    if (!it.outputs?.json_path) return;
    try {
      const r = await desktopApi.loadHistory(it.outputs.json_path);
      applyLoadedResult(r.result, false);
      setActiveTab('audit');
    } catch (e) {
      addLog(`[History Error] ${String(e)}`);
    }
  };

  return (
    <div className="h-screen w-screen overflow-hidden flex flex-col bg-surface dark:bg-slate-950 text-slate-900 dark:text-slate-100">
      <TitleBar
        version={version}
        lang={lang}
        theme={theme}
        totalPanels={auditResult?.summary.photo_panels ?? auditResult?.summary.total_panels ?? 0}
        totalCurves={auditResult?.summary.total_vector_curves ?? 0}
        onToggleLang={() => setLang((l) => (l === 'zh' ? 'en' : 'zh'))}
        onToggleTheme={() => setTheme((t) => (t === 'light' ? 'dark' : 'light'))}
        onGoHome={() => setActiveTab('audit')}
        onMinimize={() => void desktopApi.windowMinimize()}
        onMaximize={() => void desktopApi.windowToggleMaximize()}
        onClose={() => void desktopApi.windowClose()}
      />

      <div className="flex flex-1 min-h-0 overflow-hidden">
        <MicaSidebar
          activeTab={activeTab}
          onSelectTab={setActiveTab}
          lang={lang}
          historyCount={history.length}
          panelCount={auditResult?.summary.photo_panels ?? auditResult?.panels.length ?? 0}
        />

        <div className="flex-1 flex flex-col min-w-0 min-h-0">
          {activeTab === 'audit' && (
            <AuditPage
              isDemoData={isDemoData}
              inputPath={inputPath}
              settings={settings}
              isRunning={isRunning}
              auditResult={auditResult}
              selectedDocId={selectedDocId}
              selectedFindingId={selectedFindingId}
              lang={lang}
              onChangeInputPath={setInputPath}
              onToggleSetting={handleToggleSetting}
              onPickFile={async () => { const p = await desktopApi.pickFile(); if (p) setInputPath(p); }}
              onPickFolder={async () => { const p = await desktopApi.pickFolder(); if (p) setInputPath(p); }}
              onDropFiles={(f) => void handleDropFiles(f)}
              onRunAudit={() => void handleRunAudit()}
              onSelectDoc={handleSelectDoc}
              onSelectFinding={setSelectedFindingId}
              onOpenPath={(p) => void desktopApi.openPath(p)}
            />
          )}

          {activeTab === 'sandbox' && (
            <SandboxPage
              lang={lang}
              isRunning={isRunning}
              sandboxResult={sandboxResult}
              onCompareFiles={(f) => void handleCompareSandbox(f)}
            />
          )}

          {activeTab === 'gallery' && (
            <GalleryPage
              documents={auditResult?.documents || []}
              panels={auditResult?.panels || []}
              selectedDocId={selectedDocId}
              onSelectDoc={handleSelectDoc}
              lang={lang}
            />
          )}

          {activeTab === 'history' && (
            <HistoryPage
              history={history}
              lang={lang}
              onLoad={(it) => void handleLoadHistory(it)}
              onOpen={(p) => void desktopApi.openPath(p)}
            />
          )}

          {activeTab === 'methods' && <MethodsPage lang={lang} />}

          {activeTab === 'settings' && (
            <SettingsPage
              settings={settings}
              lang={lang}
              onSave={(s) => void handleSaveSettings(s)}
              onPickDir={() => desktopApi.pickFolder()}
            />
          )}

          {logOpen && (
            <div className="h-32 shrink-0 bg-slate-900 text-slate-200 border-t border-slate-700 flex flex-col">
              <div className="px-3 py-1 border-b border-slate-800 flex items-center justify-between text-[10px] font-mono-code text-slate-400">
                <span className="flex items-center gap-1.5"><Terminal className="w-3 h-3" /> LIVE CV FORENSICS LOG</span>
                <button onClick={() => setLogOpen(false)} className="hover:text-white"><ChevronDown className="w-3.5 h-3.5" /></button>
              </div>
              <div className="flex-1 overflow-y-auto px-3 py-1.5 font-mono-code text-[11px] space-y-0.5">
                {logs.map((ln, idx) => <div key={idx} className="whitespace-pre-wrap break-all">{ln}</div>)}
              </div>
            </div>
          )}

          <footer className="h-7 shrink-0 px-3 border-t border-slate-200/80 dark:border-slate-800 bg-white/90 dark:bg-slate-900/95 flex items-center justify-between text-[11px] text-slate-500 select-none">
            <div className="flex items-center gap-2 truncate">
              <span className={`w-2 h-2 rounded-full ${isRunning ? 'bg-amber-500 animate-pulse' : 'bg-emerald-500'}`} />
              <span className="truncate">{statusMsg}</span>
            </div>
            <button onClick={() => setLogOpen((o) => !o)} className="flex items-center gap-1 font-mono-code text-[10px] hover:text-slate-900 dark:hover:text-white">
              <Terminal className="w-3 h-3" /> {lang === 'zh' ? '日志' : 'Log'}
              {logOpen ? <ChevronDown className="w-3.5 h-3.5" /> : <ChevronUp className="w-3.5 h-3.5" />}
            </button>
          </footer>
        </div>
      </div>
    </div>
  );
};

export default App;
