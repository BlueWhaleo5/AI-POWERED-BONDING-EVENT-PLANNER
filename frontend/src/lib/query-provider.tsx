"use client";

import { QueryClientProvider } from "@tanstack/react-query";
import { queryClient } from "@/lib/query-client";
import { type ReactNode } from "react";

/**
 * QueryProvider — bọc toàn bộ app với React Query context.
 * Đặt bên ngoài AuthProvider trong layout.tsx để AuthProvider
 * có thể dùng useQuery để kiểm tra session.
 */
export function QueryProvider({ children }: { children: ReactNode }) {
  return (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  );
}
