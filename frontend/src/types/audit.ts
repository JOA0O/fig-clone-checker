export type NavTab = 'audit' | 'sandbox' | 'gallery' | 'history' | 'methods' | 'settings';
export type Lang = 'zh' | 'en';
export type FilterMode = 'original' | 'clahe' | 'false_color' | 'ela' | 'noise_map' | 'gradient';

export interface AppSettings {
  sensitivity: 'relaxed' | 'standard' | 'strict';
  auto_split: boolean;
  check_intra_copymove: boolean;
  check_wb_retouch: boolean;
  check_wb_strips: boolean;
  check_vector_spectra: boolean;
  filter_charts: boolean;
  filter_smart_fp: boolean;
  cross_doc_compare: boolean;
  recursive: boolean;
  default_output_dir: string;
}

export interface DocumentSummary {
  doc_id: string;
  file_name?: string;
  source_path: string;
  file_type: string;
  raw_image_count: number;
  panel_count: number;
  photo_panel_count?: number;
  filtered_chart_count?: number;
  filtered_schematic_count?: number;
  wb_strip_count?: number;
  vector_curve_count: number;
  findings_count?: number;
  high_clone_count?: number;
  suspicious_count?: number;
  cross_panel_count?: number;
  wb_strip_clone_count?: number;
  copymove_count?: number;
  wb_retouch_count?: number;
  spectra_clone_count?: number;
  verdict?: string;
  warnings?: string[];
}

export interface FindingItem {
  finding_id: string;
  finding_type: 'CROSS_PANEL_REUSE' | 'WB_STRIP_CLONE' | 'INTRA_COPY_MOVE' | 'WB_SPLICE_OR_RETOUCH' | 'VECTOR_SPECTRA_CLONE';
  doc_id?: string;
  doc_b_id?: string;
  cross_document?: boolean;
  title: string;
  doc_label: string;
  transform_or_kind: string;
  metric_text: string;
  confidence: number;
  verdict: string;
  summary_en: string;
  summary_zh: string;
  proof_image?: string;
  overlay_base_a?: string;
  overlay_warped_b?: string;
  panel_a_file?: string;
  panel_b_file?: string;
  detail?: Record<string, unknown>;
}

export interface PanelMeta {
  panel_id: string;
  doc_id: string;
  page: number | null;
  parent_figure: string;
  width: number;
  height: number;
  panel_kind: string;
  panel_file: string;
}

export interface AuditResult {
  summary: {
    version: string;
    generated_at: string;
    total_docs: number;
    total_panels: number;
    photo_panels?: number;
    filtered_chart_panels?: number;
    filtered_schematic_panels?: number;
    suppressed_zoom_count?: number;
    suppressed_multimodal_count?: number;
    suppressed_ga_reuse_count?: number;
    total_wb_strips?: number;
    total_vector_curves: number;
    total_findings: number;
    HIGH_CLONE: number;
    SUSPICIOUS: number;
    cross_panel_count: number;
    wb_strip_clone_count?: number;
    cross_doc_findings_count?: number;
    copymove_count: number;
    wb_retouch_count: number;
    spectra_clone_count: number;
    overall_verdict: string;
    elapsed_sec: number;
    sensitivity: string;
    filter_charts?: boolean;
    filter_smart_fp?: boolean;
    cross_doc_compare?: boolean;
  };
  documents: DocumentSummary[];
  panels: PanelMeta[];
  findings: FindingItem[];
  outputs?: {
    output_dir?: string;
    json_path?: string;
    excel_path?: string;
    word_path?: string;
  };
}

export interface HistoryItem {
  id: string;
  timestamp: string;
  input_name: string;
  input_path: string;
  total_docs: number;
  total_panels: number;
  total_vector_curves: number;
  HIGH_CLONE: number;
  SUSPICIOUS: number;
  outputs?: {
    output_dir?: string;
    json_path?: string;
    excel_path?: string;
    word_path?: string;
  };
}
