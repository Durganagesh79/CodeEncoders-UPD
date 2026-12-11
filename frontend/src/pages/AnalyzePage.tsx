import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Sparkles,
  Trash2,
  AlertCircle,
  CheckCircle2,
  FlaskConical,
  RefreshCw,
  ShieldCheck,
  KeyRound,
} from 'lucide-react';
import { AppShell } from '../components/layout/AppShell';
import { Card } from '../components/ui/Card';
import { Button } from '../components/ui/Button';
import { Badge } from '../components/ui/Badge';
import { SAMPLE_SCENARIOS } from '../data/sampleRequests';
import { ApiError, analyzeProjectRequest, checkHealth, saveGeminiApiKey } from '../api/client';
import { saveLocalAnalysis } from '../storage/localStore';
import { AppSettings } from '../types/analysis';
import { useToast } from '../components/ui/Toast';

const MAX_LENGTH = 12000;

const PROGRESS_STEPS = [
  'Reading project request.',
  'Extracting requirements.',
  'Verifying evidence.',
  'Detecting uncertainties.',
  'Preparing project brief.',
];

interface AnalyzePageProps {
  settings: AppSettings;
  onToggleTheme: () => void;
}

export const AnalyzePage: React.FC<AnalyzePageProps> = ({ settings, onToggleTheme }) => {
  const navigate = useNavigate();
  const { pushToast } = useToast();

  const [projectTitle, setProjectTitle] = useState('');
  const [requestText, setRequestText] = useState('');
  const [demoMode, setDemoMode] = useState(settings.preferDemoMode);
  const [geminiConfigured, setGeminiConfigured] = useState<boolean | null>(null);
  const [backendOnline, setBackendOnline] = useState<boolean>(true);
  const [loading, setLoading] = useState(false);
  const [stepIndex, setStepIndex] = useState(0);
  const [validationError, setValidationError] = useState<string | null>(null);
  const [apiError, setApiError] = useState<{ code: string; message: string } | null>(null);
  const [showKeyForm, setShowKeyForm] = useState(false);
  const [apiKeyInput, setApiKeyInput] = useState('');
  const [savingKey, setSavingKey] = useState(false);
  const [keyError, setKeyError] = useState<string | null>(null);
  const [activeScenarioId, setActiveScenarioId] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    checkHealth()
      .then((res) => {
        if (!active) return;
        setBackendOnline(true);
        setGeminiConfigured(res.gemini_configured);
        if (!res.gemini_configured) {
          setDemoMode(true);
        }
      })
      .catch(() => {
        if (!active) return;
        setBackendOnline(false);
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!loading) return;
    setStepIndex(0);
    const timer = setInterval(() => {
      setStepIndex((prev) => (prev < PROGRESS_STEPS.length - 1 ? prev + 1 : prev));
    }, 950);
    return () => clearInterval(timer);
  }, [loading]);

  const handleSaveApiKey = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!apiKeyInput.trim()) {
      setKeyError('Please paste your Gemini API key.');
      return;
    }
    setSavingKey(true);
    setKeyError(null);
    try {
      const res = await saveGeminiApiKey(apiKeyInput.trim());
      setGeminiConfigured(res.gemini_configured);
      if (res.gemini_configured) {
        setDemoMode(false);
        setShowKeyForm(false);
        setApiKeyInput('');
        setApiError(null);
        pushToast({
          title: 'Gemini API key saved',
          description: 'Live Gemini AI analysis is now active.',
          tone: 'success',
        });
      }
    } catch (err) {
      setKeyError(
        err instanceof ApiError ? err.message : 'Unable to save Gemini API key.',
      );
    } finally {
      setSavingKey(false);
    }
  };

  const validateInput = (text: string): string | null => {
    const trimmed = text.trim();
    if (!trimmed) {
      return 'Please paste or enter a client project request before analyzing.';
    }
    if (trimmed.length < 10) {
      return 'Please enter at least 10 characters so requirements can be extracted.';
    }
    if (trimmed.length > MAX_LENGTH) {
      return `Input exceeds the maximum limit of ${MAX_LENGTH.toLocaleString()} characters.`;
    }
    return null;
  };

  const runAnalysis = async (forceDemo?: boolean) => {
    if (loading) return;
    const err = validateInput(requestText);
    if (err) {
      setValidationError(err);
      return;
    }

    setValidationError(null);
    setApiError(null);
    setLoading(true);
    const useDemo = forceDemo ?? demoMode;

    try {
      const result = await analyzeProjectRequest({
        request_text: requestText.trim(),
        project_title: projectTitle.trim() || undefined,
        demo_mode: useDemo,
      });

      if (settings.autosaveLocalHistory) {
        saveLocalAnalysis(result);
      }

      pushToast({
        title: useDemo ? 'Demo analysis complete' : 'AI analysis complete',
        description: `Extracted ${result.requirements.length} requirements.`,
        tone: 'success',
      });
      navigate(`/analysis/${result.analysis_id}`, { state: { analysis: result } });
    } catch (error) {
      if (error instanceof ApiError) {
        setApiError({ code: error.code, message: error.message });
      } else {
        setApiError({
          code: 'UNKNOWN_ERROR',
          message: 'An unexpected error occurred while analyzing the request.',
        });
      }
    } finally {
      setLoading(false);
    }
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    void runAnalysis();
  };

  const handleLoadExample = (text: string, label?: string, scenarioId?: string) => {
    setRequestText(text);
    if (label && !projectTitle) {
      setProjectTitle(label);
    }
    setActiveScenarioId(scenarioId ?? null);
    setValidationError(null);
    setApiError(null);
  };

  const wordCount = requestText.trim() ? requestText.trim().split(/\s+/).length : 0;

  return (
    <AppShell
      breadcrumbs={[
        { label: 'BriefReady', to: '/' },
        { label: 'Dashboard', to: '/dashboard' },
        { label: 'New Analysis' },
      ]}
      settings={settings}
      onToggleTheme={onToggleTheme}
    >
      <div className="mx-auto max-w-4xl space-y-6 animate-fade-up">
        <div>
          <span className="font-mono text-[11px] font-semibold uppercase tracking-wider text-[#8B5CF6]">
            AI Requirement Workspace
          </span>
          <h1 className="mt-1 text-2xl font-bold text-[#17152D] sm:text-3xl dark:text-white">
            Let&rsquo;s understand your project.
          </h1>
          <p className="mt-1.5 text-sm text-[#858095] dark:text-[#9E99B5]">
            Paste the client&rsquo;s request. We&rsquo;ll uncover what is clear and what still
            needs an answer.
          </p>
        </div>

        {/* Backend / Gemini configuration status banner */}
        {!backendOnline ? (
          <div className="flex items-start gap-3 rounded-card border border-[#F06B75]/40 bg-[#F06B75]/10 p-4 text-xs text-[#C83E4A] dark:text-[#F58E96]">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
            <div>
              <p className="font-semibold">Backend API not reachable</p>
              <p className="mt-0.5">
                Start the FastAPI backend on port 8000 (<code>uvicorn app.main:app --reload</code>)
                to analyze requests.
              </p>
            </div>
          </div>
        ) : geminiConfigured === false ? (
          <div className="space-y-3 rounded-card border border-[#F5B84B]/40 bg-[#F5B84B]/10 p-4 text-xs text-[#8F5F0D] dark:text-[#F7C972]">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-start gap-2.5">
                <FlaskConical className="mt-0.5 h-4 w-4 shrink-0 text-[#F5B84B]" />
                <div>
                  <p className="font-semibold">
                    Deterministic Demo Mode Active (<code>GEMINI_API_KEY</code> not configured)
                  </p>
                  <p className="mt-0.5 opacity-90">
                    Analyze requests immediately in clearly labeled Demo Mode, or save your own
                    Gemini API key to <code>backend/.env</code> for live AI extraction.
                  </p>
                </div>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  icon={<KeyRound className="h-3.5 w-3.5" />}
                  onClick={() => setShowKeyForm((prev) => !prev)}
                >
                  {showKeyForm ? 'Hide Key Setup' : 'Add Gemini API Key'}
                </Button>
                <label className="inline-flex cursor-pointer items-center gap-2 rounded-btn border border-[#E8E3EE] bg-white px-3 py-1.5 font-semibold text-[#211E31] dark:border-[#2C2944] dark:bg-[#1C1A2D] dark:text-[#F4F1FB]">
                  <input
                    type="checkbox"
                    checked={demoMode}
                    onChange={(e) => setDemoMode(e.target.checked)}
                    className="accent-[#8B5CF6]"
                  />
                  Demo Mode
                </label>
              </div>
            </div>

            {showKeyForm && (
              <form
                onSubmit={handleSaveApiKey}
                className="flex flex-col gap-2 rounded-xl border border-[#E8E3EE] bg-white p-3 sm:flex-row sm:items-center dark:border-[#2C2944] dark:bg-[#1C1A2D]"
              >
                <input
                  type="password"
                  value={apiKeyInput}
                  onChange={(e) => {
                    setApiKeyInput(e.target.value);
                    if (keyError) setKeyError(null);
                  }}
                  placeholder="Paste your Gemini API key from Google AI Studio..."
                  aria-label="Gemini API Key"
                  className="flex-1 rounded-lg border border-[#E8E3EE] px-3 py-1.5 text-xs text-[#211E31] focus:border-[#8B5CF6] focus:outline-none dark:border-[#2C2944] dark:bg-[#11101E] dark:text-[#F4F1FB]"
                />
                <Button type="submit" size="sm" loading={savingKey}>
                  Save to backend/.env
                </Button>
                <a
                  href="https://aistudio.google.com/apikey"
                  target="_blank"
                  rel="noreferrer"
                  className="text-xs font-medium text-[#8B5CF6] hover:underline"
                >
                  Get a key
                </a>
              </form>
            )}
            {keyError && <p className="font-medium text-[#F06B75]">{keyError}</p>}
          </div>
        ) : (
          <div className="flex items-center justify-between rounded-card border border-[#36CFA3]/35 bg-[#36CFA3]/10 px-4 py-2.5 text-xs text-[#169C77] dark:text-[#5BE3BC]">
            <div className="flex items-center gap-2">
              <ShieldCheck className="h-4 w-4 text-[#36CFA3]" />
              <span>Live Gemini AI analysis is configured and ready.</span>
            </div>
            <label className="inline-flex cursor-pointer items-center gap-2 font-medium">
              <input
                type="checkbox"
                checked={demoMode}
                onChange={(e) => setDemoMode(e.target.checked)}
                className="accent-[#8B5CF6]"
              />
              Demo Mode
            </label>
          </div>
        )}

        {/* Sample Scenarios */}
        <Card padding="sm">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-mono text-[11px] font-semibold uppercase tracking-wider text-[#858095]">
              Sample Client Scenarios
            </span>
            <Button
              type="button"
              size="sm"
              variant="ghost"
              onClick={() =>
                handleLoadExample(
                  SAMPLE_SCENARIOS[0].request,
                  SAMPLE_SCENARIOS[0].label,
                  SAMPLE_SCENARIOS[0].id,
                )
              }
            >
              Load Example Request
            </Button>
          </div>
          <div className="mt-2.5 flex flex-wrap gap-2">
            {SAMPLE_SCENARIOS.map((sc) => (
              <button
                key={sc.id}
                type="button"
                onClick={() => handleLoadExample(sc.request, sc.label, sc.id)}
                className={`rounded-btn border px-3 py-1.5 text-xs font-medium transition-all ${
                  activeScenarioId === sc.id
                    ? 'border-[#8B5CF6] bg-[#8B5CF6]/12 text-[#6D28D9] shadow-sm dark:text-[#C4B5FD]'
                    : 'border-[#E8E3EE] bg-[#FAF8F4] text-[#211E31] hover:border-[#8B5CF6]/50 hover:bg-[#8B5CF6]/5 dark:border-[#2C2944] dark:bg-[#11101E] dark:text-[#F4F1FB]'
                }`}
              >
                {sc.label}
              </button>
            ))}
          </div>
        </Card>

        {/* Request Input Card with Subtle Violet Focus Glow */}
        <Card className="transition-all duration-200 focus-within:border-[#8B5CF6] focus-within:shadow-violet-glow">
          <form onSubmit={handleSubmit} className="space-y-5">
            <div>
              <label
                htmlFor="project-title"
                className="block font-mono text-[11px] font-semibold uppercase tracking-wider text-[#858095]"
              >
                Project Title (Optional)
              </label>
              <input
                id="project-title"
                type="text"
                maxLength={160}
                value={projectTitle}
                onChange={(e) => setProjectTitle(e.target.value)}
                placeholder="e.g., Clothing Store E-commerce Website"
                className="mt-1.5 w-full rounded-input border border-[#E8E3EE] bg-[#FAF8F4] px-3.5 py-2.5 text-sm text-[#211E31] placeholder:text-[#858095] transition-colors focus:border-[#8B5CF6] focus:bg-white focus:outline-none dark:border-[#2C2944] dark:bg-[#11101E] dark:text-[#F4F1FB] dark:focus:bg-[#1C1A2D]"
              />
            </div>

            <div>
              <div className="flex items-center justify-between gap-2">
                <label
                  htmlFor="client-request"
                  className="block font-mono text-[11px] font-semibold uppercase tracking-wider text-[#858095]"
                >
                  Original Client Request
                </label>
                <span
                  className={`tabular-nums font-mono text-xs ${
                    requestText.length > MAX_LENGTH ? 'font-semibold text-[#F06B75]' : 'text-[#858095]'
                  }`}
                >
                  {wordCount} words &bull; {requestText.length.toLocaleString()} /{' '}
                  {MAX_LENGTH.toLocaleString()} chars
                </span>
              </div>
              <textarea
                id="client-request"
                rows={8}
                value={requestText}
                onChange={(e) => {
                  setRequestText(e.target.value);
                  if (activeScenarioId) setActiveScenarioId(null);
                  if (validationError) setValidationError(null);
                }}
                placeholder="Paste the exact email, message, or project request from your client..."
                className="mt-1.5 w-full rounded-input border border-[#E8E3EE] bg-[#FAF8F4] p-4 text-sm leading-relaxed text-[#211E31] placeholder:text-[#858095] transition-colors focus:border-[#8B5CF6] focus:bg-white focus:outline-none dark:border-[#2C2944] dark:bg-[#11101E] dark:text-[#F4F1FB] dark:focus:bg-[#1C1A2D]"
              />
            </div>

            {validationError && (
              <div
                role="alert"
                className="flex items-center gap-2 rounded-xl border border-[#F06B75]/40 bg-[#F06B75]/10 px-3.5 py-2.5 text-xs font-medium text-[#C83E4A] dark:text-[#F58E96]"
              >
                <AlertCircle className="h-4 w-4 shrink-0" />
                {validationError}
              </div>
            )}

            {apiError && (
              <div
                role="alert"
                className="space-y-2.5 rounded-xl border border-[#F06B75]/40 bg-[#F06B75]/10 p-4 text-xs text-[#C83E4A] dark:text-[#F58E96]"
              >
                <div className="flex items-start gap-2">
                  <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
                  <div>
                    <p className="font-semibold">
                      Analysis could not be completed ({apiError.code})
                    </p>
                    <p className="mt-0.5 opacity-90">{apiError.message}</p>
                  </div>
                </div>
                <div className="flex flex-wrap gap-2 pt-1">
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    icon={<RefreshCw className="h-3.5 w-3.5" />}
                    onClick={() => void runAnalysis()}
                  >
                    Retry
                  </Button>
                  {[
                    'API_KEY_MISSING',
                    'AI_SERVICE_UNAVAILABLE',
                    'QUOTA_EXCEEDED',
                    'AI_TIMEOUT',
                    'AI_NETWORK_ERROR',
                    'INVALID_AI_RESPONSE',
                  ].includes(apiError.code) && (
                    <Button
                      type="button"
                      size="sm"
                      variant="secondary"
                      icon={<FlaskConical className="h-3.5 w-3.5" />}
                      onClick={() => {
                        setDemoMode(true);
                        void runAnalysis(true);
                      }}
                    >
                      Run Deterministic Demo Mode
                    </Button>
                  )}
                </div>
              </div>
            )}

            {loading && (
              <div className="rounded-xl border border-[#8B5CF6]/30 bg-[#8B5CF6]/8 p-4">
                <div className="flex items-center justify-between gap-2">
                  <p className="text-xs font-semibold text-[#17152D] dark:text-white">
                    Processing project request...
                  </p>
                  <span className="tabular-nums font-mono text-[11px] font-semibold text-[#8B5CF6]">
                    {stepIndex + 1} / {PROGRESS_STEPS.length}
                  </span>
                </div>
                <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-[#E8E3EE] dark:bg-[#2C2944]">
                  <div
                    className="h-full rounded-full bg-gradient-to-r from-[#8B5CF6] to-[#F97366] transition-all duration-300"
                    style={{ width: `${((stepIndex + 1) / PROGRESS_STEPS.length) * 100}%` }}
                  />
                </div>
                <div className="mt-3 space-y-1.5">
                  {PROGRESS_STEPS.map((step, idx) => (
                    <div key={step} className="flex items-center gap-2 text-xs">
                      <CheckCircle2
                        className={`h-3.5 w-3.5 shrink-0 ${
                          idx <= stepIndex
                            ? 'text-[#36CFA3]'
                            : 'text-[#858095]/40 dark:text-[#9E99B5]/30'
                        }`}
                      />
                      <span
                        className={
                          idx <= stepIndex
                            ? 'font-medium text-[#211E31] dark:text-[#F4F1FB]'
                            : 'text-[#858095]'
                        }
                      >
                        {step}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}

            <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
              <div className="flex items-center gap-2">
                <Button
                  type="button"
                  variant="outline"
                  icon={<Trash2 className="h-4 w-4" />}
                  disabled={loading || (!requestText && !projectTitle)}
                  onClick={() => {
                    setRequestText('');
                    setProjectTitle('');
                    setActiveScenarioId(null);
                    setValidationError(null);
                    setApiError(null);
                  }}
                >
                  Clear
                </Button>
                {demoMode && <Badge tone="violet">Demo Mode Enabled</Badge>}
              </div>

              <Button
                type="submit"
                variant="gradient"
                size="lg"
                loading={loading}
                disabled={loading}
                icon={<Sparkles className="h-4 w-4" />}
              >
                {demoMode ? 'Analyze Request (Demo Mode)' : 'Analyze Request'}
              </Button>
            </div>
          </form>
        </Card>

        <p className="text-center text-xs text-[#858095] dark:text-[#9E99B5]">
          Privacy notice: Requests are sent only to your configured BriefReady backend and AI
          provider when live AI analysis is used. BriefReady generates draft documentation requiring
          client verification.
        </p>
      </div>
    </AppShell>
  );
};
