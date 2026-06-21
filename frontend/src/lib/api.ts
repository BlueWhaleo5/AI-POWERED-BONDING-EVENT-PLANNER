/**
 * BondAI API Client
 *
 * Tất cả request đều đi qua Next.js proxy tại /api/backend/v1/...
 * Next.js server forward sang FastAPI (http://127.0.0.1:8000).
 * Trình duyệt không bao giờ thấy URL backend thật.
 *
 * Auth: JWT được lưu trong HTTP-Only cookie (set bởi server).
 * Browser tự gửi cookie theo mỗi request — không cần quản lý thủ công.
 */

// URL đi qua Next.js proxy (không lộ địa chỉ backend ra trình duyệt)
export const API_BASE_URL = "/api/backend/v1";

// ─── Core fetch wrapper ───────────────────────────────────────────────────

async function apiFetch(url: string, options: RequestInit = {}) {
  const res = await fetch(url, {
    ...options,
    // credentials: "include" bắt buộc để browser gửi HTTP-Only cookie
    credentials: "include",
    headers: {
      "Content-Type": "application/json",
      ...options.headers,
    },
  });

  if (res.status === 401) {
    // Cookie hết hạn — redirect về login
    if (typeof window !== "undefined") {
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
  // Login dùng form-data (OAuth2PasswordRequestForm của FastAPI)
  // Server sẽ set HTTP-Only cookie "bondai_token" trong response
  const form = new FormData();
  form.append("username", email);
  form.append("password", password);

  const res = await fetch(`${API_BASE_URL}/auth/login`, {
    method: "POST",
    body: form,
    credentials: "include", // Quan trọng: nhận cookie từ server
  });

  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new Error(data.detail || "Đăng nhập thất bại");
  }
  return res.json(); // Trả về user info (không còn lưu token vào localStorage)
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
    body: JSON.stringify({
      email,
      password,
      full_name: fullName,
      org_name: orgName,
    }),
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new Error(data.detail || "Đăng ký thất bại");
  }
  return res.json();
}

export async function logout() {
  // Server xóa cookie — sau đó client clear React state
  await fetch(`${API_BASE_URL}/auth/logout`, {
    method: "POST",
    credentials: "include",
  });
}

export async function fetchMe() {
  const res = await apiFetch(`${API_BASE_URL}/auth/me`);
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
  const res = await apiFetch(`${API_BASE_URL}/venues/search`, {
    method: "POST",
    body: JSON.stringify({
      query,
      city,
      venue_types: venueTypes || [],
      limit: 20,
    }),
  });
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
