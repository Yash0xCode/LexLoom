"use client";

import { useState, use, useEffect, useCallback } from "react";
import Link from "next/link";
import { motion, AnimatePresence } from "framer-motion";
import { FileText, ChevronRight, ClipboardList, Info, Loader2, AlertCircle } from "lucide-react";

import { useChat } from "@/hooks/use-chat";
import { useCaseStore } from "@/store/case-store";
import { MessageBubble } from "@/components/chat/message-bubble";
import { ChatInput } from "@/components/chat/chat-input";
import { TypingIndicator } from "@/components/chat/typing-indicator";
import { FileUpload } from "@/components/evidence/file-upload";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import * as api from "@/lib/api";
import type { EvidenceResponse } from "@/lib/types";

export default function ChatNavigatorPage({
  params,
}: {
  params: Promise<{ caseId: string }>;
}) {
  const { caseId } = use(params);
  const { messages, isTyping, error, send, scrollRef } = useChat(caseId);
  const { activeCase, loadCase } = useCaseStore();
  
  const [uploadDialogOpen, setUploadDialogOpen] = useState(false);
  const [evidence, setEvidence] = useState<EvidenceResponse[]>([]);
  const [evidenceLoading, setEvidenceLoading] = useState(true);
  const [evidenceError, setEvidenceError] = useState<string | null>(null);

  const refreshEvidence = useCallback(async () => {
    setEvidenceError(null);
    try {
      setEvidence(await api.listEvidence(caseId));
    } catch (error) {
      setEvidenceError(error instanceof Error ? error.message : "Could not load case evidence.");
    } finally {
      setEvidenceLoading(false);
    }
  }, [caseId]);

  useEffect(() => {
    loadCase(caseId);
    let cancelled = false;
    api.listEvidence(caseId).then((items) => {
      if (!cancelled) setEvidence(items);
    }).catch((error) => {
      if (!cancelled) setEvidenceError(error instanceof Error ? error.message : "Could not load case evidence.");
    }).finally(() => {
      if (!cancelled) setEvidenceLoading(false);
    });
    return () => { cancelled = true; };
  }, [caseId, loadCase]);

  return (
    <div className="relative flex h-[calc(100dvh-11rem)] min-h-[32rem] w-full">
      {/* Main Chat Area */}
      <div className="flex min-w-0 flex-1 flex-col">
        {/* Messages List */}
        <div
          ref={scrollRef}
          className="min-h-0 flex-1 overflow-y-auto p-4 pb-5 md:p-6"
        >
          <div className="mx-auto flex max-w-3xl flex-col gap-6">
            <AnimatePresence initial={false}>
              {messages.length === 0 && !isTyping && (
                <motion.div
                  initial={{ opacity: 0 }}
                  animate={{ opacity: 1 }}
                  className="flex flex-col items-center justify-center py-20 text-center opacity-50"
                >
                  <p className="text-muted-foreground">
                    Describe your situation or answer the questions to build your case.
                  </p>
                </motion.div>
              )}

              {messages.map((msg) => (
                <MessageBubble key={msg.id} message={msg} />
              ))}

              {isTyping && (
                <motion.div
                  initial={{ opacity: 0, y: 10 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0, scale: 0.9 }}
                >
                  <TypingIndicator />
                </motion.div>
              )}
            </AnimatePresence>
            
            {error && (
              <div className="rounded-lg bg-destructive/10 p-3 text-sm text-destructive text-center">
                {error}
              </div>
            )}
          </div>
        </div>

        {/* Input Area */}
        <div className="sticky bottom-0 z-10 shrink-0 border-t border-border bg-background/95 p-3 backdrop-blur-sm sm:p-4">
          <div className="mx-auto max-w-3xl">
            <ChatInput
              onSend={send}
              isTyping={isTyping}
              onAttachClick={() => setUploadDialogOpen(true)}
            />
          </div>
        </div>
      </div>

      {/* Context Sidebar (Right) */}
      <div className="hidden w-80 shrink-0 flex-col overflow-y-auto border-l border-border bg-muted/30 pb-6 md:flex xl:w-96">
        <div className="p-6">
          <h3 className="mb-4 text-sm font-semibold uppercase tracking-wider text-muted-foreground">
            Case Context
          </h3>

          <div className="space-y-6">
            {/* Metadata */}
            <div className="rounded-xl border border-border/50 bg-card p-4">
              <div className="flex items-center gap-2 mb-2">
                <Info className="size-4 text-primary" />
                <h4 className="font-medium text-sm">Status & Domain</h4>
              </div>
              <div className="space-y-2 mt-3">
                <div className="flex justify-between text-sm">
                  <span className="text-muted-foreground">Domain</span>
                    <span className="font-medium">{activeCase?.domain || "Not classified"}</span>
                </div>
                <div className="flex justify-between text-sm">
                  <span className="text-muted-foreground">Status</span>
                  <span className="font-medium capitalize text-primary">
                    {activeCase?.status ? activeCase.status.replaceAll("_", " ") : "Loading case"}
                  </span>
                </div>
                <div className="flex justify-between text-sm">
                  <span className="text-muted-foreground">Created</span>
                  <span className="font-medium">
                    {activeCase ? new Date(activeCase.created_at).toLocaleDateString() : "Loading"}
                  </span>
                </div>
              </div>
            </div>

            {/* Next Steps */}
            <div>
              <h4 className="mb-3 text-sm font-medium">Quick Actions</h4>
              <div className="flex flex-col gap-2">
                <Link href={`/cases/${caseId}/plan`}>
                  <Button variant="outline" className="w-full justify-between glass-hover">
                    <span className="flex items-center gap-2">
                      <ClipboardList className="size-4 text-accent" />
                      View Action Plan
                    </span>
                    <ChevronRight className="size-4 text-muted-foreground" />
                  </Button>
                </Link>
                <Link href={`/cases/${caseId}/documents`}>
                  <Button variant="outline" className="w-full justify-between glass-hover">
                    <span className="flex items-center gap-2">
                      <FileText className="size-4 text-primary" />
                      Generate Documents
                    </span>
                    <ChevronRight className="size-4 text-muted-foreground" />
                  </Button>
                </Link>
              </div>
            </div>
            
            {/* Evidence Summary */}
            <div className="rounded-xl border border-border/50 bg-card p-4">
              <div className="flex items-center justify-between mb-3">
                <h4 className="font-medium text-sm">Evidence Uploaded</h4>
                <Button variant="ghost" size="xs" className="h-6 text-xs text-primary" onClick={() => setUploadDialogOpen(true)}>
                  Upload New
                </Button>
              </div>
              
              {evidenceError && <p role="alert" className="mb-2 flex gap-2 text-xs text-destructive"><AlertCircle className="size-4 shrink-0" />{evidenceError}</p>}
              {evidenceLoading ? <div className="flex items-center gap-2 py-4 text-xs text-muted-foreground"><Loader2 className="size-3.5 animate-spin motion-reduce:animate-none" />Loading evidence…</div> : evidence.length ? (
                <ul className="space-y-2">
                  {evidence.map((item) => <li key={item.id || item.evidence_id || item.file_name} className="flex items-start justify-between gap-2 rounded-md border border-border bg-card p-2.5"><span className="min-w-0 truncate text-xs font-medium" title={item.file_name}>{item.file_name}</span><span className="shrink-0 text-[10px] text-muted-foreground">{(item.processing_status || "UPLOADED").replaceAll("_", " ")}</span></li>)}
                </ul>
              ) : <p className="rounded-md border border-dashed border-border p-3 text-xs text-muted-foreground">No evidence uploaded to this case yet.</p>}
            </div>

          </div>
        </div>
      </div>

      {/* Upload Dialog */}
      <Dialog open={uploadDialogOpen} onOpenChange={setUploadDialogOpen}>
        <DialogContent className="sm:max-w-lg glass-card border-border/50">
          <DialogHeader>
            <DialogTitle>Upload Evidence</DialogTitle>
          </DialogHeader>
          <div className="py-4">
            <FileUpload 
              caseId={caseId} 
              onUploadSuccess={() => { void refreshEvidence(); setUploadDialogOpen(false); }}
            />
          </div>
        </DialogContent>
      </Dialog>
    </div>
  );
}
