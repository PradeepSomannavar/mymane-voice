import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Clock3,
  Headphones,
  IndianRupee,
  MessageSquareText,
  RefreshCw,
  ShieldCheck,
  Trash2,
} from "lucide-react";
import type { AuthSession } from "./auth";
import type { Line } from "./trial";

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
  recording: RecordingView | null;
};

type SpeakerTurn = {
  speaker: "caller" | "agent" | "staff";
  language: string;
  text: string;
  timestamp_sec: number;
};

type CallDetail = CallSummary & {
  turns: SpeakerTurn[];
  usage: {
    stt_seconds?: number;
    tts_chars?: number;
    llm_input_tokens?: number;
    llm_output_tokens?: number;
  };
  lead: {
    id: string;
    intent: string;
    propertyType: string;
    locality: string;
    amountInr: number | null;
    bedrooms: number | null;
    status: string;
  } | null;
  customer: {
    id: string;
    displayName: string;
    phoneMasked: string;
    preferredLanguage: string;
  } | null;
  task: {
    id: string;
    kind: string;
    status: string;
    summary: string;
  } | null;
  handledBy: {
    id: string;
    fullName: string;
    role: string;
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
  initialCallId?: string;
  onOpenSignIn?: () => void;
};

function fmtDuration(sec: number): string {
  const s = Math.max(0, Math.round(sec));
  const m = Math.floor(s / 60);
  const rem = s % 60;
  return `${m}:${String(rem).padStart(2, "0")}`;
}

function outcomeBadgeClass(outcome: string): string {
  if (outcome === "transferred") return "ws-badge ws-badge-good";
  if (outcome === "callback_scheduled" || outcome === "busy_fallback") {
    return "ws-badge ws-badge-warn";
  }
  return "ws-badge";
}

function outcomeLabel(outcome: string): string {
  switch (outcome) {
    case "transferred":
      return "Transferred";
    case "callback_scheduled":
      return "Callback";
    case "busy_fallback":
      return "Busy fallback";
    case "failed":
      return "Failed";
    default:
      return "Completed";
  }
}

export function CallHistoryPanel({
  session,
  localSessions = [],
  initialCallId = "",
  onOpenSignIn,
}: Props) {
  const [calls, setCalls] = useState<CallSummary[]>([]);
  const [selectedId, setSelectedId] = useState<string>(initialCallId);
  const [selected, setSelected] = useState<CallDetail | null>(null);
  const [detailTab, setDetailTab] = useState<"transcript" | "summary">(
    "transcript",
  );
  const [localIdx, setLocalIdx] = useState<number>(0);
  const [outcomeFilter, setOutcomeFilter] = useState("");
  const [query, setQuery] = useState("");
  const [playbackNote, setPlaybackNote] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const isAdmin =
    session?.employee.role === "owner" || session?.employee.role === "manager";

  const openCall = useCallback(
    async (callId: string) => {
      if (!session || !callId) return;
      setSelectedId(callId);
      setPlaybackNote("");
      setError("");
      try {
        const res = await fetch(`/api/calls/${callId}`, {
          headers: { Authorization: `Bearer ${session.sessionToken}` },
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) {
          throw new Error(
            data.detail || `Failed to load call (${res.status}).`,
          );
        }
        setSelected(data.call);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load call.");
      }
    },
    [session],
  );

  const loadCalls = useCallback(async () => {
    if (!session) return;
    setError("");
    setBusy(true);
    const qs = outcomeFilter
      ? `?transfer_outcome=${encodeURIComponent(outcomeFilter)}`
      : "";
    try {
      const res = await fetch(`/api/calls${qs}`, {
        headers: { Authorization: `Bearer ${session.sessionToken}` },
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data.detail || `Failed to load calls (${res.status}).`);
      }
      const list: CallSummary[] = data.calls ?? [];
      setCalls(list);
      if (list.length > 0) {
        const keep = list.some((c) => c.id === selectedId)
          ? selectedId
          : list[0].id;
        await openCall(keep);
      } else {
        setSelected(null);
        setSelectedId("");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load calls.");
    } finally {
      setBusy(false);
    }
  }, [session, outcomeFilter, selectedId, openCall]);

  useEffect(() => {
    if (session && initialCallId && initialCallId !== selectedId) {
      void openCall(initialCallId);
    }
  }, [session, initialCallId]);

  useEffect(() => {
    if (session) {
      void loadCalls();
    }
  }, [session, outcomeFilter]);

  const filteredCalls = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return calls;
    return calls.filter(
      (c) =>
        c.roomName.toLowerCase().includes(q) ||
        c.englishSummary.toLowerCase().includes(q) ||
        c.matchedPropertyIds.some((id) => id.toLowerCase().includes(q)),
    );
  }, [calls, query]);

  async function requestPlayback(callId: string) {
    if (!session) return;
    setError("");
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
      setPlaybackNote(
        `Playback authorized (${data.contentType}, ${data.durationSeconds}s). Expires ${new Date(data.expiresAt).toLocaleTimeString()}.`,
      );
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Recording playback denied.",
      );
    } finally {
      setBusy(false);
    }
  }

  async function runExpirySweep() {
    if (!session) return;
    setError("");
    setMessage("");
    setBusy(true);
    try {
      const res = await fetch("/api/recordings/expire", {
        method: "POST",
        headers: { Authorization: `Bearer ${session.sessionToken}` },
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data.detail || `Expiry sweep failed (${res.status}).`);
      }
      setMessage(
        `Retention sweep complete: purged ${data.purgedCount} expired recording(s).`,
      );
      await loadCalls();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Expiry sweep failed.");
    } finally {
      setBusy(false);
    }
  }

  if (!session) {
    const activeLocal = localSessions[localIdx] ?? null;
    return (
      <div className="page">
        <div className="page-head">
          <div>
            <h1>Call history</h1>
            <p>Sign in to view saved calls, summaries, and recordings.</p>
          </div>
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

        <div className="inbox-shell">
          <div className="card inbox-pane">
            <div className="card-head">
              <h3>This session ({localSessions.length})</h3>
            </div>
            <div className="inbox-list">
              {localSessions.map((entry, idx) => (
                <button
                  key={`${entry.title}-${entry.when}-${idx}`}
                  type="button"
                  className={`inbox-item ${idx === localIdx ? "selected" : ""}`}
                  onClick={() => setLocalIdx(idx)}
                >
                  <div className="inbox-top">
                    <span className="inbox-title">{entry.title}</span>
                    <span className="ws-badge">
                      {fmtDuration(entry.duration)}
                    </span>
                  </div>
                  <div className="inbox-meta">
                    <span>{entry.when}</span>
                    <span>· {entry.lines.length} turns</span>
                  </div>
                </button>
              ))}
              {!localSessions.length && (
                <div className="empty-state">
                  <MessageSquareText />
                  <h3>No calls yet</h3>
                  <p>Run a call in Voice or sign in for saved history.</p>
                </div>
              )}
            </div>
          </div>

          <div className="card detail-pane">
            {activeLocal ? (
              <>
                <div className="card-head">
                  <div>
                    <h3>{activeLocal.title}</h3>
                    <small>
                      {activeLocal.when} · {fmtDuration(activeLocal.duration)}
                    </small>
                  </div>
                  <span className="ws-badge">Local only</span>
                </div>
                <div className="chat-scroll">
                  {activeLocal.lines.map((line, i) => (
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
              </>
            ) : (
              <div className="empty-state">
                <Headphones />
                <h3>Select a call</h3>
                <p>Sign in to inspect saved transcripts and summaries.</p>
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
          <h1>Call history</h1>
          <p>{calls.length} saved call(s)</p>
        </div>
        <div className="page-actions">
          <button
            className="btn btn-secondary"
            type="button"
            disabled={busy}
            onClick={() => void loadCalls()}
          >
            <RefreshCw />
            Refresh
          </button>
          {isAdmin && (
            <button
              className="btn btn-secondary"
              type="button"
              disabled={busy}
              onClick={() => void runExpirySweep()}
            >
              <Trash2 />
              Purge expired
            </button>
          )}
        </div>
      </div>

      {error && <div role="alert">{error}</div>}
      {message && <div className="alert-ok">{message}</div>}

      <div className="inbox-shell">
        <div className="card inbox-pane">
          <div className="inbox-filters">
            <input
              className="ws-input"
              type="search"
              placeholder="Search calls…"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
            <select
              className="ws-select"
              value={outcomeFilter}
              onChange={(e) => setOutcomeFilter(e.target.value)}
            >
              <option value="">All outcomes</option>
              <option value="transferred">Transferred</option>
              <option value="callback_scheduled">Callback</option>
              <option value="busy_fallback">Busy fallback</option>
              <option value="none">Completed</option>
            </select>
          </div>

          <div className="inbox-list">
            {filteredCalls.map((c) => (
              <button
                key={c.id}
                type="button"
                className={`inbox-item ${c.id === selectedId ? "selected" : ""}`}
                onClick={() => void openCall(c.id)}
              >
                <div className="inbox-top">
                  <span className="inbox-title">{c.roomName}</span>
                  <span className={outcomeBadgeClass(c.transferOutcome)}>
                    {outcomeLabel(c.transferOutcome)}
                  </span>
                </div>
                <span className="inbox-preview">
                  {c.englishSummary || "No summary recorded."}
                </span>
                <div className="inbox-meta">
                  <span className="ws-badge ws-badge-accent">
                    {c.primaryLanguage.toUpperCase()}
                  </span>
                  <span>{fmtDuration(c.durationSeconds)}</span>
                  <span>· {c.turnCount} turns</span>
                </div>
              </button>
            ))}
            {!filteredCalls.length && (
              <div className="empty-state">
                <MessageSquareText />
                <h3>No calls found</h3>
                <p>Complete a call in Voice to see it listed here.</p>
              </div>
            )}
          </div>
        </div>

        <div className="card detail-pane">
          {selected ? (
            <>
              <div className="card-head">
                <div>
                  <h3>{selected.roomName}</h3>
                  <small>
                    {new Date(selected.startedAt).toLocaleString()} ·{" "}
                    {fmtDuration(selected.durationSeconds)} · ₹
                    {selected.estimatedCostInr.toFixed(2)}
                  </small>
                </div>
                <div className="seg">
                  <button
                    type="button"
                    className={detailTab === "transcript" ? "chosen" : ""}
                    onClick={() => setDetailTab("transcript")}
                  >
                    Transcript
                  </button>
                  <button
                    type="button"
                    className={detailTab === "summary" ? "chosen" : ""}
                    onClick={() => setDetailTab("summary")}
                  >
                    Summary &amp; Audio
                  </button>
                </div>
              </div>

              {detailTab === "transcript" ? (
                <div className="chat-scroll">
                  {selected.turns.map((turn, idx) => (
                    <div
                      key={idx}
                      className={`chat-msg ${turn.speaker === "caller" ? "caller" : "agent"}`}
                    >
                      <div className="chat-meta">
                        <b>
                          {turn.speaker === "caller"
                            ? "Caller"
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
                      <h3>No transcript stored</h3>
                    </div>
                  )}
                </div>
              ) : (
                <div className="summary-grid">
                  <div className="info-box full">
                    <h4>English summary</h4>
                    <p>{selected.englishSummary || "—"}</p>
                  </div>

                  <div className="info-box">
                    <h4>Call details</h4>
                    <div className="inbox-meta">
                      <span className="ws-badge ws-badge-accent">
                        {selected.primaryLanguage.toUpperCase()}
                      </span>
                      <span className={outcomeBadgeClass(selected.transferOutcome)}>
                        {outcomeLabel(selected.transferOutcome)}
                      </span>
                      <span className="ws-badge">
                        <Clock3 />
                        {fmtDuration(selected.durationSeconds)}
                      </span>
                      <span className="ws-badge">
                        <IndianRupee />
                        {selected.estimatedCostInr.toFixed(2)}
                      </span>
                    </div>
                  </div>

                  <div className="info-box">
                    <h4>Matched listings</h4>
                    {selected.matchedPropertyIds.length ? (
                      <div className="form-actions">
                        {selected.matchedPropertyIds.map((ref) => (
                          <span key={ref} className="ws-badge ws-badge-accent">
                            {ref}
                          </span>
                        ))}
                      </div>
                    ) : (
                      <small>None matched</small>
                    )}
                  </div>

                  {selected.lead && (
                    <div className="info-box">
                      <h4>Captured lead</h4>
                      <b>
                        {selected.lead.intent.toUpperCase()} ·{" "}
                        {selected.lead.propertyType}
                      </b>
                      <small>
                        {selected.lead.locality || "Belagavi"}
                        {selected.lead.bedrooms
                          ? ` · ${selected.lead.bedrooms} BHK`
                          : ""}
                        {selected.lead.amountInr
                          ? ` · ₹${selected.lead.amountInr.toLocaleString("en-IN")}`
                          : ""}
                      </small>
                    </div>
                  )}

                  {selected.task && (
                    <div className="info-box">
                      <h4>Follow-up task</h4>
                      <div className="form-actions">
                        <span className="ws-badge ws-badge-warn">
                          {selected.task.kind}
                        </span>
                        <span className="ws-badge">{selected.task.status}</span>
                      </div>
                      <p>{selected.task.summary}</p>
                    </div>
                  )}

                  <div className="info-box full">
                    <h4>Private recording</h4>
                    {playbackNote && (
                      <div className="alert-ok">{playbackNote}</div>
                    )}
                    {selected.recording ? (
                      <div className="page-head">
                        <div>
                          <p>
                            {selected.recording.expired
                              ? "Expired / purged (90-day policy)"
                              : selected.recording.playable
                                ? "Encrypted in private storage"
                                : selected.recording.captureStatus}
                          </p>
                          <small>
                            Expires{" "}
                            {new Date(
                              selected.recording.expiresAt,
                            ).toLocaleDateString()}
                          </small>
                        </div>
                        <button
                          className="btn btn-secondary"
                          type="button"
                          disabled={busy || selected.recording.expired}
                          onClick={() => void requestPlayback(selected.id)}
                        >
                          <ShieldCheck />
                          Authorize playback
                        </button>
                      </div>
                    ) : (
                      <small>No recording attached.</small>
                    )}
                  </div>
                </div>
              )}
            </>
          ) : (
            <div className="empty-state">
              <Headphones />
              <h3>Select a call</h3>
              <p>Pick a call on the left to read its transcript or summary.</p>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
