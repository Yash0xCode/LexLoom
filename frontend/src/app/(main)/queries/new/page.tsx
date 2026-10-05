"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { 
  ArrowLeft, Send, Sparkles, Loader2, BookOpen,
  Scale, ShieldCheck, CheckCircle2, FileText, AlertCircle, Copy, Check
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { Label } from "@/components/ui/label";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { INDIAN_STATES, UNION_TERRITORIES } from "@/lib/constants/states";
import * as api from "@/lib/api";

const DOMAINS = [
  { id: "traffic", label: "Traffic Rules & Vehicles", icon: "🚗" },
  { id: "consumer", label: "Consumer Protection & Refunds", icon: "🛍️" },
  { id: "cyber", label: "Cyber Crime & Banking Fraud", icon: "💻" },
  { id: "tenant", label: "Landlord, Tenant & Rent", icon: "🏠" },
  { id: "rights", label: "Fundamental Rights & Police", icon: "⚖️" },
  { id: "workplace", label: "Workplace & POSH Act", icon: "💼" },
];

export default function AskLegalQuestionPage() {
  const router = useRouter();
  const [question, setQuestion] = useState("");
  const [selectedDomain, setSelectedDomain] = useState("traffic");
  const [selectedState, setSelectedState] = useState("maharashtra");

  const [isGenerating, setIsGenerating] = useState(false);
  const [aiResponse, setAiResponse] = useState<string | null>(null);
  const [citedProvisions, setCitedProvisions] = useState<string[]>([]);
  const [legalDisclaimer, setLegalDisclaimer] = useState<string | null>(null);
  const [saveState, setSaveState] = useState<"idle" | "saving" | "error">("idle");
  const [saveError, setSaveError] = useState<string | null>(null);
  const [groundingStatus, setGroundingStatus] = useState<string>("needs_repair");
  const [groundingWarnings, setGroundingWarnings] = useState<string[]>([]);
  const [sources, setSources] = useState<api.LegalSearchResponse["sources"]>([]);
  const [copied, setCopied] = useState(false);
  const [searchError, setSearchError] = useState<string | null>(null);
  const [researchSucceeded, setResearchSucceeded] = useState(false);

  const handleQuickQuestion = (text: string, domainId: string) => {
    setQuestion(text);
    setSelectedDomain(domainId);
  };

  const handleAskAI = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!question.trim() || isGenerating) return;

    setIsGenerating(true);
    setAiResponse("");
    setCitedProvisions([]);
    setLegalDisclaimer(null);
    setGroundingWarnings([]);
    setSources([]);
    setSearchError(null);
    setResearchSucceeded(false);

    try {
      const result = await api.legalSearch({
        query: `${question}\nRelevant topic: ${selectedDomain}\nState: ${selectedState}`,
        domain_filter: selectedDomain,
      });
      setAiResponse(result.answer);
      setCitedProvisions(
        result.citations.map((citation) =>
          `${citation.valid === false || citation.supported === false ? "[Warning] " : ""}${citation.act}${citation.section_number ? ` Section ${citation.section_number}` : ""}`
        )
      );
      setLegalDisclaimer(result.disclaimer);
      setGroundingStatus(result.grounding_status);
      setGroundingWarnings(result.grounding_warnings || []);
      setSources(result.sources);
      setResearchSucceeded(true);
    } catch (error) {
      setGroundingStatus("needs_repair");
      setAiResponse(null);
      setSearchError(error instanceof Error ? error.message : "Legal search is temporarily unavailable.");
    } finally {
      setIsGenerating(false);
    }
  };

  const handleSaveAsCase = async () => {
    if (!researchSucceeded || !aiResponse || saveState === "saving") return;
    setSaveState("saving");
    setSaveError(null);
    try {
      const location = [...INDIAN_STATES, ...UNION_TERRITORIES].find((state) => state.value === selectedState)?.label || selectedState;
      const caseItem = await api.createCase(`${question.trim()}\n\nLegal topic: ${selectedDomain}`, location);
      router.push(`/cases/${caseItem.id}/chat`);
    } catch (error) {
      setSaveState("error");
      setSaveError(error instanceof Error ? error.message : "Could not save this question as a case.");
    }
  };

  const handleCopy = () => {
    if (!aiResponse) return;
    navigator.clipboard.writeText(`${question}\n\nAI Guidance:\n${aiResponse}\n\nProvisions:\n${citedProvisions.join(", ")}`);
    setCopied(true);
    setTimeout(() => setCopied(false), 2500);
  };

  return (
    <div className="max-w-4xl mx-auto space-y-8 pb-12">
      {/* Top Header Navigation */}
      <div className="flex items-center justify-between border-b border-slate-200 pb-4">
        <Link href="/dashboard" className="inline-flex items-center text-sm font-semibold text-slate-500 hover:text-slate-900 transition-colors">
          <ArrowLeft className="mr-2 size-4" /> Back to Dashboard
        </Link>
        <Link href="/queries" className="text-xs font-semibold text-blue-600 hover:underline">
          View Past Queries →
        </Link>
      </div>

      <div className="space-y-2">
        <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-blue-50 border border-blue-200 text-blue-700 text-xs font-bold uppercase tracking-wider">
          <Sparkles className="size-3.5 text-blue-600" /> Interactive Legal AI
        </div>
        <h1 className="text-3xl font-serif font-bold text-slate-900">
          Ask a Legal Question
        </h1>
        <p className="text-slate-600 text-base">
          Describe your concern to search the legal sources currently available to LexLoom. Review the cited provisions and source passages with the answer.
        </p>
      </div>

      {/* Main Form */}
      <Card className="shadow-sm border-[#DEE3EA] bg-white">
        <CardContent className="p-6 space-y-6">
          {/* Domain Category Selector */}
          <div className="space-y-3">
            <Label className="font-bold text-slate-800 text-sm">Select Legal Topic</Label>
            <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
              {DOMAINS.map((d) => (
                <button
                  key={d.id}
                  type="button"
                  onClick={() => setSelectedDomain(d.id)}
                  className={`p-3 rounded-xl border text-left flex items-center gap-3 transition-all ${
                    selectedDomain === d.id
                      ? "bg-[#10233B] text-[#D7AE56] border-[#10233B] font-semibold shadow-sm"
                      : "bg-slate-50/50 text-slate-700 border-slate-200 hover:bg-slate-100"
                  }`}
                >
                  <span className="text-lg">{d.icon}</span>
                  <span className="text-xs leading-snug">{d.label}</span>
                </button>
              ))}
            </div>
          </div>

          {/* State / UT Selection */}
          <div className="space-y-2">
            <Label htmlFor="state_select" className="font-bold text-slate-800 text-sm">
              Your State or Union Territory
            </Label>
            <select
              id="state_select"
              value={selectedState}
              onChange={(e) => setSelectedState(e.target.value)}
              className="flex h-10 w-full rounded-xl border border-[#DEE3EA] bg-white px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-[#D7AE56]"
            >
              <optgroup label="States (28)">
                {INDIAN_STATES.map((st) => (
                  <option key={st.value} value={st.value}>
                    {st.label}
                  </option>
                ))}
              </optgroup>
              <optgroup label="Union Territories (8)">
                {UNION_TERRITORIES.map((ut) => (
                  <option key={ut.value} value={ut.value}>
                    {ut.label}
                  </option>
                ))}
              </optgroup>
            </select>
          </div>

          {/* Question Text Area */}
          <form onSubmit={handleAskAI} className="space-y-4">
            <div className="space-y-2">
              <div className="flex justify-between items-center">
                <Label htmlFor="question_input" className="font-bold text-slate-800 text-sm">
                  What is your legal question or concern?
                </Label>
                <span className="text-xs text-slate-400">English, Hindi or Hinglish</span>
              </div>
              <Textarea
                id="question_input"
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                placeholder="Example: Traffic police stopped me in Pune and took my bike keys. Is this legal under traffic rules?"
                className="min-h-[140px] text-base p-4 rounded-xl border-[#DEE3EA]"
                required
              />
            </div>

            <div className="flex items-center justify-between">
              <span className="max-w-xs text-xs text-muted-foreground">For document analysis, upload evidence inside a case workspace.</span>

              <Button
                type="submit"
                disabled={!question.trim() || isGenerating}
                className="bg-[#10233B] hover:bg-[#1B3655] text-white font-bold px-6 rounded-xl shadow-md"
              >
                {isGenerating ? (
                  <>
                    <Loader2 className="mr-2 size-4 animate-spin text-[#D7AE56]" />
                    Analyzing Legal Sections...
                  </>
                ) : (
                  <>
                    Get AI Legal Guidance <Send className="ml-2 size-4 text-[#D7AE56]" />
                  </>
                )}
              </Button>
            </div>
          </form>

          {/* Quick Example Chips */}
          <div className="pt-2 border-t border-slate-100">
            <span className="text-xs font-semibold text-slate-400 block mb-2">Try asking:</span>
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                onClick={() => handleQuickQuestion("Is DigiLocker DL valid for traffic police check in India?", "traffic")}
                className="text-xs bg-slate-100 hover:bg-slate-200 text-slate-700 px-3 py-1 rounded-full transition-colors"
              >
                &ldquo;Is DigiLocker DL valid for a traffic police check?&rdquo;
              </button>
              <button
                type="button"
                onClick={() => handleQuickQuestion("E-commerce site refusing refund for damaged delivery.", "consumer")}
                className="text-xs bg-slate-100 hover:bg-slate-200 text-slate-700 px-3 py-1 rounded-full transition-colors"
              >
                &ldquo;Refusing refund for a damaged delivery&rdquo;
              </button>
              <button
                type="button"
                onClick={() => handleQuickQuestion("Money debited without OTP. Bank refusing liability.", "cyber")}
                className="text-xs bg-slate-100 hover:bg-slate-200 text-slate-700 px-3 py-1 rounded-full transition-colors"
              >
                &ldquo;Unauthorized bank debit without OTP&rdquo;
              </button>
            </div>
          </div>
        </CardContent>
      </Card>

      {searchError && <p role="alert" className="rounded-md border border-destructive/30 bg-destructive/5 p-4 text-sm text-destructive">{searchError}</p>}

      {/* AI Generated Legal Guidance Output */}
      {aiResponse && (
        <Card className="shadow-lg border-[#D7AE56]/40 bg-gradient-to-b from-[#FFFFFF] to-white overflow-hidden">
          <div className="bg-[#10233B] px-6 py-4 flex items-center justify-between text-white">
            <div className="flex items-center gap-2">
              <Scale className="size-5 text-[#D7AE56]" />
              <h3 className="font-serif font-bold text-base text-[#D7AE56]">LexLoom AI Legal Analysis</h3>
            </div>
            <Button
              variant="ghost"
              size="sm"
              onClick={handleCopy}
              className="text-xs text-slate-300 hover:text-white hover:bg-white/10"
            >
              {copied ? <Check className="mr-1 size-3.5 text-emerald-400" /> : <Copy className="mr-1 size-3.5" />}
              {copied ? "Copied" : "Copy Guidance"}
            </Button>
          </div>

          <CardContent className="p-6 md:p-8 space-y-6">
            <div className={`flex items-center gap-2 rounded-lg border px-3 py-2 text-sm font-semibold ${
              groundingStatus === "grounded"
                ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                : "border-amber-200 bg-amber-50 text-amber-900"
            }`}>
              {groundingStatus === "grounded" ? <CheckCircle2 className="size-4" /> : <AlertCircle className="size-4" />}
              {groundingStatus === "grounded" ? "Grounded in retrieved legal sources" : "Grounding requires caution"}
            </div>

            {groundingWarnings.length > 0 && (
              <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
                {groundingWarnings.join("; ")}
              </div>
            )}

            <div>
              <h4 className="text-xs font-bold uppercase tracking-wider text-slate-400 mb-2">Legal Guidance & Interpretation</h4>
              <p className="text-slate-800 text-base leading-relaxed whitespace-pre-wrap font-sans">
                {aiResponse}
              </p>
            </div>

            {citedProvisions.length > 0 && (
              <div>
                <h4 className="text-xs font-bold uppercase tracking-wider text-slate-400 mb-2 flex items-center gap-1.5">
                  <BookOpen className="size-4 text-[#D7AE56]" /> Relevant Indian Acts & Sections
                </h4>
                <div className="flex flex-wrap gap-2">
                  {citedProvisions.map((prov, i) => (
                    <Badge key={i} className="bg-[#10233B] text-[#D7AE56] font-mono px-3 py-1 text-xs">
                      {prov}
                    </Badge>
                  ))}
                </div>
              </div>
            )}

            {sources.length > 0 && (
              <div>
                <h4 className="text-xs font-bold uppercase tracking-wider text-slate-400 mb-2 flex items-center gap-1.5">
                  <FileText className="size-4 text-[#D7AE56]" /> Retrieved Source Context
                </h4>
                <div className="space-y-2">
                  {sources.slice(0, 5).map((source: api.LegalSearchResponse["sources"][number]) => (
                    <div key={source.chunk_id} className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs text-slate-700">
                      <div className="font-semibold text-slate-900">
                        {source.act_name || source.title} {source.section_number ? `Section ${source.section_number}` : ""}
                      </div>
                      <div className="mt-1 leading-relaxed">{source.snippet}</div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {legalDisclaimer && (
              <div>
                <h4 className="text-xs font-bold uppercase tracking-wider text-slate-400 mb-2 flex items-center gap-1.5">
                  <ShieldCheck className="size-4 text-amber-600" /> Important limitation
                </h4>
                <div className="rounded-md border border-amber-200 bg-amber-50 p-4 text-sm leading-relaxed text-amber-950">
                  {legalDisclaimer}
                </div>
              </div>
            )}

            <div className="pt-4 border-t border-[#DEE3EA] flex flex-col sm:flex-row items-center justify-between gap-4">
              <span className="text-xs text-slate-400">
                LexLoom provides informational guidance. Consult a registered advocate for formal litigation.
              </span>
              <div className="flex items-center gap-3">
                <div className="flex flex-col items-end gap-2">
                  {researchSucceeded && <>
                  <Button onClick={handleSaveAsCase} disabled={saveState === "saving"} className="text-xs">
                    {saveState === "saving" ? <><Loader2 className="mr-2 size-4 animate-spin motion-reduce:animate-none" />Saving as case…</> : "Save question as a case"}
                  </Button>
                  {saveError && <p role="alert" className="max-w-xs text-right text-xs text-destructive">{saveError}</p>}
                  </>}
                </div>
              </div>
            </div>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
