import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  History,
  LayoutGrid,
  Monitor,
  Moon,
  Settings2,
  Sun,
  Users,
} from "lucide-react";
import {
  fetchMe,
  loadSavedSession,
  persistSession,
  resolveEmployeeTheme,
  saveEmployeeTheme,
  type AuthSession,
  type ThemePreference,
} from "./auth";
import { AgentConfigPanel } from "./AgentConfigPanel";
import { CallHistoryPanel } from "./CallHistoryPanel";
import { DashboardPanel } from "./DashboardPanel";
import { OwnerDashboard, type SystemStatus } from "./OwnerDashboard";
import "@fontsource-variable/geist";
import "./style.css";

const themes: ThemePreference[] = ["Light", "Dark", "System"];
type ActiveView = "dashboard" | "calls" | "config" | "account";

function App() {
  const [authSession, setAuthSession] = useState<AuthSession | null>(() =>
    loadSavedSession(),
  );
  const [theme, setTheme] = useState<ThemePreference>(() =>
    resolveEmployeeTheme(
      loadSavedSession()?.employee,
      localStorage.getItem("trial-theme"),
    ),
  );
  const [activeView, setActiveView] = useState<ActiveView>("dashboard");
  const [status, setStatus] = useState<SystemStatus>();

  function refresh() {
    fetch("/api/status")
      .then((r) => r.json())
      .then(setStatus)
      .catch(() => setStatus(undefined));
  }

  useEffect(() => {
    refresh();
    const saved = loadSavedSession();
    if (saved) {
      fetchMe(saved.sessionToken)
        .then((res) => {
          const updated = { ...saved, employee: res.employee };
          setAuthSession(updated);
          persistSession(updated);
          setTheme(resolveEmployeeTheme(res.employee, "Light"));
        })
        .catch(() => {
          setAuthSession(null);
          persistSession(null);
        });
    }
  }, []);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    if (!authSession) {
      localStorage.setItem("trial-theme", theme);
    }
  }, [theme, authSession]);

  async function chooseTheme(next: ThemePreference) {
    setTheme(next);
    if (authSession) {
      try {
        const res = await saveEmployeeTheme(authSession.sessionToken, next);
        setAuthSession({ ...authSession, employee: res.employee });
      } catch {
        // Keep local UI theme updated even if server sync fails transiently.
      }
    }
  }

  function cycleTheme() {
    const next = themes[(themes.indexOf(theme) + 1) % themes.length];
    void chooseTheme(next);
  }

  const navItems: { id: ActiveView; label: string; icon: typeof LayoutGrid }[] =
    [
      { id: "dashboard", label: "Dashboard", icon: LayoutGrid },
      { id: "calls", label: "Calls", icon: History },
      { id: "config", label: "Agent", icon: Settings2 },
      { id: "account", label: "Account", icon: Users },
    ];

  return (
    <div className="app-shell">
      <aside className="rail" aria-label="Primary navigation">
        <button
          type="button"
          className="rail-brand"
          onClick={() => setActiveView("dashboard")}
        >
          <span className="rail-logo">M</span>
          <div className="rail-brand-text">
            <strong>MyMane</strong>
            <small>Belagavi Voice</small>
          </div>
        </button>

        <nav className="rail-nav">
          {navItems.map((item) => {
            const Icon = item.icon;
            return (
              <button
                key={item.id}
                type="button"
                className={`rail-btn ${activeView === item.id ? "active" : ""}`}
                onClick={() => setActiveView(item.id)}
              >
                <Icon />
                <span>{item.label}</span>
              </button>
            );
          })}
        </nav>

        <div className="rail-footer">
          <div className="rail-status" title="Voice server status">
            <i className={`dot ${status ? "online" : ""}`} />
            <span>{status ? "Voice line online" : "Voice line offline"}</span>
          </div>
          <button
            type="button"
            className="rail-btn"
            onClick={cycleTheme}
            aria-label="Theme"
            title={`Theme: ${theme}`}
          >
            {theme === "Dark" ? (
              <Moon />
            ) : theme === "Light" ? (
              <Sun />
            ) : (
              <Monitor />
            )}
            <span>{theme}</span>
          </button>
        </div>
      </aside>

      <main className="canvas">
        {activeView === "dashboard" && (
          <OwnerDashboard
            session={authSession}
            status={status}
            onRefreshStatus={refresh}
            onOpenCalls={() => setActiveView("calls")}
            onOpenConfig={() => setActiveView("config")}
            onOpenSignIn={() => setActiveView("account")}
          />
        )}

        {activeView === "calls" && (
          <div className="canvas-wide">
            <CallHistoryPanel
              session={authSession}
              onOpenSignIn={() => setActiveView("account")}
            />
          </div>
        )}

        {activeView === "config" && (
          <div className="canvas-inner">
            <AgentConfigPanel
              session={authSession}
              onOpenSignIn={() => setActiveView("account")}
            />
          </div>
        )}

        {activeView === "account" && (
          <div className="canvas-inner">
            <DashboardPanel
              session={authSession}
              onSignedIn={(next) => {
                setAuthSession(next);
                persistSession(next);
                setTheme(resolveEmployeeTheme(next.employee, "Light"));
                setActiveView("dashboard");
              }}
              onSignedOut={() => {
                setAuthSession(null);
                persistSession(null);
              }}
            />
          </div>
        )}
      </main>
    </div>
  );
}

createRoot(document.getElementById("root")!).render(<App />);
