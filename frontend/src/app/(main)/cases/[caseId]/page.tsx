"use client";

import { useState, useEffect, use, useRef } from "react";
import { format } from "date-fns";
import { 
  ArrowLeft, MessageSquare, ClipboardList, FileText, CheckCircle2, 
  AlertCircle, BookOpen, ExternalLink, Paperclip, Send, Loader2, 
  Upload, Shield, Scale, Check, Copy, Clock, RefreshCw 
} from "lucide-react";
import Link from "next/link";
import { motion, AnimatePresence } from "framer-motion";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import * as api from "@/lib/api";
import { useCaseStore } from "@/store/case-store";
import type { Case, ActionPlan, EvidenceResponse, LegalSearchSource } from "@/lib/types";

type Tab = "overview" | "action-plan" | "evidence" | "chat";

interface ActionStepUI {
  step: number;
  status: "pending" | "current" | "completed";
  title: string;
  explanation?: string;
  link?: string;
}

interface TimelineItem { id: string; event: string; time: string; }

export default function CaseWorkspace({ params }: { params: Promise<{ caseId: string }> }) {
  const { caseId } = use(params);
  const [activeTab, setActiveTab] = useState<Tab>("overview");
  const [caseData, setCaseData] = useState<Case | null>(null);
  const [actionSteps, setActionSteps] = useState<ActionStepUI[]>([]);
  const [actionPlanError, setActionPlanError] = useState<string | null>(null);
  const [evidenceItems, setEvidenceItems] = useState<EvidenceResponse[]>([]);
  const [evidenceLoadError, setEvidenceLoadError] = useState<string | null>(null);
  const [legalSources, setLegalSources] = useState<LegalSearchSource[]>([]);
  const [legalSourcesError, setLegalSourcesError] = useState<string | null>(null);
  const [timelineEvents, setTimelineEvents] = useState<TimelineItem[]>([]);
  const [timelineLoadError, setTimelineLoadError] = useState<string | null>(null);
  const [timelineTitle, setTimelineTitle] = useState("");
  const [timelineError, setTimelineError] = useState<string | null>(null);
  const [caseNotes, setCaseNotes] = useState<{ id: string; title: string; content: string; created_at: string }[]>([]);
  const [notesLoadError, setNotesLoadError] = useState<string | null>(null);
  const [noteTitle, setNoteTitle] = useState("");
  const [noteContent, setNoteContent] = useState("");
  const [savingNote, setSavingNote] = useState(false);
  const [noteError, setNoteError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [uploadingEvidence, setUploadingEvidence] = useState(false);
  const [evidenceUploadError, setEvidenceUploadError] = useState<string | null>(null);

  // Chat state
  const [messages, setMessages] = useState<{ role: "user" | "ai"; text: string; citations?: { act?: string; section?: string; source_url?: string }[] }[]>([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [chatHistoryError, setChatHistoryError] = useState<string | null>(null);
  const chatBottomRef = useRef<HTMLDivElement>(null);

  const { cases } = useCaseStore();

  useEffect(() => {
    async function loadWorkspaceData() {
      setLoading(true);
      try {
        // 1. Fetch Case Data
        let currentCase: Case | null = null;
        try {
          currentCase = await api.getCase(caseId);
        } catch {
          const inStore = cases.find((c) => c.id === caseId);
          if (inStore) currentCase = inStore;
        }

        if (!currentCase) {
          setCaseData(null);
          return;
        }
        setCaseData(currentCase);

        try {
          setLegalSourcesError(null);
          const research = await api.legalSearch({
            query: currentCase.issue || currentCase.description || currentCase.summary || "Legal case research",
            case_id: caseId,
            domain_filter: currentCase.domain,
            include_case_evidence: true,
            generate_answer: false,
            top_k: 8,
          });
          setLegalSources(research.sources);
        } catch (error) {
          setLegalSources([]);
          setLegalSourcesError(error instanceof Error ? error.message : "Could not load legal sources.");
        }

        // 2. Fetch Action Plan
        setActionPlanError(null);
        try {
          const plan = await api.getActionPlan(caseId);
          if (plan && plan.steps && plan.steps.length > 0) {
            setActionSteps(
              plan.steps.map((s, idx) => ({
                step: s.step || idx + 1,
                status: ["COMPLETED", "completed", "done"].includes(s.status || "") ? "completed" : ["IN_PROGRESS", "in_progress"].includes(s.status || "") ? "current" : "pending",
                title: s.title,
                explanation: s.description,
              }))
            );
          } else {
            setActionSteps([]);
          }
        } catch (error) {
          setActionSteps([]);
          setActionPlanError(error instanceof Error ? error.message : "Could not load this action plan.");
        }

        // 3. Fetch Uploaded Evidence
        try {
          setEvidenceLoadError(null);
          const evList = await api.listEvidence(caseId);
          setEvidenceItems(evList || []);
        } catch (error) {
          setEvidenceItems([]);
          setEvidenceLoadError(error instanceof Error ? error.message : "Could not load evidence.");
        }

        try {
          setTimelineLoadError(null);
          const events = await api.fetchTimeline(caseId);
          setTimelineEvents(events.map((event) => ({
            id: event.id,
            event: event.title,
            time: format(new Date(event.event_date), "MMM d, yyyy"),
          })));
        } catch (error) {
          setTimelineEvents([]);
          setTimelineLoadError(error instanceof Error ? error.message : "Could not load timeline events.");
        }
        try {
          setNotesLoadError(null);
          setCaseNotes(await api.fetchCaseNotes(caseId));
        } catch (error) {
          setCaseNotes([]);
          setNotesLoadError(error instanceof Error ? error.message : "Could not load case notes.");
        }

        // 4. Fetch Message History
        setChatHistoryError(null);
        try {
          await api.openChatSession(caseId);
          const history = await api.getMessages(caseId);
          if (history && history.length > 0) {
            setMessages(
              history.map((m) => ({
                role: m.role === "user" ? "user" : "ai",
                text: m.content,
                citations: m.citations,
              }))
            );
          } else {
            const domainName = currentCase.title || currentCase.domain || "your legal matter";
            setMessages([
              {
                role: "ai",
                text: `Hello! I am your LexLoom AI Legal Navigator. I've reviewed your case regarding **${domainName}**.\n\nI can help you understand your legal rights, draft formal legal notices, or guide you through step-by-step procedures. What would you like assistance with?`,
              },
            ]);
          }
        } catch {
          setMessages([]);
          setChatHistoryError("Chat history could not be loaded. You can still send a new question.");
        }
      } catch (e) {
        console.error("Failed to load workspace data:", e);
      } finally {
        setLoading(false);
      }
    }

    loadWorkspaceData();
  }, [caseId, cases]);

  useEffect(() => {
    chatBottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, sending]);

  const handleSendMessage = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!input.trim() || sending) return;

    const userMsg = input.trim();
    setInput("");
    setMessages((prev) => [...prev, { role: "user", text: userMsg }]);
    setSending(true);

    try {
      const res = await api.sendChatMessage(caseId, userMsg);
      const replyText = res.reply || res.response || "Based on your case details, please refer to your Action Plan for immediate statutory next steps.";
      setMessages((prev) => [...prev, { role: "ai", text: replyText, citations: res.citations }]);
    } catch (e) {
      console.error("Chat error:", e);
      setMessages((prev) => [...prev, { role: "ai", text: e instanceof Error ? e.message : "The legal research service is unavailable. Please try again when the backend dependencies are ready." }]);
    } finally {
      setSending(false);
    }
  };

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files.length > 0) {
      const file = e.target.files[0];
      setUploadingEvidence(true);
      setEvidenceUploadError(null);
      try {
        const uploaded = await api.uploadEvidence(caseId, file);
        setEvidenceItems((prev) => [uploaded, ...prev.filter((item) => item.id !== uploaded.id)]);
        try {
          setEvidenceItems(await api.listEvidence(caseId));
        } catch (refreshError) {
          console.error("Evidence uploaded, but the evidence list could not refresh:", refreshError);
        }
      } catch (err) {
        setEvidenceUploadError(err instanceof Error ? err.message : "Evidence upload failed.");
        try {
          setEvidenceItems(await api.listEvidence(caseId));
        } catch (refreshError) {
          console.error("Could not refresh evidence after upload failure:", refreshError);
        }
      } finally {
        setUploadingEvidence(false);
        e.target.value = "";
      }
    }
  };

  const toggleStepStatus = async (index: number) => {
    const previous = actionSteps[index];
    const nextStatus = previous.status === "completed" ? "pending" : "completed";
    setActionSteps((steps) => steps.map((step, idx) => idx === index ? { ...step, status: nextStatus } : step));
    try {
      await api.updateActionPlanStep(caseId, index, nextStatus === "completed" ? "COMPLETED" : "PENDING");
    } catch (error) {
      setActionSteps((steps) => steps.map((step, idx) => idx === index ? previous : step));
      window.alert(error instanceof Error ? error.message : "Could not update this action step.");
    }
  };

  const saveCaseNote = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!noteTitle.trim() || !noteContent.trim() || savingNote) return;
    setSavingNote(true);
    setNoteError(null);
    try {
      const note = await api.createCaseNote(caseId, { title: noteTitle.trim(), content: noteContent.trim() });
      setCaseNotes((notes) => [note, ...notes]);
      setNoteTitle("");
      setNoteContent("");
    } catch (error) {
      setNoteError(error instanceof Error ? error.message : "Could not save note.");
    } finally {
      setSavingNote(false);
    }
  };

  const addTimelineEvent = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!timelineTitle.trim()) return;
    setTimelineError(null);
    try {
      const created = await api.createTimelineEvent(caseId, { event_date: new Date().toISOString(), title: timelineTitle.trim() });
      setTimelineEvents((items) => [...items, { id: created.id, event: created.title, time: format(new Date(created.event_date), "MMM d, yyyy") }]);
      setTimelineTitle("");
    } catch (error) {
      setTimelineError(error instanceof Error ? error.message : "Could not add timeline event.");
    }
  };

  if (loading) {
    return (
      <div className="p-8 space-y-6 max-w-6xl mx-auto">
        <Skeleton className="h-10 w-48" />
        <Skeleton className="h-28 w-full rounded-2xl" />
        <Skeleton className="h-[400px] w-full rounded-2xl" />
      </div>
    );
  }

  if (!caseData) {
    return (
      <div className="p-12 text-center space-y-4">
        <AlertCircle className="mx-auto size-12 text-amber-500" />
        <h2 className="text-xl font-bold text-slate-800">Case Not Found</h2>
        <p className="text-slate-500 text-sm">The requested case could not be located.</p>
        <Link href="/dashboard">
          <Button variant="outline">Back to Dashboard</Button>
        </Link>
      </div>
    );
  }

  const caseTitle = caseData.title || caseData.domain || "Legal Case Workspace";
  const caseUrgency = caseData.urgency;

  return (
    <div className="flex min-h-full flex-col bg-background pb-12">
      {/* Header */}
      <header className="sticky top-0 z-20 border-b border-slate-200 bg-white/95 backdrop-blur-md px-6 py-4 shadow-sm">
        <div className="mx-auto max-w-6xl">
          <Link
            href="/dashboard"
            className="mb-3 inline-flex items-center text-xs font-bold uppercase tracking-wider text-slate-500 hover:text-slate-900 transition-colors"
          >
            <ArrowLeft className="mr-1.5 size-3.5" /> Back to Dashboard
          </Link>

          <div className="flex flex-col gap-3 md:flex-row md:items-start md:justify-between">
            <div className="space-y-1">
              <div className="flex flex-wrap items-center gap-3">
                <h1 className="text-2xl font-serif font-bold tracking-tight text-slate-900">
                  {caseTitle}
                </h1>
                <Badge variant="outline" className="bg-amber-50 text-amber-800 border-amber-300 font-semibold text-xs">
                  {caseUrgency ? `${caseUrgency} Priority` : "Priority not set"}
                </Badge>
                {caseData.location && (
                  <Badge variant="secondary" className="bg-slate-100 text-slate-700 text-xs font-medium">
                    {caseData.location}
                  </Badge>
                )}
              </div>
              <p className="text-sm text-slate-600 max-w-3xl leading-relaxed">
                {caseData.summary || caseData.description || caseData.issue}
              </p>
            </div>

            <div className="flex items-center gap-2 text-xs font-mono text-slate-500 shrink-0">
              <span className="font-bold bg-slate-100 px-2 py-1 rounded border border-slate-200">
                ID: {caseId.split("-")[0].toUpperCase()}
              </span>
              <span>•</span>
              <span>{format(new Date(caseData.created_at), "MMM d, yyyy")}</span>
            </div>
          </div>

          {/* Navigation Tabs */}
          <nav className="mt-6 flex gap-2 border-b border-slate-200">
            {[
              { id: "overview", label: "Overview & Law", icon: BookOpen },
              { id: "action-plan", label: `Action Plan (${actionSteps.length})`, icon: ClipboardList },
              { id: "evidence", label: `Evidence (${evidenceItems.length})`, icon: FileText },
              { id: "chat", label: "AI Navigator Chat", icon: MessageSquare },
            ].map((tab) => {
              const Icon = tab.icon;
              return (
                <button
                  key={tab.id}
                  onClick={() => setActiveTab(tab.id as Tab)}
                  className={`flex items-center gap-2 border-b-2 px-3 pb-3 text-sm font-bold transition-all ${
                    activeTab === tab.id
                      ? "border-[#10233B] text-[#10233B] dark:text-[#D7AE56] dark:border-[#D7AE56]"
                      : "border-transparent text-slate-500 hover:border-slate-300 hover:text-slate-900"
                  }`}
                >
                  <Icon className="size-4" />
                  {tab.label}
                </button>
              );
            })}
          </nav>
        </div>
      </header>

      {/* Main Content */}
      <main className="flex-1 p-6">
        <div className="mx-auto max-w-6xl">
          {/* Overview Tab */}
          {activeTab === "overview" && (
            <>
            <div className="grid gap-6 md:grid-cols-3">
              <div className="md:col-span-2 space-y-6">
                <Card className="shadow-sm border-[#DEE3EA] bg-white">
                  <CardHeader className="pb-3">
                    <CardTitle className="text-base font-bold text-slate-900 flex items-center gap-2">
                      <Scale className="size-5 text-[#D7AE56]" /> Applicable Legal Sources & Statutory Provisions
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="space-y-3">
                    {legalSourcesError ? <p role="alert" className="text-sm text-red-700">Could not load legal sources: {legalSourcesError}</p> : legalSources.length > 0 ? legalSources.map((src) => (
                      <div key={src.chunk_id} className="rounded-xl border border-slate-200 p-4 bg-slate-50/70 space-y-1">
                        <div className="flex items-center gap-2">
                          <BookOpen className="size-4 text-[#D7AE56] shrink-0" />
                          <span className="font-bold text-sm text-slate-900 font-mono">
                            {src.act_name || src.title} {src.section_number ? `Section ${src.section_number}` : ""}
                          </span>
                        </div>
                        <p className="text-xs text-slate-600 leading-relaxed pl-6">{src.snippet}</p>
                      </div>
                    )) : (
                      <p className="text-sm text-slate-500">No legal sources were retrieved for this case yet.</p>
                    )}
                  </CardContent>
                </Card>

                {/* Case Summary Card */}
                <Card className="shadow-sm border-[#DEE3EA] bg-white">
                  <CardHeader className="pb-3">
                    <CardTitle className="text-base font-bold text-slate-900">Case Assessment Summary</CardTitle>
                  </CardHeader>
                  <CardContent className="space-y-3 text-sm text-slate-700">
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                      <div className="p-3 bg-slate-50 rounded-xl border border-slate-200">
                        <p className="text-xs font-bold text-slate-400 uppercase">Primary Domain</p>
                        <p className="text-sm font-semibold text-slate-900 mt-0.5">{caseData.domain || "Civil / Statutory"}</p>
                      </div>
                      <div className="p-3 bg-slate-50 rounded-xl border border-slate-200">
                        <p className="text-xs font-bold text-slate-400 uppercase">Case Status</p>
                        <p className="text-sm font-semibold text-emerald-700 mt-0.5">{caseData.status || "ACTIVE"}</p>
                      </div>
                    </div>
                    <p className="text-xs text-slate-600 leading-relaxed pt-2">
                      {caseData.description || caseData.summary}
                    </p>
                  </CardContent>
                </Card>
              </div>

              {/* Case Timeline */}
              <div>
                <Card className="shadow-sm border-[#DEE3EA] bg-white">
                  <CardHeader className="pb-3">
                    <CardTitle className="text-base font-bold text-slate-900 flex items-center gap-2">
                      <Clock className="size-4 text-[#D7AE56]" /> Case Timeline
                    </CardTitle>
                  </CardHeader>
                  <CardContent>
                    <div className="space-y-4">
                      {timelineLoadError && <p role="alert" className="text-xs text-red-700">{timelineLoadError}</p>}
                      {!timelineLoadError && timelineEvents.length ? timelineEvents.map((event, i) => (
                        <div key={event.id} className="flex gap-3">
                          <div className="relative mt-1 flex flex-col items-center">
                            <div className="size-2.5 rounded-full bg-[#10233B]" />
                            {i !== timelineEvents.length - 1 && (
                              <div className="absolute top-3.5 bottom-[-16px] w-0.5 bg-slate-200" />
                            )}
                          </div>
                          <div className="pb-2">
                            <p className="text-xs font-bold text-slate-900">{event.event}</p>
                            <p className="text-[11px] text-slate-500 mt-0.5">{event.time}</p>
                            <div className="mt-1 flex gap-2">
                              <button className="text-[11px] text-blue-700 underline" onClick={async () => {
                                const title = window.prompt("Edit timeline event", event.event);
                                if (title === null || !title.trim()) return;
                                try { const updated = await api.updateTimelineEvent(caseId, event.id, { title: title.trim() }); setTimelineEvents((items) => items.map((item) => item.id === event.id ? { ...item, event: updated.title } : item)); }
                                catch (error) { setTimelineError(error instanceof Error ? error.message : "Could not update event."); }
                              }}>Edit</button>
                              <button className="text-[11px] text-red-700 underline" onClick={async () => {
                                if (!window.confirm("Delete this timeline event?")) return;
                                try { await api.deleteTimelineEvent(caseId, event.id); setTimelineEvents((items) => items.filter((item) => item.id !== event.id)); }
                                catch (error) { setTimelineError(error instanceof Error ? error.message : "Could not delete event."); }
                              }}>Delete</button>
                            </div>
                          </div>
                        </div>
                      )) : !timelineLoadError && <p className="text-xs text-slate-500">No timeline events have been added yet.</p>}
                    </div>

                    <form onSubmit={addTimelineEvent} className="mt-4 flex gap-2">
                      <Input aria-label="Timeline event" placeholder="Add an event" value={timelineTitle} onChange={(event) => setTimelineTitle(event.target.value)} required />
                      <Button type="submit" variant="outline">Add</Button>
                    </form>
                    {timelineError && <p role="alert" className="mt-2 text-xs text-red-700">{timelineError}</p>}

                    <div className="mt-6 pt-4 border-t border-slate-100">
                      <Button
                        onClick={() => setActiveTab("chat")}
                        className="w-full bg-[#10233B] text-white hover:bg-[#1B3655] text-xs font-bold"
                      >
                        <MessageSquare className="mr-2 size-3.5 text-[#D7AE56]" /> Ask Navigator About This Case
                      </Button>
                    </div>
                  </CardContent>
                </Card>
              </div>
            </div>
            <Card className="mt-6 border-[#DEE3EA]">
              <CardHeader><CardTitle className="text-base">Case Notes</CardTitle></CardHeader>
              <CardContent className="space-y-4">
                <form onSubmit={saveCaseNote} className="grid gap-3 md:grid-cols-[1fr_2fr_auto]">
                  <Input aria-label="Note title" placeholder="Note title" value={noteTitle} onChange={(event) => setNoteTitle(event.target.value)} required />
                  <Input aria-label="Note content" placeholder="Add a note to this case" value={noteContent} onChange={(event) => setNoteContent(event.target.value)} required />
                  <Button type="submit" disabled={savingNote}>{savingNote ? "Saving…" : "Add note"}</Button>
                </form>
                {noteError && <p role="alert" className="text-sm text-red-700">{noteError}</p>}
                {notesLoadError ? <p role="alert" className="text-sm text-red-700">{notesLoadError}</p> : caseNotes.length ? caseNotes.map((note) => <article key={note.id} className="rounded-lg border p-3"><h3 className="text-sm font-semibold">{note.title}</h3><p className="mt-1 whitespace-pre-wrap text-sm text-slate-600">{note.content}</p><div className="mt-2 flex gap-3"><button className="text-xs text-blue-700 underline" onClick={async () => { const content = window.prompt("Edit note", note.content); if (content === null || !content.trim()) return; try { const updated = await api.updateCaseNote(caseId, note.id, { content: content.trim() }); setCaseNotes((items) => items.map((item) => item.id === note.id ? { ...item, content: updated.content } : item)); } catch (error) { setNoteError(error instanceof Error ? error.message : "Could not update note."); } }}>Edit</button><button className="text-xs text-red-700 underline" onClick={async () => { if (!window.confirm("Delete this note?")) return; try { await api.deleteCaseNote(caseId, note.id); setCaseNotes((items) => items.filter((item) => item.id !== note.id)); } catch (error) { setNoteError(error instanceof Error ? error.message : "Could not delete note."); } }}>Delete</button></div></article>) : <p className="text-sm text-slate-500">No notes saved for this case.</p>}
              </CardContent>
            </Card>
            </>
          )}

          {/* Action Plan Tab */}
          {activeTab === "action-plan" && (
            <div className="grid gap-6 md:grid-cols-3">
              <div className="md:col-span-2 space-y-4">
                <div className="flex items-center justify-between">
                  <h2 className="text-lg font-bold text-slate-900 flex items-center gap-2">
                    <ClipboardList className="size-5 text-[#D7AE56]" /> Recommended Action Plan
                  </h2>
                  <span className="text-xs text-slate-500">Click a step to toggle completed</span>
                </div>

                {actionPlanError && <p role="alert" className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-700">{actionPlanError}</p>}
                {!actionPlanError && actionSteps.length === 0 && <p className="rounded-lg border border-dashed p-4 text-sm text-slate-600">No action plan is available for this case yet.</p>}
                {actionSteps.map((step, idx) => (
                  <Card
                    key={idx}
                    onClick={() => toggleStepStatus(idx)}
                    className={`border-l-4 shadow-sm transition-all cursor-pointer ${
                      step.status === "completed"
                        ? "border-l-emerald-500 bg-slate-50/60 opacity-80"
                        : step.status === "current"
                        ? "border-l-[#10233B] bg-white hover:shadow-md"
                        : "border-l-slate-300 bg-white hover:shadow-sm"
                    }`}
                  >
                    <CardContent className="p-5 flex items-start gap-4">
                      <div className="mt-0.5 shrink-0">
                        {step.status === "completed" ? (
                          <CheckCircle2 className="size-5 text-emerald-600" />
                        ) : (
                          <div className="flex size-5 items-center justify-center rounded-full bg-slate-100 text-xs font-bold text-slate-700">
                            {step.step}
                          </div>
                        )}
                      </div>
                      <div className="flex-1 min-w-0">
                        <h3 className={`font-bold text-sm ${step.status === "completed" ? "text-slate-500 line-through" : "text-slate-900"}`}>
                          {step.title}
                        </h3>
                        {step.explanation && (
                          <p className="mt-1 text-xs text-slate-600 leading-relaxed">{step.explanation}</p>
                        )}
                      </div>
                    </CardContent>
                  </Card>
                ))}
              </div>

              {/* Action Plan Sidebar */}
              <div>
                <Card className="bg-[#10233B] text-white border-none shadow-xl rounded-2xl">
                  <CardContent className="p-6 space-y-4">
                    <div className="size-10 rounded-xl bg-[#D7AE56]/20 flex items-center justify-center text-[#D7AE56]">
                      <Shield className="size-6" />
                    </div>
                    <h3 className="font-serif font-bold text-lg text-white">Need Guidance on these Steps?</h3>
                    <p className="text-slate-300 text-xs leading-relaxed">
                      Your AI Legal Navigator can draft legal notices, dispute letters, and complaint petitions tailored to this case.
                    </p>
                    <Button
                      onClick={() => setActiveTab("chat")}
                      className="w-full bg-[#D7AE56] hover:bg-[#B88F3F] text-[#10233B] font-bold text-xs shadow-md"
                    >
                      Chat with AI Navigator
                    </Button>
                  </CardContent>
                </Card>
              </div>
            </div>
          )}

          {/* Evidence Tab */}
          {activeTab === "evidence" && (
            <div className="space-y-6">
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
                <div>
                  <h2 className="text-lg font-bold text-slate-900">Case Evidence & Attachments</h2>
                  <p className="text-xs text-slate-500 mt-0.5">Upload receipts, agreements, notices, or communication exports.</p>
                </div>
                <div>
                  <input
                    type="file"
                    id="evidence-file-workspace"
                    className="hidden"
                    onChange={handleFileUpload}
                    accept=".pdf,.docx,.txt,.png,.jpg,.jpeg"
                  />
                  <Button
                    onClick={() => document.getElementById("evidence-file-workspace")?.click()}
                    disabled={uploadingEvidence}
                    className="bg-[#10233B] text-white font-bold text-xs"
                  >
                    {uploadingEvidence ? (
                      <>
                        <Loader2 className="mr-2 size-3.5 animate-spin" /> Uploading & processing...
                      </>
                    ) : (
                      <>
                        <Upload className="mr-2 size-3.5 text-[#D7AE56]" /> Upload New Evidence
                      </>
                    )}
                  </Button>
                </div>
              </div>

              {evidenceUploadError && (
                <div role="alert" className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
                  Evidence processing failed: {evidenceUploadError}
                </div>
              )}
              {evidenceLoadError && <p role="alert" className="mb-3 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">Could not load evidence: {evidenceLoadError}</p>}

              {evidenceItems.length > 0 ? (
                <div className="grid gap-4 md:grid-cols-2">
                  {evidenceItems.map((ev) => (
                    <Card key={ev.id} className="shadow-sm border-[#DEE3EA] bg-white">
                      <CardContent className="p-5">
                        <div className="flex items-start gap-3">
                          <div className="rounded-xl bg-slate-100 p-2.5 text-[#D7AE56] shrink-0">
                            <FileText className="size-5" />
                          </div>
                          <div className="min-w-0 flex-1">
                            <p className="font-bold text-sm text-slate-900 truncate">{ev.file_name}</p>
                            <p className="text-[11px] text-slate-500 mt-0.5">
                              Uploaded on {format(new Date(ev.created_at || Date.now()), "MMM d, yyyy")}
                            </p>
                            <span className={`mt-2 inline-flex rounded-full px-2 py-0.5 text-[10px] font-bold uppercase ${
                              ev.processing_status === "PROCESSED"
                                ? "bg-emerald-100 text-emerald-800"
                                : ev.processing_status === "FAILED"
                                ? "bg-red-100 text-red-800"
                                : ev.processing_status === "PROCESSING"
                                ? "bg-amber-100 text-amber-800"
                                : "bg-slate-100 text-slate-700"
                            }`}>
                              {(ev.processing_status || "UPLOADED").toLowerCase()}
                            </span>
                          </div>
                        </div>

                        {ev.processing_status === "FAILED" && typeof ev.metadata_json?.processing_error === "string" && (
                          <p role="alert" className="mt-3 text-xs text-red-700">
                            {ev.metadata_json.processing_error}
                          </p>
                        )}

                        {ev.extracted_text && (
                          <div className="mt-4 border-t border-slate-100 pt-3">
                            <p className="text-[10px] font-bold uppercase tracking-wider text-slate-400 mb-1">
                              Extracted Text Snapshot
                            </p>
                            <p className="text-xs text-slate-600 line-clamp-3 font-mono bg-slate-50 p-2 rounded border border-slate-200">
                              {ev.extracted_text}
                            </p>
                          </div>
                        )}
                      </CardContent>
                    </Card>
                  ))}
                </div>
              ) : evidenceLoadError ? null : (
                <div className="text-center py-16 px-4 border-2 border-dashed border-[#DEE3EA] rounded-2xl bg-white space-y-3">
                  <FileText className="mx-auto size-10 text-slate-300" />
                  <h3 className="text-base font-bold text-slate-800">No evidence documents uploaded yet</h3>
                  <p className="text-xs text-slate-500 max-w-sm mx-auto">
                    Attach screenshots, receipts, or contracts to enrich the AI analysis and generate precise draft documents.
                  </p>
                </div>
              )}
            </div>
          )}

          {/* AI Navigator Chat Tab */}
          {activeTab === "chat" && (
            <div className="flex flex-col h-[650px] rounded-2xl border border-slate-200 bg-white shadow-md overflow-hidden">
              {/* Chat Header */}
              <div className="bg-[#10233B] px-6 py-3.5 flex items-center justify-between text-white border-b border-slate-800">
                <div className="flex items-center gap-2">
                  <Scale className="size-4 text-[#D7AE56]" />
                  <span className="font-serif font-bold text-sm text-[#D7AE56]">LexLoom AI Legal Navigator</span>
                </div>
                <span className="text-[11px] text-slate-300 font-medium">Context: {caseTitle}</span>
              </div>

              {/* Chat Messages */}
              <div className="flex-1 overflow-y-auto p-5 space-y-4 bg-slate-50/50">
                {chatHistoryError && <p role="alert" className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-800">{chatHistoryError}</p>}
                {messages.map((msg, i) => (
                  <motion.div
                    key={i}
                    initial={{ opacity: 0, y: 8 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ duration: 0.2 }}
                    className={`flex ${msg.role === "user" ? "justify-end" : "justify-start"}`}
                  >
                    <div
                      className={`max-w-[85%] rounded-2xl px-5 py-3.5 text-sm leading-relaxed ${
                        msg.role === "user"
                          ? "bg-[#10233B] text-white rounded-br-none shadow-sm"
                          : "bg-white border border-slate-200 text-slate-800 rounded-bl-none shadow-sm whitespace-pre-wrap font-sans"
                      }`}
                    >
                      {msg.text}
                      {msg.citations && msg.citations.length > 0 && (
                        <div className="mt-3 border-t border-slate-200 pt-2 text-xs">
                          <p className="mb-1 font-semibold">Sources</p>
                          {msg.citations.map((citation, citationIndex) => (
                            <div key={`${citation.section}-${citationIndex}`}>
                              {citation.source_url ? <a className="underline" href={citation.source_url} target="_blank" rel="noreferrer">{citation.act || "Legal source"}{citation.section ? `, Section ${citation.section}` : ""}</a> : <span>{citation.act || "Legal source"}{citation.section ? `, Section ${citation.section}` : ""}</span>}
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  </motion.div>
                ))}

                {sending && (
                  <div className="flex justify-start">
                    <div className="bg-white border border-slate-200 text-slate-500 rounded-2xl rounded-bl-none px-5 py-3 text-xs shadow-sm flex items-center gap-2">
                      <Loader2 className="size-3.5 animate-spin text-[#D7AE56]" />
                      <span>LexLoom AI is analyzing statutory laws and case context...</span>
                    </div>
                  </div>
                )}
                <div ref={chatBottomRef} />
              </div>

              {/* Suggested Quick Question Prompts */}
              <div className="px-4 py-2 bg-slate-50 border-t border-slate-100 flex items-center gap-2 overflow-x-auto no-scrollbar">
                <span className="text-[11px] font-medium text-slate-600 whitespace-nowrap">Suggested:</span>
                {[
                  "What if they ignore my calls?",
                  "Can they deduct painting charges?",
                  "Can they cut electricity or water?",
                  "Is WhatsApp chat valid in court?",
                  "Draft a formal demand notice",
                  "How many days do they have to refund?",
                  "What if they threaten me?",
                ].map((prompt, idx) => (
                  <button
                    key={idx}
                    type="button"
                    onClick={() => {
                      setInput(prompt);
                    }}
                    className="text-xs px-2.5 py-1 rounded-full bg-white border border-slate-200 text-slate-700 hover:bg-slate-100 hover:border-slate-300 transition-colors whitespace-nowrap shrink-0 shadow-2xs"
                  >
                    {prompt}
                  </button>
                ))}
              </div>

              {/* Chat Input */}
              <div className="border-t border-slate-200 p-4 bg-white">
                <form onSubmit={handleSendMessage} className="flex gap-2 relative">
                  <Input
                    value={input}
                    onChange={(e) => setInput(e.target.value)}
                    placeholder={`Ask any legal question regarding ${caseTitle}...`}
                    className="flex-1 rounded-xl pl-4 pr-12 bg-slate-50 border-slate-200 text-sm h-11"
                  />
                  <Button
                    type="submit"
                    size="icon"
                    disabled={!input.trim() || sending}
                    className="absolute right-1 top-1 bottom-1 h-auto w-9 rounded-lg bg-[#10233B] text-[#D7AE56] hover:bg-[#1B3655]"
                  >
                    <Send className="size-4" />
                  </Button>
                </form>
              </div>
            </div>
          )}
        </div>
      </main>
    </div>
  );
}
