"use client";

import { useState } from "react";
import Link from "next/link";
import { 
  HelpCircle, PhoneCall, ChevronDown, ChevronUp
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { FadeIn } from "@/components/fade-in";

const HELPLINES = [
  { name: "National Cyber Crime Helpline", number: "1930", hours: "24x7", desc: "Report financial cyber fraud to the national cybercrime service.", source: "https://www.cybercrime.gov.in/" },
  { name: "National Consumer Helpline", number: "1915", hours: "8 AM – 8 PM (except national holidays)", desc: "Register a consumer grievance with the Department of Consumer Affairs.", source: "https://consumerhelpline.gov.in/public/index.php/contact" },
  { name: "NALSA Legal Aid Helpline", number: "15100", hours: "Eligibility applies", desc: "Contact the National Legal Services Authority about legal aid and assistance.", source: "https://nalsa.gov.in/promoting-inclusive-legal-system/" },
];

const FAQS = [
  {
    q: "How does LexLoom provide legal guidance?",
    a: "LexLoom uses its legal research and language-model services to provide informational answers with references when available. Review cited law and seek qualified legal advice before acting.",
  },
  {
    q: "Is my personal data and evidence document secure?",
    a: "Evidence is stored with your case in LexLoom. Do not upload information you are not comfortable storing. This app does not provide a zero-retention guarantee.",
  },
  {
    q: "Can I rely on LexLoom as formal legal advice?",
    a: "No. LexLoom provides general legal information and research support, not formal legal advice or representation. Check current official law and consult a qualified advocate before making legal decisions.",
  },
  {
    q: "Can LexLoom connect me with an advocate?",
    a: "LexLoom does not provide an advocate referral or consultation service. You can contact an appropriate legal services authority or find an advocate independently.",
  },
];

export default function HelpPage() {
  const [openFaq, setOpenFaq] = useState<number | null>(0);

  return (
    <FadeIn className="space-y-8 pb-12">
      {/* Header */}
      <div className="border-b border-slate-200 pb-6">
        <h1 className="text-3xl font-serif font-bold text-slate-900 flex items-center gap-3">
          <HelpCircle className="size-8 text-[#D7AE56]" />
          Help & Support Center
        </h1>
        <p className="text-slate-600 mt-1 text-base">
          Emergency helpline directory and citizen FAQs.
        </p>
      </div>

      {/* Emergency Helplines Grid */}
      <div className="space-y-4">
        <h2 className="text-xl font-serif font-bold text-slate-900 flex items-center gap-2">
          <PhoneCall className="size-5 text-amber-600" /> Emergency Legal Helplines (India)
        </h2>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {HELPLINES.map((h, i) => (
            <Card key={i} className="shadow-sm border-amber-200/80 bg-amber-500/10">
              <CardContent className="p-5 flex items-start justify-between gap-4">
                <div className="space-y-1">
                  <div className="flex items-center gap-2">
                    <h3 className="font-bold text-sm text-slate-900">{h.name}</h3>
                    <span className="text-[10px] bg-amber-200/80 text-amber-900 px-2 py-0.5 rounded font-bold">
                      {h.hours}
                    </span>
                  </div>
                  <p className="text-xs text-slate-600 leading-relaxed">{h.desc}</p>
                </div>

                <a
                  href={`tel:${h.number.split(" ")[0]}`}
                  className="px-3.5 py-2 rounded-xl bg-[#10233B] text-[#D7AE56] font-mono text-sm font-bold shrink-0 hover:bg-[#1B3655] transition-colors"
                >
                  {h.number}
                </a>
              </CardContent>
              <div className="px-5 pb-4 text-xs"><a className="text-primary underline underline-offset-2" href={h.source} target="_blank" rel="noreferrer">Official contact details</a></div>
            </Card>
          ))}
        </div>
      </div>

      {/* FAQs Section */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-8">
        <div className="lg:col-span-2 space-y-4">
          <h2 className="text-xl font-serif font-bold text-slate-900">Frequently Asked Questions</h2>
          <div className="space-y-3">
            {FAQS.map((faq, idx) => {
              const isOpen = openFaq === idx;
              return (
                <div key={idx} className="rounded-xl border border-[#DEE3EA] bg-white overflow-hidden shadow-sm">
                  <button
                    type="button"
                    onClick={() => setOpenFaq(isOpen ? null : idx)}
                    className="w-full p-4 text-left font-bold text-slate-900 text-sm flex items-center justify-between gap-4 hover:bg-slate-50 transition-colors"
                  >
                    <span>{faq.q}</span>
                    {isOpen ? <ChevronUp className="size-4 text-[#D7AE56]" /> : <ChevronDown className="size-4 text-slate-400" />}
                  </button>
                  {isOpen && (
                    <div className="px-4 pb-4 text-xs text-slate-600 leading-relaxed border-t border-slate-100 pt-3">
                      {faq.a}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>

        {/* Contact route is intentionally not shown until the application has a support endpoint. */}
        <div className="space-y-4">
          <h2 className="text-xl font-serif font-bold text-slate-900">Need help?</h2>
          <Card className="shadow-sm border-[#DEE3EA] bg-white">
            <CardContent className="p-6 space-y-4">
              <p className="text-sm text-slate-600">There is no in-app support request service configured yet. For urgent legal help, contact one of the listed public helplines.</p>
              <Link href="/resources"><Button variant="outline" className="w-full">Browse legal resources</Button></Link>
            </CardContent>
          </Card>
        </div>
      </div>
    </FadeIn>
  );
}
