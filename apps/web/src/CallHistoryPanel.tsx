import { useCallback, useEffect, useMemo, useState } from "react";
import {
  ArrowLeft,
  ChevronRight,
  Download,
  MessageSquareText,
  Play,
  RefreshCw,
  Trash2,
  Volume2,
} from "lucide-react";
import type { AuthSession } from "./auth";

type Line = { role: string; text: string; time: number };

type RecordingView = {
  id: string;
  contentType: string;
  durationSeconds: number;
  sizeBytes: number;
  captureStatus: string;
  consentStatus: string;
  ingestionStatus: string;
  retentionDays: number;
  expiresAt: string;
  deletedAt: string | null;
  expired: boolean;
  playable: boolean;
};

type LeadSummary = {
  id: string;
  intent: string;
  propertyType: string;
  locality: string;
  amountInr: number | null;
  bedrooms: number | null;
  rawExpression?: string;
  status: string;
};

type CustomerSummary = {
  id: string;
  displayName: string;
  phoneMasked: string;
  preferredLanguage?: string;
};

type ExtractedDetails = {
  caller_name?: string;
  call_type?: string;
  wants_to?: string;
  intent?: string;
  property_type?: string;
  details?: string;
  area?: string;
  budget?: string;
  budget_inr?: number | null;
  bedrooms?: number | null;
  how_soon?: string;
  callback_needed?: boolean;
  callback_reason?: string;
  request?: string;
  summary?: string;
};

type CallSummary = {
  id: string;
  roomName: string;
  direction: string;
  primaryLanguage: string;
  startedAt: string;
  endedAt: string;
  durationSeconds: number;
  turnCount: number;
  englishSummary: string;
  matchedPropertyIds: string[];
  transferOutcome: string;
  estimatedCostInr: number;
  callerPhone?: string | null;
  extracted?: ExtractedDetails | null;
  recording: RecordingView | null;
  lead?: LeadSummary | null;
  customer?: CustomerSummary | null;
};

type SpeakerTurn = {
  speaker: "caller" | "agent" | "staff";
  language: string;
  text: string;
  timestamp_sec: number;
};

type CallDetail = CallSummary & {
  turns: SpeakerTurn[];
  task: {
    id: string;
    kind: string;
    status: string;
    summary: string;
  } | null;
};

export type LocalSessionItem = {
  title: string;
  when: string;
  duration: number;
  lines: Line[];
};

type Props = {
  session: AuthSession | null;
  localSessions?: LocalSessionItem[];
  onOpenSignIn?: () => void;
};

type CategoryKey = "all" | "seeker" | "owner" | "other";

