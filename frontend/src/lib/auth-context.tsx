"use client";

import {
  createContext,
  useContext,
  useState,
  useCallback,
  useEffect,
  type ReactNode,
} from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { fetchMe, login as apiLogin, logout as apiLogout, register as apiRegister } from "@/lib/api";

// ─── Types ────────────────────────────────────────────────────────────────

interface User {
  id: string;
  email: string;
  full_name: string | null;
  role: string;
  org_id: string;
  avatar_url: string | null;
  export_count?: number;
  is_platform_admin?: boolean;
  platform_role?: "member" | "moderator" | "smod" | "admin";
}

interface AuthContextType {
  user: User | null;
  isLoading: boolean;
  signIn: (email: string, password: string) => Promise<void>;
  signUp: (email: string, password: string, fullName: string, orgName: string, inviteToken?: string) => Promise<void>;
  signOut: () => Promise<void>;
}

// ─── Context ──────────────────────────────────────────────────────────────

const AuthContext = createContext<AuthContextType | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const router = useRouter();
  const qc = useQueryClient();

  /**
   * useQuery để validate session: gọi /auth/me dựa vào HTTP-Only cookie.
   * - enabled: true (luôn chạy khi component mount)
   * - retry: false (nếu cookie không hợp lệ → 401, không thử lại)
   * - staleTime: 5 phút (không re-fetch liên tục)
   */
  const { data: user, isLoading } = useQuery<User | null>({
    queryKey: ["auth", "me"],
    queryFn: async () => {
      try {
        const me = await fetchMe();
        return {
          id: me.id,
          email: me.email,
          full_name: me.full_name ?? null,
          role: typeof me.role === "object" ? me.role.value ?? me.role : me.role,
          org_id: me.org_id,
          avatar_url: me.avatar_url ?? null,
          export_count: me.export_count,
          is_platform_admin: me.is_platform_admin ?? false,
          platform_role: me.platform_role ?? "member",
        } satisfies User;
      } catch {
        // Cookie không tồn tại hoặc hết hạn → chưa đăng nhập
        return null;
      }
    },
    staleTime: 5 * 60 * 1000, // 5 phút
    retry: false,
  });

  /**
   * signIn: gọi API login → server set HTTP-Only cookie → invalidate query để
   * React Query re-fetch /auth/me và cập nhật user state.
   */
  const signIn = useCallback(async (email: string, password: string) => {
    await apiLogin(email, password);
    // Invalidate cache để useQuery re-fetch /auth/me với cookie mới
    await qc.invalidateQueries({ queryKey: ["auth", "me"] });
  }, [qc]);

  /**
   * signUp: đăng ký → server set cookie → invalidate để load user.
   */
  const signUp = useCallback(
    async (email: string, password: string, fullName: string, orgName: string, inviteToken?: string) => {
      await apiRegister(email, password, fullName, orgName, inviteToken);
      await qc.invalidateQueries({ queryKey: ["auth", "me"] });
    },
    [qc]
  );

  /**
   * signOut: gọi API logout (server xóa cookie) → clear toàn bộ React Query cache
   * → redirect về login.
   */
  const signOut = useCallback(async () => {
    try {
      await apiLogout(); // Route Handler xóa HTTP-only cookie phía server
    } catch {
      // Ignore — cookie sẽ hết hạn tự nhiên
    }
    qc.clear();
    router.push("/login");
  }, [qc, router]);

  return (
    <AuthContext.Provider
      value={{
        user: user ?? null,
        isLoading,
        signIn,
        signUp,
        signOut,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
