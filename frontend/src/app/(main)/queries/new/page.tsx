"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { 
  MessageSquare, ArrowLeft, Send, Sparkles, Loader2, BookOpen, 
  Scale, ShieldCheck, CheckCircle2, FileText, Upload, AlertCircle, Copy, Check 
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { Input } from "@/components/ui/input";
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
  const [attachment, setAttachment] = useState<File | null>(null);

  const [isGenerating, setIsGenerating] = useState(false);
  const [aiResponse, setAiResponse] = useState<string | null>(null);
  const [citedProvisions, setCitedProvisions] = useState<string[]>([]);
  const [recommendedAction, setRecommendedAction] = useState<string | null>(null);
  const [groundingStatus, setGroundingStatus] = useState<string>("needs_repair");
  const [groundingWarnings, setGroundingWarnings] = useState<string[]>([]);
  const [sources, setSources] = useState<api.LegalSearchResponse["sources"]>([]);
  const [copied, setCopied] = useState(false);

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
    setRecommendedAction(null);
    setGroundingWarnings([]);
    setSources([]);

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
      setRecommendedAction(result.disclaimer);
      setGroundingStatus(result.grounding_status);
      setGroundingWarnings(result.grounding_warnings || []);
      setSources(result.sources);
      const stored = JSON.parse(window.localStorage.getItem("lexloom-legal-queries") || "[]") as object[];
      const historyItem = {
        id: crypto.randomUUID(),
        question,
        category: DOMAINS.find((domain) => domain.id === selectedDomain)?.label || selectedDomain,
        state: selectedState,
        date: new Date().toLocaleDateString(),
        status: "Answered" as const,
        summaryResponse: result.answer,
        sectionsCited: result.citations.map((citation) =>
          `${citation.act}${citation.section_number ? ` Section ${citation.section_number}` : ""}`
        ),
        actionStep: result.disclaimer,
      };
      window.localStorage.setItem(
        "lexloom-legal-queries",
        JSON.stringify([historyItem, ...stored].slice(0, 50))
      );
    } catch (error) {
      setGroundingStatus("needs_repair");
      setAiResponse(error instanceof Error ? error.message : "Legal search is temporarily unavailable.");
    } finally {
      setIsGenerating(false);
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
          Describe your legal query in simple language. Nyaya AI analyzes Indian Acts, Constitution articles, and court precedents to provide instant guidance.
        </p>
      </div>

      {/* Main Form */}
      <Card className="shadow-sm border-[#EAE5D9] bg-white">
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
                      ? "bg-[#19201D] text-[#C49B63] border-[#19201D] font-semibold shadow-sm"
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
              className="flex h-10 w-full rounded-xl border border-[#EAE5D9] bg-white px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-[#C49B63]"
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
                className="min-h-[140px] text-base p-4 rounded-xl border-[#EAE5D9]"
                required
              />
            </div>

            {/* Attachment Button */}
            <div className="flex items-center justify-between">
              <div>
                <input
                  type="file"
                  id="query-file"
                  className="hidden"
                  onChange={(e) => {
                    if (e.target.files && e.target.files[0]) {
                      setAttachment(e.target.files[0]);
                    }
                  }}
                />
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => document.getElementById("query-file")?.click()}
                  className="text-xs border-[#EAE5D9]"
                >
                  <Upload className="mr-1.5 size-3.5" />
                  {attachment ? attachment.name : "Attach Photo/Notice (Optional)"}
                </Button>
              </div>

              <Button
                type="submit"
                disabled={!question.trim() || isGenerating}
                className="bg-[#19201D] hover:bg-[#28352F] text-white font-bold px-6 rounded-xl shadow-md"
              >
                {isGenerating ? (
                  <>
                    <Loader2 className="mr-2 size-4 animate-spin text-[#C49B63]" />
                    Analyzing Legal Sections...
                  </>
                ) : (
                  <>
                    Get AI Legal Guidance <Send className="ml-2 size-4 text-[#C49B63]" />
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
                "Is DigiLocker DL valid for traffic police check?"
              </button>
              <button
                type="button"
                onClick={() => handleQuickQuestion("E-commerce site refusing refund for damaged delivery.", "consumer")}
                className="text-xs bg-slate-100 hover:bg-slate-200 text-slate-700 px-3 py-1 rounded-full transition-colors"
              >
                "Refusing refund for damaged delivery"
              </button>
              <button
                type="button"
                onClick={() => handleQuickQuestion("Money debited without OTP. Bank refusing liability.", "cyber")}
                className="text-xs bg-slate-100 hover:bg-slate-200 text-slate-700 px-3 py-1 rounded-full transition-colors"
              >
                "Unauthorized bank debit without OTP"
              </button>
            </div>
          </div>
        </CardContent>
      </Card>

      {/* AI Generated Legal Guidance Output */}
      {aiResponse && (
        <Card className="shadow-lg border-[#C49B63]/40 bg-gradient-to-b from-[#FDFBF7] to-white overflow-hidden">
          <div className="bg-[#19201D] px-6 py-4 flex items-center justify-between text-white">
            <div className="flex items-center gap-2">
              <Scale className="size-5 text-[#C49B63]" />
              <h3 className="font-serif font-bold text-base text-[#C49B63]">Nyaya AI Legal Analysis</h3>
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
                  <BookOpen className="size-4 text-[#C49B63]" /> Relevant Indian Acts & Sections
                </h4>
                <div className="flex flex-wrap gap-2">
                  {citedProvisions.map((prov, i) => (
                    <Badge key={i} className="bg-[#19201D] text-[#C49B63] font-mono px-3 py-1 text-xs">
                      {prov}
                    </Badge>
                  ))}
                </div>
              </div>
            )}

            {sources.length > 0 && (
              <div>
                <h4 className="text-xs font-bold uppercase tracking-wider text-slate-400 mb-2 flex items-center gap-1.5">
                  <FileText className="size-4 text-[#C49B63]" /> Retrieved Source Context
                </h4>
                <div className="space-y-2">
                  {sources.slice(0, 5).map((source) => (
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

            {recommendedAction && (
              <div>
                <h4 className="text-xs font-bold uppercase tracking-wider text-slate-400 mb-2 flex items-center gap-1.5">
                  <ShieldCheck className="size-4 text-emerald-600" /> Recommended Action Step
                </h4>
                <div className="p-4 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-950 text-sm font-medium">
                  {recommendedAction}
                </div>
              </div>
            )}

            <div className="pt-4 border-t border-[#EAE5D9] flex flex-col sm:flex-row items-center justify-between gap-4">
              <span className="text-xs text-slate-400">
                Nyaya Saathi provides informational guidance. Consult a registered advocate for formal litigation.
              </span>
              <div className="flex items-center gap-3">
                <Link href="/cases/new">
                  <Button className="bg-[#C49B63] hover:bg-[#b08752] text-[#19201D] font-bold text-xs">
                    Start Case Workspace
                  </Button>
                </Link>
              </div>
            </div>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
