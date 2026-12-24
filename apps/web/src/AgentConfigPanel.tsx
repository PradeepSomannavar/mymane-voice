import { useCallback, useEffect, useState } from "react";
import { RefreshCw, RotateCcw, SlidersHorizontal } from "lucide-react";
import type { AuthSession } from "./auth";

type ConfigRevision = {
  id: string | null;
  version: number;
  active: boolean;
  source: string;
  greeting: string;
  fallbackLanguage: "kn" | "en" | "hi" | "mr";
  officeVolume: number;
  voiceModel:
    | "bulbul:v3"
    | "bulbul:v4-flash"
    | "eleven_v3"
    | "eleven_flash_v2_5"
    | "eleven_multilingual_v2";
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

export function AgentConfigPanel({
  session,
  onOpenSignIn,
}: {
  session: AuthSession | null;
  onOpenSignIn?: () => void;
}) {
  const [tab, setTab] = useState<"leads" | "config">("leads");
  const [active, setActive] = useState<ConfigRevision | null>(null);
  const [revisions, setRevisions] = useState<ConfigRevision[]>([]);
  const [leads, setLeads] = useState<LeadItem[]>([]);
  const [greeting, setGreeting] = useState("");
  const [fallbackLanguage, setFallbackLanguage] =
    useState<ConfigRevision["fallbackLanguage"]>("kn");
  const [officeVolume, setOfficeVolume] = useState(0.06);
  const [voiceModel, setVoiceModel] =
    useState<ConfigRevision["voiceModel"]>("bulbul:v4-flash");
  const [voiceSpeaker, setVoiceSpeaker] = useState("chaitra_kn_conversation");
  const [statusMsg, setStatusMsg] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const isAdmin =
    session?.employee.role === "owner" || session?.employee.role === "manager";

  const refreshAll = useCallback(async () => {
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
        setVoiceModel(data.active.voiceModel);
        setVoiceSpeaker(data.active.voiceSpeaker);
      }
      if (lRes.ok) {
        const data = await lRes.json();
        setLeads(data.leads || []);
      }
    } catch {
      setError("Could not load AI configuration.");
    }
  }, [session]);

  useEffect(() => {
    void refreshAll();
  }, [refreshAll]);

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
          voice_model: voiceModel,
          voice_speaker: voiceSpeaker,
          voice_pace: active.voicePace,
          kannada_style: active.kannadaStyle,
          personality: active.personality,
          rules: active.rules,
        }),
      });
      const payload = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(payload.detail || "Publish failed.");
      setStatusMsg(`Published v${payload.active.version}.`);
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
      setStatusMsg(`Rolled back to v${payload.active.version}.`);
      await refreshAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Rollback failed.");
    }
  }

  if (!session) {
    return (
      <div className="page">
        <div className="card">
          <div className="empty-state">
            <SlidersHorizontal />
            <h3>Sign in to view leads &amp; AI settings</h3>
            <p>Review captured leads and manage Dhvani&apos;s live greeting.</p>
            {onOpenSignIn && (
              <button
                className="btn btn-primary"
                type="button"
                onClick={onOpenSignIn}
              >
                Sign in
              </button>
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
          <h1>AI &amp; Leads</h1>
          <p>{leads.length} captured lead(s)</p>
        </div>
        <div className="page-actions">
          <div className="seg">
            <button
              type="button"
              className={tab === "leads" ? "chosen" : ""}
              onClick={() => setTab("leads")}
            >
              Leads ({leads.length})
            </button>
            <button
              type="button"
              className={tab === "config" ? "chosen" : ""}
              onClick={() => setTab("config")}
            >
              Voice settings
            </button>
          </div>
          <button
            className="btn btn-secondary"
            type="button"
            onClick={() => void refreshAll()}
          >
            <RefreshCw />
            Refresh
          </button>
        </div>
      </div>

      {error && <div role="alert">{error}</div>}
      {statusMsg && <div className="alert-ok">{statusMsg}</div>}

      {tab === "leads" && (
        <div className="card">
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Intent</th>
                  <th>Property</th>
                  <th>Locality</th>
                  <th>Budget</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {leads.map((lead) => (
                  <tr key={lead.id}>
                    <td>
                      <span className="ws-badge ws-badge-accent">
                        {lead.intent}
                      </span>
                    </td>
                    <td>{lead.propertyType}</td>
                    <td>{lead.locality || "Belagavi"}</td>
                    <td>
                      {lead.amountInr
                        ? `₹${lead.amountInr.toLocaleString("en-IN")}`
                        : lead.rawExpression || "—"}
                    </td>
                    <td>
                      <span className="ws-badge">{lead.status}</span>
                    </td>
                  </tr>
                ))}
                {!leads.length && (
                  <tr>
                    <td colSpan={5}>
                      <div className="empty-state">
                        <h3>No leads yet</h3>
                        <p>
                          Leads captured by Dhvani appear here automatically.
                        </p>
                      </div>
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {tab === "config" && (
        <div className="page">
          {active && (
            <div className="card">
              <div className="card-head">
                <h3>Active voice profile</h3>
                <span className="ws-badge ws-badge-accent">
                  v{active.version} · {active.voiceModel}
                </span>
              </div>
              <form className="card-body" onSubmit={handlePublish}>
                <div className="ws-field">
                  <label>Opening greeting</label>
                  <textarea
                    className="ws-textarea"
                    required
                    rows={3}
                    disabled={!isAdmin || busy}
                    value={greeting}
                    onChange={(e) => setGreeting(e.target.value)}
                  />
                </div>
                <div className="form-row">
                  <div className="ws-field">
                    <label>Voice provider &amp; model</label>
                    <select
                      className="ws-select"
                      disabled={!isAdmin || busy}
                      value={voiceModel}
                      onChange={(e) => {
                        const next = e.target
                          .value as ConfigRevision["voiceModel"];
                        setVoiceModel(next);
                        if (
                          next.startsWith("eleven_") &&
                          voiceSpeaker.includes("_")
                        ) {
                          setVoiceSpeaker("90ipbRoKi4CpHXvKVtl0");
                        } else if (
                          next.startsWith("bulbul:") &&
                          !voiceSpeaker.includes("_")
                        ) {
                          setVoiceSpeaker("chaitra_kn_conversation");
                        }
                      }}
                    >
                      <option value="bulbul:v4-flash">
                        Sarvam · Bulbul v4 Flash (Kannada-first)
                      </option>
                      <option value="bulbul:v3">Sarvam · Bulbul v3</option>
                      <option value="eleven_v3">
                        ElevenLabs · Eleven v3 (Kannada + Multilingual)
                      </option>
                      <option value="eleven_flash_v2_5">
                        ElevenLabs · Flash v2.5 (EN / HI / MR)
                      </option>
                      <option value="eleven_multilingual_v2">
                        ElevenLabs · Multilingual v2 (EN / HI)
                      </option>
                    </select>
                  </div>
                  <div className="ws-field">
                    <label>
                      {voiceModel.startsWith("eleven_")
                        ? "ElevenLabs Voice ID"
                        : "Sarvam Speaker"}
                    </label>
                    <input
                      className="ws-input"
                      type="text"
                      required
                      disabled={!isAdmin || busy}
                      value={voiceSpeaker}
                      onChange={(e) => setVoiceSpeaker(e.target.value)}
                    />
                  </div>
                </div>
                <div className="form-row">
                  <div className="ws-field">
                    <label>Default language</label>
                    <select
                      className="ws-select"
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
                  </div>
                  <div className="ws-field">
                    <label>Room ambience (0–1)</label>
                    <input
                      className="ws-input"
                      type="number"
                      min={0}
                      max={1}
                      step={0.02}
                      disabled={!isAdmin || busy}
                      value={officeVolume}
                      onChange={(e) => setOfficeVolume(Number(e.target.value))}
                    />
                  </div>
                </div>
                {isAdmin && (
                  <div className="form-actions">
                    <button
                      className="btn btn-primary"
                      type="submit"
                      disabled={busy}
                    >
                      Publish revision
                    </button>
                  </div>
                )}
              </form>
            </div>
          )}

          {revisions.length > 0 && (
            <div className="card">
              <div className="card-head">
                <h3>Revision history ({revisions.length})</h3>
              </div>
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Version</th>
                      <th>Greeting</th>
                      <th>Status</th>
                      {isAdmin && <th>Action</th>}
                    </tr>
                  </thead>
                  <tbody>
                    {revisions.map((rev) => (
                      <tr key={rev.id || rev.version}>
                        <td>
                          <b>v{rev.version}</b>
                        </td>
                        <td>{rev.greeting.slice(0, 72)}</td>
                        <td>
                          <span
                            className={
                              rev.active
                                ? "ws-badge ws-badge-good"
                                : "ws-badge"
                            }
                          >
                            {rev.active ? "active" : "archived"}
                          </span>
                        </td>
                        {isAdmin && (
                          <td>
                            {!rev.active && rev.id && (
                              <button
                                type="button"
                                className="btn btn-secondary"
                                style={{ height: 30, fontSize: 12.5 }}
                                onClick={() =>
                                  void handleRollback(rev.id as string)
                                }
                              >
                                <RotateCcw />
                                Rollback
                              </button>
                            )}
                          </td>
                        )}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
