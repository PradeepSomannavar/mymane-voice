import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Building2,
  ChevronRight,
  Headphones,
  History,
  Phone,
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
  startedAt: string;
  transferOutcome: string;
  lead?: {
    intent: string;
    propertyType: string;
    locality: string;
    amountInr: number | null;
    bedrooms: number | null;
  } | null;
};

type Props = {
  session: AuthSession | null;
  status?: ExtendedStatus;
  onRefreshStatus: () => void;
  onOpenVoice: (live: boolean) => void;
  onOpenCalls: () => void;
  onOpenProperties: () => void;
  onOpenConfig: () => void;
  onOpenSignIn: () => void;
  onOpenConnections: () => void;
};

type RangeKey = "7d" | "30d" | "90d" | "all";

function fmtInrShort(val: number | null | undefined): string {
  if (!val) return "—";
  if (val >= 10_000_000) return `₹${(val / 10_000_000).toFixed(2)} Cr`;
  if (val >= 100_000) return `₹${(val / 100_000).toFixed(1)} L`;
  return `₹${val.toLocaleString("en-IN")}`;
}

export function OwnerDashboard({
  session,
  status,
  onRefreshStatus,
  onOpenVoice,
  onOpenCalls,
  onOpenProperties,
  onOpenConfig,
  onOpenSignIn,
  onOpenConnections,
}: Props) {
  const [calls, setCalls] = useState<CallRow[]>([]);
  const [range, setRange] = useState<RangeKey>("30d");

  const loadCalls = useCallback(async () => {
    if (!session) return;
    const res = await fetch("/api/calls?limit=100", {
      headers: { Authorization: `Bearer ${session.sessionToken}` },
    });
    if (res.ok) {
      const data = await res.json();
      setCalls(data.calls || []);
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
    let seekers = 0;
    let owners = 0;
    let callbacks = 0;
    const buyBudgets: number[] = [];
    const rentBudgets: number[] = [];
    const propCounts: Record<string, number> = {};
    const areaCounts: Record<string, number> = {};

    for (const c of rangedCalls) {
      if (c.transferOutcome !== "none") callbacks++;
      const intent = c.lead?.intent;
      if (
        intent === "buy" ||
        intent === "rent" ||
        intent === "lease" ||
        intent === "pg"
      ) {
        seekers++;
      } else if (intent === "sell" || intent === "lease_offer") {
        owners++;
      }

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

    return {
      total: rangedCalls.length,
      seekers,
      owners,
      callbacks,
      buyRange: buyBudgets.length
        ? `${fmtInrShort(Math.min(...buyBudgets))} – ${fmtInrShort(Math.max(...buyBudgets))}`
        : "Nothing recorded yet",
      rentRange: rentBudgets.length
        ? `${fmtInrShort(Math.min(...rentBudgets))} – ${fmtInrShort(Math.max(...rentBudgets))}`
        : "Nothing recorded yet",
      topProp: topProp
        ? `${topProp[0]} (${topProp[1]})`
        : "Nothing recorded yet",
      topArea: topArea
        ? `${topArea[0]} (${topArea[1]})`
        : "Nothing recorded yet",
    };
  }, [rangedCalls]);

  const ttsName = status?.ttsProvider || "sarvam";

  return (
    <div className="canvas-inner page">
      <div className="page-head">
        <div>
          <h1>Dashboard</h1>
          <p>
            Overview of MyMane caller demand, callbacks, and live voice status.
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
          <strong>{session ? stats.total : "—"}</strong>
        </div>
        <div className="dash-tile">
          <small>Looking for property</small>
          <strong>{session ? stats.seekers : "—"}</strong>
        </div>
        <div className="dash-tile">
          <small>Owners listing</small>
          <strong>{session ? stats.owners : "—"}</strong>
        </div>
        <div className="dash-tile">
          <small>Callbacks waiting</small>
          <strong>{session ? stats.callbacks : "—"}</strong>
        </div>
      </div>

      {session ? (
        <div className="insight-grid">
          <div className="dash-tile">
            <small>Buying · Budget</small>
            <strong>{stats.buyRange}</strong>
          </div>
          <div className="dash-tile">
            <small>Renting · Per month</small>
            <strong>{stats.rentRange}</strong>
          </div>
          <div className="dash-tile">
            <small>Top property type</small>
            <strong>{stats.topProp}</strong>
          </div>
          <div className="dash-tile">
            <small>Top area requested</small>
            <strong>{stats.topArea}</strong>
          </div>
        </div>
      ) : (
        <div className="dash-row">
          <div className="dash-row-text">
            <b>Owner sign in</b>
            <small>
              Sign in to view caller demand, callback queue, and call
              transcripts.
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
      )}

      <div className="dash-row">
        <div className="dash-row-text">
          <b>Calls &amp; transcripts</b>
          <small>
            Browse every call with caller name, area, budget, callback status,
            and full transcript.
          </small>
        </div>
        <div className="dash-row-actions">
          <button type="button" className="pill-chip" onClick={onOpenCalls}>
            <History />
            Open calls
            <ChevronRight />
          </button>
          <button
            type="button"
            className="pill-chip"
            onClick={onOpenProperties}
          >
            <Building2 />
            Properties
            <ChevronRight />
          </button>
        </div>
      </div>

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
          <button type="button" className="pill-chip" onClick={onOpenConfig}>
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
    </div>
  );
}
