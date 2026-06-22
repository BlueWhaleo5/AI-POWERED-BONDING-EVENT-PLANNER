/**
 * BondAI API Client
 *
 * Tất cả request đều đi qua Next.js Route Handler tại /api/backend/v1/...
 * Route Handler forward sang FastAPI và quản lý HTTP-only cookie đúng cách.
 *
 * Auth: JWT lưu trong HTTP-only cookie do Next.js Route Handler quản lý.
 *   - Không accessible qua JS/F12 (an toàn hơn localStorage).
 *   - Route Handler inject cookie vào request → FastAPI, và set cookie từ response FastAPI.
 */

export const API_BASE_URL = "/api/backend/v1";

// ─── Core fetch wrapper ───────────────────────────────────────────────────

/**
 * apiFetch: dùng cho các API call yêu cầu auth.
 * Redirect về /login nếu session hết hạn (401).
 */
async function apiFetch(url: string, options: RequestInit = {}) {
  const res = await fetch(url, {
    ...options,
    // credentials: "include" để browser gửi HTTP-only cookie đến same-origin Route Handler
    credentials: "include",
    headers: {
      "Content-Type": "application/json",
      ...options.headers,
    },
  });

  if (res.status === 401) {
    if (typeof window !== "undefined" && !window.location.pathname.startsWith("/login")) {
      window.location.href = "/login";
    }
    throw new Error("SESSION_EXPIRED");
  }

  if (!res.ok) {
    let errorMessage = "API request failed";
    try {
      const data = await res.json();
      if (typeof data.detail === "string") {
        errorMessage = data.detail;
      } else if (Array.isArray(data.detail)) {
        errorMessage = data.detail
          .map((e: any) => `${e.loc.join(".")}: ${e.msg}`)
          .join(", ");
      }
    } catch {
      // Ignore JSON parse errors
    }
    throw new Error(errorMessage);
  }

  return res;
}

// ─── Auth API ────────────────────────────────────────────────────────────

export async function login(email: string, password: string) {
  const form = new FormData();
  form.append("username", email);
  form.append("password", password);

  const res = await fetch(`${API_BASE_URL}/auth/login`, {
    method: "POST",
    body: form,
    credentials: "include",
  });

  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new Error(data.detail || "Đăng nhập thất bại");
  }
  // Route Handler đã set HTTP-only cookie "bondai_token" trong response
  return res.json();
}

export async function register(
  email: string,
  password: string,
  fullName: string,
  orgName: string
) {
  const res = await fetch(`${API_BASE_URL}/auth/register`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ email, password, full_name: fullName, org_name: orgName }),
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new Error(data.detail || "Đăng ký thất bại");
  }
  return res.json();
}

export async function logout() {
  // Route Handler sẽ xóa HTTP-only cookie
  await fetch(`${API_BASE_URL}/auth/logout`, {
    method: "POST",
    credentials: "include",
  }).catch(() => {});
}

/**
 * fetchMe: kiểm tra session hiện tại.
 * KHÔNG redirect khi 401 — dùng để check "đã đăng nhập chưa" khi mount app.
 * Throw lỗi để auth-context bắt và trả về null (chưa đăng nhập).
 */
export async function fetchMe() {
  const res = await fetch(`${API_BASE_URL}/auth/me`, {
    credentials: "include",
  });
  if (!res.ok) throw new Error("NOT_AUTHENTICATED");
  return res.json();
}

// ─── User Profile API ─────────────────────────────────────────────────────

export async function getMyProfile() {
  const res = await apiFetch(`${API_BASE_URL}/users/me`);
  return res.json();
}

export async function updateMyProfile(data: any) {
  const res = await apiFetch(`${API_BASE_URL}/users/me`, {
    method: "PUT",
    body: JSON.stringify(data),
  });
  return res.json();
}

export async function getMyProposals() {
  const res = await apiFetch(`${API_BASE_URL}/users/me/proposals`);
  return res.json();
}

export async function getProposalCount() {
  const res = await apiFetch(`${API_BASE_URL}/users/me/proposals/count`);
  return res.json();
}

export async function deleteProposal(id: string) {
  const res = await apiFetch(`${API_BASE_URL}/proposals/${id}`, {
    method: "DELETE",
  });
  return res.json();
}

// ─── Favorites API ────────────────────────────────────────────────────────

export async function getMyFavorites() {
  const res = await apiFetch(`${API_BASE_URL}/users/me/favorites`);
  return res.json();
}

export async function addFavorite(venueId: string) {
  const res = await apiFetch(`${API_BASE_URL}/users/me/favorites/${venueId}`, {
    method: "POST",
  });
  return res.json();
}

export async function removeFavorite(venueId: string) {
  const res = await apiFetch(`${API_BASE_URL}/users/me/favorites/${venueId}`, {
    method: "DELETE",
  });
  return res.json();
}

// ─── Venue API ────────────────────────────────────────────────────────────

export async function getVenue(id: string) {
  const res = await apiFetch(`${API_BASE_URL}/venues/${id}`);
  return res.json();
}

export async function searchVenues(
  query: string,
  city: string,
  venueTypes?: string[]
) {
  // Không gửi query rỗng — Qdrant embedding sẽ lỗi
  const safeQuery = query.trim() || `địa điểm tại ${city}`;

  // Dùng raw fetch thay vì apiFetch — Venue Explorer không nên redirect /login khi lỗi
  const res = await fetch(`${API_BASE_URL}/venues/search`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      query: safeQuery,
      city,
      venue_types: venueTypes || [],
      limit: 20,
    }),
  });
  if (!res.ok) return []; // Venue Explorer: soft fail — trả về mảng rỗng thay vì throw
  return res.json();
}

// ─── Proposal API ─────────────────────────────────────────────────────────

export async function generateProposal(inputMatrix: any) {
  const res = await apiFetch(`${API_BASE_URL}/proposals/generate`, {
    method: "POST",
    body: JSON.stringify({ input_matrix: inputMatrix }),
  });
  return res.json();
}

export async function updateProposal(id: string, content: any) {
  const res = await apiFetch(`${API_BASE_URL}/proposals/${id}`, {
    method: "PUT",
    body: JSON.stringify({ content }),
  });
  return res.json();
}

export async function getProposal(id: string) {
  const res = await apiFetch(`${API_BASE_URL}/proposals/${id}`);
  return res.json();
}

export async function exportProposalUrl(id: string, format: string) {
  const res = await apiFetch(
    `${API_BASE_URL}/proposals/${id}/export?format=${format}`
  );
  return res.blob();
}

export async function createShareLink(id: string) {
  const res = await apiFetch(`${API_BASE_URL}/proposals/${id}/share`, {
    method: "POST",
    body: JSON.stringify({ expires_hours: 168 }),
  });
  return res.json();
}

export async function getVotes(id: string) {
  const res = await apiFetch(`${API_BASE_URL}/proposals/${id}/votes`);
  return res.json();
}

export async function allocateProposal(id: string) {
  const res = await apiFetch(`${API_BASE_URL}/proposals/${id}/allocate`, {
    method: "POST",
  });
  return res.json();
}
