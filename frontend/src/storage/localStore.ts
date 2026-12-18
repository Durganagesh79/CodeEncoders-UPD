import { AnalysisResult, AppSettings, HistorySummary } from '../types/analysis';

const HISTORY_KEY = 'briefready_analyses_v1';
const SETTINGS_KEY = 'briefready_settings_v1';

export const DEFAULT_SETTINGS: AppSettings = {
  workspaceName: 'Default Workspace',
  theme: 'light',
  preferDemoMode: false,
  autosaveLocalHistory: true,
  defaultExportIncludeMissing: true,
};

export function loadSettings(): AppSettings {
  try {
    const raw = localStorage.getItem(SETTINGS_KEY);
    if (!raw) return DEFAULT_SETTINGS;
    const parsed = JSON.parse(raw) as Partial<AppSettings>;
    return { ...DEFAULT_SETTINGS, ...parsed };
  } catch {
    return DEFAULT_SETTINGS;
  }
}

export function saveSettings(settings: AppSettings): void {
  try {
    localStorage.setItem(SETTINGS_KEY, JSON.stringify(settings));
  } catch {
    // Ignore storage quota errors safely
  }
}

export function loadLocalAnalyses(): AnalysisResult[] {
  try {
    const raw = localStorage.getItem(HISTORY_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed.filter(
      (item): item is AnalysisResult =>
        item &&
        typeof item === 'object' &&
        typeof item.analysis_id === 'string' &&
        typeof item.project_title === 'string' &&
        Array.isArray(item.requirements),
    );
  } catch {
    return [];
  }
}

export function saveLocalAnalysis(analysis: AnalysisResult): void {
  try {
    const current = loadLocalAnalyses();
    const index = current.findIndex((item) => item.analysis_id === analysis.analysis_id);
    if (index >= 0) {
      current[index] = analysis;
    } else {
      current.unshift(analysis);
    }
    localStorage.setItem(HISTORY_KEY, JSON.stringify(current.slice(0, 50)));
  } catch {
    // Ignore storage quota errors safely
  }
}

export function getLocalAnalysisById(analysisId: string): AnalysisResult | null {
  const list = loadLocalAnalyses();
  return list.find((item) => item.analysis_id === analysisId) ?? null;
}

export function deleteLocalAnalysis(analysisId: string): void {
  try {
    const current = loadLocalAnalyses().filter((item) => item.analysis_id !== analysisId);
    localStorage.setItem(HISTORY_KEY, JSON.stringify(current));
  } catch {
    // Ignore errors
  }
}

export function renameLocalAnalysis(analysisId: string, newTitle: string): void {
  try {
    const current = loadLocalAnalyses();
    const target = current.find((item) => item.analysis_id === analysisId);
    if (target) {
      target.project_title = newTitle;
      target.project_info.project_title = newTitle;
      if (target.brief) {
        target.brief.project_title = newTitle;
      }
      localStorage.setItem(HISTORY_KEY, JSON.stringify(current));
    }
  } catch {
    // Ignore errors
  }
}

export function toHistorySummary(a: AnalysisResult): HistorySummary {
  const confirmed = a.requirements.filter((r) => r.status === 'confirmed').length;
  const unclear = a.requirements.filter((r) => r.status === 'unclear').length;
  const missingReqNames = new Set(
    a.requirements
      .filter((r) => r.status === 'missing')
      .map((r) => r.item.toLowerCase().trim()),
  );
  const extraMissing = a.missing_information.filter(
    (m) => !missingReqNames.has(m.item.toLowerCase().trim()),
  ).length;
  const missing = missingReqNames.size + extraMissing;
  return {
    analysis_id: a.analysis_id,
    project_title: a.project_title,
    created_at: a.generated_at,
    confirmed_count: confirmed,
    unclear_count: unclear,
    missing_count: missing,
    completeness_score: a.completeness?.score ?? 0,
    analysis_mode: a.analysis_mode,
    status: a.status,
  };
}

