import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  async rewrites() {
    // Proxy: /api/backend/:path* → FastAPI backend
    // Frontend code gọi "/api/backend/v1/..." thay vì "http://127.0.0.1:8000/api/..."
    // Next.js server forward ngầm, trình duyệt không bao giờ thấy URL backend thật.
    const backendUrl = process.env.BACKEND_URL ?? "http://127.0.0.1:8000";
    return [
      {
        source: "/api/backend/:path*",
        destination: `${backendUrl}/api/:path*`,
      },
    ];
  },
};

export default nextConfig;
