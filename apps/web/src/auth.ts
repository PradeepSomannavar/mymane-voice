export type ThemePreference = "Light" | "Dark" | "System";

export type EmployeeProfile = {
  id: string;
  email: string;
  fullName: string;
  role: "owner" | "manager" | "sales" | "qa";
  department: string;
  status: "pending" | "active" | "deactivated";
  themePreference: ThemePreference;
  methods: string[];
};

export type AuthSession = {
  employee: EmployeeProfile;
  sessionToken: string;
};

export function normalizeTheme(
  value: string | null | undefined,
): ThemePreference {
  if (value === "Dark" || value === "System") return value;
  return "Light";
}

export function resolveEmployeeTheme(
  employee: EmployeeProfile | null | undefined,
  guestTheme: string | null | undefined,
): ThemePreference {
  if (employee) return normalizeTheme(employee.themePreference);
  return normalizeTheme(guestTheme);
}

async function apiJson<T>(
  path: string,
  options: RequestInit & { token?: string } = {},
): Promise<T> {
  const { token, headers, ...rest } = options;
  const merged = new Headers(headers);
  if (rest.body && !merged.has("Content-Type")) {
    merged.set("Content-Type", "application/json");
  }
  if (token) {
    merged.set("Authorization", `Bearer ${token}`);
  }
  const res = await fetch(path, { ...rest, headers: merged });
  const payload = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail =
      typeof payload?.detail === "string"
        ? payload.detail
        : `Request failed (HTTP ${res.status})`;
    throw new Error(detail);
  }
  return payload as T;
}

export function loginWithPassword(email: string, password: string) {
  return apiJson<AuthSession>("/api/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
}

export function activateWithPassword(token: string, password: string) {
  return apiJson<AuthSession>("/api/onboarding/activate/password", {
    method: "POST",
    body: JSON.stringify({ token, password }),
  });
}

export function requestPasswordReset(email: string) {
  return apiJson<{ accepted: boolean }>("/api/auth/password-reset/request", {
    method: "POST",
    body: JSON.stringify({ email }),
  });
}

export function confirmPasswordReset(token: string, newPassword: string) {
  return apiJson<{ reset: boolean; revokedSessions: number }>(
    "/api/auth/password-reset/confirm",
    {
      method: "POST",
      body: JSON.stringify({ token, new_password: newPassword }),
    },
  );
}

export function saveEmployeeTheme(token: string, theme: ThemePreference) {
  return apiJson<{ employee: EmployeeProfile }>("/api/auth/me/theme", {
    method: "PATCH",
    token,
    body: JSON.stringify({ theme }),
  });
}

export function logoutAllDevices(token: string) {
  return apiJson<{ revokedSessions: number }>("/api/auth/logout-all", {
    method: "POST",
    token,
  });
}

export function listTeam(token: string) {
  return apiJson<{ employees: EmployeeProfile[] }>("/api/admin/employees", {
    token,
  });
}

export function inviteEmployee(
  token: string,
  input: {
    email: string;
    full_name: string;
    role: EmployeeProfile["role"];
    department: string;
  },
) {
  return apiJson<{
    employee: EmployeeProfile;
    invitation: { id: string; token: string; expiresAt: string };
  }>("/api/admin/employees", {
    method: "POST",
    token,
    body: JSON.stringify(input),
  });
}

export function deactivateEmployee(token: string, employeeId: string) {
  return apiJson<{ employee: EmployeeProfile }>(
    `/api/admin/employees/${employeeId}/deactivate`,
    { method: "POST", token },
  );
}
