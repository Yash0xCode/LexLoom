"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  LayoutDashboard,
  FileText,
  LogOut,
  Menu,
  X,
  FolderOpen,
  BookOpen,
  HelpCircle,
  User,
  Search,
  ListChecks,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { Separator } from "@/components/ui/separator";
import { useState } from "react";
import { useRouter } from "next/navigation";
import { useAuthStore } from "@/store/auth-store";
import { ThemeToggle } from "@/components/theme-toggle";

import Image from "next/image";

export function Sidebar() {
  const pathname = usePathname();
  const router = useRouter();
  const [mobileOpen, setMobileOpen] = useState(false);
  const { user, logout } = useAuthStore();

  return (
    <>
      {/* Mobile toggle */}
      <Button
        variant="ghost"
        size="icon"
        className="fixed left-3 top-3 z-50 border border-white/15 bg-[#10233B] text-white shadow-md hover:bg-[#1B3655] md:hidden"
        onClick={() => setMobileOpen(!mobileOpen)}
        aria-label="Toggle navigation"
        aria-expanded={mobileOpen}
        aria-controls="primary-navigation"
      >
        {mobileOpen ? <X className="size-5" /> : <Menu className="size-5" />}
      </Button>

      {/* Overlay */}
      {mobileOpen && (
        <div
          className="fixed inset-0 z-40 bg-black/50 backdrop-blur-sm md:hidden"
          onClick={() => setMobileOpen(false)}
        />
      )}

      {/* Sidebar */}
      <aside
        id="primary-navigation"
        className={cn(
          "fixed inset-y-0 left-0 z-40 flex w-[17rem] flex-col border-r border-[#28415E] bg-[#10233B] text-white transition-transform duration-200 motion-reduce:transition-none md:relative md:translate-x-0",
          mobileOpen ? "translate-x-0" : "-translate-x-full",
        )}
      >
        {/* Logo */}
        <div className="flex h-20 items-center justify-center gap-3 px-6">
          <div className="flex items-center gap-3">
            <div className="relative flex size-10 shrink-0 items-center justify-center rounded-lg overflow-hidden border border-white/10 shadow-md">
              <Image 
                src="/logo-mark.png" 
                alt="LexLoom Logo" 
                fill 
                className="object-cover"
                sizes="40px"
              />
            </div>
            <div className="flex flex-col">
              <h1 className="text-xl font-serif tracking-widest text-white leading-tight">
                LEXLOOM
              </h1>
            </div>
          </div>
        </div>

        <Separator className="mx-6 mt-2 w-auto bg-[#28415E]" />

        {/* Navigation */}
        <div className="flex-1 overflow-y-auto py-5">
          <nav aria-label="Primary navigation" className="flex flex-col gap-1 px-3">
            
            {[
              { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
              { href: "/queries", label: "My Queries", icon: HelpCircle },
              { href: "/queries/new", label: "Legal Research", icon: Search },
              { href: "/cases", label: "My Cases", icon: FolderOpen },
              { href: "/action-plans", label: "Action Plans", icon: ListChecks },
              { href: "/documents", label: "Documents", icon: FileText },
              { href: "/resources", label: "Resources", icon: BookOpen },
              { href: "/help", label: "Help & Guide", icon: HelpCircle },
              { href: "/profile", label: "Profile & Settings", icon: User },
            ].map((item) => {
              const isActive = item.href === "/queries"
                ? pathname === "/queries"
                : pathname === item.href || (item.href !== "/dashboard" && pathname.startsWith(`${item.href}/`));
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  onClick={() => setMobileOpen(false)}
                  className={cn(
                    "group flex items-center gap-3 rounded-md border-l-2 border-transparent px-3 py-2.5 text-sm font-medium transition-colors duration-150",
                    isActive
                      ? "border-l-[#D7AE56] bg-[#1B3655] text-white"
                      : "text-slate-300 hover:bg-[#172E49] hover:text-white",
                  )}
                >
                  <item.icon
                    className={cn(
                      "size-5",
                      isActive ? "text-[#D7AE56]" : "text-slate-400 group-hover:text-[#D7AE56]"
                    )}
                  />
                  {item.label}
                </Link>
              );
            })}
          </nav>
        </div>

        {/* User Footer */}
        <div className="space-y-3 p-4">
          <Link
            href="/profile"
            onClick={() => setMobileOpen(false)}
            className="flex w-full items-center gap-3 rounded-md border border-[#28415E] bg-[#172E49] p-3 text-left transition-colors hover:bg-[#1B3655] group"
            aria-label="Open Profile Dashboard"
          >
            <Avatar className="size-9 border border-[#D7AE56]/40 bg-[#D7AE56]/20 shrink-0">
              <AvatarFallback className="bg-[#D7AE56] text-[#10233B] font-bold text-xs">
                {(user?.username || user?.full_name || "LL").slice(0, 2).toUpperCase()}
              </AvatarFallback>
            </Avatar>
            <div className="flex flex-col min-w-0 flex-1">
                <span className="text-sm font-semibold text-white truncate leading-snug group-hover:text-[#D7AE56] transition-colors">
                {user?.username ? `@${user.username}` : (user?.full_name || "My Account")}
              </span>
                <span className="text-[11px] text-slate-400 truncate">
                {user?.email || "Account"}
              </span>
            </div>
          </Link>
          <div className="flex items-center justify-between px-1">
            <ThemeToggle />
            <Button variant="ghost" size="sm" className="text-slate-300 hover:bg-[#172E49] hover:text-white" onClick={() => { logout(); router.replace("/auth/login"); }}>
              <LogOut className="mr-2 size-4" /> Sign out
            </Button>
          </div>
        </div>
      </aside>

    </>
  );
}
