import {
  AnalysisResult,
  BriefSection,
  ClarificationQuestion,
  HistorySummary,
  ProjectBrief,
} from '../types/analysis';

function resolveApiBaseUrl(): string {
  const raw = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.trim();
  if (!raw || raw === '/') {
    return '';
  }
  const configured = raw.replace(/\/$/, '');
  if (typeof window !== 'undefined') {
    if (window.location.hostname === '127.0.0.1' && configured.includes('://localhost')) {
      return configured.replace('://localhost', '://127.0.0.1');
    }
    if (window.location.hostname === 'localhost' && configured.includes('://127.0.0.1')) {
      return configured.replace('://127.0.0.1', '://localhost');
    }
  }
  return configured;
}

const API_BASE_URL = resolveApiBaseUrl();

export class ApiError extends Error {
  status: number;
  code: string;

  constructor(message: string, status = 500, code = 'API_ERROR') {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
  }
}

async function requestJson<T>(path: string, options: RequestInit = {}): Promise<T> {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 50000);

  try {
    const response = await fetch(`${API_BASE_URL}${path}`, {
      ...options,
      signal: controller.signal,
      headers: {
        'Content-Type': 'application/json',
        ...(options.headers || {}),
      },
    });

    if (!response.ok) {
      let detail = `Request failed with status ${response.status}`;
      let code = 'API_ERROR';
      try {
        const body = await response.json();
        if (typeof body.detail === 'string') {
          detail = body.detail;
        } else if (body.detail && typeof body.detail === 'object') {
          detail = body.detail.message || detail;
          code = body.detail.code || code;
        } else if (typeof body.message === 'string') {
          detail = body.message;
          code = body.code || code;
        }
      } catch {
        // Fallback to status text
      }
      throw new ApiError(detail, response.status, code);
    }

    return (await response.json()) as T;
  } catch (err) {
    if (err instanceof ApiError) throw err;
    if (err instanceof DOMException && err.name === 'AbortError') {
      throw new ApiError(
        'The request timed out while waiting for the analysis engine. Please retry.',
        504,
        'TIMEOUT',
      );
    }
    throw new ApiError(
      'Unable to reach the BriefReady backend server. Make sure the API is running.',
      0,
      'NETWORK_ERROR',
    );
  } finally {
    clearTimeout(timeout);
  }
}

export interface HealthResponse {
  status: string;
  gemini_configured: boolean;
  gemini_model: string;
  database: string;
}

export async function checkHealth(): Promise<HealthResponse> {
  return requestJson<HealthResponse>('/api/health');
}

export async function saveGeminiApiKey(apiKey: string): Promise<HealthResponse> {
  return requestJson<HealthResponse>('/api/settings/api-key', {
    method: 'POST',
    body: JSON.stringify({ api_key: apiKey }),
  });
}

export async function analyzeProjectRequest(payload: {
  request_text: string;
  project_title?: string;
  demo_mode?: boolean;
}): Promise<AnalysisResult> {
  return requestJson<AnalysisResult>('/api/analyze', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export async function fetchHistory(): Promise<HistorySummary[]> {
  return requestJson<HistorySummary[]>('/api/history');
}

export async function fetchAnalysisById(analysisId: string): Promise<AnalysisResult> {
  return requestJson<AnalysisResult>(`/api/history/${encodeURIComponent(analysisId)}`);
}

export async function renameAnalysisRemote(
  analysisId: string,
  projectTitle: string,
): Promise<AnalysisResult> {
  return requestJson<AnalysisResult>(`/api/history/${encodeURIComponent(analysisId)}`, {
    method: 'PATCH',
    body: JSON.stringify({ project_title: projectTitle }),
  });
}

export async function updateAnalysisDeliverables(
  analysisId: string,
  deliverables: AnalysisResult['deliverables'],
): Promise<AnalysisResult> {
  return requestJson<AnalysisResult>(
    `/api/history/${encodeURIComponent(analysisId)}/deliverables`,
    {
      method: 'PUT',
      body: JSON.stringify({ deliverables }),
    },
  );
}

export async function updateAnalysisQuestions(
  analysisId: string,
  clarification_questions: AnalysisResult['clarification_questions'],
): Promise<AnalysisResult> {
  return requestJson<AnalysisResult>(
    `/api/history/${encodeURIComponent(analysisId)}/questions`,
    {
      method: 'PUT',
      body: JSON.stringify({ clarification_questions }),
    },
  );
}

export async function deleteAnalysisRemote(analysisId: string): Promise<void> {
  await requestJson<{ deleted: boolean }>(`/api/history/${encodeURIComponent(analysisId)}`, {
    method: 'DELETE',
  });
}

export async function updateBriefRemote(
  briefId: string,
  payload: { project_title: string; sections: BriefSection[] },
): Promise<ProjectBrief> {
  return requestJson<ProjectBrief>(`/api/brief/${encodeURIComponent(briefId)}`, {
    method: 'PUT',
    body: JSON.stringify(payload),
  });
}

export async function generateQuestionsRemote(
  analysisId: string,
): Promise<ClarificationQuestion[]> {
  return requestJson<ClarificationQuestion[]>('/api/questions/generate', {
    method: 'POST',
    body: JSON.stringify({ analysis_id: analysisId }),
  });
}

export async function exportBriefPdf(analysis: AnalysisResult): Promise<Blob> {
  const response = await fetch(`${API_BASE_URL}/api/export/pdf`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ analysis }),
  });
  if (!response.ok) {
    throw new ApiError('Failed to generate PDF document.', response.status, 'PDF_ERROR');
  }
  return response.blob();
}

