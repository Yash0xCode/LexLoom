"use client";

import { useState, useEffect } from "react";
import Link from "next/link";
import { 
  ClipboardList, CheckCircle2, Circle, ArrowRight, ExternalLink, 
  Clock, AlertCircle, Shield, ChevronRight, Plus, Loader2 
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent } from "@/components/ui/card";
import { FadeIn } from "@/components/fade-in";
import { useCaseStore } from "@/store/case-store";
import * as api from "@/lib/api";
import { format } from "date-fns";

interface ActionPlanItem {
  caseId: string;
  category: string;
  summary: string;
  createdDate: string;
  progress: number;
  steps: {
    id: number;
    stepIndex: number;
    title: string;
    description: string;
    completed: boolean;
    link?: string;
  }[];
}

export default function ActionPlansPage() {
  const { cases, isLoading: casesLoading, fetchCases } = useCaseStore();
  const [plans, setPlans] = useState<ActionPlanItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [planError, setPlanError] = useState<string | null>(null);

  useEffect(() => {
    fetchCases();
  }, [fetchCases]);

  useEffect(() => {
    async function loadAllPlans() {
      if (cases.length === 0) {
        setPlans([]);
        setLoading(casesLoading);
        return;
      }

      setLoading(true);
      setPlanError(null);
      const loadedPlans: ActionPlanItem[] = [];
      const errors: string[] = [];

      for (const c of cases) {
        try {
          const planData = await api.getActionPlan(c.id);
          const steps = (planData?.steps || []).map((s, idx) => ({
            id: s.step || idx + 1,
            stepIndex: idx,
            title: s.title,
            description: s.description,
            completed: (s.status || "").toUpperCase() === "COMPLETED" || s.status === "done",
          }));

          const completedCount = steps.filter((s) => s.completed).length;
          const progress = steps.length > 0 ? Math.round((completedCount / steps.length) * 100) : 0;

          loadedPlans.push({
            caseId: c.id,
            category: c.title || c.domain || "Legal Case",
            summary: c.summary || c.description || c.issue || "Legal matter action roadmap",
            createdDate: format(new Date(c.created_at), "MMM d, yyyy"),
            progress,
            steps,
          });
        } catch (error) {
          errors.push(`${c.title || c.domain || "Case"}: ${error instanceof Error ? error.message : "Could not load action plan."}`);
        }
      }

      setPlans(loadedPlans);
      if (errors.length) setPlanError(errors.join(" "));
      setLoading(false);
    }

    loadAllPlans();
  }, [cases, casesLoading]);

  const toggleStep = async (caseId: string, stepIndex: number) => {
    const current = plans.find((plan) => plan.caseId === caseId)?.steps.find((step) => step.stepIndex === stepIndex);
    if (!current) return;
    const nextCompleted = !current.completed;
    setPlans((prev) =>
      prev.map((plan) => {
        if (plan.caseId !== caseId) return plan;
        const updatedSteps = plan.steps.map((s) => (s.stepIndex === stepIndex ? { ...s, completed: nextCompleted } : s));
        const completedCount = updatedSteps.filter((s) => s.completed).length;
        const newProgress = Math.round((completedCount / updatedSteps.length) * 100);
        return { ...plan, steps: updatedSteps, progress: newProgress };
      })
    );
    try {
      await api.updateActionPlanStep(caseId, stepIndex, nextCompleted ? "COMPLETED" : "PENDING");
    } catch (error) {
      setPlans((prev) => prev.map((plan) => plan.caseId !== caseId ? plan : {
        ...plan,
        steps: plan.steps.map((step) => step.stepIndex === stepIndex ? { ...step, completed: current.completed } : step),
        progress: Math.round((plan.steps.filter((step) => step.stepIndex === stepIndex ? current.completed : step.completed).length / (plan.steps.length || 1)) * 100),
      }));
      setPlanError(error instanceof Error ? error.message : "Could not save the action step.");
    }
  };

  return (
    <FadeIn className="space-y-8 pb-12">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-slate-200 pb-6">
        <div>
          <h1 className="text-3xl font-serif font-bold text-slate-900 flex items-center gap-3">
            <ClipboardList className="size-8 text-[#D7AE56]" />
            Action Plans & Roadmaps
          </h1>
          <p className="text-slate-600 mt-1 text-base">
            Track interactive step-by-step resolution roadmaps generated for your legal matters.
          </p>
        </div>

        <Link href="/cases/new">
          <Button className="bg-[#10233B] hover:bg-[#1B3655] text-white shadow-md rounded-xl font-bold px-5">
            <Plus className="mr-2 size-4 text-[#D7AE56]" /> Start a Case
          </Button>
        </Link>
      </div>

      {loading || casesLoading ? (
        <div className="flex flex-col items-center justify-center py-20">
          <Loader2 className="size-8 animate-spin text-[#D7AE56] mb-3" />
          <p className="text-sm text-slate-500 font-medium">Loading your legal roadmaps...</p>
        </div>
      ) : plans.length > 0 ? (
        <div className="space-y-6">
          {planError && <p role="alert" className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">Some action plans could not be loaded or saved: {planError}</p>}
          {plans.map((plan) => (
            <Card key={plan.caseId} className="shadow-sm border-[#DEE3EA] bg-white overflow-hidden">
              <CardContent className="p-6 md:p-8 space-y-6">
                <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 border-b border-slate-100 pb-4">
                  <div>
                    <div className="flex items-center gap-2 mb-1">
                      <Badge className="bg-[#10233B] text-[#D7AE56] text-xs font-bold">
                        {plan.category}
                      </Badge>
                      <span className="text-xs text-slate-400">• ID: {plan.caseId.split("-")[0].toUpperCase()}</span>
                      <span className="text-xs text-slate-400">• Created: {plan.createdDate}</span>
                    </div>
                    <h2 className="text-xl font-bold text-slate-900 line-clamp-2">{plan.summary}</h2>
                  </div>

                  <div className="flex items-center gap-3 shrink-0">
                    <div className="text-right">
                      <p className="text-xs font-bold text-slate-500">Completion Status</p>
                      <p className="text-lg font-bold text-[#D7AE56]">{plan.progress}% Done</p>
                    </div>
                    <Link href={`/cases/${plan.caseId}`}>
                      <Button variant="outline" size="sm" className="border-[#DEE3EA] text-xs font-bold">
                        Open Workspace <ChevronRight className="ml-1 size-3.5" />
                      </Button>
                    </Link>
                  </div>
                </div>

                {/* Progress Bar */}
                <div className="h-2 w-full bg-slate-100 rounded-full overflow-hidden">
                  <div
                    className="h-full bg-gradient-to-r from-[#10233B] to-[#D7AE56] transition-all duration-500"
                    style={{ width: `${plan.progress}%` }}
                  />
                </div>

                {/* Steps List */}
                <div className="space-y-3 pt-2">
                  <h3 className="text-xs font-bold uppercase tracking-wider text-slate-400">Step-by-Step Action Items</h3>
                  {plan.steps.map((step) => (
                    <div
                      key={step.id}
                      role="button"
                      tabIndex={0}
                      aria-pressed={step.completed}
                      onClick={() => toggleStep(plan.caseId, step.stepIndex)}
                      onKeyDown={(event) => {
                        if (event.key === "Enter" || event.key === " ") {
                          event.preventDefault();
                          toggleStep(plan.caseId, step.stepIndex);
                        }
                      }}
                      className={`p-4 rounded-xl border transition-all flex items-start gap-4 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                        step.completed
                          ? "bg-slate-50/70 border-slate-200 opacity-90"
                          : "bg-white border-[#DEE3EA] shadow-sm hover:border-[#D7AE56]/40"
                      }`}
                    >
                      <span aria-hidden="true" className="mt-0.5 shrink-0">
                        {step.completed ? (
                          <CheckCircle2 className="size-5 text-emerald-600" />
                        ) : (
                          <Circle className="size-5 text-slate-300" />
                        )}
                      </span>

                      <div className="flex-1 min-w-0">
                        <div className="flex items-center justify-between gap-2">
                          <h4 className={`text-sm font-bold ${step.completed ? "line-through text-slate-500" : "text-slate-900"}`}>
                            Step {step.id}: {step.title}
                          </h4>
                          {step.link && (
                            <a
                              href={step.link}
                              target="_blank"
                              rel="noreferrer"
                              onClick={(e) => e.stopPropagation()}
                              className="text-xs text-blue-600 font-bold hover:underline flex items-center shrink-0"
                            >
                              Portal <ExternalLink className="ml-1 size-3" />
                            </a>
                          )}
                        </div>
                        <p className="text-xs text-slate-600 mt-1 leading-relaxed">{step.description}</p>
                      </div>
                    </div>
                  ))}
                  {plan.steps.length === 0 && <p className="text-sm text-slate-500">This case has no saved plan steps.</p>}
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      ) : (
        <div className="text-center py-20 px-4 border-2 border-dashed border-[#DEE3EA] rounded-2xl bg-white space-y-4">
          {planError && <p role="alert" className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">{planError}</p>}
          <ClipboardList className="mx-auto size-12 text-slate-300" />
          <h3 className="text-lg font-bold text-slate-800">No action plans created yet</h3>
          <p className="text-slate-500 max-w-sm mx-auto text-sm">
            Start a case to receive a personalized, step-by-step legal roadmap generated by LexLoom AI.
          </p>
          <Link href="/cases/new">
            <Button className="bg-[#10233B] text-white font-bold">Start New Case Plan</Button>
          </Link>
        </div>
      )}
    </FadeIn>
  );
}
