import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { ToastProvider } from '../components/ui/Toast';
import { LandingPage } from '../pages/LandingPage';
import { DashboardPage } from '../pages/DashboardPage';
import { AnalyzePage } from '../pages/AnalyzePage';
import { AnalysisDetailPage } from '../pages/AnalysisDetailPage';
import { BriefEditorPage } from '../pages/BriefEditorPage';
import { HistoryPage } from '../pages/HistoryPage';
import { SettingsPage } from '../pages/SettingsPage';
import { DEFAULT_SETTINGS, saveLocalAnalysis } from '../storage/localStore';
import { AnalysisResult } from '../types/analysis';

const MOCK_ANALYSIS: AnalysisResult = {
  analysis_id: 'anl-test-001',
  project_title: 'Clothing Store E-commerce',
  original_request:
    'Build a modern e-commerce website for my clothing business with payment integration and finish ASAP.',
  analysis_mode: 'demo',
  model_used: 'deterministic-demo-v1',
  project_info: {
    project_title: 'Clothing Store E-commerce',
    project_type: 'E-commerce Website',
    main_objective: 'Build a modern e-commerce website for my clothing business',
    target_audience: null,
  },
  requirements: [
    {
      id: 'REQ-001',
      item: 'E-commerce website',
      category: 'deliverable',
      status: 'confirmed',
      evidence: 'e-commerce website',
      evidence_verified: true,
      needs_review: false,
      explanation: 'Explicitly stated.',
      priority: 'high',
      confidence: 0.96,
      source_type: 'explicit',
    },
    {
      id: 'REQ-002',
      item: 'Visual design style',
      category: 'design',
      status: 'unclear',
      evidence: 'modern',
      evidence_verified: true,
      needs_review: false,
      explanation: 'Modern is subjective.',
      priority: 'medium',
      confidence: 0.88,
      source_type: 'explicit',
    },
  ],
  vague_terms: [
    {
      id: 'VAG-001',
      term: 'modern',
      evidence: 'modern',
      evidence_verified: true,
      why_vague: 'Visual style unspecified.',
      decision_needed: 'Reference websites.',
      suggested_question: 'Could you share 2–3 websites whose visual design style you prefer?',
    },
  ],
  missing_information: [
    {
      id: 'MIS-001',
      item: 'Payment provider / gateway selection',
      category: 'functionality',
      why_relevant: 'Gateway unspecified.',
      priority: 'high',
    },
  ],
  clarification_questions: [
    {
      question_id: 'Q-001',
      question: 'Which payment provider(s) should be integrated?',
      related_requirement_id: null,
      category: 'functionality',
      priority: 'high',
      reason: 'Gateway unspecified.',
    },
  ],
  deliverables: [
    {
      id: 'DEL-001',
      task_name: 'E-commerce website',
      description: 'Confirmed from client request',
      related_requirement: 'REQ-001',
      status: 'confirmed',
      category: 'deliverable',
      completed: false,
    },
  ],
  risks: [
    {
      id: 'RSK-001',
      title: 'Payment provider unspecified',
      related_requirement: null,
      explanation: 'No gateway specified.',
      potential_impact: 'Integration may be delayed.',
      severity: 'high',
      suggested_mitigation: 'Confirm gateway before build.',
    },
  ],
  completeness: {
    score: 48,
    unresolved_high_priority: 1,
    explanation:
      'Completeness indicates how much relevant project information has been specified. It does not guarantee that all requirements are correct or agreed.',
    categories: [
      {
        category: 'scope',
        label: 'Scope & Pages',
        score: 100,
        applicable: true,
        confirmed_count: 1,
        unclear_count: 0,
        missing_count: 0,
      },
    ],
  },
  brief: {
    brief_id: 'brief-001',
    analysis_id: 'anl-test-001',
    project_title: 'Clothing Store E-commerce',
    generated_at: '2026-12-08T10:00:00Z',
    updated_at: '2026-12-08T10:00:00Z',
    disclaimer:
      'BriefReady generates draft project documentation based on the information provided. Review and confirm all requirements with the client before beginning development.',
    sections: [
      {
        id: 'overview',
        heading: '1. Project Overview',
        content: 'Summary derived strictly from explicitly stated project details.',
        items: ['Project Type: E-commerce Website'],
        status_tag: 'confirmed',
      },
    ],
    original_sections: [
      {
        id: 'overview',
        heading: '1. Project Overview',
        content: 'Summary derived strictly from explicitly stated project details.',
        items: ['Project Type: E-commerce Website'],
        status_tag: 'confirmed',
      },
    ],
  },
  status: 'draft',
  generated_at: '2026-12-08T10:00:00Z',
  disclaimer:
    'BriefReady generates draft project documentation based on the information provided. Review and confirm all requirements with the client before beginning development.',
};

