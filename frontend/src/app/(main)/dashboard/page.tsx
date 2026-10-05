"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { 
  BookOpen, MessageSquare, ClipboardList, FolderOpen, ArrowRight, 
  ShieldAlert, CheckCircle2, HelpCircle, Scale, PhoneCall
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { format } from "date-fns";
import * as api from "@/lib/api";
import type { DashboardSummary } from "@/lib/types";

export default function DashboardPage() {
  const [dashboard, setDashboard] = useState<DashboardSummary | null>(null);
  const [dashboardError, setDashboardError] = useState<string | null>(null);

  useEffect(() => {
    api.fetchDashboard().then(setDashboard).catch((err) => setDashboardError(err instanceof Error ? err.message : "Could not load dashboard."));
  }, []);

  const cases = dashboard?.recent_cases ?? [];

  const cards = [
    {
      title: "Know Your Rights",
      description: "Understand your constitutional and statutory rights in simple language",
      icon: BookOpen,
      href: "/resources/rights",
      color: "bg-amber-500/10 text-amber-700 dark:text-amber-400 border-amber-200",
    },
    {
      title: "Ask a Legal Question",
      description: "Search available Indian legal sources and review the retrieved citations",
      icon: MessageSquare,
      href: "/queries/new",
      color: "bg-blue-500/10 text-primary dark:text-blue-400 border-blue-200",
    },
    {
      title: "My Cases",
      description: "Track active legal matters, timeline updates, and action roadmaps",
      icon: FolderOpen,
      href: "/cases",
      color: "bg-emerald-500/10 text-emerald-700 dark:text-emerald-400 border-emerald-200",
    },
    {
      title: "Legal Resources",
      description: "Open the rights guide and LexLoom product help",
      icon: ClipboardList,
      href: "/resources",
      color: "bg-purple-500/10 text-purple-700 dark:text-purple-400 border-purple-200",
    },
  ];

  return (
    <div className="flex flex-col space-y-8 pb-10">
      {/* Welcome Banner */}
      <div className="rounded-2xl bg-gradient-to-r from-[#10233B] via-[#1B3655] to-[#10233B] p-6 md:p-8 text-white shadow-xl border border-[#28415E]/50 flex flex-col md:flex-row items-start md:items-center justify-between gap-6 relative overflow-hidden">
        <div className="space-y-2 z-10 max-w-xl">
          <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-[#D7AE56]/20 border border-[#D7AE56]/30 text-[#D7AE56] text-xs font-semibold uppercase tracking-wider">
            <Scale className="size-3.5" /> Indian legal research workspace
          </div>
          <h1 className="text-2xl md:text-3xl font-serif font-bold text-white tracking-wide">
            Welcome to LexLoom
          </h1>
          <p className="text-sm text-slate-300">
            Organize legal matters, evidence, research conversations, and case documents in one workspace.
          </p>
        </div>
        
        <div className="flex flex-wrap items-center gap-3 z-10 shrink-0">
          <Link href="/queries/new">
            <Button className="bg-[#D7AE56] hover:bg-[#B88F3F] text-[#10233B] font-bold shadow-md">
              <MessageSquare className="mr-2 size-4" /> Ask LexLoom AI
            </Button>
          </Link>
          <Link href="/cases/new">
            <Button variant="outline" className="bg-transparent border-white/20 text-white hover:bg-white/10 hover:text-white">
              <FolderOpen className="mr-2 size-4" /> Start New Case
            </Button>
          </Link>
        </div>
      </div>

      {/* Main 4 Action Cards */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {cards.map((card, idx) => (
          <Link href={card.href} key={idx} className="group">
            <div className="flex flex-col h-full bg-white rounded-2xl p-6 border border-[#DEE3EA] shadow-sm hover:shadow-md hover:border-[#D7AE56]/40 transition-all cursor-pointer relative overflow-hidden">
              <div className="flex items-start justify-between mb-4">
                <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-[#FFFFFF] border border-[#DEE3EA] text-[#10233B] group-hover:bg-[#10233B] group-hover:text-[#D7AE56] transition-colors">
                  <card.icon className="size-6" />
                </div>
                <div className="text-slate-300 group-hover:text-[#D7AE56] transition-colors">
                  <ArrowRight className="size-5 opacity-0 -translate-x-2 group-hover:opacity-100 group-hover:translate-x-0 transition-all duration-300" />
                </div>
              </div>
              <h3 className="text-lg font-bold text-[#1F2937] mb-1 group-hover:text-[#10233B]">{card.title}</h3>
              <p className="text-sm text-slate-500 font-medium leading-relaxed">
                {card.description}
              </p>
            </div>
          </Link>
        ))}
      </div>

      {/* Quick Dashboard Sections */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Active Cases / Recent Queries */}
        <div className="lg:col-span-2 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-lg font-bold text-[#1F2937] flex items-center gap-2">
              {cases.length > 0 ? (
                <>
                  <FolderOpen className="size-5 text-[#D7AE56]" /> Active Legal Matters ({dashboard?.total_cases ?? cases.length})
                </>
              ) : (
                <>
                  <HelpCircle className="size-5 text-[#D7AE56]" /> Recent Activity
                </>
              )}
            </h2>
            <Link
              href="/cases"
              className="text-xs font-semibold text-primary hover:underline flex items-center"
            >
              View All Cases <ArrowRight className="ml-1 size-3" />
            </Link>
          </div>

          <div className="space-y-3">
            {dashboardError ? (
              <p role="alert" className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-700">{dashboardError}</p>
            ) : !dashboard ? (
              <div className="animate-pulse space-y-3" aria-label="Loading dashboard cases"><div className="h-20 rounded-lg bg-muted" /><div className="h-20 rounded-lg bg-muted" /></div>
            ) : cases.length > 0 ? (
              cases.slice(0, 3).map((c) => (
                <Link key={c.id} href={`/cases/${c.id}`}>
                  <div className="p-4 rounded-xl bg-white border border-[#DEE3EA] shadow-sm hover:border-[#D7AE56]/50 transition-all flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-3 cursor-pointer group">
                    <div className="space-y-1 min-w-0 flex-1">
                      <div className="flex items-center gap-2">
                        <Badge className="bg-[#10233B] text-[#D7AE56] text-[10px] font-bold">
                          {c.domain || "Civil / Statutory"}
                        </Badge>
                        <span className="text-xs text-slate-400 font-mono">
                          ID: {c.id.split("-")[0].toUpperCase()}
                        </span>
                        <span className="text-xs text-slate-400 font-medium">
                           • {c.created_at ? format(new Date(c.created_at), "MMM d, yyyy") : "Date unavailable"}
                        </span>
                      </div>
                      <p className="text-sm font-semibold text-[#1F2937] group-hover:text-primary transition-colors line-clamp-1">
                        {c.title || c.domain}
                      </p>
                      <p className="text-xs text-slate-500 line-clamp-1">{c.summary || c.issue}</p>
                    </div>
                    <div className="flex items-center gap-3 shrink-0">
                      <Badge className="bg-emerald-50 text-emerald-700 border-emerald-200 text-xs font-semibold">
                        <CheckCircle2 className="mr-1 size-3" /> {c.status}
                      </Badge>
                      <Button variant="outline" size="sm" className="text-xs font-semibold border-[#DEE3EA]">
                        Open Workspace →
                      </Button>
                    </div>
                  </div>
                </Link>
              ))
            ) : (
              <div className="rounded-xl border border-dashed border-[#DEE3EA] bg-white p-6 text-sm text-slate-600">
                {dashboard ? "No cases have been created yet." : "Loading your cases…"} <Link className="font-semibold text-primary underline" href="/cases/new">Start a case</Link>
              </div>
            )}
          </div>
        </div>

        {/* Emergency Legal Helplines Widget */}
        <div className="space-y-4">
          <h2 className="text-lg font-bold text-[#1F2937] flex items-center gap-2">
            <PhoneCall className="size-5 text-amber-600" /> Emergency Legal Helplines
          </h2>

          <div className="rounded-2xl bg-amber-500/10 border border-amber-200/80 p-5 space-y-4 text-slate-900">
            <div className="flex items-start gap-3">
              <ShieldAlert className="size-6 text-amber-700 shrink-0 mt-0.5" />
              <div>
                <p className="text-sm font-bold text-amber-900">National Helplines (24x7)</p>
                <p className="text-xs text-amber-800/90 mt-0.5">Government helplines; check each service&apos;s availability and eligibility.</p>
              </div>
            </div>

            <div className="space-y-2 text-xs divide-y divide-amber-200/60 pt-1">
              <div className="flex justify-between py-1.5 font-medium">
                <span className="text-slate-700">Cyber Crime Helpline</span>
                <a href="tel:1930" className="font-bold text-amber-900 hover:underline">1930</a>
              </div>
              <div className="flex justify-between py-1.5 font-medium">
                <span className="text-slate-700">National Consumer Helpline</span>
                <a href="tel:1915" className="font-bold text-amber-900 hover:underline">1915</a>
              </div>
              <div className="flex justify-between py-1.5 font-medium">
                <span className="text-slate-700">NALSA Legal Aid</span>
                <a href="tel:15100" className="font-bold text-amber-900 hover:underline">15100</a>
              </div>
            </div>

            <Link href="/help" className="block text-center text-xs font-bold text-amber-900 hover:underline pt-2">
              View All Support Options →
            </Link>
          </div>
        </div>
      </div>
    </div>
  );
}
