export const API_BASE_URL = typeof window !== "undefined" 
  ? `http://${window.location.hostname === "localhost" ? "127.0.0.1" : window.location.hostname}:8000/api/v1` 
  : "http://127.0.0.1:8000/api/v1";

// ─── Auth Helpers ────────────────────────────────────────

function isTokenExpired(token: string): boolean {
  try {
    const payload = JSON.parse(atob(token.split('.')[1]));
    return Date.now() >= payload.exp * 1000 - 10000;
  } catch {
    return true;
  }
}

export function getStoredToken(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem("bondai_token");
}

export function getStoredUser(): any | null {
  if (typeof window === "undefined") return null;
  const raw = localStorage.getItem("bondai_user");
  try { return raw ? JSON.parse(raw) : null; } catch { return null; }
}

export function storeAuth(token: string, user: any) {
  localStorage.setItem("bondai_token", token);
  localStorage.setItem("bondai_user", JSON.stringify(user));
}

export function clearAuth() {
  localStorage.removeItem("bondai_token");
  localStorage.removeItem("bondai_user");
}

async function getApiToken() {
  const token = localStorage.getItem("bondai_token");
  if (token && !isTokenExpired(token)) return token;
  // Token expired — clear auth so user is redirected to login
  clearAuth();
  throw new Error("SESSION_EXPIRED");
}

async function authenticatedFetch(url: string, options: RequestInit = {}) {
  let token = await getApiToken();
  let headers = new Headers(options.headers || {});
  
  if (!headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  let res = await fetch(url, { ...options, headers });

  if (res.status === 401) {
    clearAuth();
    throw new Error("SESSION_EXPIRED");
  }

  if (!res.ok) {
    let errorMessage = "API request failed";
    try {
      const data = await res.json();
      if (typeof data.detail === "string") {
        errorMessage = data.detail;
      } else if (Array.isArray(data.detail)) {
        errorMessage = data.detail.map((e: any) => `${e.loc.join('.')}: ${e.msg}`).join(', ');
      }
    } catch {
      // Ignore JSON parse errors
    }
    throw new Error(errorMessage);
  }

  return res;
}

// ─── Auth API ────────────────────────────────────────────

export async function login(email: string, password: string) {
  const form = new FormData();
  form.append("username", email);
  form.append("password", password);
  const res = await fetch(`${API_BASE_URL}/auth/login`, { method: "POST", body: form });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new Error(data.detail || "Đăng nhập thất bại");
  }
  return res.json();
}

export async function register(email: string, password: string, fullName: string, orgName: string) {
  const res = await fetch(`${API_BASE_URL}/auth/register`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password, full_name: fullName, org_name: orgName }),
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new Error(data.detail || "Đăng ký thất bại");
  }
  return res.json();
}

// ─── User Profile API ────────────────────────────────────

export async function getMyProfile() {
  const res = await authenticatedFetch(`${API_BASE_URL}/users/me`);
  return res.json();
}

export async function updateMyProfile(data: any) {
  const res = await authenticatedFetch(`${API_BASE_URL}/users/me`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });
  return res.json();
}

export async function getMyProposals() {
  const res = await authenticatedFetch(`${API_BASE_URL}/users/me/proposals`);
  return res.json();
}

export async function getProposalCount() {
  const res = await authenticatedFetch(`${API_BASE_URL}/users/me/proposals/count`);
  return res.json();
}

export async function deleteProposal(id: string) {
  const res = await authenticatedFetch(`${API_BASE_URL}/proposals/${id}`, {
    method: "DELETE",
  });
  return res.json();
}

// ─── Favorites API ───────────────────────────────────────

export async function getMyFavorites() {
  const res = await authenticatedFetch(`${API_BASE_URL}/users/me/favorites`);
  return res.json();
}

export async function addFavorite(venueId: string) {
  const res = await authenticatedFetch(`${API_BASE_URL}/users/me/favorites/${venueId}`, {
    method: "POST",
  });
  return res.json();
}

export async function removeFavorite(venueId: string) {
  const res = await authenticatedFetch(`${API_BASE_URL}/users/me/favorites/${venueId}`, {
    method: "DELETE",
  });
  return res.json();
}

// ─── Venue API ───────────────────────────────────────────

export async function getVenue(id: string) {
  const res = await authenticatedFetch(`${API_BASE_URL}/venues/${id}`);
  return res.json();
}

export async function searchVenues(query: string, city: string, venueTypes?: string[]) {
  const res = await authenticatedFetch(`${API_BASE_URL}/venues/search`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ query, city, venue_types: venueTypes || [], limit: 20 }),
  });
  return res.json();
}

// ─── Proposal API ────────────────────────────────────────

export async function generateProposal(inputMatrix: any) {
  const res = await authenticatedFetch(`${API_BASE_URL}/proposals/generate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ input_matrix: inputMatrix }),
  });
  return res.json();
}

export async function updateProposal(id: string, content: any) {
  const res = await authenticatedFetch(`${API_BASE_URL}/proposals/${id}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ content }),
  });
  return res.json();
}

export async function getProposal(id: string) {
  const res = await authenticatedFetch(`${API_BASE_URL}/proposals/${id}`);
  return res.json();
}

export async function exportProposalUrl(id: string, format: string) {
  const res = await authenticatedFetch(`${API_BASE_URL}/proposals/${id}/export?format=${format}`);
  return res.blob();
}

export async function createShareLink(id: string) {
  const res = await authenticatedFetch(`${API_BASE_URL}/proposals/${id}/share`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ expires_hours: 168 }),
  });
  return res.json();
}

export async function getVotes(id: string) {
  const res = await authenticatedFetch(`${API_BASE_URL}/proposals/${id}/votes`);
  return res.json();
}

export async function allocateProposal(id: string) {
  const res = await authenticatedFetch(`${API_BASE_URL}/proposals/${id}/allocate`, {
    method: "POST",
  });
  return res.json();
}
