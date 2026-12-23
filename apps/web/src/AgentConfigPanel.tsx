import { useEffect, useState } from "react";
import type { AuthSession } from "./auth";

type ConfigRevision = {
  id: string | null;
  version: number;
  active: boolean;
  source: string;
  greeting: string;
  fallbackLanguage: "kn" | "en" | "hi" | "mr";
  officeVolume: number;
  voiceModel: "bulbul:v3" | "bulbul:v4-flash";
  voiceSpeaker: string;
  voicePace: number;
  kannadaStyle: string;
  personality: string;
  rules: string;
  createdAt: string | null;
};

type LeadItem = {
  id: string;
  intent: string;
  propertyType: string;
  locality: string;
  amountInr: number | null;
  rawExpression: string;
  status: string;
};

export function AgentConfigPanel({ session }: { session: AuthSession | null }) {
  const [active, setActive] = useState<ConfigRevision | null>(null);
  const [revisions, setRevisions] = useState<ConfigRevision[]>([]);
  const [leads, setLeads] = useState<LeadItem[]>([]);
  const [greeting, setGreeting] = useState("");
  const [fallbackLanguage, setFallbackLanguage] =
    useState<ConfigRevision["fallbackLanguage"]>("kn");
  const [officeVolume, setOfficeVolume] = useState(0.18);
  const [statusMsg, setStatusMsg] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const isAdmin =
    session?.employee.role === "owner" || session?.employee.role === "manager";

  async function refreshAll() {
    if (!session) return;
    setError("");
    const headers = { Authorization: `Bearer ${session.sessionToken}` };
    try {
      const [cRes, lRes] = await Promise.all([
        fetch("/api/agent-config", { headers }),
        fetch("/api/leads", { headers }),
      ]);
      if (cRes.ok) {
        const data = await cRes.json();
        setActive(data.active);
        setRevisions(data.revisions || []);
        setGreeting(data.active.greeting);
        setFallbackLanguage(data.active.fallbackLanguage);
        setOfficeVolume(data.active.officeVolume);
      }
      if (lRes.ok) {
        const data = await lRes.json();
        setLeads(data.leads || []);
      }
    } catch {
      setError("Could not load AI configuration.");
    }
  }

  useEffect(() => {
    void refreshAll();
  }, [session]);

  async function handlePublish(e: React.FormEvent) {
    e.preventDefault();
    if (!session || !active) return;
    setError("");
    setStatusMsg("");
    setBusy(true);
    try {
      const res = await fetch("/api/agent-config", {
        method: "PUT",
        headers: {
          Authorization: `Bearer ${session.sessionToken}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          greeting,
          fallback_language: fallbackLanguage,
          office_volume: officeVolume,
          voice_model: active.voiceModel,
          voice_speaker: active.voiceSpeaker,
          voice_pace: active.voicePace,
          kannada_style: active.kannadaStyle,
          personality: active.personality,
          rules: active.rules,
        }),
      });
      const payload = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(payload.detail || "Publish failed.");
      setStatusMsg(
        `Published revision v${payload.active.version}. New calls will use it immediately.`,
      );
      await refreshAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Publish failed.");
    } finally {
      setBusy(false);
    }
  }

  async function handleRollback(id: string) {
    if (!session) return;
    setError("");
    setStatusMsg("");
    try {
      const res = await fetch(`/api/agent-config/${id}/rollback`, {
        method: "POST",
        headers: { Authorization: `Bearer ${session.sessionToken}` },
      });
      const payload = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(payload.detail || "Rollback failed.");
      setStatusMsg(`Rolled back to revision v${payload.active.version}.`);
      await refreshAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Rollback failed.");
    }
  }

  if (!session) {
    return (
      <p>
        Sign in from <b>Employee sign in</b> to edit Dhvani&apos;s greeting,
        review AI revisions, and inspect captured leads.
      </p>
    );
  }

  return (
    <div style={{ display: "grid", gap: 14 }}>
      {error && <div role="alert">{error}</div>}
      {statusMsg && <p role="status">{statusMsg}</p>}
      {active && (
        <form onSubmit={handlePublish} style={{ display: "grid", gap: 8 }}>
          <h4>
            Active AI config · v{active.version} ({active.source})
          </h4>
          <label style={{ fontSize: 13 }}>
            Greeting
            <textarea
              required
              rows={2}
              disabled={!isAdmin || busy}
              value={greeting}
              onChange={(e) => setGreeting(e.target.value)}
            />
          </label>
          <div style={{ display: "flex", gap: 8 }}>
            <select
              disabled={!isAdmin || busy}
              value={fallbackLanguage}
              onChange={(e) =>
                setFallbackLanguage(
                  e.target.value as ConfigRevision["fallbackLanguage"],
                )
              }
            >
              <option value="kn">Kannada (kn)</option>
              <option value="en">English (en)</option>
              <option value="hi">Hindi (hi)</option>
              <option value="mr">Marathi (mr)</option>
            </select>
            <input
              type="number"
              min={0}
              max={1}
              step={0.02}
              disabled={!isAdmin || busy}
              value={officeVolume}
              onChange={(e) => setOfficeVolume(Number(e.target.value))}
            />
          </div>
          {isAdmin && (
            <button className="primary" type="submit" disabled={busy}>
              Publish revision
            </button>
          )}
        </form>
      )}
      {revisions.length > 0 && (
        <div style={{ display: "grid", gap: 6 }}>
          <h4>Revision history ({revisions.length})</h4>
          {revisions.map((rev) => (
            <div
              key={rev.id || rev.version}
              style={{
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
                padding: "6px 8px",
                border: "1px solid var(--border, #e2e8f0)",
                borderRadius: 4,
                fontSize: 13,
              }}
            >
              <span>
                <b>v{rev.version}</b> · {rev.greeting.slice(0, 48)}
                {rev.active ? " (active)" : ""}
              </span>
              {isAdmin && !rev.active && rev.id && (
                <button
                  type="button"
                  className="secondary"
                  onClick={() => void handleRollback(rev.id as string)}
                >
                  Rollback
                </button>
              )}
            </div>
          ))}
        </div>
      )}
      <div style={{ display: "grid", gap: 6 }}>
        <h4>Captured leads ({leads.length})</h4>
        {leads.map((lead) => (
          <div
            key={lead.id}
            style={{
              padding: "6px 8px",
              border: "1px solid var(--border, #e2e8f0)",
              borderRadius: 4,
              fontSize: 13,
            }}
          >
            <b>{lead.intent}</b> · {lead.propertyType} ·{" "}
            {lead.locality || "Belagavi"} ·{" "}
            {lead.amountInr
              ? `₹${lead.amountInr.toLocaleString("en-IN")}`
              : "—"}
          </div>
        ))}
        {!leads.length && <p>No leads captured yet.</p>}
      </div>
    </div>
  );
}
