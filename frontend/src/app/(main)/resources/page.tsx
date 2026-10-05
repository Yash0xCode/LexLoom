"use client";

import Link from "next/link";
import { BookOpen, CircleHelp, Search, ArrowRight, ShieldCheck } from "lucide-react";
import { FadeIn } from "@/components/fade-in";
import { Button } from "@/components/ui/button";

const destinations = [
  { href: "/resources/rights", title: "Know your rights", description: "Browse the in-app rights guide by topic.", icon: ShieldCheck },
  { href: "/queries/new", title: "Legal research", description: "Ask a question and review available legal sources and citations.", icon: Search },
  { href: "/help", title: "Help & product guide", description: "Learn how to use cases, evidence, conversations, and drafts in LexLoom.", icon: CircleHelp },
];

export default function LegalResourcesPage() {
  return (
    <FadeIn className="space-y-8 pb-10">
      <div className="border-b border-border pb-6">
        <p className="mb-2 text-xs font-semibold uppercase tracking-[0.16em] text-primary">Explore LexLoom</p>
        <h1 className="text-3xl font-semibold tracking-tight text-foreground">Legal resources</h1>
        <p className="mt-2 max-w-2xl text-sm leading-6 text-muted-foreground">Use the rights guide for general information, or ask a research question to see retrieved sources for your situation.</p>
      </div>
      <div className="divide-y divide-border border-y border-border">
        {destinations.map(({ href, title, description, icon: Icon }) => (
          <Link key={href} href={href} className="group flex items-center justify-between gap-4 py-5 transition-colors hover:bg-muted/30 sm:px-3">
            <div className="flex items-start gap-4">
              <span className="rounded-md border border-border bg-card p-2.5 text-primary"><Icon className="size-5" /></span>
              <div><h2 className="font-semibold text-foreground">{title}</h2><p className="mt-1 text-sm text-muted-foreground">{description}</p></div>
            </div>
            <ArrowRight className="size-4 shrink-0 text-muted-foreground transition-transform group-hover:translate-x-1 group-hover:text-primary" />
          </Link>
        ))}
      </div>
      <p className="flex items-start gap-2 text-xs leading-5 text-muted-foreground"><BookOpen className="mt-0.5 size-4 shrink-0" />LexLoom provides general information and research assistance, not formal legal advice. Check the applicable law and official sources for your situation.</p>
      <Link href="/queries/new"><Button>Start legal research <ArrowRight className="ml-2 size-4" /></Button></Link>
    </FadeIn>
  );
}
