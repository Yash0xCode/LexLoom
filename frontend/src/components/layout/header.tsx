"use client";

import Link from "next/link";
import { useAuthStore } from "@/store/auth-store";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { NotificationDropdown } from "@/components/layout/notification-dropdown";

export function Header() {
  const { user } = useAuthStore();
  const displayName = user?.full_name || user?.username || user?.email?.split("@")[0] || "Account";
  const initials = (user?.username || user?.full_name || "LL")
    .slice(0, 2)
    .toUpperCase();

  return (
    <>
      <header className="sticky top-0 z-30 flex min-h-16 items-center justify-between border-b border-border/80 bg-background/95 px-4 backdrop-blur-sm sm:px-6 md:px-8">
        <div className="flex min-w-0 flex-col gap-0.5 pl-10 md:pl-0">
          <h2 className="truncate text-lg font-semibold tracking-tight text-foreground sm:text-xl">
            Welcome, <span className="text-primary">{displayName}</span>
          </h2>
          <p className="text-xs text-muted-foreground sm:text-sm">Your legal matters, research, and documents</p>
        </div>

        <div className="flex items-center gap-3">
          <NotificationDropdown />

          <Link
            href="/profile"
            className="flex items-center gap-2 rounded-full border border-border bg-card px-2.5 py-1.5 transition-colors hover:border-primary sm:px-3"
          >
            <Avatar className="size-8 bg-primary text-primary-foreground">
              <AvatarFallback className="bg-primary text-primary-foreground font-semibold text-xs">
                {initials}
              </AvatarFallback>
            </Avatar>
            <span className="hidden max-w-36 truncate text-xs font-medium text-foreground sm:inline-block">
              {displayName}
            </span>
          </Link>
        </div>
      </header>
    </>
  );
}
