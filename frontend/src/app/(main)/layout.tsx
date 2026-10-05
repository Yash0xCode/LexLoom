"use client";

import { Sidebar } from "@/components/layout/sidebar";
import { Header } from "@/components/layout/header";
import { useAuth } from "@/hooks/use-auth";

export default function MainLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  useAuth(false);

  return (
    <div className="flex h-dvh w-full bg-[#10233B]">
      <Sidebar />
      <div className="flex flex-1 flex-col overflow-y-auto min-w-0 bg-background md:rounded-tl-xl md:border-l md:border-t md:border-border">
        <Header />
        <a href="#main-content" className="sr-only z-50 rounded bg-primary px-4 py-2 text-primary-foreground focus:not-sr-only focus:fixed focus:left-4 focus:top-4">Skip to content</a>
        <main id="main-content" tabIndex={-1} className="flex-1 px-4 pb-8 pt-4 outline-none sm:px-6 md:px-8">
          <div className="mx-auto max-w-6xl min-h-full">
            {children}
          </div>
        </main>
      </div>
    </div>
  );
}
