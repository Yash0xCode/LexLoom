"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { ArrowRight, Loader2, MessageSquare, Search, Scale } from "lucide-react";
import { format } from "date-fns";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { FadeIn } from "@/components/fade-in";
import * as api from "@/lib/api";
import type { ChatMessage } from "@/lib/types";

type SavedTurn = {
  caseId: string;
  caseTitle: string;
  question: ChatMessage;
  answer?: ChatMessage;
};

export default function QueriesPage() {
  const [turns, setTurns] = useState<SavedTurn[]>([]);
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    async function loadHistory() {
      setLoading(true);
      setError(null);
      try {
        const cases = await api.fetchCases();
        const recentCases = [...cases].sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at)).slice(0, 30);
        const histories = await Promise.all(recentCases.map(async (item) => ({
          item,
          messages: await api.getMessages(item.id).catch(() => []),
        })));
        const saved: SavedTurn[] = [];
        for (const { item, messages } of histories) {
          for (let index = 0; index < messages.length; index += 1) {
            const message = messages[index];
            if (message.role !== "user") continue;
            const next = messages.slice(index + 1).find((candidate) => candidate.role === "assistant");
            saved.push({
              caseId: item.id,
              caseTitle: item.title || item.domain || "Legal matter",
              question: { ...message, role: "user" },
              answer: next ? { ...next, role: "assistant" } : undefined,
            });
          }
          // Case creation records the original issue separately from chat messages.
          if (item.issue && !messages.some((message) => message.role === "user" && message.content === item.issue)) {
            saved.push({
              caseId: item.id,
              caseTitle: item.title || item.domain || "Legal matter",
              question: { id: item.id, role: "user", content: item.issue, timestamp: item.created_at },
            });
          }
        }
        saved.sort((a, b) => Date.parse(b.question.timestamp) - Date.parse(a.question.timestamp));
        if (!cancelled) setTurns(saved);
      } catch (cause) {
        if (!cancelled) setError(cause instanceof Error ? cause.message : "Could not load saved conversations.");
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    loadHistory();
    return () => { cancelled = true; };
  }, []);

  const filtered = useMemo(() => {
    const term = search.trim().toLowerCase();
    if (!term) return turns;
    return turns.filter((turn) => `${turn.question.content} ${turn.answer?.content || ""} ${turn.caseTitle}`.toLowerCase().includes(term));
  }, [search, turns]);

  return (
    <FadeIn className="space-y-7 pb-10">
      <div className="flex flex-col gap-4 border-b border-border pb-5 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="mb-2 text-xs font-semibold uppercase tracking-[0.16em] text-primary">Research archive</p>
          <h1 className="text-3xl font-semibold tracking-tight text-foreground">Saved case conversations</h1>
          <p className="mt-2 max-w-2xl text-sm text-muted-foreground">Questions and answers saved in your case workspaces appear here.</p>
        </div>
        <Link href="/queries/new"><Button><Scale className="mr-2 size-4" /> Start legal research</Button></Link>
      </div>

      <div className="relative max-w-xl">
        <Search className="absolute left-3 top-3 size-4 text-muted-foreground" />
        <Input aria-label="Search saved conversations" placeholder="Search questions, answers, or cases" className="pl-9" value={search} onChange={(event) => setSearch(event.target.value)} />
      </div>

      {error && <div role="alert" className="rounded-md border border-destructive/30 bg-destructive/5 p-4 text-sm text-destructive">{error}</div>}
      {loading ? (
        <div className="flex items-center gap-3 py-12 text-sm text-muted-foreground"><Loader2 className="size-4 animate-spin motion-reduce:animate-none" /> Loading saved conversations…</div>
      ) : filtered.length ? (
        <div className="divide-y divide-border border-y border-border">
          {filtered.map((turn) => (
            <article key={`${turn.caseId}-${turn.question.id}`} className="py-5 transition-colors hover:bg-muted/30 sm:px-4">
              <div className="flex flex-wrap items-center gap-2">
                <Badge variant="secondary">{turn.caseTitle}</Badge>
                <time className="text-xs text-muted-foreground" dateTime={turn.question.timestamp}>{format(new Date(turn.question.timestamp), "MMM d, yyyy")}</time>
              </div>
              <h2 className="mt-3 font-semibold leading-relaxed text-foreground">{turn.question.content}</h2>
              {turn.answer ? <p className="mt-2 line-clamp-3 whitespace-pre-wrap text-sm leading-6 text-muted-foreground">{turn.answer.content}</p> : <p className="mt-2 text-sm text-muted-foreground">No saved answer is available for this question.</p>}
              {turn.answer?.citations?.length ? <p className="mt-3 flex items-center gap-1.5 text-xs text-muted-foreground"><Scale className="size-3.5 text-primary" />{turn.answer.citations.length} citation{turn.answer.citations.length === 1 ? "" : "s"} saved with this response</p> : null}
              <Link className="mt-3 inline-flex items-center gap-1 text-sm font-medium text-primary hover:underline" href={`/cases/${turn.caseId}/chat`}>Open case conversation <ArrowRight className="size-3.5" /></Link>
            </article>
          ))}
        </div>
      ) : (
        <div className="border-y border-border py-14 text-center">
          <MessageSquare className="mx-auto size-9 text-muted-foreground/50" />
          <h2 className="mt-4 font-semibold text-foreground">{search ? "No conversations match your search" : "No saved conversations yet"}</h2>
          <p className="mx-auto mt-2 max-w-md text-sm text-muted-foreground">Start a case to save its initial question, then continue in the case chat to keep a record of the legal guidance and citations.</p>
          <div className="mt-5 flex justify-center gap-3"><Link href="/cases/new"><Button>Create a case</Button></Link><Link href="/queries/new"><Button variant="outline">Research a question</Button></Link></div>
        </div>
      )}
    </FadeIn>
  );
}
