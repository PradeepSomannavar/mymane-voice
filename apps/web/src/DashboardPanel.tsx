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
  const [viewTab, setViewTab] = useState<"members" | "invite">("members");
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
        "If an active account matches that email, a recovery token was issued.",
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
      setMessage("Password updated. You can sign in now.");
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
      <div className="auth-shell">
        <div className="card">
          <div className="card-head">
            <h3>Employee sign in</h3>
            <span className="ws-badge ws-badge-accent">Invite only</span>
          </div>
          <div className="card-body">
            <div className="seg" style={{ width: "100%" }}>
              {(
                [
                  ["signin", "Sign in"],
                  ["activate", "Activate"],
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
                    placeholder="Enter password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                  />
                </div>
                <button
                  className="btn btn-primary"
                  type="submit"
                  disabled={busy}
                >
                  Sign in
                </button>
              </form>
            )}

            {tab === "activate" && (
              <form onSubmit={handleActivate} className="page">
                <div className="ws-field">
                  <label>Activation token</label>
                  <input
                    className="ws-input"
                    type="text"
                    required
                    placeholder="Paste invite token"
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
                <button
                  className="btn btn-primary"
                  type="submit"
                  disabled={busy}
                >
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
                  <button
                    className="btn btn-secondary"
                    type="submit"
                    disabled={busy}
                  >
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
                      placeholder="Paste token"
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
                  <button
                    className="btn btn-primary"
                    type="submit"
                    disabled={busy}
                  >
                    Reset password
                  </button>
                </form>
              </div>
            )}
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>{session.employee.fullName}</h1>
          <p>
            {session.employee.email} · {session.employee.role} ·{" "}
            {session.employee.department}
          </p>
        </div>
        <div className="page-actions">
          {isAdmin && (
            <div className="seg">
              <button
                type="button"
                className={viewTab === "members" ? "chosen" : ""}
                onClick={() => setViewTab("members")}
              >
                Members ({team.length})
              </button>
              <button
                type="button"
                className={viewTab === "invite" ? "chosen" : ""}
                onClick={() => setViewTab("invite")}
              >
                Invite
              </button>
            </div>
          )}
          <button
            className="btn btn-secondary"
            type="button"
            onClick={handleLogoutAll}
            disabled={busy}
          >
            <Shield />
            Log out all
          </button>
          <button
            className="btn btn-secondary"
            type="button"
            onClick={onSignedOut}
          >
            <LogOut />
            Sign out
          </button>
        </div>
      </div>

      {error && <div role="alert">{error}</div>}

      {isAdmin && viewTab === "members" && (
        <div className="card">
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Name</th>
                  <th>Email</th>
                  <th>Role</th>
                  <th>Status</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {team.map((member) => (
                  <tr key={member.id}>
                    <td>
                      <b>{member.fullName}</b>
                    </td>
                    <td>{member.email}</td>
                    <td>
                      <span className="ws-badge ws-badge-accent">
                        {member.role}
                      </span>
                    </td>
                    <td>
                      <span
                        className={
                          member.status === "active"
                            ? "ws-badge ws-badge-good"
                            : "ws-badge ws-badge-warn"
                        }
                      >
                        {member.status}
                      </span>
                    </td>
                    <td>
                      {member.id !== session.employee.id &&
                        member.status === "active" && (
                          <button
                            type="button"
                            className="btn btn-secondary"
                            style={{ height: 30, fontSize: 12.5 }}
                            onClick={() => void handleDeactivate(member.id)}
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
      )}

      {isAdmin && viewTab === "invite" && (
        <div className="card" style={{ maxWidth: 520 }}>
          <div className="card-head">
            <h3>
              <UserPlus />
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
                  <option value="sales">Sales</option>
                  <option value="qa">QA</option>
                  <option value="manager">Manager</option>
                  {session.employee.role === "owner" && (
                    <option value="owner">Owner</option>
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
              <button
                className="btn btn-primary"
                type="submit"
                disabled={busy}
              >
                Create invite
              </button>
            </div>
            {issuedToken && (
              <div className="alert-ok" role="status">
                Activation token: <code>{issuedToken}</code>
              </div>
            )}
          </form>
        </div>
      )}
    </div>
  );
}
