import { QueryClient } from "@tanstack/react-query";

/**
 * QueryClient singleton với cấu hình tối ưu cho BondAI:
 * - staleTime: 60s — dữ liệu được giữ "fresh" 1 phút, tránh re-fetch không cần thiết
 * - retry: 1 — thử lại 1 lần nếu request thất bại (tránh spam khi server down)
 * - refetchOnWindowFocus: false — không re-fetch khi user quay lại tab (giảm tải server)
 */
export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 60 * 1000,      // 1 phút
      retry: 1,
      refetchOnWindowFocus: false,
    },
  },
});
