import { useEffect, useState } from "react";
import {
  activateWithPassword,
  confirmPasswordReset,
  deactivateEmployee,
  inviteEmployee,
  listTeam,
  loginWithPassword,
  logoutAllDevices,
  requestPasswordReset,
  type AuthSession,
  type EmployeeProfile,
} from "./auth";

type Props = {
  session: AuthSession | null;
  onSignedIn: (next: AuthSession) => void;
  onSignedOut: () => void;
};

type AuthTab = "signin" | "activate" | "recover";

export function DashboardPanel({ session, onSignedIn, onSignedOut }: Props) {
  const [tab, setTab] = useState<AuthTab>("signin");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [token, setToken] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const [team, setTeam] = useState<EmployeeProfile[]>([]);
  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteName, setInviteName] = useState("");
  const [inviteRole, setInviteRole] =
    useState<EmployeeProfile["role"]>("sales");
  const [inviteDept, setInviteDept] = useState("operations");
  const [issuedToken, setIssuedToken] = useState("");

  const isAdmin =
    session?.employee.role === "owner" || session?.employee.role === "manager";

  useEffect(() => {
    if (!session || !isAdmin) return;
    listTeam(session.sessionToken)
      .then((res) => setTeam(res.employees))
      .catch(() => setTeam([]));
  }, [session, isAdmin]);

  async function handleSignIn(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    setMessage("");
    setBusy(true);
    try {
      const next = await loginWithPassword(email, password);
      setPassword("");
      onSignedIn(next);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Sign-in failed.");
    } finally {
      setBusy(false);
    }
  }

  async function handleActivate(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    setMessage("");
    setBusy(true);
    try {
      const next = await activateWithPassword(token, password);
      setPassword("");
      setToken("");
      onSignedIn(next);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Activation failed.");
    } finally {
      setBusy(false);
    }
  }

  async function handleRequestReset(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    setMessage("");
    setBusy(true);
    try {
      await requestPasswordReset(email);
      setMessage(
        "If an active password-enabled employee matches that email, a recovery link was issued.",
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Reset request failed.");
    } finally {
      setBusy(false);
    }
  }

  async function handleConfirmReset(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    setMessage("");
    setBusy(true);
    try {
      await confirmPasswordReset(token, password);
      setToken("");
      setPassword("");
      setMessage("Password updated and active sessions revoked. Sign in now.");
      setTab("signin");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Reset failed.");
    } finally {
      setBusy(false);
    }
  }

  async function handleInvite(e: React.FormEvent) {
    e.preventDefault();
    if (!session) return;
    setError("");
    setIssuedToken("");
    setBusy(true);
    try {
      const res = await inviteEmployee(session.sessionToken, {
        email: inviteEmail,
        full_name: inviteName,
        role: inviteRole,
        department: inviteDept,
      });
      setIssuedToken(res.invitation.token);
      setInviteEmail("");
      setInviteName("");
      const updated = await listTeam(session.sessionToken);
      setTeam(updated.employees);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Invitation failed.");
    } finally {
      setBusy(false);
    }
  }

  async function handleLogoutAll() {
    if (!session) return;
    setError("");
    setBusy(true);
    try {
      await logoutAllDevices(session.sessionToken);
      onSignedOut();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Logout failed.");
    } finally {
      setBusy(false);
    }
  }

  async function handleDeactivate(employeeId: string) {
    if (!session) return;
    setError("");
    try {
      await deactivateEmployee(session.sessionToken, employeeId);
      const updated = await listTeam(session.sessionToken);
      setTeam(updated.employees);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Deactivation failed.");
    }
  }

  if (!session) {
    return (
      <div style={{ display: "grid", gap: 12 }}>
        <div style={{ display: "flex", gap: 6 }}>
          {(
            [
              ["signin", "Sign in"],
              ["activate", "Activate invite"],
              ["recover", "Password recovery"],
            ] as const
          ).map(([id, label]) => (
            <button
              key={id}
              type="button"
              className={tab === id ? "primary" : "secondary"}
              onClick={() => {
                setTab(id);
                setError("");
                setMessage("");
              }}
            >
              {label}
            </button>
          ))}
        </div>
        {error && <div role="alert">{error}</div>}
        {message && <p role="status">{message}</p>}
        {tab === "signin" && (
          <form onSubmit={handleSignIn} style={{ display: "grid", gap: 8 }}>
            <input
              type="email"
              required
              placeholder="Employee email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
            <input
              type="password"
              required
              placeholder="Password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
            <button className="primary" type="submit" disabled={busy}>
              Sign in
            </button>
          </form>
        )}
        {tab === "activate" && (
          <form onSubmit={handleActivate} style={{ display: "grid", gap: 8 }}>
            <input
              type="text"
              required
              placeholder="Single-use activation token"
              value={token}
              onChange={(e) => setToken(e.target.value)}
            />
            <input
              type="password"
              required
              minLength={12}
              placeholder="Set password (min 12 chars)"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
            <button className="primary" type="submit" disabled={busy}>
              Activate account
            </button>
          </form>
        )}
        {tab === "recover" && (
          <div style={{ display: "grid", gap: 12 }}>
            <form
              onSubmit={handleRequestReset}
              style={{ display: "grid", gap: 8 }}
            >
              <input
                type="email"
                required
                placeholder="Employee email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
              <button className="secondary" type="submit" disabled={busy}>
                Request recovery token
              </button>
            </form>
            <form
              onSubmit={handleConfirmReset}
              style={{ display: "grid", gap: 8 }}
            >
              <input
                type="text"
                required
                placeholder="Recovery token"
                value={token}
                onChange={(e) => setToken(e.target.value)}
              />
              <input
                type="password"
                required
                minLength={12}
                placeholder="New password (min 12 chars)"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
              <button className="primary" type="submit" disabled={busy}>
                Confirm password reset
              </button>
            </form>
          </div>
        )}
      </div>
    );
  }

  return (
    <div style={{ display: "grid", gap: 14 }}>
      <div>
        <strong>{session.employee.fullName}</strong> ·{" "}
        <code>{session.employee.role}</code> ({session.employee.department})
        <p style={{ margin: "4px 0 0" }}>
          {session.employee.email} · Linked:{" "}
          {session.employee.methods.join(", ")}
        </p>
      </div>
      {error && <div role="alert">{error}</div>}
      <div style={{ display: "flex", gap: 8 }}>
        <button
          className="secondary"
          type="button"
          onClick={handleLogoutAll}
          disabled={busy}
        >
          Log out all devices
        </button>
        <button className="secondary" type="button" onClick={onSignedOut}>
          Sign out
        </button>
      </div>
      {isAdmin && (
        <div style={{ display: "grid", gap: 10 }}>
          <h4>Invite employee</h4>
          <form onSubmit={handleInvite} style={{ display: "grid", gap: 8 }}>
            <input
              type="email"
              required
              placeholder="Work email"
              value={inviteEmail}
              onChange={(e) => setInviteEmail(e.target.value)}
            />
            <input
              type="text"
              required
              placeholder="Full name"
              value={inviteName}
              onChange={(e) => setInviteName(e.target.value)}
            />
            <div style={{ display: "flex", gap: 8 }}>
              <select
                value={inviteRole}
                onChange={(e) =>
                  setInviteRole(e.target.value as EmployeeProfile["role"])
                }
              >
                <option value="sales">sales</option>
                <option value="qa">qa</option>
                <option value="manager">manager</option>
                {session.employee.role === "owner" && (
                  <option value="owner">owner</option>
                )}
              </select>
              <input
                type="text"
                required
                placeholder="Department"
                value={inviteDept}
                onChange={(e) => setInviteDept(e.target.value)}
              />
            </div>
            <button className="primary" type="submit" disabled={busy}>
              Create pending account
            </button>
          </form>
          {issuedToken && (
            <p role="status">
              One-time activation token: <code>{issuedToken}</code>
            </p>
          )}
          <h4>Team ({team.length})</h4>
          <div style={{ display: "grid", gap: 6 }}>
            {team.map((emp) => (
              <div
                key={emp.id}
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  padding: "6px 8px",
                  border: "1px solid var(--border, #e2e8f0)",
                  borderRadius: 4,
                }}
              >
                <span>
                  <b>{emp.fullName}</b> · {emp.role} · {emp.status}
                </span>
                {emp.id !== session.employee.id &&
                  emp.status !== "deactivated" && (
                    <button
                      type="button"
                      className="secondary"
                      onClick={() => handleDeactivate(emp.id)}
                    >
                      Deactivate
                    </button>
                  )}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
