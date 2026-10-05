"use client";

import { AlertCircle, RotateCcw } from "lucide-react";
import { Button } from "@/components/ui/button";

export default function MainError({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return (
    <div role="alert" className="mx-auto max-w-2xl border-y border-destructive/30 py-12 text-center">
      <AlertCircle className="mx-auto size-8 text-destructive" />
      <h1 className="mt-4 text-xl font-semibold text-foreground">This page could not be loaded</h1>
      <p className="mt-2 text-sm text-muted-foreground">{error.message || "An unexpected error occurred."}</p>
      <Button className="mt-5" onClick={reset}><RotateCcw className="mr-2 size-4" /> Try again</Button>
    </div>
  );
}
