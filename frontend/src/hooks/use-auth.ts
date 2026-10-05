"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { useAuthStore } from "@/store/auth-store";

/**
 * Custom hook for auth state + route protection.
 *
 * Usage:
 *   const { user, isAuthenticated, login, logout } = useAuth();
 *
 * When `requireAuth` is true (default), redirects to /auth/login
 * if the user is not authenticated.
 */
export function useAuth(requireAuth = true) {
  const router = useRouter();
  const { user, isAuthenticated, isLoading, error, isHydrated, sessionValidated, fetchProfile, login, register, logout, clearError } =
    useAuthStore();

  useEffect(() => {
    if (isHydrated && isAuthenticated && !sessionValidated && !isLoading) {
      void fetchProfile();
    }
  }, [isHydrated, isAuthenticated, sessionValidated, isLoading, fetchProfile]);

  useEffect(() => {
    // Only redirect if hydration is complete, auth is required, and not authenticated
    if (isHydrated && requireAuth && !isAuthenticated && !isLoading) {
      router.replace("/auth/login");
    }
  }, [requireAuth, isAuthenticated, isLoading, isHydrated, router]);

  return {
    user,
    isAuthenticated,
    isLoading,
    isHydrated,
    sessionValidated,
    error,
    login,
    register,
    logout,
    clearError,
  };
}
