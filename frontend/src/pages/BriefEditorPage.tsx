import React, { useEffect, useRef, useState } from 'react';
import { Link, useLocation, useParams } from 'react-router-dom';
import {
  Save,
  RotateCcw,
  Copy,
  Download,
  Printer,
  Plus,
  Trash2,
  ArrowLeft,
  Check,
} from 'lucide-react';
import { AppShell } from '../components/layout/AppShell';
import { Button } from '../components/ui/Button';
import { Badge } from '../components/ui/Badge';
import { EmptyState } from '../components/ui/EmptyState';
import { HistorySkeleton } from '../components/ui/Skeleton';
import { exportBriefPdf, fetchAnalysisById, updateBriefRemote } from '../api/client';
import { getLocalAnalysisById, saveLocalAnalysis } from '../storage/localStore';
import { AnalysisResult, AppSettings, BriefSection } from '../types/analysis';
import { useToast } from '../components/ui/Toast';

interface BriefEditorPageProps {
  settings: AppSettings;
  onToggleTheme: () => void;
}

export const BriefEditorPage: React.FC<BriefEditorPageProps> = ({
  settings,
  onToggleTheme,
}) => {
  const { id } = useParams<{ id: string }>();
  const location = useLocation();
  const { pushToast } = useToast();

  const initialState = (location.state as { analysis?: AnalysisResult } | null)?.analysis ?? null;
  const [analysis, setAnalysis] = useState<AnalysisResult | null>(() => {
    if (initialState && initialState.analysis_id === id) return initialState;
    return id ? getLocalAnalysisById(id) : null;
  });

  const [title, setTitle] = useState(analysis?.brief.project_title || '');
  const [sections, setSections] = useState<BriefSection[]>(analysis?.brief.sections || []);
  const [loading, setLoading] = useState(!analysis);
  const [saving, setSaving] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [copiedBrief, setCopiedBrief] = useState(false);
  const [autosaveLabel, setAutosaveLabel] = useState<string>('Synced');
  const [newItemDrafts, setNewItemDrafts] = useState<Record<string, string>>({});
  const hasUserEditedRef = useRef(false);

  useEffect(() => {
    if (!id) return;
    hasUserEditedRef.current = false;
    if (initialState && initialState.analysis_id === id) {
      setAnalysis(initialState);
      setTitle(initialState.brief.project_title);
      setSections(initialState.brief.sections);
      setLoading(false);
      return;
    }
    const local = getLocalAnalysisById(id);
    if (local) {
      setAnalysis(local);
      setTitle(local.brief.project_title);
      setSections(local.brief.sections);
      setLoading(false);
      return;
    }
    let active = true;
    setLoading(true);
    fetchAnalysisById(id)
      .then((res) => {
        if (!active) return;
        setAnalysis(res);
        setTitle(res.brief.project_title);
        setSections(res.brief.sections);
        saveLocalAnalysis(res);
      })
      .catch(() => {
        if (!active) return;
        setAnalysis(null);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [id, initialState]);

  // Lightweight autosave to localStorage after user edits
  useEffect(() => {
    if (!analysis || !settings.autosaveLocalHistory || !hasUserEditedRef.current) return;
    setAutosaveLabel('Saving...');
    const timer = setTimeout(() => {
      const updated: AnalysisResult = {
        ...analysis,
        project_title: title || analysis.project_title,
        brief: {
          ...analysis.brief,
          project_title: title || analysis.brief.project_title,
          sections,
          updated_at: new Date().toISOString(),
        },
      };
      saveLocalAnalysis(updated);
      setAutosaveLabel(
        `Saved ${new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}`,
      );
    }, 600);
    return () => clearTimeout(timer);
  }, [analysis, title, sections, settings.autosaveLocalHistory]);

  if (loading) {
    return (
      <AppShell
        breadcrumbs={[
          { label: 'BriefReady', to: '/' },
          { label: 'Project Brief' },
        ]}
        settings={settings}
        onToggleTheme={onToggleTheme}
      >
        <div className="mx-auto max-w-4xl">
          <HistorySkeleton />
        </div>
      </AppShell>
    );
  }

  if (!analysis) {
    return (
      <AppShell
        breadcrumbs={[
          { label: 'BriefReady', to: '/' },
          { label: 'Brief Not Found' },
        ]}
        settings={settings}
        onToggleTheme={onToggleTheme}
      >
        <EmptyState
          icon={<ArrowLeft className="h-6 w-6" />}
          title="Project brief not found"
          description="Analyze a client request first or select one from your history."
          action={
            <Link to="/analyze">
              <Button variant="gradient">Start New Analysis</Button>
            </Link>
          }
        />
      </AppShell>
    );
  }

  const updateSectionField = (
    secId: string,
    field: 'heading' | 'content',
    value: string,
  ) => {
    hasUserEditedRef.current = true;
    setSections((prev) => prev.map((s) => (s.id === secId ? { ...s, [field]: value } : s)));
  };

  const updateSectionItem = (secId: string, itemIdx: number, value: string) => {
    hasUserEditedRef.current = true;
    setSections((prev) =>
      prev.map((s) =>
        s.id === secId
          ? { ...s, items: s.items.map((it, idx) => (idx === itemIdx ? value : it)) }
          : s,
      ),
    );
  };

  const deleteSectionItem = (secId: string, itemIdx: number) => {
    hasUserEditedRef.current = true;
    setSections((prev) =>
      prev.map((s) =>
        s.id === secId ? { ...s, items: s.items.filter((_, idx) => idx !== itemIdx) } : s,
      ),
    );
  };

  const addSectionItem = (secId: string) => {
    const val = (newItemDrafts[secId] || '').trim();
    if (!val) return;
    hasUserEditedRef.current = true;
    setSections((prev) =>
      prev.map((s) => (s.id === secId ? { ...s, items: [...s.items, val] } : s)),
    );
    setNewItemDrafts((prev) => ({ ...prev, [secId]: '' }));
  };

  const handleSave = async () => {
    setSaving(true);
    hasUserEditedRef.current = false;
    const updatedAnalysis: AnalysisResult = {
      ...analysis,
      project_title: title.trim() || analysis.project_title,
      status: 'in_review',
      brief: {
        ...analysis.brief,
        project_title: title.trim() || analysis.brief.project_title,
        sections,
        updated_at: new Date().toISOString(),
      },
    };
    setAnalysis(updatedAnalysis);
    saveLocalAnalysis(updatedAnalysis);

    try {
      await updateBriefRemote(analysis.brief.brief_id, {
        project_title: updatedAnalysis.brief.project_title,
        sections,
      });
      pushToast({ title: 'Brief saved', tone: 'success' });
    } catch {
      pushToast({
        title: 'Saved locally',
        description: 'Backend unreachable, so edits were saved in browser storage.',
        tone: 'info',
      });
    } finally {
      setSaving(false);
    }
  };

  const handleRestore = () => {
    hasUserEditedRef.current = true;
    const originals = analysis.brief.original_sections.map((s) => ({
      ...s,
      items: [...s.items],
    }));
    setSections(originals);
    pushToast({ title: 'Restored AI-generated brief content', tone: 'info' });
  };

  const handleCopyBrief = async () => {
    const text = [
      `BRIEFREADY PROJECT BRIEF (DRAFT): ${title}`,
      analysis.disclaimer,
      '',
      ...sections.flatMap((s) => [
        s.heading.toUpperCase(),
        s.content,
        ...s.items.map((it) => `  - ${it}`),
        '',
      ]),
    ].join('\n');

    try {
      await navigator.clipboard.writeText(text);
      setCopiedBrief(true);
      setTimeout(() => setCopiedBrief(false), 1800);
      pushToast({ title: 'Project brief copied to clipboard', tone: 'success' });
    } catch {
      pushToast({ title: 'Clipboard unavailable', tone: 'error' });
    }
  };

  const handleDownloadPdf = async () => {
    setExporting(true);
    const payload: AnalysisResult = {
      ...analysis,
      project_title: title || analysis.project_title,
      brief: { ...analysis.brief, project_title: title || analysis.brief.project_title, sections },
    };
    try {
      const blob = await exportBriefPdf(payload);
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `BriefReady-${payload.project_title.replace(/[^a-z0-9]+/gi, '-')}.pdf`;
      a.click();
      URL.revokeObjectURL(url);
      pushToast({ title: 'PDF exported', tone: 'success' });
    } catch {
      pushToast({ title: 'PDF export failed', tone: 'error' });
    } finally {
      setExporting(false);
    }
  };

  return (
    <AppShell
      breadcrumbs={[
        { label: 'BriefReady', to: '/' },
        { label: analysis.project_title, to: `/analysis/${analysis.analysis_id}` },
        { label: 'Project Brief' },
      ]}
      settings={settings}
      onToggleTheme={onToggleTheme}
      latestAnalysisId={analysis.analysis_id}
    >
      <div className="print-container mx-auto max-w-4xl space-y-6 animate-fade-up">
        {/* Compact Sticky Toolbar */}
        <div className="no-print sticky top-16 z-20 flex flex-wrap items-center justify-between gap-3 rounded-card border border-[#E8E3EE] bg-white/95 px-4 py-2.5 shadow-card backdrop-blur-md dark:border-[#2C2944] dark:bg-[#1C1A2D]/95">
          <div className="flex items-center gap-3">
            <Link
              to={`/analysis/${analysis.analysis_id}`}
              className="inline-flex items-center gap-1.5 text-sm font-medium text-[#858095] transition-colors hover:text-[#211E31] dark:text-[#9E99B5] dark:hover:text-white"
            >
              <ArrowLeft className="h-4 w-4" />
              Back
            </Link>
            {settings.autosaveLocalHistory && (
              <span className="hidden rounded-full bg-[#F4F0E8] px-2.5 py-0.5 font-mono text-[11px] font-medium text-[#858095] sm:inline-block dark:bg-[#11101E] dark:text-[#9E99B5]">
                {autosaveLabel}
              </span>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Button
              variant="outline"
              size="sm"
              icon={<RotateCcw className="h-4 w-4" />}
              onClick={handleRestore}
            >
              Restore Original
            </Button>
            <Button
              variant="outline"
              size="sm"
              icon={
                copiedBrief ? (
                  <Check className="h-4 w-4 text-[#36CFA3]" />
                ) : (
                  <Copy className="h-4 w-4" />
                )
              }
              onClick={handleCopyBrief}
            >
              {copiedBrief ? 'Copied' : 'Copy Brief'}
            </Button>
            <Button
              variant="outline"
              size="sm"
              icon={<Printer className="h-4 w-4" />}
              onClick={() => window.print()}
            >
              Print
            </Button>
            <Button
              variant="outline"
              size="sm"
              loading={exporting}
              icon={<Download className="h-4 w-4" />}
              onClick={handleDownloadPdf}
            >
              PDF
            </Button>
            <Button
              variant="gradient"
              size="sm"
              loading={saving}
              icon={<Save className="h-4 w-4" />}
              onClick={handleSave}
            >
              Save Changes
            </Button>
          </div>
        </div>

        {/* Central Document Canvas */}
        <div className="rounded-[20px] border border-[#E8E3EE] bg-white p-6 shadow-elevated sm:p-10 dark:border-[#2C2944] dark:bg-[#1C1A2D]">
          {/* Document Header */}
          <div className="border-b border-[#E8E3EE] pb-6 dark:border-[#2C2944]">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <Badge tone="unclear">DRAFT — Requires Client Verification</Badge>
              <span className="font-mono text-xs text-[#858095]">
                Completeness: <strong className="text-[#8B5CF6]">{analysis.completeness.score}%</strong>
              </span>
            </div>
            <input
              type="text"
              value={title}
              onChange={(e) => {
                hasUserEditedRef.current = true;
                setTitle(e.target.value);
              }}
              aria-label="Project Brief Title"
              className="mt-3 w-full rounded-xl border border-transparent bg-transparent font-display text-2xl font-bold text-[#17152D] transition-colors focus:border-[#8B5CF6] focus:bg-[#FAF8F4] focus:px-3 focus:py-1 focus:outline-none sm:text-3xl dark:text-white dark:focus:bg-[#11101E]"
            />
            <p className="mt-2.5 text-xs leading-relaxed text-[#858095] dark:text-[#9E99B5]">
              {analysis.disclaimer}
            </p>
          </div>

          {/* Editable 14 Sections */}
          <div className="mt-6 space-y-6">
            {sections.map((section) => (
              <section
                key={section.id}
                className="rounded-card border border-[#E8E3EE] bg-[#FAF8F4]/70 p-5 transition-colors focus-within:border-[#8B5CF6]/60 dark:border-[#2C2944] dark:bg-[#11101E]/60"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <input
                    type="text"
                    value={section.heading}
                    onChange={(e) => updateSectionField(section.id, 'heading', e.target.value)}
                    className="flex-1 rounded-lg border border-transparent bg-transparent font-display text-base font-bold text-[#17152D] focus:border-[#8B5CF6] focus:bg-white focus:px-2 focus:outline-none dark:text-white dark:focus:bg-[#1C1A2D]"
                  />
                  {section.status_tag && (
                    <Badge
                      tone={
                        section.status_tag === 'confirmed'
                          ? 'confirmed'
                          : section.status_tag === 'requires_clarification'
                            ? 'unclear'
                            : section.status_tag === 'to_be_confirmed'
                              ? 'missing'
                              : 'violet'
                      }
                    >
                      {section.status_tag.replace(/_/g, ' ')}
                    </Badge>
                  )}
                </div>

                <textarea
                  rows={2}
                  value={section.content}
                  onChange={(e) => updateSectionField(section.id, 'content', e.target.value)}
                  className="mt-2.5 w-full rounded-input border border-[#E8E3EE] bg-white p-3 text-sm leading-relaxed text-[#211E31] focus:border-[#8B5CF6] focus:outline-none dark:border-[#2C2944] dark:bg-[#1C1A2D] dark:text-[#F4F1FB]"
                />

                <div className="mt-3 space-y-2">
                  {section.items.map((item, idx) => (
                    <div key={`${section.id}-${idx}`} className="flex items-center gap-2">
                      <span className="text-xs text-[#8B5CF6]">&bull;</span>
                      <input
                        type="text"
                        value={item}
                        onChange={(e) => updateSectionItem(section.id, idx, e.target.value)}
                        className="flex-1 rounded-lg border border-[#E8E3EE] bg-white px-3 py-1.5 text-sm text-[#211E31] focus:border-[#8B5CF6] focus:outline-none dark:border-[#2C2944] dark:bg-[#1C1A2D] dark:text-[#F4F1FB]"
                      />
                      <button
                        type="button"
                        onClick={() => deleteSectionItem(section.id, idx)}
                        aria-label="Delete section item"
                        className="no-print rounded-lg p-1.5 text-[#858095] transition-colors hover:bg-[#F06B75]/12 hover:text-[#F06B75]"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  ))}

                  <div className="no-print flex items-center gap-2 pt-1.5">
                    <input
                      type="text"
                      value={newItemDrafts[section.id] || ''}
                      onChange={(e) =>
                        setNewItemDrafts((prev) => ({ ...prev, [section.id]: e.target.value }))
                      }
                      onKeyDown={(e) => {
                        if (e.key === 'Enter') {
                          e.preventDefault();
                          addSectionItem(section.id);
                        }
                      }}
                      placeholder="Add item to this section (press Enter)..."
                      className="flex-1 rounded-lg border border-dashed border-[#D5CCE2] bg-white px-3 py-1.5 text-xs focus:border-[#8B5CF6] focus:outline-none dark:border-[#2C2944] dark:bg-[#1C1A2D]"
                    />
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      icon={<Plus className="h-3.5 w-3.5" />}
                      onClick={() => addSectionItem(section.id)}
                    >
                      Add
                    </Button>
                  </div>
                </div>
              </section>
            ))}
          </div>
        </div>
      </div>
    </AppShell>
  );
};