function fmtDateIst(iso: string): string {
  const d = new Date(iso);
  return d.toLocaleString("en-IN", {
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
}

function fmtDuration(sec: number): string {
  const s = Math.max(0, Math.round(sec));
  const m = Math.floor(s / 60);
  const rem = s % 60;
  return `${m}:${String(rem).padStart(2, "0")}`;
}

function fmtLen(sec: number): string {
  const s = Math.max(0, Math.round(sec));
  const m = Math.floor(s / 60);
  const rem = s % 60;
  return m ? `${m}m ${rem}s` : `${rem}s`;
}

function fmtInrShort(val: number | null | undefined): string {
  if (!val) return "—";
  if (val >= 10_000_000) return `₹${(val / 10_000_000).toFixed(2)} Cr`;
  if (val >= 100_000) return `₹${(val / 100_000).toFixed(1)} L`;
  return `₹${val.toLocaleString("en-IN")}`;
}

function intentCategory(intent?: string): CategoryKey {
  if (!intent) return "other";
  if (
    intent === "buy" ||
    intent === "rent" ||
    intent === "lease" ||
    intent === "pg"
  ) {
    return "seeker";
  }
  if (intent === "sell" || intent === "lease_offer") return "owner";
  return "other";
}

function intentLabel(intent?: string): string {
  switch (intent) {
    case "buy":
      return "Buy";
    case "rent":
      return "Rent";
    case "lease":
      return "Lease";
    case "pg":
      return "PG";
    case "sell":
      return "Sell";
    case "lease_offer":
      return "Rent out";
    default:
      return "Enquiry";
  }
}

function langName(code: string): string {
  switch (code.toLowerCase()) {
    case "kn":
      return "Kannada";
    case "mr":
      return "Marathi";
    case "hi":
      return "Hindi";
    default:
      return "English";
  }
}

export function CallHistoryPanel({
  session,
  localSessions = [],
  onOpenSignIn,
}: Props) {
  const [calls, setCalls] = useState<CallSummary[]>([]);
  const [selected, setSelected] = useState<CallDetail | null>(null);
  const [selectedLocal, setSelectedLocal] = useState<LocalSessionItem | null>(
    null,
  );
  const [category, setCategory] = useState<CategoryKey>("all");
  const [query, setQuery] = useState("");
  const [audioUrl, setAudioUrl] = useState("");
  const [playbackNote, setPlaybackNote] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [manageAudio, setManageAudio] = useState(false);
  const [checkedIds, setCheckedIds] = useState<Set<string>>(new Set());

  const isAdmin =
    session?.employee.role === "owner" || session?.employee.role === "manager";

  const loadCalls = useCallback(async () => {
    if (!session) return;
    setError("");
    setBusy(true);
    try {
      const res = await fetch("/api/calls?limit=300", {
        headers: { Authorization: `Bearer ${session.sessionToken}` },
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data.detail || `Failed to load calls (${res.status}).`);
      }
      setCalls(data.calls ?? []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load calls.");
    } finally {
      setBusy(false);
    }
  }, [session]);

  useEffect(() => {
    if (session) void loadCalls();
  }, [session, loadCalls]);

  async function openCall(callId: string) {
    if (!session) return;
    setAudioUrl("");
    setPlaybackNote("");
    setError("");
    setBusy(true);
    try {
      const res = await fetch(`/api/calls/${callId}`, {
        headers: { Authorization: `Bearer ${session.sessionToken}` },
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data.detail || `Failed to load call (${res.status}).`);
      }
      setSelected(data.call);
      window.scrollTo({ top: 0, behavior: "smooth" });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load call.");
    } finally {
      setBusy(false);
    }
  }

  async function requestPlayback(callId: string) {
    if (!session) return;
    setError("");
    setAudioUrl("");
    setPlaybackNote("");
    setBusy(true);
    try {
      const res = await fetch(`/api/calls/${callId}/recording/playback`, {
        method: "POST",
        headers: { Authorization: `Bearer ${session.sessionToken}` },
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data.detail || `Playback blocked (${res.status}).`);
      }
      if (data.streamUrl) {
        setAudioUrl(data.streamUrl);
      } else {
        setPlaybackNote(
          `Playback authorized (${data.contentType}, ${data.durationSeconds}s).`,
        );
      }
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Recording playback denied.",
      );
    } finally {
      setBusy(false);
    }
  }

  function selectAudioByPreset(
    preset: "all" | "last30" | "older30" | "older60" | "none",
  ) {
    if (preset === "none") {
      setCheckedIds(new Set());
      return;
    }
    const nowMs = Date.now();
    const dayMs = 86_400_000;
    const next = new Set<string>();
    for (const c of filteredCalls) {
      if (!c.recording?.playable) continue;
      const ageDays = (nowMs - new Date(c.startedAt).getTime()) / dayMs;
      if (
        preset === "all" ||
        (preset === "last30" && ageDays <= 30) ||
        (preset === "older30" && ageDays > 30) ||
        (preset === "older60" && ageDays > 60)
      ) {
        next.add(c.id);
      }
    }
    setCheckedIds(next);
  }

  function toggleChecked(callId: string) {
    setCheckedIds((prev) => {
      const next = new Set(prev);
      if (next.has(callId)) next.delete(callId);
      else next.add(callId);
      return next;
    });
  }

  const selectedAudioStats = useMemo(() => {
    let count = 0;
    let bytes = 0;
    for (const c of calls) {
      if (checkedIds.has(c.id) && c.recording?.playable) {
        count += 1;
        bytes += c.recording.sizeBytes || 0;
      }
    }
    return { count, mb: (bytes / (1024 * 1024)).toFixed(1) };
  }, [calls, checkedIds]);

  async function deleteSelectedRecordings() {
    if (!session || !selectedAudioStats.count) return;
    const ok = window.confirm(
      `Delete ${selectedAudioStats.count} audio recording(s) (${selectedAudioStats.mb} MB)? Transcripts, caller details, and Insights will be kept.`,
    );
    if (!ok) return;
    setError("");
    setMessage("");
    setBusy(true);
    try {
      const res = await fetch("/api/recordings/delete", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${session.sessionToken}`,
        },
        body: JSON.stringify({ callIds: Array.from(checkedIds) }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(
          data.detail || `Failed to delete recordings (${res.status}).`,
        );
      }
      const freedMb = ((data.freedBytes || 0) / (1024 * 1024)).toFixed(1);
      setMessage(
        `Deleted ${data.deletedCount} audio recording(s) (${freedMb} MB freed). Transcripts and caller details are kept.`,
      );
      setCheckedIds(new Set());
      await loadCalls();
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to delete recordings.",
      );
    } finally {
      setBusy(false);
    }
  }

  const counts = useMemo(() => {
    let seekers = 0;
    let owners = 0;
    let other = 0;
    for (const c of calls) {
      const cat = intentCategory(c.lead?.intent);
      if (cat === "seeker") seekers++;
      else if (cat === "owner") owners++;
      else other++;
    }
    return { total: calls.length, seekers, owners, other };
  }, [calls]);

  const filteredCalls = useMemo(() => {
    const q = query.trim().toLowerCase();
    return calls.filter((c) => {
      if (category !== "all" && intentCategory(c.lead?.intent) !== category) {
        return false;
      }
      if (!q) return true;
      return (
        (c.customer?.displayName || "").toLowerCase().includes(q) ||
        (c.customer?.phoneMasked || "").toLowerCase().includes(q) ||
        (c.lead?.locality || "").toLowerCase().includes(q) ||
        (c.lead?.propertyType || "").toLowerCase().includes(q) ||
        (c.englishSummary || "").toLowerCase().includes(q)
      );
    });
  }, [calls, category, query]);

  function downloadCsv() {
    const header = [
      "When (IST)",
      "Caller",
      "Phone",
      "Wants to",
      "Property",
      "Area",
      "Budget",
      "Callback",
      "Length",
      "Language",
      "Summary",
    ];
    const rows = filteredCalls.map((c) => [
      fmtDateIst(c.startedAt),
      c.customer?.displayName || "Caller",
      c.customer?.phoneMasked || "—",
      intentLabel(c.lead?.intent),
      c.lead
        ? `${c.lead.bedrooms ? `${c.lead.bedrooms} BHK ` : ""}${c.lead.propertyType}`
        : "—",
      c.lead?.locality || "—",
      c.lead?.amountInr ? fmtInrShort(c.lead.amountInr) : "—",
      c.transferOutcome === "none" ? "No" : "Yes",
      fmtLen(c.durationSeconds),
      langName(c.primaryLanguage),
      (c.englishSummary || "").replace(/\s+/g, " "),
    ]);
    const csv = [header, ...rows]
      .map((r) => r.map((v) => `"${String(v).replace(/"/g, '""')}"`).join(","))
      .join("\n");
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "mymane-calls.csv";
    a.click();
    URL.revokeObjectURL(url);
  }

  // Signed-out view (local session calls only)
  if (!session) {
    if (selectedLocal) {
      return (
        <div className="canvas-inner page">
          <div>
            <button
              type="button"
              className="btn btn-ghost"
              onClick={() => setSelectedLocal(null)}
            >
              <ArrowLeft />
              Back to calls
            </button>
          </div>
          <div className="card">
            <div className="card-head">
              <h3>{selectedLocal.title}</h3>
              <small>
                {selectedLocal.when} · {fmtLen(selectedLocal.duration)}
              </small>
            </div>
            <div className="chat-scroll">
              {selectedLocal.lines.map((line, i) => (
                <div
                  key={i}
                  className={`chat-msg ${line.role === "user" ? "caller" : "agent"}`}
                >
                  <div className="chat-meta">
                    <b>
                      {line.role === "user"
                        ? "Caller"
                        : line.role === "trial"
                          ? "Tool"
                          : "Dhvani"}
                    </b>
                    <span>{fmtDuration(line.time)}</span>
                  </div>
                  <div className="chat-bubble">{line.text}</div>
                </div>
              ))}
            </div>
          </div>
        </div>
      );
    }

    return (
      <div className="page">
        <div className="page-head">
          <div>
            <h1>Calls</h1>
            <p>
              Sign in to view all saved calls, caller details, and transcripts.
            </p>
          </div>
          {onOpenSignIn && (
            <button
              className="btn btn-primary"
              type="button"
              onClick={onOpenSignIn}
            >
              Owner sign in
            </button>
          )}
        </div>

        <div className="card">
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>When</th>
                  <th>Session</th>
                  <th>Turns</th>
                  <th>Length</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {localSessions.map((entry, idx) => (
                  <tr key={`${entry.title}-${entry.when}-${idx}`}>
                    <td>{entry.when}</td>
                    <td>
                      <b>{entry.title}</b>
                    </td>
                    <td>{entry.lines.length}</td>
                    <td>{fmtLen(entry.duration)}</td>
                    <td>
                      <button
                        type="button"
                        className="btn btn-ghost"
                        onClick={() => setSelectedLocal(entry)}
                      >
                        Transcript
                        <ChevronRight />
                      </button>
                    </td>
                  </tr>
                ))}
                {!localSessions.length && (
                  <tr>
                    <td colSpan={5}>
                      <div className="empty-state">
                        <MessageSquareText />
                        <h3>No calls in this tab yet</h3>
                        <p>
                          Start a call in Voice or sign in to view saved calls.
                        </p>
                      </div>
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    );
  }

  // Signed-in Level 2: Clean Call Summary + Full Transcript
  if (selected) {
    const needsCb = selected.transferOutcome !== "none";
    const propText = selected.lead
      ? `${selected.lead.bedrooms ? `${selected.lead.bedrooms} BHK ` : ""}${selected.lead.propertyType}`
      : "—";

    return (
      <div className="canvas-inner page">
        <div>
          <button
            type="button"
            className="btn btn-ghost"
            onClick={() => setSelected(null)}
          >
            <ArrowLeft />
            Back to calls
          </button>
        </div>

        <div className="page-head">
          <div>
            <h1>Call details</h1>
            <p>{fmtDateIst(selected.startedAt)} IST</p>
          </div>
          <span className="ws-badge ws-badge-accent">
            {langName(selected.primaryLanguage)}
          </span>
        </div>

        {error && <div role="alert">{error}</div>}
        {playbackNote && <div className="alert-ok">{playbackNote}</div>}

        <div className="card">
          <dl className="kv-list">
            <dt>When</dt>
            <dd>{fmtDateIst(selected.startedAt)} IST</dd>

            <dt>Caller</dt>
            <dd>
              {selected.callerPhone ||
                selected.customer?.phoneMasked ||
                selected.extracted?.caller_name ||
                selected.customer?.displayName ||
                "Caller"}
            </dd>

            <dt>Length</dt>
            <dd>{fmtLen(selected.durationSeconds)}</dd>

            <dt>Name</dt>
            <dd>
              {selected.extracted?.caller_name ||
                selected.customer?.displayName ||
                "—"}
            </dd>

            {selected.extracted?.call_type && (
              <>
                <dt>Call type</dt>
                <dd>{selected.extracted.call_type}</dd>
              </>
            )}

            {selected.extracted?.request && (
              <>
                <dt>Request</dt>
                <dd>{selected.extracted.request}</dd>
              </>
            )}

            <dt>Wants to</dt>
            <dd>
              {selected.extracted?.wants_to ||
                intentLabel(selected.lead?.intent)}
            </dd>

            <dt>Property type</dt>
            <dd>{selected.extracted?.property_type || propText}</dd>

            {selected.extracted?.details && (
              <>
                <dt>Details</dt>
                <dd>{selected.extracted.details}</dd>
              </>
            )}

            <dt>Area</dt>
            <dd>
              {selected.extracted?.area || selected.lead?.locality || "—"}
            </dd>

            <dt>Budget</dt>
            <dd>
              {selected.extracted?.budget ||
                fmtInrShort(selected.lead?.amountInr)}
            </dd>

            {selected.extracted?.how_soon && (
              <>
                <dt>How soon</dt>
                <dd>{selected.extracted.how_soon}</dd>
              </>
            )}

            <dt>Callback needed</dt>
            <dd>
              {needsCb || selected.extracted?.callback_needed ? "Yes" : "No"}
            </dd>

            {selected.extracted?.callback_reason && (
              <>
                <dt>Why</dt>
                <dd>{selected.extracted.callback_reason}</dd>
              </>
            )}

            <dt>Language</dt>
            <dd>{langName(selected.primaryLanguage)}</dd>

            {selected.matchedPropertyIds.length > 0 && (
              <>
                <dt>Matched listings</dt>
                <dd>{selected.matchedPropertyIds.join(", ")}</dd>
              </>
            )}

            <dt>Summary</dt>
            <dd>
              {selected.extracted?.summary || selected.englishSummary || "—"}
            </dd>

            {selected.recording && (
              <>
                <dt>Recording</dt>
                <dd>
                  {audioUrl ? (
                    <div
                      style={{
                        display: "flex",
                        alignItems: "center",
                        gap: 10,
                        flexWrap: "wrap",
                      }}
                    >
                      <audio
                        controls
                        autoPlay
                        src={audioUrl}
                        style={{ height: 34, width: 320, maxWidth: "100%" }}
                      />
                      <a
                        className="btn btn-secondary"
                        style={{ height: 32, fontSize: 12 }}
                        href={audioUrl}
                        download={`${selected.roomName}.wav`}
                      >
                        <Download />
                        Download
                      </a>
                    </div>
                  ) : (
                    <button
                      className="btn btn-secondary"
                      style={{ height: 32, fontSize: 12 }}
                      type="button"
                      disabled={busy || selected.recording.expired}
                      onClick={() => void requestPlayback(selected.id)}
                    >
                      <Play />
                      {selected.recording.expired
                        ? "Expired (90-day policy)"
                        : `Play recording (${fmtLen(selected.recording.durationSeconds)})`}
                    </button>
                  )}
                </dd>
              </>
            )}
          </dl>
        </div>

        <div className="card">
          <div className="card-head">
            <h3>
              <MessageSquareText />
              Transcript
              <span className="ws-badge">{selected.turns.length}</span>
            </h3>
          </div>
          <div className="chat-scroll">
            {selected.turns.map((turn, idx) => (
              <div
                key={idx}
                className={`chat-msg ${turn.speaker === "caller" ? "caller" : "agent"}`}
              >
                <div className="chat-meta">
                  <b>
                    {turn.speaker === "caller"
                      ? selected.customer?.displayName || "Caller"
                      : turn.speaker === "staff"
                        ? "Staff"
                        : "Dhvani"}
                  </b>
                  <span>{fmtDuration(turn.timestamp_sec)}</span>
                </div>
                <div className="chat-bubble">{turn.text}</div>
              </div>
            ))}
            {!selected.turns.length && (
              <div className="empty-state">
                <MessageSquareText />
                <h3>No transcript turns stored</h3>
              </div>
            )}
          </div>
        </div>
      </div>
    );
  }

  // Signed-in Level 1: Clean Full-Width Calls Table
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>Calls</h1>
          <p>{calls.length} recorded call(s)</p>
        </div>
        <div className="page-actions">
          <input
            className="ws-input"
            style={{ width: 220 }}
            type="search"
            placeholder="Search caller, area, summary…"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
          <button
            className="btn btn-secondary"
            type="button"
            disabled={busy}
            onClick={() => void loadCalls()}
          >
            <RefreshCw />
            Refresh
          </button>
          <button
            className="btn btn-secondary"
            type="button"
            disabled={!filteredCalls.length}
            onClick={downloadCsv}
          >
            <Download />
            CSV
          </button>
          {isAdmin && (
            <button
              className={manageAudio ? "btn btn-primary" : "btn btn-ghost"}
              type="button"
              disabled={busy}
              onClick={() => {
                setManageAudio((v) => !v);
                setCheckedIds(new Set());
              }}
            >
              <Trash2 />
              {manageAudio ? "Done" : "Manage audio"}
            </button>
          )}
        </div>
      </div>

      {error && <div role="alert">{error}</div>}
      {message && <div className="alert-ok">{message}</div>}

      {isAdmin && manageAudio && (
        <div
          className="card"
          style={{
            padding: "12px 16px",
            display: "flex",
            flexWrap: "wrap",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 12,
          }}
        >
          <div
            style={{
              display: "flex",
              flexWrap: "wrap",
              alignItems: "center",
              gap: 8,
            }}
          >
            <small style={{ color: "var(--muted)", marginRight: 4 }}>
              Select audio:
            </small>
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() => selectAudioByPreset("last30")}
            >
              Last 30 days
            </button>
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() => selectAudioByPreset("older30")}
            >
              Older than 30 days
            </button>
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() => selectAudioByPreset("older60")}
            >
              Older than 60 days
            </button>
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() => selectAudioByPreset("all")}
            >
              All with audio
            </button>
            {checkedIds.size > 0 && (
              <button
                type="button"
                className="btn btn-ghost"
                onClick={() => selectAudioByPreset("none")}
              >
                Clear
              </button>
            )}
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <small style={{ color: "var(--muted)" }}>
              {selectedAudioStats.count
                ? `${selectedAudioStats.count} selected (${selectedAudioStats.mb} MB)`
                : "Transcripts & details stay saved"}
            </small>
            <button
              type="button"
              className="btn btn-primary"
              disabled={busy || selectedAudioStats.count === 0}
              onClick={() => void deleteSelectedRecordings()}
            >
              <Trash2 />
              Delete audio
            </button>
          </div>
        </div>
      )}

      <div className="card">
        <div className="card-head">
          <div className="seg">
            {(
              [
                ["all", `All (${counts.total})`],
                ["seeker", `Buy or rent (${counts.seekers})`],
                ["owner", `List property (${counts.owners})`],
                ["other", `Other (${counts.other})`],
              ] as const
            ).map(([id, label]) => (
              <button
                key={id}
                type="button"
                className={category === id ? "chosen" : ""}
                onClick={() => setCategory(id)}
              >
                {label}
              </button>
            ))}
          </div>
        </div>

        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                {isAdmin && manageAudio && <th style={{ width: 34 }} />}
                <th>When (IST)</th>
                <th>Caller</th>
                <th>Wants to</th>
                <th>Property</th>
                <th>Area</th>
                <th>Budget</th>
                <th>Callback</th>
                <th>Length</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {filteredCalls.map((c) => {
                const needsCb =
                  c.transferOutcome !== "none" ||
                  Boolean(c.extracted?.callback_needed);
                const callerDisplay =
                  c.extracted?.caller_name ||
                  c.customer?.displayName ||
                  "Caller";
                const phoneSub = c.callerPhone || c.customer?.phoneMasked;
                return (
                  <tr
                    key={c.id}
                    style={{ cursor: "pointer" }}
                    onClick={() =>
                      isAdmin && manageAudio
                        ? c.recording?.playable && toggleChecked(c.id)
                        : void openCall(c.id)
                    }
                  >
                    {isAdmin && manageAudio && (
                      <td onClick={(e) => e.stopPropagation()}>
                        <input
                          type="checkbox"
                          disabled={!c.recording?.playable}
                          checked={checkedIds.has(c.id)}
                          onChange={() => toggleChecked(c.id)}
                          aria-label={`Select recording for ${callerDisplay}`}
                        />
                      </td>
                    )}
                    <td style={{ whiteSpace: "nowrap" }}>
                      {fmtDateIst(c.startedAt)}
                    </td>
                    <td>
                      <b>{callerDisplay}</b>
                      {phoneSub && (
                        <div>
                          <small>{phoneSub}</small>
                        </div>
                      )}
                    </td>
                    <td>
                      <span className="ws-badge ws-badge-accent">
                        {c.extracted?.wants_to || intentLabel(c.lead?.intent)}
                      </span>
                    </td>
                    <td>
                      {c.extracted?.property_type ||
                        (c.lead
                          ? `${c.lead.bedrooms ? `${c.lead.bedrooms} BHK ` : ""}${c.lead.propertyType}`
                          : "—")}
                    </td>
                    <td>{c.extracted?.area || c.lead?.locality || "—"}</td>
                    <td>
                      {c.extracted?.budget || fmtInrShort(c.lead?.amountInr)}
                    </td>
                    <td>
                      {needsCb ? (
                        <span className="ws-badge ws-badge-good">Yes</span>
                      ) : (
                        <small>—</small>
                      )}
                    </td>
                    <td style={{ whiteSpace: "nowrap" }}>
                      <span
                        style={{
                          display: "inline-flex",
                          alignItems: "center",
                          gap: 6,
                        }}
                      >
                        {fmtLen(c.durationSeconds)}
                        {c.recording?.playable && (
                          <span
                            title="Audio recording saved"
                            style={{
                              display: "inline-flex",
                              color: "var(--muted)",
                            }}
                          >
                            <Volume2 size={14} />
                          </span>
                        )}
                      </span>
                    </td>
                    <td>
                      <button
                        type="button"
                        className="btn btn-ghost"
                        onClick={(e) => {
                          e.stopPropagation();
                          void openCall(c.id);
                        }}
                      >
                        Transcript
                        <ChevronRight />
                      </button>
                    </td>
                  </tr>
                );
              })}
              {!filteredCalls.length && (
                <tr>
                  <td colSpan={isAdmin && manageAudio ? 10 : 9}>
                    <div className="empty-state">
                      <MessageSquareText />
                      <h3>No calls match</h3>
                      <p>
                        Start a live call in Voice to see caller details and
                        transcripts here automatically.
                      </p>
                    </div>
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
