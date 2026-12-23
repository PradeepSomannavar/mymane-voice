import { useCallback, useEffect, useState } from "react";
import type { AuthSession } from "./auth";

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

type Props = {
  session: AuthSession | null;
};

export function CallHistoryPanel({ session }: Props) {
  const [calls, setCalls] = useState<CallSummary[]>([]);
  const [selected, setSelected] = useState<CallDetail | null>(null);
  const [outcomeFilter, setOutcomeFilter] = useState("");
  const [playbackNote, setPlaybackNote] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const isAdmin =
    session?.employee.role === "owner" || session?.employee.role === "manager";

  const loadCalls = useCallback(async () => {
    if (!session) return;
    setError("");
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
      setCalls(data.calls ?? []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load calls.");
    }
  }, [session, outcomeFilter]);

  useEffect(() => {
    void loadCalls();
  }, [loadCalls]);

  async function openCall(callId: string) {
    if (!session) return;
    setError("");
    setPlaybackNote("");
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
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load call.");
    } finally {
      setBusy(false);
    }
  }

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
        `Private playback authorized (${data.contentType}, ${data.durationSeconds}s). Grant expires at ${new Date(data.expiresAt).toLocaleTimeString()}.`,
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
        `90-day retention sweep complete: purged ${data.purgedCount} expired recording(s).`,
      );
      await loadCalls();
      if (selected) {
        await openCall(selected.id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Expiry sweep failed.");
    } finally {
      setBusy(false);
    }
  }

  if (!session) {
    return (
      <div className="dash">
        <p>
          Sign in from <b>Employee sign in</b> to review persisted call history,
          English summaries, usage costs, and private recordings.
        </p>
      </div>
    );
  }

  if (selected) {
    return (
      <div className="dash">
        <button
          className="secondary"
          type="button"
          onClick={() => {
            setSelected(null);
            setPlaybackNote("");
            setError("");
          }}
        >
          ← All calls
        </button>

        {error && <p className="dash-error">{error}</p>}
        {playbackNote && <p className="dash-ok">{playbackNote}</p>}

        <h4>{selected.roomName}</h4>
        <p>
          {selected.primaryLanguage.toUpperCase()} · {selected.durationSeconds}s
          · Outcome: <b>{selected.transferOutcome}</b> · Est. cost:{" "}
          <b>₹{selected.estimatedCostInr.toFixed(2)}</b>
        </p>

        {selected.englishSummary && (
          <div className="dash-row">
            <span>
              <b>English summary</b>
              <small>{selected.englishSummary}</small>
            </span>
          </div>
        )}

        {selected.matchedPropertyIds.length > 0 && (
          <p>
            Matched listings:{" "}
            <code>{selected.matchedPropertyIds.join(", ")}</code>
          </p>
        )}

        {selected.lead && (
          <div className="dash-row">
            <span>
              <b>
                Lead ({selected.lead.intent} · {selected.lead.propertyType})
              </b>
              <small>
                {selected.lead.locality || "Belagavi"}
                {selected.lead.bedrooms
                  ? ` · ${selected.lead.bedrooms} BHK`
                  : ""}
                {selected.lead.amountInr
                  ? ` · ₹${selected.lead.amountInr.toLocaleString("en-IN")}`
                  : ""}
                {" · "}
                {selected.lead.status}
              </small>
            </span>
          </div>
        )}

        {selected.task && (
          <div className="dash-row">
            <span>
              <b>
                Follow-up ({selected.task.kind} · {selected.task.status})
              </b>
              <small>{selected.task.summary}</small>
            </span>
          </div>
        )}

        {selected.handledBy && (
          <p>
            Handled by <b>{selected.handledBy.fullName}</b> (
            {selected.handledBy.role})
          </p>
        )}

        <h4>Private recording</h4>
        {selected.recording ? (
          <div className="dash-row">
            <span>
              <b>
                {selected.recording.expired
                  ? "Expired / purged"
                  : selected.recording.playable
                    ? "Ready for private playback"
                    : selected.recording.captureStatus}
              </b>
              <small>
                Retention: {selected.recording.retentionDays}d · Expires{" "}
                {new Date(selected.recording.expiresAt).toLocaleDateString()}
              </small>
            </span>
            <button
              className="secondary"
              type="button"
              disabled={busy || selected.recording.expired}
              onClick={() => void requestPlayback(selected.id)}
            >
              Authorize playback
            </button>
          </div>
        ) : (
          <p>No recording attached to this call.</p>
        )}

        <h4>Original speaker turns ({selected.turns.length})</h4>
        <div className="dash-list">
          {selected.turns.map((t, i) => (
            <div className="dash-row" key={i}>
              <span>
                <b>
                  {t.speaker} ({t.language.toUpperCase()})
                </b>
                <small>{t.text}</small>
              </span>
            </div>
          ))}
          {!selected.turns.length && <p>No transcript turns stored.</p>}
        </div>
      </div>
    );
  }

  return (
    <div className="dash">
      <div className="dash-tabs">
        <select
          value={outcomeFilter}
          onChange={(e) => setOutcomeFilter(e.target.value)}
        >
          <option value="">All outcomes</option>
          <option value="transferred">Transferred</option>
          <option value="callback_scheduled">Callback scheduled</option>
          <option value="busy_fallback">Busy fallback</option>
          <option value="none">No transfer</option>
        </select>
        {isAdmin && (
          <button
            className="secondary"
            type="button"
            disabled={busy}
            onClick={() => void runExpirySweep()}
          >
            Run 90-day expiry sweep
          </button>
        )}
      </div>

      {error && <p className="dash-error">{error}</p>}
      {message && <p className="dash-ok">{message}</p>}

      <div className="dash-list">
        {calls.map((c) => (
          <button
            key={c.id}
            type="button"
            className="option"
            onClick={() => void openCall(c.id)}
          >
            <span>
              {c.roomName} · {c.primaryLanguage.toUpperCase()} ·{" "}
              {c.durationSeconds}s · ₹{c.estimatedCostInr.toFixed(2)}
              <small>
                {c.transferOutcome} · {c.englishSummary || "No summary"}
              </small>
            </span>
          </button>
        ))}
        {!calls.length && <p>No persisted calls recorded yet.</p>}
      </div>
    </div>
  );
}
