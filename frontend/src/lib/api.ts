export const API_BASE_URL = typeof window !== "undefined" 
  ? `http://${window.location.hostname === "localhost" ? "127.0.0.1" : window.location.hostname}:8000/api/v1` 
  : "http://127.0.0.1:8000/api/v1";

function isTokenExpired(token: string): boolean {
  try {
    const payload = JSON.parse(atob(token.split('.')[1]));
    const expiry = payload.exp * 1000;
    // Add 10 seconds buffer
    return Date.now() >= expiry - 10000;
  } catch (e) {
    return true; // Assume expired if invalid
  }
}

async function getApiToken(forceRefresh = false) {
  let token = localStorage.getItem("bondai_token");
  if (token && !forceRefresh && !isTokenExpired(token)) {
    return token;
  }

  const demoEmail = "demo@bondai.com";
  const demoPassword = "password123";

  // Try to login
  const loginFormData = new FormData();
  loginFormData.append("username", demoEmail);
  loginFormData.append("password", demoPassword);

  let res = await fetch(`${API_BASE_URL}/auth/login`, {
    method: "POST",
    body: loginFormData,
  });

  if (!res.ok) {
    // If login fails, try to register
    res = await fetch(`${API_BASE_URL}/auth/register`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        email: demoEmail,
        password: demoPassword,
        full_name: "Demo User",
        org_name: "BondAI Demo Org",
      }),
    });
    if (!res.ok) {
      throw new Error("Failed to authenticate demo user");
    }
  }

  const data = await res.json();
  localStorage.setItem("bondai_token", data.access_token);
  return data.access_token;
}

async function authenticatedFetch(url: string, options: RequestInit = {}) {
  let token = await getApiToken();
  let headers = new Headers(options.headers || {});
  
  if (!headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  let res = await fetch(url, { ...options, headers });

  if (res.status === 401) {
    // Token might have expired or been revoked
    token = await getApiToken(true);
    headers.set("Authorization", `Bearer ${token}`);
    res = await fetch(url, { ...options, headers });
  }

  if (!res.ok) {
    let errorMessage = "API request failed";
    try {
      const data = await res.json();
      if (typeof data.detail === "string") {
        errorMessage = data.detail;
      } else if (Array.isArray(data.detail)) {
        // Pydantic validation errors
        errorMessage = data.detail.map((e: any) => `${e.loc.join('.')}: ${e.msg}`).join(', ');
      }
    } catch (e) {
      // Ignore JSON parse errors for non-JSON responses
    }
    throw new Error(errorMessage);
  }

  return res;
}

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

export async function getVenue(id: string) {
  const res = await authenticatedFetch(`${API_BASE_URL}/venues/${id}`);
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
    body: JSON.stringify({ expires_hours: 168 }), // 7 days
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
