export const API_BASE_URL = typeof window !== "undefined" 
  ? `http://${window.location.hostname}:8000/api/v1` 
  : "http://localhost:8000/api/v1";

async function getApiToken() {
  let token = localStorage.getItem("bondai_token");
  if (token) return token;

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

export async function generateProposal(inputMatrix: any) {
  const token = await getApiToken();
  const res = await fetch(`${API_BASE_URL}/proposals/generate`, {
    method: "POST",
    headers: { "Content-Type": "application/json", "Authorization": `Bearer ${token}` },
    body: JSON.stringify({ input_matrix: inputMatrix }),
  });
  if (!res.ok) {
    throw new Error("Failed to generate proposal");
  }
  return res.json();
}

export async function updateProposal(id: string, content: any) {
  const token = await getApiToken();
  const res = await fetch(`${API_BASE_URL}/proposals/${id}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json", "Authorization": `Bearer ${token}` },
    body: JSON.stringify({ content }),
  });
  if (!res.ok) {
    throw new Error("Failed to update proposal");
  }
  return res.json();
}

export async function getVenue(id: string) {
  const token = await getApiToken();
  const res = await fetch(`${API_BASE_URL}/venues/${id}`, {
    headers: { "Authorization": `Bearer ${token}` }
  });
  if (!res.ok) {
    throw new Error("Failed to fetch venue");
  }
  return res.json();
}

export async function getProposal(id: string) {
  const token = await getApiToken();
  const res = await fetch(`${API_BASE_URL}/proposals/${id}`, {
    method: "GET",
    headers: {
      "Authorization": `Bearer ${token}`
    },
  });

  if (!res.ok) {
    throw new Error("Failed to fetch proposal");
  }
  return res.json();
}

export async function exportProposalUrl(id: string, format: string) {
  const token = await getApiToken();
  // We can't easily fetch and download a file via standard JSON fetch, 
  // but we can return the URL and append the token if needed, or use fetch and Blob.
  const res = await fetch(`${API_BASE_URL}/proposals/${id}/export?format=${format}`, {
    method: "GET",
    headers: {
      "Authorization": `Bearer ${token}`
    },
  });
  
  if (!res.ok) {
    throw new Error(`Failed to export ${format}`);
  }
  return res.blob();
}

export async function createShareLink(id: string) {
  const token = await getApiToken();
  const res = await fetch(`${API_BASE_URL}/proposals/${id}/share`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "Authorization": `Bearer ${token}`
    },
    body: JSON.stringify({ expires_hours: 168 }), // 7 days
  });
  if (!res.ok) throw new Error("Failed to create share link");
  return res.json();
}

export async function getVotes(id: string) {
  const token = await getApiToken();
  const res = await fetch(`${API_BASE_URL}/proposals/${id}/votes`, {
    method: "GET",
    headers: {
      "Authorization": `Bearer ${token}`
    },
  });
  if (!res.ok) throw new Error("Failed to fetch votes");
  return res.json();
}
export async function allocateProposal(id: string) {
  const token = await getApiToken();
  const res = await fetch(`${API_BASE_URL}/proposals/${id}/allocate`, {
    method: "POST",
    headers: {
      "Authorization": `Bearer ${token}`
    },
  });
  if (!res.ok) {
    const data = await res.json().catch(() => null);
    throw new Error(data?.detail || "Failed to run AI allocation");
  }
  return res.json();
}
