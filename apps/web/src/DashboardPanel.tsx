import { useState } from "react";
import { LogOut, Shield } from "lucide-react";
import {
  loginWithPassword,
  logoutAllDevices,
  type AuthSession,
} from "./auth";

type Props = {
  session: AuthSession | null;
  onSignedIn: (next: AuthSession) => void;
  onSignedOut: () => void;
};

export function DashboardPanel({ session, onSignedIn, onSignedOut }: Props) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function handleSignIn(e: React.FormEvent) {
    e.preventDefault();
    setError("");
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

  if (!session) {
    return (
      <div className="auth-shell">
        <div className="card">
          <div className="card-head">
            <h3>Owner sign in</h3>
            <span className="ws-badge">Single admin</span>
          </div>
          <form className="card-body" onSubmit={handleSignIn}>
            {error && <div role="alert">{error}</div>}
            <div className="ws-field">
              <label>Email</label>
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
            <button className="btn btn-primary" type="submit" disabled={busy}>
              Sign in
            </button>
          </form>
        </div>
      </div>
    );
  }

  return (
    <div className="canvas-inner page">
      <div className="page-head">
        <div>
          <h1>Account</h1>
          <p>Single-owner workspace controls and active session.</p>
        </div>
      </div>

      {error && <div role="alert">{error}</div>}

      <div className="dash-row">
        <div className="dash-row-text">
          <b>{session.employee.fullName}</b>
          <small>
            {session.employee.email} · {session.employee.role}
          </small>
        </div>
        <div className="dash-row-actions">
          <button
            className="btn btn-secondary"
            type="button"
            onClick={handleLogoutAll}
            disabled={busy}
          >
            <Shield />
            Revoke all sessions
          </button>
          <button
            className="btn btn-primary"
            type="button"
            onClick={onSignedOut}
          >
            <LogOut />
            Sign out
          </button>
        </div>
      </div>
    </div>
  );
}
