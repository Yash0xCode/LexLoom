import Link from "next/link";
import { ArrowRight, FileText, MessageSquareText, Scale } from "lucide-react";

const steps = [
  {
    number: "01",
    icon: FileText,
    title: "Create a case",
    description:
      "Add a short description of your situation and choose the area of law that best fits. Your case workspace keeps its documents and questions together.",
    href: "/cases/new",
    action: "Start a case",
  },
  {
    number: "02",
    icon: MessageSquareText,
    title: "Ask a question",
    description:
      "Ask for general legal information in the context of a case. Review the answer and its cited sources, and verify important points against current official law.",
    href: "/queries/new",
    action: "Ask a question",
  },
  {
    number: "03",
    icon: Scale,
    title: "Review your workspace",
    description:
      "Use the case workspace to review saved conversations, uploaded evidence, and any available action plan. Uploads can take time to process; check their status before relying on extracted text.",
    href: "/cases",
    action: "View cases",
  },
];

export default function UserGuide() {
  return (
    <div className="space-y-6">
      <ol className="grid gap-4 md:grid-cols-3">
        {steps.map((step) => {
          const Icon = step.icon;
          return (
            <li key={step.number} className="flex flex-col rounded-2xl border border-border bg-card p-6 shadow-sm">
              <div className="mb-5 flex items-center justify-between">
                <span className="text-xs font-semibold tracking-[0.18em] text-muted-foreground">{step.number}</span>
                <span className="flex size-10 items-center justify-center rounded-xl bg-primary/10 text-primary">
                  <Icon className="size-5" aria-hidden="true" />
                </span>
              </div>
              <h2 className="text-lg font-semibold text-foreground">{step.title}</h2>
              <p className="mt-2 flex-1 text-sm leading-6 text-muted-foreground">{step.description}</p>
              <Link href={step.href} className="mt-5 inline-flex items-center gap-2 text-sm font-semibold text-primary hover:underline">
                {step.action}<ArrowRight className="size-4" aria-hidden="true" />
              </Link>
            </li>
          );
        })}
      </ol>
      <p className="rounded-xl border border-border bg-muted/40 p-4 text-sm leading-6 text-muted-foreground">
        LexLoom provides general legal information, not legal representation or a substitute for advice from a qualified lawyer. Features available in a case depend on your account and the information you provide.
      </p>
    </div>
  );
}
