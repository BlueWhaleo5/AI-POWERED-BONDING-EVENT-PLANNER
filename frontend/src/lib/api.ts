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
  const reqHeaders: Record<string, string> = {};
  
  if (options.body && typeof options.body === "string") {
    reqHeaders["Content-Type"] = "application/json";
  }

  // Override with any user-provided headers
  if (options.headers) {
    Object.assign(reqHeaders, options.headers);
  }

  const fetchOptions: RequestInit = {
    ...options,
    credentials: "include",
    cache: "no-store",
  };
  if (Object.keys(reqHeaders).length > 0) {
    fetchOptions.headers = reqHeaders;
  }

  const res = await fetch(url, fetchOptions);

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
    const error = new Error(errorMessage) as Error & { status?: number };
    error.status = res.status;
    throw error;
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
  orgName: string,
  inviteToken?: string
) {
  const res = await fetch(`${API_BASE_URL}/auth/register`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    body: JSON.stringify({
      email, password, full_name: fullName, org_name: orgName,
      invite_token: inviteToken || undefined,
    }),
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

/**
 * Short-lived token used to authenticate the Socket.IO workspace connection
 * (see useWorkspace) — the WS handshake hits the backend directly, not
 * through this proxy, so it can't rely on the httpOnly cookie the way a
 * normal fetch() here does.
 */
export async function getWsToken(): Promise<string | null> {
  try {
    const res = await fetch(`${API_BASE_URL}/auth/ws-token`, {
      credentials: "include",
    });
    if (!res.ok) return null;
    const data = await res.json();
    return data.ws_token ?? null;
  } catch {
    return null;
  }
}

export async function getAlgorithmicVenueSuggestions(
  city: string,
  excludeNames: string[] = [],
  category: string = "all",
  limit: number = 12
) {
  try {
    const res = await apiFetch(`${API_BASE_URL}/venues/suggestions`, {
      method: "POST",
      body: JSON.stringify({
        city,
        exclude_names: excludeNames,
        category,
        limit,
      }),
    });
    return res.json();
  } catch (err) {
    return [];
  }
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
  venueTypes?: string[],
  amenities?: string[],
  limit: number = 50
) {
  // Không gửi query rỗng — Qdrant embedding sẽ lỗi
  const safeQuery = query.trim() || `địa điểm tại ${city}`;

  // Dùng apiFetch → Next.js route handler (/api/backend/v1/...) tự inject HTTP-only cookie
  const res = await apiFetch(`${API_BASE_URL}/venues/search`, {
    method: "POST",
    body: JSON.stringify({
      query: safeQuery,
      city,
      venue_types: venueTypes || [],
      amenities: amenities || [],
      limit: limit,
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

export async function updateProposal(id: string, content: any, expectedUpdatedAt?: string) {
  const res = await apiFetch(`${API_BASE_URL}/proposals/${id}`, {
    method: "PUT",
    body: JSON.stringify({ content, expected_updated_at: expectedUpdatedAt || undefined }),
  });
  return res.json();
}

export async function updateChecklistProgress(id: string, sectionIndex: number, taskIndex: number, done: boolean) {
  const res = await apiFetch(`${API_BASE_URL}/proposals/${id}/checklist-progress`, {
    method: "PATCH",
    body: JSON.stringify({ section_index: sectionIndex, task_index: taskIndex, done }),
  });
  return res.json();
}

export async function getProposal(id: string) {
  const res = await apiFetch(`${API_BASE_URL}/proposals/${id}`);
  return res.json();
}

export async function summarizeProposalVotes(id: string) {
  const res = await apiFetch(`${API_BASE_URL}/proposals/${id}/summarize-votes`, {
    method: "POST",
  });
  return res.json();
}

export async function smartModifyProposal(id: string, message: string) {
  const res = await apiFetch(`${API_BASE_URL}/proposals/${id}/smart-modify`, {
    method: "POST",
    body: JSON.stringify({ user_request: message }),
  });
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

export async function allocateProposal(id: string, busCapacity: number = 45) {
  const res = await apiFetch(`${API_BASE_URL}/proposals/${id}/allocate`, {
    method: "POST",
    body: JSON.stringify({ bus_capacity: busCapacity }),
  });
  return res.json();
}

export async function uploadTshirtChart(id: string, file: File) {
  const formData = new FormData();
  formData.append("file", file);

  const res = await apiFetch(`${API_BASE_URL}/proposals/${id}/upload-chart`, {
    method: "POST",
    body: formData,
  });
  return res.json();
}

// ─── Co-editor (group permissions) ─────────────────────────────────────────

export async function setCoEditor(id: string, email: string) {
  const res = await apiFetch(`${API_BASE_URL}/proposals/${id}/co-editor`, {
    method: "POST",
    body: JSON.stringify({ email }),
  });
  return res.json();
}

export async function removeCoEditor(id: string) {
  const res = await apiFetch(`${API_BASE_URL}/proposals/${id}/co-editor`, {
    method: "DELETE",
  });
  return res.json();
}

// ─── Venue suggestions (member-proposed, via app for organizer view) ──────

export async function getVenueSuggestions(id: string) {
  const res = await apiFetch(`${API_BASE_URL}/proposals/${id}/suggestions`);
  return res.json();
}

// ─── Comments ───────────────────────────────────────────────────────────────

export async function getComments(id: string, itemRef?: string) {
  const qs = itemRef ? `?item_ref=${encodeURIComponent(itemRef)}` : "";
  const res = await apiFetch(`${API_BASE_URL}/proposals/${id}/comments${qs}`);
  return res.json();
}

export async function addComment(id: string, itemRef: string, content: string) {
  const res = await apiFetch(`${API_BASE_URL}/proposals/${id}/comments`, {
    method: "POST",
    body: JSON.stringify({ item_ref: itemRef, content }),
  });
  return res.json();
}

// ─── Public (share-link) endpoints — no auth, used by /vote/[token] ───────

export async function suggestVenue(
  token: string,
  payload: { suggested_by_name: string; venue_name: string; venue_id?: string | null; note?: string }
) {
  const res = await fetch(`${API_BASE_URL}/proposals/public/${token}/suggest-venue`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error("Không thể gửi đề xuất địa điểm");
  return res.json();
}

export async function getPublicSuggestions(token: string) {
  const res = await fetch(`${API_BASE_URL}/proposals/public/${token}/suggestions`);
  if (!res.ok) throw new Error("Không thể tải danh sách đề xuất");
  return res.json();
}

export async function toggleSuggestionVote(token: string, suggestionId: string, voterName: string) {
  const res = await fetch(`${API_BASE_URL}/proposals/public/${token}/suggestions/${suggestionId}/vote`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ voter_name: voterName }),
  });
  if (!res.ok) throw new Error("Không thể bình chọn");
  return res.json();
}

export async function addPublicComment(
  token: string,
  payload: { item_ref: string; content: string; guest_name: string }
) {
  const res = await fetch(`${API_BASE_URL}/proposals/public/${token}/comments`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error("Không thể gửi bình luận");
  return res.json();
}

export async function getPublicComments(token: string, itemRef?: string) {
  const qs = itemRef ? `?item_ref=${encodeURIComponent(itemRef)}` : "";
  const res = await fetch(`${API_BASE_URL}/proposals/public/${token}/comments${qs}`);
  if (!res.ok) throw new Error("Không thể tải bình luận");
  return res.json();
}

// ─── ChatBot API ────────────────────────────────────────────────────────────

export async function sendChatMessage(
  message: string,
  options?: {
    context?: string;
    history?: Array<{ role: "user" | "assistant"; content: string }>;
  }
) {
  const res = await fetch(`${API_BASE_URL}/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      message,
      context: options?.context,
      history: options?.history ?? [],
    }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || "Không thể kết nối AI");
  }
  return res.json() as Promise<{ reply: string; model_used: string }>;
}
