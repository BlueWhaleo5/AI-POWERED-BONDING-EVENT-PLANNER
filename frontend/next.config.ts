import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Proxy /api/backend/:path* → FastAPI được xử lý bởi Route Handler:
  // src/app/api/backend/[...path]/route.ts
  // (Không dùng rewrites vì server-side proxy không relay Set-Cookie về browser)
};

export default nextConfig;
