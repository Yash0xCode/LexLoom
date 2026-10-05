import type { Metadata } from "next";
import { Inter, Geist_Mono, DM_Serif_Display } from "next/font/google";
import { ThemeProvider } from "@/components/theme-provider";
import { NextAuthProvider } from "@/components/providers/session-provider";
import { MotionConfig } from "framer-motion";
import "./globals.css";

const inter = Inter({
  variable: "--font-sans",
  subsets: ["latin"],
  display: "swap",
});

const dmSerif = DM_Serif_Display({
  variable: "--font-display",
  weight: "400",
  subsets: ["latin"],
  display: "swap",
});

const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
});

export const metadata: Metadata = {
  title: {
    default: "LexLoom — AI-Powered Legal Rights Assistant",
    template: "%s | LexLoom",
  },
  description:
    "AI-powered legal rights assistant for Indian citizens. Manage cases, analyze evidence, search Indian law, and draft legal documents with grounded citation verification.",
  keywords: [
    "LexLoom",
    "legal rights",
    "AI legal assistant",
    "Indian law",
    "case workspace",
    "BNS 2023",
    "BNSS",
    "BSA",
    "legal drafting",
  ],
  authors: [{ name: "LexLoom Legal Tech" }],
  openGraph: {
    title: "LexLoom — AI-Powered Legal Rights Assistant",
    description:
      "AI-powered legal rights assistant for Indian citizens. Manage cases, analyze evidence, search Indian law, and draft legal documents.",
    type: "website",
    locale: "en_IN",
    siteName: "LexLoom",
  },
  twitter: {
    card: "summary_large_image",
    title: "LexLoom — AI-Powered Legal Rights Assistant",
    description:
      "AI-powered legal rights assistant for Indian citizens. Manage cases, analyze evidence, search Indian law, and draft legal documents.",
  },
  robots: {
    index: true,
    follow: true,
  },
  icons: {
    icon: "/favicon.ico",
    shortcut: "/favicon.ico",
    apple: "/logo-mark.png",
  },
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html
      lang="en"
      suppressHydrationWarning
      className={`${inter.variable} ${dmSerif.variable} ${geistMono.variable} h-full antialiased`}
    >
      <body className="min-h-full flex flex-col bg-background text-foreground">
        <NextAuthProvider>
          <ThemeProvider
            attribute="class"
            defaultTheme="light"
            enableSystem
            disableTransitionOnChange
          >
            <MotionConfig reducedMotion="user">{children}</MotionConfig>
          </ThemeProvider>
        </NextAuthProvider>
      </body>
    </html>
  );
}
