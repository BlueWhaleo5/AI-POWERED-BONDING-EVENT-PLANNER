/**
 * Next.js Catch-All Route Handler: /api/backend/[...path]
 *
 * Proxy từ Next.js → FastAPI với HTTP-only cookie hoạt động đúng.
 *
 * Tại sao không dùng `rewrites` hoặc relay header thô:
 *   - `rewrites`: server-side, Set-Cookie không đến browser.
 *   - `responseHeaders.append("set-cookie", ...)`: bị Next.js strip/ignore.
 *
 * Giải pháp đúng:
 *   - Cookie từ browser → FastAPI: đọc qua `cookies()` (next/headers), inject vào request.
 *   - Cookie từ FastAPI → browser: parse Set-Cookie, ghi qua `response.cookies.set()`
 *     để Next.js tự handle HTTP-only flag đúng chuẩn.
 */

import { cookies } from "next/headers";
import { type NextRequest, NextResponse } from "next/server";

const BACKEND_URL = process.env.BACKEND_URL ?? "http://127.0.0.1:8000";
const AUTH_COOKIE_NAME = "bondai_token";

// Headers không forward qua proxy
const SKIP_HEADERS = new Set([
  "connection", "keep-alive", "proxy-authenticate", "proxy-authorization",
  "te", "trailers", "transfer-encoding", "upgrade", "host",
  // Cookie/Set-Cookie được xử lý thủ công
  "cookie", "set-cookie",
]);

async function proxyRequest(req: NextRequest, params: { path: string[] }) {
  const backendPath = "/api/" + params.path.join("/");
  const targetUrl = `${BACKEND_URL}${backendPath}${req.nextUrl.search ?? ""}`;

  // ── 1. Build headers forward lên FastAPI ──────────────────────────────────
  const forwardHeaders = new Headers();
  req.headers.forEach((value, key) => {
    if (!SKIP_HEADERS.has(key.toLowerCase())) {
      forwardHeaders.set(key, value);
    }
  });

  // Đọc HTTP-only cookie (bonding_token) từ Next.js cookie store (server-side)
  // và inject vào Cookie header gửi lên FastAPI
  const cookieStore = await cookies();
  const authCookie = cookieStore.get(AUTH_COOKIE_NAME);
  if (authCookie) {
    forwardHeaders.set("Cookie", `${AUTH_COOKIE_NAME}=${authCookie.value}`);
  }

  // ── 2. Forward body ────────────────────────────────────────────────────────
  let body: BodyInit | null = null;
  if (!["GET", "HEAD"].includes(req.method)) {
    body = await req.arrayBuffer();
  }

  // ── 3. Gọi FastAPI ─────────────────────────────────────────────────────────
  const backendRes = await fetch(targetUrl, {
    method: req.method,
    headers: forwardHeaders,
    body,
    redirect: "manual",
  });

  // ── 4. Xây dựng NextResponse ───────────────────────────────────────────────
  const responseBody = await backendRes.arrayBuffer();
  const nextRes = new NextResponse(responseBody, {
    status: backendRes.status,
    statusText: backendRes.statusText,
  });

  // Forward các response headers (trừ cookie — xử lý riêng bên dưới)
  backendRes.headers.forEach((value, key) => {
    if (!SKIP_HEADERS.has(key.toLowerCase())) {
      nextRes.headers.set(key, value);
    }
  });

  // ── 5. Xử lý Set-Cookie từ FastAPI ─────────────────────────────────────────
  // `response.cookies.set()` là cách duy nhất để Next.js ghi HTTP-only cookie
  // xuống browser đúng cách từ Route Handler.
  const setCookies = backendRes.headers.getSetCookie?.() ?? [];
  for (const rawCookie of setCookies) {
    const parts = rawCookie.split(/;\s*/);
    const [nameValue, ...attrs] = parts;
    const eqIdx = nameValue.indexOf("=");
    if (eqIdx === -1) continue;
    const name = nameValue.slice(0, eqIdx).trim();
    const value = nameValue.slice(eqIdx + 1).trim();

    const opts: Record<string, any> = {};
    for (const attr of attrs) {
      const [k, v] = attr.split("=");
      switch (k.trim().toLowerCase()) {
        case "httponly": opts.httpOnly = true; break;
        case "secure": opts.secure = true; break;
        case "samesite": opts.sameSite = v?.trim().toLowerCase(); break;
        case "path": opts.path = v?.trim(); break;
        case "domain": opts.domain = v?.trim(); break;
        case "max-age": opts.maxAge = parseInt(v ?? "0"); break;
        case "expires": opts.expires = new Date(v ?? ""); break;
      }
    }
    nextRes.cookies.set(name, value, opts);
  }

  // ── 6. Xóa cookie khi logout ───────────────────────────────────────────────
  if (params.path.at(-1) === "logout") {
    nextRes.cookies.delete(AUTH_COOKIE_NAME);
  }

  return nextRes;
}

export async function GET(req: NextRequest, { params }: { params: Promise<{ path: string[] }> }) {
  return proxyRequest(req, await params);
}
export async function POST(req: NextRequest, { params }: { params: Promise<{ path: string[] }> }) {
  return proxyRequest(req, await params);
}
export async function PUT(req: NextRequest, { params }: { params: Promise<{ path: string[] }> }) {
  return proxyRequest(req, await params);
}
export async function PATCH(req: NextRequest, { params }: { params: Promise<{ path: string[] }> }) {
  return proxyRequest(req, await params);
}
export async function DELETE(req: NextRequest, { params }: { params: Promise<{ path: string[] }> }) {
  return proxyRequest(req, await params);
}
