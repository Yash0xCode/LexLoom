"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { FileText, Files, Loader2, FolderOpen, ArrowRight } from "lucide-react";
import { format } from "date-fns";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { FadeIn } from "@/components/fade-in";
import { useCaseStore } from "@/store/case-store";
import * as api from "@/lib/api";

type VaultItem = {
  id: string;
  caseId: string;
  caseTitle: string;
  name: string;
  type: "Generated document" | "Evidence";
  date: string;
  status: string;
};

export default function DocumentsPage() {
  const { cases, fetchCases } = useCaseStore();
  const [items, setItems] = useState<VaultItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => { void fetchCases(); }, [fetchCases]);

  useEffect(() => {
    let cancelled = false;
    async function loadVault() {
      setLoading(true);
      setError(null);
      const output: VaultItem[] = [];
      const failures: string[] = [];
      await Promise.all(cases.map(async (caseItem) => {
        const [documents, evidence] = await Promise.all([
          api.listDocuments(caseItem.id).catch((cause) => { failures.push(cause instanceof Error ? cause.message : "Could not load generated documents."); return []; }),
          api.listEvidence(caseItem.id).catch((cause) => { failures.push(cause instanceof Error ? cause.message : "Could not load evidence."); return []; }),
        ]);
        for (const document of documents) output.push({
          id: document.id,
          caseId: caseItem.id,
          caseTitle: caseItem.title || caseItem.domain || "Legal matter",
          name: document.title || document.doc_type || "Generated document",
          type: "Generated document",
          date: document.created_at || caseItem.created_at,
          status: "Saved",
        });
        for (const file of evidence) output.push({
          id: file.id || file.evidence_id || `${caseItem.id}-${file.file_name}`,
          caseId: caseItem.id,
          caseTitle: caseItem.title || caseItem.domain || "Legal matter",
          name: file.file_name,
          type: "Evidence",
          date: file.created_at || caseItem.created_at,
          status: file.processing_status || "UPLOADED",
        });
      }));
      output.sort((a, b) => Date.parse(b.date) - Date.parse(a.date));
      if (!cancelled) {
        setItems(output);
        setError(failures[0] || null);
        setLoading(false);
      }
    }
    void loadVault();
    return () => { cancelled = true; };
  }, [cases]);

  return (
    <FadeIn className="space-y-7 pb-10">
      <div className="flex flex-col gap-4 border-b border-border pb-5 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="mb-2 text-xs font-semibold uppercase tracking-[0.16em] text-primary">Case files</p>
          <h1 className="text-3xl font-semibold tracking-tight text-foreground">Documents & evidence</h1>
          <p className="mt-2 max-w-2xl text-sm text-muted-foreground">Generated drafts and uploaded evidence from your case workspaces.</p>
        </div>
        <Link href="/cases"><Button variant="outline"><FolderOpen className="mr-2 size-4" /> Open cases</Button></Link>
      </div>

      {error && <div role="alert" className="rounded-md border border-destructive/30 bg-destructive/5 p-4 text-sm text-destructive">Some files could not be loaded: {error}</div>}
      {loading ? (
        <div className="flex items-center gap-3 py-12 text-sm text-muted-foreground"><Loader2 className="size-4 animate-spin motion-reduce:animate-none" /> Loading your case files…</div>
      ) : items.length ? (
        <div className="divide-y divide-border border-y border-border">
          {items.map((item) => (
            <article key={`${item.caseId}-${item.id}`} className="flex flex-col gap-3 py-4 transition-colors hover:bg-muted/30 sm:flex-row sm:items-center sm:justify-between sm:px-3">
              <div className="flex min-w-0 items-start gap-3">
                <span className="mt-0.5 rounded-md bg-primary/8 p-2 text-primary"><FileText className="size-4" /></span>
                <div className="min-w-0">
                  <h2 className="truncate text-sm font-semibold text-foreground">{item.name}</h2>
                  <p className="mt-1 text-xs text-muted-foreground">{item.type} · {item.caseTitle} · {format(new Date(item.date), "MMM d, yyyy")}</p>
                </div>
              </div>
              <div className="flex items-center gap-3 pl-11 sm:pl-0">
                <Badge variant={item.status.toUpperCase() === "FAILED" ? "destructive" : "secondary"}>{item.status.replaceAll("_", " ")}</Badge>
                <Link href={`/cases/${item.caseId}`}><Button size="sm" variant="outline">Open case <ArrowRight className="ml-1.5 size-3.5" /></Button></Link>
              </div>
            </article>
          ))}
        </div>
      ) : (
        <div className="border-y border-border py-14 text-center">
          <Files className="mx-auto size-9 text-muted-foreground/50" />
          <h2 className="mt-4 font-semibold text-foreground">No case files yet</h2>
          <p className="mx-auto mt-2 max-w-md text-sm text-muted-foreground">Upload evidence or generate a draft from a case workspace. Those files will appear here.</p>
          <Link href="/cases/new" className="mt-5 inline-flex"><Button>Start a case</Button></Link>
        </div>
      )}
    </FadeIn>
  );
}
