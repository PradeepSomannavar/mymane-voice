import { useCallback, useEffect, useMemo, useState } from "react";
import { ArrowUpRight, Globe, MapPin, RefreshCw } from "lucide-react";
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
  turnCount?: number;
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

type RangeKey = "today" | "7d" | "30d" | "90d" | "all";

const LANG_META: Record<string, { label: string; color: string }> = {
  kn: { label: "Kannada", color: "#2563eb" },
  mr: { label: "Marathi", color: "#d97706" },
  hi: { label: "Hindi", color: "#059669" },
  en: { label: "English", color: "#7c3aed" },
};

function fmtDuration(sec: number): string {
  if (!sec || sec < 1) return "0s";
  const m = Math.floor(sec / 60);
  const s = Math.round(sec % 60);
  return m > 0 ? `${m}m ${s}s` : `${s}s`;
}

function classifyUrgency(raw: string | undefined): string {
  const s = (raw || "").trim().toLowerCase();
  if (!s) return "Not stated";
  if (
    s.includes("immediate") ||
    s.includes("urgent") ||
    s.includes("asap") ||
    s.includes("now") ||
    s.includes("today") ||
    s.includes("tomorrow") ||
    s.includes("day") ||
    s.includes("week")
  ) {
    return "Immediately";
  }
  if (
    s.includes("1 month") ||
    s.includes("one month") ||
    s.includes("within a month")
  ) {
    return "Within a month";
  }
  if (
    s.includes("2") ||
    s.includes("3") ||
    s.includes("4") ||
    s.includes("few month") ||
    s.includes("couple of month")
  ) {
    return "1–3 months";
  }
  return "Later";
}

function classifyPropertyType(raw: string | undefined): string {
  const s = (raw || "").trim().toLowerCase();
  if (!s) return "Not stated";
  if (s.includes("flat") || s.includes("apartment")) return "Flat";
  if (
    s.includes("independent") ||
    s.includes("house") ||
    s.includes("villa") ||
    s.includes("home")
  )
    return "Independent house";
  if (s.includes("agricult") || s.includes("farm")) return "Agricultural land";
  if (s.includes("plot") || s.includes("site") || s.includes("land"))
    return "Plot";
  if (
    s.includes("shop") ||
    s.includes("commercial") ||
    s.includes("office") ||
    s.includes("godown")
  )
    return "Shop";
  if (s.includes("pg") || s.includes("hostel")) return "PG";
  return raw!.trim();
}

function classifyBuyBudget(inr: number | null | undefined): string {
  if (!inr || inr <= 0) return "Not stated";
  if (inr < 3_000_000) return "Under ₹30L";
  if (inr < 6_000_000) return "₹30L – ₹60L";
  if (inr < 10_000_000) return "₹60L – ₹1 Cr";
  return "₹1 Cr+";
}

function classifyRentBudget(inr: number | null | undefined): string {
  if (!inr || inr <= 0) return "Not stated";
  if (inr < 10_000) return "Under ₹10k";
  if (inr < 20_000) return "₹10k – ₹20k";
  if (inr < 35_000) return "₹20k – ₹35k";
  return "₹35k+";
}

function MetricBars({
  rows,
  emptyText = "Nothing recorded yet.",
}: {
  rows: [string, number][];
  emptyText?: string;
}) {
  const nonZero = rows.filter(([, count]) => count > 0);
  if (nonZero.length === 0) {
    return <p className="metric-empty">{emptyText}</p>;
  }
  const max = Math.max(1, ...nonZero.map(([, count]) => count));
  return (
    <div className="metric-bars">
      {nonZero.map(([label, count]) => (
        <div key={label} className="metric-bar-row">
          <span className="metric-bar-label">{label}</span>
          <div className="metric-bar-track">
            <div
              className="metric-bar-fill"
              style={{
                width: `${Math.max(8, Math.round((count / max) * 100))}%`,
              }}
            />
          </div>
          <strong className="metric-bar-count">{count}</strong>
        </div>
      ))}
    </div>
  );
}

