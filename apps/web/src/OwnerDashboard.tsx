import { useCallback, useEffect, useMemo, useState } from "react";
import {
  ArrowUpRight,
  Clock3,
  Globe,
  IndianRupee,
  MapPin,
  PhoneCall,
  PhoneIncoming,
  RefreshCw,
  Settings2,
  TrendingUp,
  Users,
} from "lucide-react";
import type { AuthSession } from "./auth";

export type SystemStatus = {
  missing: string[];
  provider?: string;
  model?: string;
  ttsProvider?: string;
  sttProvider?: string;
  voiceIsolator?: { mode: string; ready: boolean };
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

type CallRow = {
  id: string;
  roomName: string;
  direction: string;
  primaryLanguage: string;
  startedAt: string;
  durationSeconds: number;
  estimatedCostInr: number;
  transferOutcome: string;
  callerPhone?: string | null;
  extracted?: ExtractedDetails | null;
};

type Props = {
  session: AuthSession | null;
  status?: SystemStatus;
  onRefreshStatus: () => void;
  onOpenCalls: () => void;
  onOpenConfig: () => void;
  onOpenSignIn: () => void;
};

type RangeKey = "7d" | "30d" | "90d" | "all";

const LANG_META: Record<
  string,
  { label: string; short: string; color: string }
> = {
  kn: { label: "Kannada", short: "KN", color: "#2563eb" },
  mr: { label: "Marathi", short: "MR", color: "#d97706" },
  hi: { label: "Hindi", short: "HI", color: "#059669" },
  en: { label: "English", short: "EN", color: "#7c3aed" },
};

function fmtInrShort(val: number | null | undefined): string {
  if (!val) return "—";
  if (val >= 10_000_000) return `₹${(val / 10_000_000).toFixed(2)} Cr`;
  if (val >= 100_000) return `₹${(val / 100_000).toFixed(1)} L`;
  return `₹${val.toLocaleString("en-IN")}`;
}

function fmtDuration(sec: number): string {
  if (!sec || sec < 1) return "0s";
  const m = Math.floor(sec / 60);
  const s = Math.round(sec % 60);
  return m > 0 ? `${m}m ${s}s` : `${s}s`;
}

function fmtWhen(iso: string): string {
  try {
    return new Date(iso).toLocaleString("en-IN", {
      day: "numeric",
      month: "short",
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
    });
  } catch {
    return iso;
  }
}

export function OwnerDashboard({
  session,
  status,
  onRefreshStatus,
  onOpenCalls,
  onOpenConfig,
  onOpenSignIn,
}: Props) {
  const [calls, setCalls] = useState<CallRow[]>([]);
  const [range, setRange] = useState<RangeKey>("30d");
  const [loading, setLoading] = useState(false);

  const loadCalls = useCallback(async () => {
    if (!session) return;
    setLoading(true);
    try {
      const res = await fetch("/api/calls?limit=200", {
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

  const stats = useMemo(() => {
    let buyCount = 0;
    let rentCount = 0;
    let ownerCount = 0;
    let socialCount = 0;
    let otherCount = 0;
    let callbacks = 0;
    let totalDuration = 0;
    let totalCost = 0;

    const buyBudgets: number[] = [];
    const rentBudgets: number[] = [];
    const propCounts: Record<string, number> = {};
    const areaCounts: Record<string, number> = {};
    const langCounts: Record<string, number> = { kn: 0, mr: 0, hi: 0, en: 0 };

    for (const c of rangedCalls) {
      totalDuration += c.durationSeconds || 0;
      totalCost += c.estimatedCostInr || 0;

      const lang = (c.primaryLanguage || "kn").toLowerCase();
      if (lang in langCounts) langCounts[lang] += 1;

      const ex = c.extracted;
      const needsCb =
        ex?.callback_needed === true ||
        (c.transferOutcome && c.transferOutcome !== "none");
      if (needsCb) callbacks += 1;

      const intent = (ex?.intent || "").toLowerCase();
      const wants = (ex?.wants_to || "").toLowerCase();
      const detailsText =
        `${ex?.details || ""} ${ex?.summary || ""}`.toLowerCase();
      if (
        detailsText.includes("instagram") ||
        detailsText.includes("website")
      ) {
        socialCount += 1;
      }

      if (intent === "buy" || wants === "buy") {
        buyCount += 1;
        if (ex?.budget_inr) buyBudgets.push(ex.budget_inr);
      } else if (
        intent === "rent" ||
        intent === "lease_seek" ||
        intent === "pg" ||
        wants === "rent" ||
        wants === "lease" ||
        wants === "pg"
      ) {
        rentCount += 1;
        if (ex?.budget_inr) rentBudgets.push(ex.budget_inr);
      } else if (
        intent === "sell" ||
        intent === "lease_offer" ||
        wants === "sell" ||
        wants === "rent out" ||
        wants === "lease out"
      ) {
        ownerCount += 1;
      } else {
        otherCount += 1;
      }

      if (ex?.property_type) {
        const pt = ex.property_type.trim();
        if (pt) propCounts[pt] = (propCounts[pt] || 0) + 1;
      }
      if (ex?.area) {
        for (const rawPart of ex.area.split(/[,/]/)) {
          const area = rawPart.trim();
          if (area && area.length > 1) {
            areaCounts[area] = (areaCounts[area] || 0) + 1;
          }
        }
      }
    }

    const total = rangedCalls.length;
    const seekers = buyCount + rentCount;
    const topProps = Object.entries(propCounts)
      .sort((a, b) => b[1] - a[1])
      .slice(0, 4);
    const topAreas = Object.entries(areaCounts)
      .sort((a, b) => b[1] - a[1])
      .slice(0, 6);

    return {
      total,
      seekers,
      buyCount,
      rentCount,
      ownerCount,
      socialCount,
      otherCount,
      callbacks,
      avgDuration: total ? totalDuration / total : 0,
      totalCost,
      avgCost: total ? totalCost / total : 0,
      buyRange: buyBudgets.length
        ? `${fmtInrShort(Math.min(...buyBudgets))} – ${fmtInrShort(Math.max(...buyBudgets))}`
        : "No data yet",
      rentRange: rentBudgets.length
        ? `${fmtInrShort(Math.min(...rentBudgets))} – ${fmtInrShort(Math.max(...rentBudgets))}`
        : "No data yet",
      topProp: topProps[0]
        ? `${topProps[0][0]} (${topProps[0][1]})`
        : "No data yet",
      topAreas,
      langCounts,
    };
  }, [rangedCalls]);

  const intentBars = [
    { label: "Buying property", count: stats.buyCount, color: "#2563eb" },
    { label: "Renting / Lease / PG", count: stats.rentCount, color: "#059669" },
    { label: "Owners listing", count: stats.ownerCount, color: "#d97706" },
    {
      label: "Instagram / Website",
      count: stats.socialCount,
      color: "#db2777",
    },
    { label: "Enquiry / Other", count: stats.otherCount, color: "#64748b" },
  ];
  const maxIntent = Math.max(1, ...intentBars.map((b) => b.count));

  return (
    <div className="canvas-wide page">
      <div className="page-head">
        <div>
          <h1>Dashboard</h1>
          <p>
            Real-time Belagavi call analytics, buyer &amp; owner demand, and
            callback queue.
          </p>
        </div>
        <div className="page-actions">
          {session && (
            <>
              <div className="seg" role="tablist" aria-label="Time range">
                {(
                  [
                    ["7d", "7d"],
                    ["30d", "30d"],
                    ["90d", "90d"],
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
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => {
                  onRefreshStatus();
                  void loadCalls();
                }}
                disabled={loading}
              >
                <RefreshCw />
                Refresh
              </button>
            </>
          )}
          <button
            type="button"
            className="btn btn-primary"
            onClick={session ? onOpenCalls : onOpenSignIn}
          >
            {session ? "Open Calls" : "Sign in"}
            <ArrowUpRight />
          </button>
        </div>
      </div>

      {!session ? (
        <div className="dash-row">
          <div className="dash-row-text">
            <b>Owner sign in required</b>
            <small>
              Sign in to view Belagavi caller analytics, recordings, extracted
              requirements, and callback queue.
            </small>
          </div>
          <button
            type="button"
            className="btn btn-primary"
            onClick={onOpenSignIn}
          >
            Sign in
          </button>
        </div>
      ) : (
        <>
          {/* Hero KPI Strip */}
          <div className="kpi-grid">
            <div className="kpi-card">
              <div className="kpi-top">
                <span>Calls answered</span>
                <PhoneIncoming />
              </div>
              <strong className="kpi-value">{stats.total}</strong>
              <small>
                <Clock3 /> {fmtDuration(stats.avgDuration)} avg length
              </small>
            </div>

            <button
              type="button"
              className={`kpi-card kpi-clickable ${stats.callbacks > 0 ? "kpi-warn" : ""}`}
              onClick={onOpenCalls}
            >
              <div className="kpi-top">
                <span>Callbacks waiting</span>
                <PhoneCall />
              </div>
              <strong className="kpi-value">{stats.callbacks}</strong>
              <small>
                {stats.total
                  ? `${Math.round((stats.callbacks / stats.total) * 100)}% of calls need follow-up`
                  : "All caught up"}
              </small>
            </button>

            <div className="kpi-card">
              <div className="kpi-top">
                <span>Seekers vs. Owners</span>
                <Users />
              </div>
              <strong className="kpi-value">
                {stats.seekers} <span className="kpi-sep">/</span>{" "}
                {stats.ownerCount}
              </strong>
              <small>
                {stats.buyCount} buy · {stats.rentCount} rent ·{" "}
                {stats.ownerCount} listing
              </small>
            </div>

            <div className="kpi-card">
              <div className="kpi-top">
                <span>Voice spend</span>
                <IndianRupee />
              </div>
              <strong className="kpi-value">
                ₹{stats.totalCost.toFixed(2)}
              </strong>
              <small>₹{stats.avgCost.toFixed(2)} avg per call</small>
            </div>
          </div>

          {/* 2-Column Visual Analytics */}
          <div className="analytics-grid">
            <section className="panel-card">
              <div className="panel-head">
                <div>
                  <h3>Demand &amp; intent breakdown</h3>
                  <small>Classified from structured call extractions</small>
                </div>
                <TrendingUp />
              </div>
              <div className="bar-list">
                {intentBars.map((item) => {
                  const pct = stats.total
                    ? Math.round((item.count / stats.total) * 100)
                    : 0;
                  const width = item.count
                    ? Math.max(4, Math.round((item.count / maxIntent) * 100))
                    : 0;
                  return (
                    <div key={item.label} className="bar-row">
                      <div className="bar-meta">
                        <span>{item.label}</span>
                        <strong>
                          {item.count}{" "}
                          <small className="bar-pct">({pct}%)</small>
                        </strong>
                      </div>
                      <div className="bar-track">
                        <div
                          className="bar-fill"
                          style={{
                            width: `${width}%`,
                            backgroundColor: item.color,
                          }}
                        />
                      </div>
                    </div>
                  );
                })}
              </div>
            </section>

            <section className="panel-card">
              <div className="panel-head">
                <div>
                  <h3>Languages &amp; top Belagavi areas</h3>
                  <small>
                    Auto-detected call language and requested localities
                  </small>
                </div>
                <Globe />
              </div>

              <div
                className="lang-bar-track"
                aria-label="Language distribution"
              >
                {Object.entries(LANG_META).map(([code, meta]) => {
                  const count = stats.langCounts[code] || 0;
                  if (!count || !stats.total) return null;
                  return (
                    <div
                      key={code}
                      className="lang-seg"
                      style={{
                        width: `${(count / stats.total) * 100}%`,
                        backgroundColor: meta.color,
                      }}
                      title={`${meta.label}: ${count}`}
                    />
                  );
                })}
              </div>
              <div className="lang-legend">
                {Object.entries(LANG_META).map(([code, meta]) => {
                  const count = stats.langCounts[code] || 0;
                  const pct = stats.total
                    ? Math.round((count / stats.total) * 100)
                    : 0;
                  return (
                    <div key={code} className="lang-item">
                      <i
                        className="lang-dot"
                        style={{ backgroundColor: meta.color }}
                      />
                      <span>{meta.label}</span>
                      <strong>
                        {count} ({pct}%)
                      </strong>
                    </div>
                  );
                })}
              </div>

              <div className="area-section">
                <div className="area-title">
                  <MapPin />
                  <span>Top requested Belagavi areas</span>
                </div>
                {stats.topAreas.length ? (
                  <div className="area-chips">
                    {stats.topAreas.map(([area, count]) => (
                      <span key={area} className="area-chip">
                        {area}
                        <b>{count}</b>
                      </span>
                    ))}
                  </div>
                ) : (
                  <small>No localities captured in this range yet.</small>
                )}
              </div>
            </section>
          </div>

          {/* Market Snapshot Strip */}
          <div className="insight-grid">
            <div className="dash-tile">
              <small>Buying budget range</small>
              <strong>{stats.buyRange}</strong>
            </div>
            <div className="dash-tile">
              <small>Monthly rent range</small>
              <strong>{stats.rentRange}</strong>
            </div>
            <div className="dash-tile">
              <small>Top property type</small>
              <strong>{stats.topProp}</strong>
            </div>
            <div className="dash-tile">
              <small>Active voice stack</small>
              <strong>
                {status?.sttProvider || "sarvam"} · {status?.model || "105b"}
              </strong>
            </div>
          </div>

          {/* Recent Calls Queue */}
          <section className="panel-card">
            <div className="panel-head">
              <div>
                <h3>Recent calls</h3>
                <small>Latest caller requirements and listings</small>
              </div>
              <div className="panel-actions">
                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={onOpenConfig}
                >
                  <Settings2 />
                  Agent config
                </button>
                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={onOpenCalls}
                >
                  View all calls
                  <ArrowUpRight />
                </button>
              </div>
            </div>

            {rangedCalls.length === 0 ? (
              <div className="empty-state">
                No calls recorded in this time window yet.
              </div>
            ) : (
              <div className="recent-table-wrap">
                <table className="recent-table">
                  <thead>
                    <tr>
                      <th>Caller</th>
                      <th>Lang</th>
                      <th>Intent</th>
                      <th>Property &amp; Area</th>
                      <th>Budget</th>
                      <th>Duration</th>
                      <th>When</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rangedCalls.slice(0, 6).map((c) => {
                      const ex = c.extracted;
                      const lang = LANG_META[c.primaryLanguage] || LANG_META.kn;
                      const wants = ex?.wants_to || ex?.call_type || "Enquiry";
                      return (
                        <tr
                          key={c.id}
                          onClick={onOpenCalls}
                          className="recent-row"
                        >
                          <td>
                            <div className="caller-cell">
                              <strong>
                                {ex?.caller_name || c.callerPhone || "Caller"}
                              </strong>
                              {ex?.caller_name && c.callerPhone && (
                                <small>{c.callerPhone}</small>
                              )}
                            </div>
                          </td>
                          <td>
                            <span
                              className="lang-badge"
                              style={{ color: lang.color }}
                            >
                              {lang.short}
                            </span>
                          </td>
                          <td>
                            <span className="intent-pill">{wants}</span>
                          </td>
                          <td>
                            <div className="prop-cell">
                              <span>{ex?.property_type || "—"}</span>
                              {ex?.area && <small>{ex.area}</small>}
                            </div>
                          </td>
                          <td>{ex?.budget || "—"}</td>
                          <td className="mono">
                            {fmtDuration(c.durationSeconds)}
                          </td>
                          <td className="muted-cell">{fmtWhen(c.startedAt)}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </>
      )}
    </div>
  );
}
