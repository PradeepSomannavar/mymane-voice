import { useEffect, useState } from "react";
import { LogOut, Shield, UserPlus } from "lucide-react";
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
      <div className="page">
        <div className="auth-shell">
          <div className="card">
            <div className="card-head">
              <h3>Employee access</h3>
              <span className="ws-badge ws-badge-accent">Invitation only</span>
            </div>
            <div className="card-body">
              <div className="seg" style={{ width: "100%" }}>
                {(
                  [
                    ["signin", "Sign in"],
                    ["activate", "Activate invite"],
                    ["recover", "Recover"],
                  ] as const
                ).map(([id, label]) => (
                  <button
                    key={id}
                    type="button"
                    style={{ flex: 1 }}
                    className={tab === id ? "chosen" : ""}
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
              {message && <div className="alert-ok">{message}</div>}

              {tab === "signin" && (
                <form onSubmit={handleSignIn} className="page">
                  <div className="ws-field">
                    <label>Work email</label>
                    <input
                      className="ws-input"
                      type="email"
                      required
                      placeholder="owner@mymane.in"
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                    />
                  </div>
                  <div className="ws-field">
                    <label>Password</label>
                    <input
                      className="ws-input"
                      type="password"
                      required
                      placeholder="Enter your password"
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                    />
                  </div>
                  <button className="primary" type="submit" disabled={busy}>
                    Sign in
                  </button>
                </form>
              )}

              {tab === "activate" && (
                <form onSubmit={handleActivate} className="page">
                  <div className="ws-field">
                    <label>Single-use activation token</label>
                    <input
                      className="ws-input"
                      type="text"
                      required
                      placeholder="Paste invitation token"
                      value={token}
                      onChange={(e) => setToken(e.target.value)}
                    />
                  </div>
                  <div className="ws-field">
                    <label>Choose password (min 12 chars)</label>
                    <input
                      className="ws-input"
                      type="password"
                      required
                      minLength={12}
                      placeholder="At least 12 characters"
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                    />
                  </div>
                  <button className="primary" type="submit" disabled={busy}>
                    Activate account
                  </button>
                </form>
              )}

              {tab === "recover" && (
                <div className="page">
                  <form onSubmit={handleRequestReset} className="page">
                    <div className="ws-field">
                      <label>Work email</label>
                      <input
                        className="ws-input"
                        type="email"
                        required
                        placeholder="owner@mymane.in"
                        value={email}
                        onChange={(e) => setEmail(e.target.value)}
                      />
                    </div>
                    <button className="secondary" type="submit" disabled={busy}>
                      Request recovery token
                    </button>
                  </form>
                  <form onSubmit={handleConfirmReset} className="page">
                    <div className="ws-field">
                      <label>Recovery token</label>
                      <input
                        className="ws-input"
                        type="text"
                        required
                        placeholder="Paste recovery token"
                        value={token}
                        onChange={(e) => setToken(e.target.value)}
                      />
                    </div>
                    <div className="ws-field">
                      <label>New password (min 12 chars)</label>
                      <input
                        className="ws-input"
                        type="password"
                        required
                        minLength={12}
                        placeholder="At least 12 characters"
                        value={password}
                        onChange={(e) => setPassword(e.target.value)}
                      />
                    </div>
                    <button className="primary" type="submit" disabled={busy}>
                      Confirm password reset
                    </button>
                  </form>
                </div>
              )}
            </div>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>Team &amp; account</h1>
          <p>
            Manage your active sessions, employee invitations, and role-based
            permissions.
          </p>
        </div>
        <div className="page-actions">
          <button
            className="secondary"
            type="button"
            onClick={handleLogoutAll}
            disabled={busy}
          >
            <Shield />
            Log out all devices
          </button>
          <button className="secondary" type="button" onClick={onSignedOut}>
            <LogOut />
            Sign out
          </button>
        </div>
      </div>

      {error && <div role="alert">{error}</div>}

      <div className="card">
        <div className="card-head">
          <h3>{session.employee.fullName}</h3>
          <span className="ws-badge ws-badge-accent">
            {session.employee.role}
          </span>
        </div>
        <div className="card-body">
          <div className="inbox-meta">
            <span>{session.employee.email}</span>
            <span>· Department: {session.employee.department}</span>
            <span>· Methods: {session.employee.methods.join(", ")}</span>
          </div>
        </div>
      </div>

      {isAdmin && (
        <div className="two-col">
          <div className="card">
            <div className="card-head">
              <h3>
                <UserPlus style={{ display: "inline", marginRight: 6 }} />
                Invite employee
              </h3>
            </div>
            <form className="card-body" onSubmit={handleInvite}>
              <div className="ws-field">
                <label>Work email</label>
                <input
                  className="ws-input"
                  type="email"
                  required
                  placeholder="name@mymane.in"
                  value={inviteEmail}
                  onChange={(e) => setInviteEmail(e.target.value)}
                />
              </div>
              <div className="ws-field">
                <label>Full name</label>
                <input
                  className="ws-input"
                  type="text"
                  required
                  placeholder="Employee full name"
                  value={inviteName}
                  onChange={(e) => setInviteName(e.target.value)}
                />
              </div>
              <div className="form-row">
                <div className="ws-field">
                  <label>Role</label>
                  <select
                    className="ws-select"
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
                </div>
                <div className="ws-field">
                  <label>Department</label>
                  <input
                    className="ws-input"
                    type="text"
                    required
                    placeholder="operations"
                    value={inviteDept}
                    onChange={(e) => setInviteDept(e.target.value)}
                  />
                </div>
              </div>
              <div className="form-actions">
                <button className="primary" type="submit" disabled={busy}>
                  Create pending account
                </button>
              </div>
              {issuedToken && (
                <div className="alert-ok" role="status">
                  One-time activation token: <code>{issuedToken}</code>
                </div>
              )}
            </form>
          </div>

          <div className="card">
            <div className="card-head">
              <h3>Team directory ({team.length})</h3>
            </div>
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Name</th>
                    <th>Role</th>
                    <th>Status</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {team.map((emp) => (
                    <tr key={emp.id}>
                      <td>
                        <b>{emp.fullName}</b>
                        <small style={{ display: "block" }}>{emp.email}</small>
                      </td>
                      <td>
                        <span className="ws-badge ws-badge-accent">
                          {emp.role}
                        </span>
                      </td>
                      <td>
                        <span
                          className={
                            emp.status === "active"
                              ? "ws-badge ws-badge-good"
                              : "ws-badge ws-badge-warn"
                          }
                        >
                          {emp.status}
                        </span>
                      </td>
                      <td>
                        {emp.id !== session.employee.id &&
                          emp.status !== "deactivated" && (
                            <button
                              type="button"
                              className="secondary"
                              onClick={() => void handleDeactivate(emp.id)}
                            >
                              Deactivate
                            </button>
                          )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