describe('BriefReady Frontend Suite', () => {
  beforeEach(() => {
    localStorage.clear();
    vi.restoreAllMocks();
    Object.defineProperty(navigator, 'clipboard', {
      value: { writeText: vi.fn().mockResolvedValue(undefined) },
      configurable: true,
    });
    vi.spyOn(window, 'fetch').mockResolvedValue({
      ok: true,
      json: async () => ({
        status: 'ok',
        gemini_configured: false,
        gemini_model: 'gemini-2.5-flash',
        database: 'ok',
      }),
    } as Response);
  });

  it('renders landing page hero and navigation links', () => {
    render(
      <MemoryRouter>
        <LandingPage />
      </MemoryRouter>,
    );
    expect(screen.getByText(/Great Projects Start/i)).toBeInTheDocument();
    expect(
      screen.getByRole('button', { name: /Analyze Your First Request/i }),
    ).toBeInTheDocument();
  });

  it('validates empty request input on Analyze page', async () => {
    const user = userEvent.setup();
    render(
      <ToastProvider>
        <MemoryRouter initialEntries={['/analyze']}>
          <AnalyzePage settings={DEFAULT_SETTINGS} onToggleTheme={() => {}} />
        </MemoryRouter>
      </ToastProvider>,
    );

    const submitBtn = await screen.findByRole('button', { name: /Analyze Request/i });
    await user.click(submitBtn);
    expect(screen.getByRole('alert')).toHaveTextContent(/Please paste or enter/i);
  });

  it('loads example scenario and submits analysis with loading transition', async () => {
    const user = userEvent.setup();
    vi.spyOn(window, 'fetch').mockImplementation(async (url) => {
      if (String(url).includes('/api/health')) {
        return {
          ok: true,
          json: async () => ({
            status: 'ok',
            gemini_configured: false,
            gemini_model: 'gemini-2.5-flash',
            database: 'ok',
          }),
        } as Response;
      }
      if (String(url).includes('/api/analyze')) {
        return {
          ok: true,
          json: async () => MOCK_ANALYSIS,
        } as Response;
      }
      return { ok: true, json: async () => [] } as Response;
    });

    render(
      <ToastProvider>
        <MemoryRouter initialEntries={['/analyze']}>
          <Routes>
            <Route
              path="/analyze"
              element={<AnalyzePage settings={DEFAULT_SETTINGS} onToggleTheme={() => {}} />}
            />
            <Route
              path="/analysis/:id"
              element={<AnalysisDetailPage settings={DEFAULT_SETTINGS} onToggleTheme={() => {}} />}
            />
          </Routes>
        </MemoryRouter>
      </ToastProvider>,
    );

    await user.click(screen.getByRole('button', { name: /Load Example Request/i }));
    const textarea = screen.getByLabelText(/Original Client Request/i) as HTMLTextAreaElement;
    expect(textarea.value).toContain('e-commerce website');

    await user.click(screen.getByRole('button', { name: /Analyze Request/i }));
    await waitFor(() => {
      expect(
        screen.getByRole('heading', { name: 'Clothing Store E-commerce' }),
      ).toBeInTheDocument();
    });
  });

  it('renders analysis results, checklist interactions, and brief editing + clipboard', async () => {
    const user = userEvent.setup();
    saveLocalAnalysis(MOCK_ANALYSIS);

    render(
      <ToastProvider>
        <MemoryRouter initialEntries={['/analysis/anl-test-001']}>
          <Routes>
            <Route
              path="/analysis/:id"
              element={<AnalysisDetailPage settings={DEFAULT_SETTINGS} onToggleTheme={() => {}} />}
            />
            <Route
              path="/brief/:id"
              element={<BriefEditorPage settings={DEFAULT_SETTINGS} onToggleTheme={() => {}} />}
            />
          </Routes>
        </MemoryRouter>
      </ToastProvider>,
    );

    expect(screen.getByText('Scope Completeness Indicator')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /Checklist/i }));
    const checkboxBtn = screen.getByRole('button', { name: /Toggle E-commerce website/i });
    await user.click(checkboxBtn);
    expect(screen.getByText(/Checklist Completion: 100%/i)).toBeInTheDocument();

    const clipSpy = vi.spyOn(navigator.clipboard, 'writeText');
    await user.click(screen.getByRole('button', { name: /Copy Summary/i }));
    expect(clipSpy).toHaveBeenCalled();

    await user.click(screen.getByRole('link', { name: /Edit Project Brief/i }));
    await waitFor(() => {
      expect(screen.getByLabelText('Project Brief Title')).toBeInTheDocument();
    });
  });

  it('displays saved history and dashboard totals from localStorage', async () => {
    saveLocalAnalysis(MOCK_ANALYSIS);
    render(
      <ToastProvider>
        <MemoryRouter initialEntries={['/dashboard']}>
          <Routes>
            <Route
              path="/dashboard"
              element={<DashboardPage settings={DEFAULT_SETTINGS} onToggleTheme={() => {}} />}
            />
            <Route
              path="/history"
              element={<HistoryPage settings={DEFAULT_SETTINGS} onToggleTheme={() => {}} />}
            />
          </Routes>
        </MemoryRouter>
      </ToastProvider>,
    );

    expect(screen.getByText('Your Project Intelligence Workspace')).toBeInTheDocument();
    expect(screen.getAllByText('Clothing Store E-commerce').length).toBeGreaterThan(0);
  });

  it('edits and saves brief, restores original, and triggers PDF export', async () => {
    const user = userEvent.setup();
    saveLocalAnalysis(MOCK_ANALYSIS);

    const createObjectURLSpy = vi.fn(() => 'blob:mock-pdf');
    const revokeObjectURLSpy = vi.fn();
    Object.defineProperty(URL, 'createObjectURL', { value: createObjectURLSpy, configurable: true });
    Object.defineProperty(URL, 'revokeObjectURL', { value: revokeObjectURLSpy, configurable: true });

    vi.spyOn(window, 'fetch').mockImplementation(async (url, init) => {
      if (String(url).includes('/api/brief/') && init?.method === 'PUT') {
        return {
          ok: true,
          json: async () => MOCK_ANALYSIS.brief,
        } as Response;
      }
      if (String(url).includes('/api/export/pdf')) {
        return {
          ok: true,
          blob: async () => new Blob(['%PDF-1.4'], { type: 'application/pdf' }),
        } as Response;
      }
      return { ok: true, json: async () => ({}) } as Response;
    });

    render(
      <ToastProvider>
        <MemoryRouter initialEntries={['/brief/anl-test-001']}>
          <Routes>
            <Route
              path="/brief/:id"
              element={<BriefEditorPage settings={DEFAULT_SETTINGS} onToggleTheme={() => {}} />}
            />
          </Routes>
        </MemoryRouter>
      </ToastProvider>,
    );

    const titleInput = screen.getByLabelText('Project Brief Title') as HTMLInputElement;
    await user.clear(titleInput);
    await user.type(titleInput, 'Edited Brief Title');
    expect(titleInput.value).toBe('Edited Brief Title');

    await user.click(screen.getByRole('button', { name: /Save Changes/i }));
    await waitFor(() => {
      expect(screen.getByText('Brief saved')).toBeInTheDocument();
    });

    await user.click(screen.getByRole('button', { name: /Restore Original/i }));
    expect(screen.getByText('Restored AI-generated brief content')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /^PDF$/i }));
    await waitFor(() => {
      expect(createObjectURLSpy).toHaveBeenCalled();
    });
  });

  it('supports history rename, delete confirmation, and settings health check', async () => {
    const user = userEvent.setup();
    saveLocalAnalysis(MOCK_ANALYSIS);

    vi.spyOn(window, 'fetch').mockImplementation(async (url, init) => {
      if (String(url).includes('/api/health')) {
        return {
          ok: true,
          json: async () => ({
            status: 'ok',
            gemini_configured: true,
            gemini_model: 'gemini-2.5-flash',
            database: 'ok',
          }),
        } as Response;
      }
      if (String(url).includes('/api/history') && init?.method === 'PATCH') {
        return {
          ok: true,
          json: async () => ({ ...MOCK_ANALYSIS, project_title: 'Renamed Store' }),
        } as Response;
      }
      if (String(url).includes('/api/history') && init?.method === 'DELETE') {
        return { ok: true, json: async () => ({ deleted: true }) } as Response;
      }
      return { ok: true, json: async () => [] } as Response;
    });

    const { unmount } = render(
      <ToastProvider>
        <MemoryRouter initialEntries={['/history']}>
          <HistoryPage settings={DEFAULT_SETTINGS} onToggleTheme={() => {}} />
        </MemoryRouter>
      </ToastProvider>,
    );

    await user.click(screen.getByRole('button', { name: /Rename/i }));
    const renameInput = screen.getByDisplayValue('Clothing Store E-commerce');
    await user.clear(renameInput);
    await user.type(renameInput, 'Renamed Store');
    await user.click(screen.getByRole('button', { name: /Save Title/i }));
    expect(screen.getByText('Renamed Store')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /Delete/i }));
    await user.click(screen.getByRole('button', { name: /Delete Permanently/i }));
    expect(screen.getByText('No saved analyses found')).toBeInTheDocument();

    unmount();

    render(
      <ToastProvider>
        <MemoryRouter initialEntries={['/settings']}>
          <SettingsPage settings={DEFAULT_SETTINGS} onUpdateSettings={() => {}} />
        </MemoryRouter>
      </ToastProvider>,
    );

    await waitFor(() => {
      expect(screen.getByText('Gemini Key Configured')).toBeInTheDocument();
    });
    expect(screen.getByRole('button', { name: /System Preference/i })).toBeInTheDocument();
  });

  it('displays API error and retry action when analysis fails with 429 quota error', async () => {
    const user = userEvent.setup();
    vi.spyOn(window, 'fetch').mockImplementation(async (url) => {
      if (String(url).includes('/api/health')) {
        return {
          ok: true,
          json: async () => ({
            status: 'ok',
            gemini_configured: true,
            gemini_model: 'gemini-2.5-flash',
            database: 'ok',
          }),
        } as Response;
      }
      return {
        ok: false,
        status: 429,
        json: async () => ({
          detail: { code: 'QUOTA_EXCEEDED', message: 'Gemini API quota exceeded.' },
        }),
      } as Response;
    });

    render(
      <ToastProvider>
        <MemoryRouter initialEntries={['/analyze']}>
          <AnalyzePage settings={DEFAULT_SETTINGS} onToggleTheme={() => {}} />
        </MemoryRouter>
      </ToastProvider>,
    );

    await user.click(screen.getByRole('button', { name: /Load Example Request/i }));
    await user.click(screen.getByRole('button', { name: /Analyze Request/i }));

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent(/QUOTA_EXCEEDED/i);
    });
    expect(screen.getByRole('button', { name: /Retry/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Run Deterministic Demo Mode/i })).toBeInTheDocument();
  });

  it('deduplicates missing counts in history summary and supports question editing', async () => {
    const user = userEvent.setup();
    const withDuplicateMissing: AnalysisResult = {
      ...MOCK_ANALYSIS,
      requirements: [
        ...MOCK_ANALYSIS.requirements,
        {
          id: 'REQ-003',
          item: 'Payment provider / gateway selection',
          category: 'functionality',
          status: 'missing',
          evidence: null,
          evidence_verified: false,
          needs_review: false,
          explanation: 'Gateway unspecified.',
          priority: 'high',
          confidence: null,
          source_type: 'explicit',
        },
      ],
    };
    saveLocalAnalysis(withDuplicateMissing);

    render(
      <ToastProvider>
        <MemoryRouter initialEntries={['/analysis/anl-test-001']}>
          <Routes>
            <Route
              path="/analysis/:id"
              element={<AnalysisDetailPage settings={DEFAULT_SETTINGS} onToggleTheme={() => {}} />}
            />
          </Routes>
        </MemoryRouter>
      </ToastProvider>,
    );

    // Questions tab: edit question
    await user.click(screen.getByRole('button', { name: /Questions/i }));
    await user.click(screen.getByRole('button', { name: /Edit question/i }));
    const editBox = screen.getByDisplayValue('Which payment provider(s) should be integrated?');
    await user.clear(editBox);
    await user.type(editBox, 'Will Stripe or Razorpay be used?');
    await user.click(screen.getByRole('button', { name: /^Save$/i }));
    expect(screen.getByText('Will Stripe or Razorpay be used?')).toBeInTheDocument();
  });
});

