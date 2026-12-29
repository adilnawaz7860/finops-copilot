const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8001";

export function getToken(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem("finops_token");
}

export async function login(email: string, password: string) {
  const res = await fetch(`${API_URL}/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });

  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || "Login failed");
  }

  const data = await res.json();
  localStorage.setItem("finops_token", data.access_token);
  return data;
}

export function logout() {
  localStorage.removeItem("finops_token");
}

export async function askCopilot(payload: {
  query: string;
  tenant_id: string;
  thread_id: string;
}) {
  const token = getToken();
  const res = await fetch(`${API_URL}/copilot`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify(payload),
  });

  if (res.status === 401) {
    logout();
    throw new Error("Session expired. Please log in again.");
  }

  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || "Copilot request failed");
  }

  return res.json();
}