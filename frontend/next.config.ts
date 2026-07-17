import path from "path";
import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Proxy /api/backend/:path* → FastAPI được xử lý bởi Route Handler:
  // src/app/api/backend/[...path]/route.ts
  // (Không dùng rewrites vì server-side proxy không relay Set-Cookie về browser)

  // Pin the workspace root to this folder — the repo root also has a
  // package-lock.json (unrelated Node deps for a different part of the
  // project), which otherwise makes Turbopack infer the wrong root and warn.
  turbopack: {
    root: path.join(__dirname),
  },
};

export default nextConfig;
