import { useCallback, useEffect, useMemo, useState } from "react";
import {
  ChevronRight,
  Download,
  Headphones,
  Phone,
  RefreshCw,
  Settings2,
} from "lucide-react";
import type { AuthSession } from "./auth";
import type { Status } from "./trial";

type ExtendedStatus = Status & {
  ttsProvider?: string;
  sttProvider?: string;
};

type CallRow = {
  id: string;
  roomName: string;
  primaryLanguage: string;
  startedAt: string;
  durationSeconds: number;
  turnCount: number;
  englishSummary: string;
  transferOutcome: string;
  estimatedCostInr: number;
  lead?: {
    id: string;
    intent: string;
    propertyType: string;
    locality: string;
    amountInr: number | null;
    bedrooms: number | null;
    rawExpression: string;
    status: string;
  } | null;
  customer?: {
    id: string;
    displayName: string;
    phoneMasked: string;
  } | null;
};

type Props = {
  session: AuthSession | null;
  status?: ExtendedStatus;
  onRefreshStatus: () => void;
  onOpenVoice: (live: boolean) => void;
  onOpenCall: (callId: string) => void;
  onOpenConfig: () => void;
  onOpenSignIn: () => void;
  onOpenConnections: () => void;
};

type RangeKey = "7d" | "30d" | "90d" | "all";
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
  if (intent === "buy" || intent === "rent" || intent === "lease" || intent === "pg") {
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

export function OwnerDashboard({
  session,
  status,
  onRefreshStatus,
  onOpenVoice,
  onOpenCall,
  onOpenConfig,
  onOpenSignIn,
  onOpenConnections,
}: Props) {
  const [calls, setCalls] = useState<CallRow[]>([]);
  const [range, setRange] = useState<RangeKey>("30d");
  const [category, setCategory] = useState<CategoryKey>("all");
  const [loading, setLoading] = useState(false);

  const loadCalls = useCallback(async () => {
    if (!session) return;
    setLoading(true);
    try {
      const res = await fetch("/api/calls?limit=100", {
        headers: { Authorization: `Bearer ${session.sessionToken}` },
      });
      if (res.ok) {
        const data = await res.json();
        setCalls(data.calls || []);
      }
    } finally {
      setLoading(false);
    }
  }, [session]);

  useEffect(() => {
    void loadCalls();
  }, [loadCalls]);

  const rangedCalls = useMemo(() => {
    if (range === "all") return calls;
    const days = range === "7d" ? 7 : range === "30d" ? 30 : 90;
    const cutoff = Date.now() - days * 86_400_000;
    return calls.filter((c) => new Date(c.startedAt).getTime() >= cutoff);
  }, [calls, range]);

  const counts = useMemo(() => {
    let seekers = 0;
    let owners = 0;
    let other = 0;
    let callbacks = 0;
    let costInr = 0;
    const buyBudgets: number[] = [];
    const rentBudgets: number[] = [];
    const propCounts: Record<string, number> = {};
    const areaCounts: Record<string, number> = {};

    for (const c of rangedCalls) {
      costInr += c.estimatedCostInr || 0;
      if (
        c.transferOutcome === "callback_scheduled" ||
        c.transferOutcome === "busy_fallback" ||
        c.transferOutcome === "transferred"
      ) {
        callbacks++;
      }
      const cat = intentCategory(c.lead?.intent);
      if (cat === "seeker") seekers++;
      else if (cat === "owner") owners++;
      else other++;

      if (c.lead) {
        if (c.lead.amountInr) {
          if (c.lead.intent === "buy") buyBudgets.push(c.lead.amountInr);
          if (c.lead.intent === "rent" || c.lead.intent === "pg") {
            rentBudgets.push(c.lead.amountInr);
          }
        }
        if (c.lead.propertyType) {
          const p = c.lead.bedrooms
            ? `${c.lead.bedrooms} BHK ${c.lead.propertyType}`
            : c.lead.propertyType;
          propCounts[p] = (propCounts[p] || 0) + 1;
        }
        if (c.lead.locality) {
          areaCounts[c.lead.locality] = (areaCounts[c.lead.locality] || 0) + 1;
        }
      }
    }

    const topProp = Object.entries(propCounts).sort((a, b) => b[1] - a[1])[0];
    const topArea = Object.entries(areaCounts).sort((a, b) => b[1] - a[1])[0];
    const buyRange = buyBudgets.length
      ? `${fmtInrShort(Math.min(...buyBudgets))} – ${fmtInrShort(Math.max(...buyBudgets))}`
      : "Nothing recorded yet";
    const rentRange = rentBudgets.length
      ? `${fmtInrShort(Math.min(...rentBudgets))} – ${fmtInrShort(Math.max(...rentBudgets))}`
      : "Nothing recorded yet";

    return {
      total: rangedCalls.length,
      seekers,
      owners,
      other,
      callbacks,
      costInr,
      buyRange,
      rentRange,
      topProp: topProp ? `${topProp[0]} (${topProp[1]})` : "Nothing recorded yet",
      topArea: topArea ? `${topArea[0]} (${topArea[1]})` : "Nothing recorded yet",
    };
  }, [rangedCalls]);

  const visibleCalls = useMemo(() => {
    if (category === "all") return rangedCalls;
    return rangedCalls.filter((c) => intentCategory(c.lead?.intent) === category);
  }, [rangedCalls, category]);

  function downloadCsv() {
    const header = [
      "When (IST)",
      "Caller",
      "Wants to",
      "Property",
      "Area",
      "Budget",
      "Callback",
      "Length",
      "Language",
      "Summary",
    ];
    const rows = visibleCalls.map((c) => [
      fmtDateIst(c.startedAt),
      c.customer?.displayName || c.roomName,
      intentLabel(c.lead?.intent),
      c.lead
        ? `${c.lead.bedrooms ? `${c.lead.bedrooms} BHK ` : ""}${c.lead.propertyType}`
        : "—",
      c.lead?.locality || "—",
      c.lead?.amountInr ? fmtInrShort(c.lead.amountInr) : "—",
      c.transferOutcome === "none" ? "No" : "Yes",
      fmtLen(c.durationSeconds),
      c.primaryLanguage.toUpperCase(),
      (c.englishSummary || "").replace(/\s+/g, " "),
    ]);
    const csv = [header, ...rows]
      .map((r) => r.map((v) => `"${String(v).replace(/"/g, '""')}"`).join(","))
      .join("\n");
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `mymane-calls-${range}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  }

  const ttsName = status?.ttsProvider || "sarvam";

  return (
    <div className="canvas-wide page">
      <div className="page-head">
        <div>
          <h1>Dashboard</h1>
          <p>
            What callers to MyMane are looking for, who needs a callback, and
            live voice status.
          </p>
        </div>
        <div className="page-actions">
          {session && (
            <div className="seg">
              {(
                [
                  ["7d", "7 days"],
                  ["30d", "30 days"],
                  ["90d", "90 days"],
                  ["all", "All"],
                ] as const
              ).map(([id, label]) => (
                <button
                  key={id}
                  type="button"
                  className={range === id ? "chosen" : ""}
                  onClick={() => setRange(id)}
                >
                  {label}
                </button>
              ))}
            </div>
          )}
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => onOpenVoice(true)}
          >
            <Phone />
            Live voice
          </button>
        </div>
      </div>

      {/* Top 5 KPI tiles */}
      <div className="dash-tiles">
        <div className="dash-tile">
          <small>Voice line</small>
          <strong className={status ? "good" : ""}>
            <i className={`dot ${status ? "online" : ""}`} />
            {status ? "Online" : "Offline"}
          </strong>
        </div>
        <div className="dash-tile">
          <small>Calls answered</small>
          <strong>{session ? counts.total : "—"}</strong>
        </div>
        <div className="dash-tile">
          <small>Looking for property</small>
          <strong>{session ? counts.seekers : "—"}</strong>
        </div>
        <div className="dash-tile">
          <small>Owners listing</small>
          <strong>{session ? counts.owners : "—"}</strong>
        </div>
        <div className="dash-tile">
          <small>Callbacks waiting</small>
          <strong>{session ? counts.callbacks : "—"}</strong>
        </div>
      </div>

      {/* Quick voice & provider strip */}
      <div className="dash-row">
        <div className="dash-row-text">
          <b>Active voice stack</b>
          <small>
            TTS: {ttsName} · LLM: {status?.model || "—"} · Isolation:{" "}
            {status?.voiceIsolator?.mode || "voicebot"}
          </small>
        </div>
        <div className="dash-row-actions">
          <button
            type="button"
            className="pill-chip"
            onClick={() => onOpenVoice(false)}
          >
            <Headphones />
            Sample call
          </button>
          <button
            type="button"
            className="pill-chip"
            onClick={onOpenConfig}
          >
            Voice settings
            <ChevronRight />
          </button>
          <button
            type="button"
            className="pill-chip"
            onClick={() => {
              onRefreshStatus();
              onOpenConnections();
            }}
          >
            <Settings2 />
            Connections
          </button>
        </div>
      </div>

      {!session ? (
        <div className="card">
          <div className="empty-state">
            <h3>Sign in to view call analytics &amp; leads</h3>
            <p>
              See caller budgets, top requested areas, callback queue, and full
              transcripts.
            </p>
            <button
              type="button"
              className="btn btn-primary"
              onClick={onOpenSignIn}
            >
              Owner sign in
            </button>
          </div>
        </div>
      ) : (
        <>
          {/* Demand insights */}
          <div className="insight-grid">
            <div className="dash-tile">
              <small>Buying · Budget</small>
              <strong>{counts.buyRange}</strong>
            </div>
            <div className="dash-tile">
              <small>Renting · Per month</small>
              <strong>{counts.rentRange}</strong>
            </div>
            <div className="dash-tile">
              <small>Top property type</small>
              <strong>{counts.topProp}</strong>
            </div>
            <div className="dash-tile">
              <small>Top area requested</small>
              <strong>{counts.topArea}</strong>
            </div>
          </div>

          {/* Call analytics table */}
          <div className="card">
            <div className="card-head">
              <div className="page-actions">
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
              <div className="page-actions">
                <button
                  type="button"
                  className="btn btn-ghost"
                  disabled={loading}
                  onClick={() => void loadCalls()}
                >
                  <RefreshCw />
                  Refresh
                </button>
                <button
                  type="button"
                  className="btn btn-secondary"
                  style={{ height: 30, fontSize: 12 }}
                  disabled={!visibleCalls.length}
                  onClick={downloadCsv}
                >
                  <Download />
                  CSV
                </button>
              </div>
            </div>

            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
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
                  {visibleCalls.slice(0, 20).map((c) => {
                    const needsCb = c.transferOutcome !== "none";
                    return (
                      <tr key={c.id}>
                        <td style={{ whiteSpace: "nowrap" }}>
                          {fmtDateIst(c.startedAt)}
                        </td>
                        <td>
                          <b>{c.customer?.displayName || "Caller"}</b>
                          {c.customer?.phoneMasked && (
                            <div>
                              <small>{c.customer.phoneMasked}</small>
                            </div>
                          )}
                        </td>
                        <td>
                          <span className="ws-badge ws-badge-accent">
                            {intentLabel(c.lead?.intent)}
                          </span>
                        </td>
                        <td>
                          {c.lead
                            ? `${c.lead.bedrooms ? `${c.lead.bedrooms} BHK ` : ""}${c.lead.propertyType}`
                            : "—"}
                        </td>
                        <td>{c.lead?.locality || "—"}</td>
                        <td>{fmtInrShort(c.lead?.amountInr)}</td>
                        <td>
                          {needsCb ? (
                            <span className="ws-badge ws-badge-good">Yes</span>
                          ) : (
                            <small>—</small>
                          )}
                        </td>
                        <td style={{ whiteSpace: "nowrap" }}>
                          {fmtLen(c.durationSeconds)}
                        </td>
                        <td>
                          <button
                            type="button"
                            className="btn btn-ghost"
                            onClick={() => onOpenCall(c.id)}
                          >
                            Transcript
                            <ChevronRight />
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                  {!visibleCalls.length && (
                    <tr>
                      <td colSpan={9}>
                        <div className="empty-state">
                          <h3>No calls in this view</h3>
                          <p>
                            Start a live call in Voice to see caller demand and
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
        </>
      )}
    </div>
  );
}