export function OwnerDashboard({
  session,
  onRefreshStatus,
  onOpenCalls,
  onOpenSignIn,
}: Props) {
  const [calls, setCalls] = useState<CallRow[]>([]);
  const [range, setRange] = useState<RangeKey>("today");
  const [loading, setLoading] = useState(false);

  const loadCalls = useCallback(async () => {
    if (!session) return;
    setLoading(true);
    try {
      const res = await fetch("/api/calls?limit=300", {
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
    if (range === "today") {
      const start = new Date();
      start.setHours(0, 0, 0, 0);
      return calls.filter(
        (c) => new Date(c.startedAt).getTime() >= start.getTime(),
      );
    }
    const days = range === "7d" ? 7 : range === "30d" ? 30 : 90;
    const cutoff = Date.now() - days * 86_400_000;
    return calls.filter((c) => new Date(c.startedAt).getTime() >= cutoff);
  }, [calls, range]);

  const stats = useMemo(() => {
    let conversations = 0;
    let seekers = 0;
    let owners = 0;
    let callbacks = 0;
    let totalDuration = 0;
    let totalCost = 0;

    const buyBuckets: Record<string, number> = {
      "Under ₹30L": 0,
      "₹30L – ₹60L": 0,
      "₹60L – ₹1 Cr": 0,
      "₹1 Cr+": 0,
      "Not stated": 0,
    };
    const rentBuckets: Record<string, number> = {
      "Under ₹10k": 0,
      "₹10k – ₹20k": 0,
      "₹20k – ₹35k": 0,
      "₹35k+": 0,
      "Not stated": 0,
    };
    const urgencyBuckets: Record<string, number> = {
      Immediately: 0,
      "Within a month": 0,
      "1–3 months": 0,
      Later: 0,
      "Not stated": 0,
    };
    const propCounts: Record<string, number> = {};
    const areaCounts: Record<string, number> = {};
    const langCounts: Record<string, number> = { kn: 0, mr: 0, hi: 0, en: 0 };

    let buyCalls = 0;
    let rentCalls = 0;

    for (const c of rangedCalls) {
      totalDuration += c.durationSeconds || 0;
      totalCost += c.estimatedCostInr || 0;

      const lang = (c.primaryLanguage || "kn").toLowerCase();
      if (lang in langCounts) langCounts[lang] += 1;

      const ex = c.extracted;
      const hadConversation =
        Boolean(ex?.wants_to || ex?.property_type || ex?.area || ex?.request) ||
        (c.turnCount ?? 0) >= 3;
      if (hadConversation) conversations += 1;

      const needsCb =
        ex?.callback_needed === true ||
        (c.transferOutcome && c.transferOutcome !== "none");
      if (needsCb) callbacks += 1;

      const intent = (ex?.intent || "").toLowerCase();
      const wants = (ex?.wants_to || "").toLowerCase();

      const isBuy = intent === "buy" || wants === "buy";
      const isRent =
        intent === "rent" ||
        intent === "lease_seek" ||
        intent === "pg" ||
        wants === "rent" ||
        wants === "lease" ||
        wants === "pg";
      const isOwner =
        intent === "sell" ||
        intent === "lease_offer" ||
        wants === "sell" ||
        wants === "rent out" ||
        wants === "lease out";

      if (isBuy || isRent) {
        seekers += 1;
        if (isBuy) {
          buyCalls += 1;
          buyBuckets[classifyBuyBudget(ex?.budget_inr)] += 1;
        } else {
          rentCalls += 1;
          rentBuckets[classifyRentBudget(ex?.budget_inr)] += 1;
        }
        urgencyBuckets[classifyUrgency(ex?.how_soon)] += 1;
        const pt = classifyPropertyType(ex?.property_type);
        propCounts[pt] = (propCounts[pt] || 0) + 1;
      } else if (isOwner) {
        owners += 1;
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
    const hungUpEarly = Math.max(0, total - conversations);

    const propRows = Object.entries(propCounts).sort((a, b) => {
      if (a[0] === "Not stated") return 1;
      if (b[0] === "Not stated") return -1;
      return b[1] - a[1];
    });

    const topAreas = Object.entries(areaCounts)
      .sort((a, b) => b[1] - a[1])
      .slice(0, 6);

    return {
      total,
      conversations,
      hungUpEarly,
      seekers,
      owners,
      callbacks,
      buyCalls,
      rentCalls,
      avgDuration: total ? totalDuration / total : 0,
      totalCost,
      avgCost: total ? totalCost / total : 0,
      buyRows: Object.entries(buyBuckets) as [string, number][],
      rentRows: Object.entries(rentBuckets) as [string, number][],
      urgencyRows: Object.entries(urgencyBuckets) as [string, number][],
      propRows,
      topAreas,
      langCounts,
    };
  }, [rangedCalls]);

  return (
    <div className="canvas-wide page">
      <div className="page-head">
        <div>
          <h1>Dashboard</h1>
          <p>Belagavi caller demand, budgets, urgency, and callback queue.</p>
        </div>
        <div className="page-actions">
          {session && (
            <>
              <div className="seg" role="tablist" aria-label="Time range">
                {(
                  [
                    ["today", "Today"],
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
            {session ? "View Calls" : "Sign in"}
            <ArrowUpRight />
          </button>
        </div>
      </div>

      {!session ? (
        <div className="dash-row">
          <div className="dash-row-text">
            <b>Owner sign in required</b>
            <small>
              Sign in to view Belagavi caller demand, budgets, urgency, and
              callback queue.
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
          {/* 5 Clean Executive KPI Cards */}
          <div className="hero-kpi-wrap">
            <div className="hero-kpi-grid">
              <div className="hero-kpi">
                <strong>{stats.total}</strong>
                <span>calls answered</span>
              </div>
              <div className="hero-kpi hero-kpi-highlight">
                <strong>{stats.conversations}</strong>
                <span>conversations</span>
              </div>
              <div className="hero-kpi">
                <strong>{stats.seekers}</strong>
                <span>looking for property</span>
              </div>
              <div className="hero-kpi">
                <strong>{stats.owners}</strong>
                <span>owners listing</span>
              </div>
              <button
                type="button"
                className="hero-kpi hero-kpi-btn"
                onClick={onOpenCalls}
              >
                <strong>{stats.callbacks}</strong>
                <span>callbacks requested</span>
              </button>
            </div>
            {stats.hungUpEarly > 0 && (
              <p className="hero-kpi-note">
                {stats.hungUpEarly}{" "}
                {stats.hungUpEarly === 1 ? "caller" : "callers"} hung up before
                saying what they needed.
              </p>
            )}
          </div>

          {/* Budgets and Urgency — 4-Column Analytics Grid */}
          <section className="section-block">
            <h2 className="section-title">Budgets and urgency</h2>
            <div className="budget-grid">
              <div className="panel-card">
                <span className="eyebrow">BUYING · TOTAL BUDGET</span>
                <MetricBars
                  rows={stats.buyCalls > 0 ? stats.buyRows : []}
                  emptyText="Nothing recorded yet."
                />
              </div>

              <div className="panel-card">
                <span className="eyebrow">RENTING · PER MONTH</span>
                <MetricBars
                  rows={stats.rentCalls > 0 ? stats.rentRows : []}
                  emptyText="Nothing recorded yet."
                />
              </div>

              <div className="panel-card">
                <span className="eyebrow">HOW SOON THEY NEED IT</span>
                <MetricBars
                  rows={stats.seekers > 0 ? stats.urgencyRows : []}
                  emptyText="Nothing recorded yet."
                />
              </div>

              <div className="panel-card">
                <span className="eyebrow">PROPERTY TYPE WANTED</span>
                <MetricBars
                  rows={stats.propRows}
                  emptyText="Nothing recorded yet."
                />
              </div>
            </div>
          </section>

          {/* Bottom 2-Column Belagavi Areas & Languages/Spend */}
          <div className="analytics-grid">
            <section className="panel-card">
              <div className="panel-head">
                <div>
                  <span className="eyebrow">TOP BELAGAVI AREAS</span>
                  <small>Most requested localities</small>
                </div>
                <MapPin />
              </div>
              <MetricBars
                rows={stats.topAreas}
                emptyText="No areas recorded yet."
              />
            </section>

            <section className="panel-card">
              <div className="panel-head">
                <div>
                  <span className="eyebrow">LANGUAGES &amp; VOICE SPEND</span>
                  <small>
                    {fmtDuration(stats.avgDuration)} avg call · ₹
                    {stats.totalCost.toFixed(2)} total (₹
                    {stats.avgCost.toFixed(2)}/call)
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
            </section>
          </div>
        </>
      )}
    </div>
  );
}
