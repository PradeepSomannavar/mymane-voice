import { useCallback, useEffect, useMemo, useState } from "react";
import { Building2, FileUp, RefreshCw } from "lucide-react";
import type { AuthSession } from "./auth";

type PropertyItem = {
  id: string;
  reference: string;
  transaction: "rent" | "buy" | "lease";
  propertyType: "flat" | "house" | "plot" | "shop" | "office";
  locality: string;
  bedrooms: number | null;
  priceInr: number;
  status: "active" | "withdrawn";
};

type KnowledgeItem = {
  id: string;
  title: string;
  category: "policy" | "faq" | "brochure";
  content: string;
  active: boolean;
};

type ImportReport = {
  importedCount: number;
  skippedDuplicates: Array<{ row: number; reference: string }>;
  invalidRows: Array<{ row: number; reference: string; reason: string }>;
};

export function PropertiesPanel({
  session,
  onOpenSignIn,
}: {
  session: AuthSession | null;
  onOpenSignIn?: () => void;
}) {
  const [tab, setTab] = useState<"listings" | "knowledge">("listings");
  const [properties, setProperties] = useState<PropertyItem[]>([]);
  const [docs, setDocs] = useState<KnowledgeItem[]>([]);
  const [includeWithdrawn, setIncludeWithdrawn] = useState(true);
  const [query, setQuery] = useState("");
  const [report, setReport] = useState<ImportReport | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const [docTitle, setDocTitle] = useState("");
  const [docCategory, setDocCategory] =
    useState<KnowledgeItem["category"]>("policy");
  const [docContent, setDocContent] = useState("");

  const isAdmin =
    session?.employee.role === "owner" || session?.employee.role === "manager";

  const refreshAll = useCallback(async () => {
    if (!session) return;
    setError("");
    const headers = { Authorization: `Bearer ${session.sessionToken}` };
    try {
      const [pRes, kRes] = await Promise.all([
        fetch(`/api/properties?include_withdrawn=${includeWithdrawn}`, {
          headers,
        }),
        fetch("/api/knowledge", { headers }),
      ]);
      if (pRes.ok) {
        const data = await pRes.json();
        setProperties(data.properties || []);
      }
      if (kRes.ok) {
        const data = await kRes.json();
        setDocs(data.documents || []);
      }
    } catch {
      setError("Could not load properties and knowledge base.");
    }
  }, [session, includeWithdrawn]);

  useEffect(() => {
    void refreshAll();
  }, [refreshAll]);

  const filteredProperties = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return properties;
    return properties.filter(
      (p) =>
        p.reference.toLowerCase().includes(q) ||
        p.locality.toLowerCase().includes(q) ||
        p.propertyType.toLowerCase().includes(q) ||
        p.transaction.toLowerCase().includes(q),
    );
  }, [properties, query]);

  async function handleFileImport(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file || !session) return;
    setError("");
    setReport(null);
    setBusy(true);
    try {
      const form = new FormData();
      form.append("file", file);
      const res = await fetch("/api/properties/import", {
        method: "POST",
        headers: { Authorization: `Bearer ${session.sessionToken}` },
        body: form,
      });
      const payload = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(payload.detail || "Import failed.");
      setReport(payload as ImportReport);
      await refreshAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Import failed.");
    } finally {
      setBusy(false);
      e.target.value = "";
    }
  }

  async function toggleStatus(item: PropertyItem) {
    if (!session) return;
    setError("");
    const next = item.status === "active" ? "withdrawn" : "active";
    try {
      const res = await fetch(`/api/properties/${item.id}`, {
        method: "PATCH",
        headers: {
          Authorization: `Bearer ${session.sessionToken}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ status: next }),
      });
      if (!res.ok) throw new Error("Could not update property status.");
      await refreshAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Update failed.");
    }
  }

  async function handleAddKnowledge(e: React.FormEvent) {
    e.preventDefault();
    if (!session) return;
    setError("");
    setBusy(true);
    try {
      const res = await fetch("/api/knowledge", {
        method: "POST",
        headers: {
          Authorization: `Bearer ${session.sessionToken}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          title: docTitle,
          category: docCategory,
          content: docContent,
        }),
      });
      const payload = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(payload.detail || "Could not save policy.");
      setDocTitle("");
      setDocContent("");
      await refreshAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Save failed.");
    } finally {
      setBusy(false);
    }
  }

  if (!session) {
    return (
      <div className="page">
        <div className="card">
          <div className="empty-state">
            <Building2 />
            <h3>Sign in to manage properties &amp; knowledge</h3>
            <p>
              Import CSV/Excel listings, toggle withdrawn properties, and update
              policies that Dhvani cites during calls.
            </p>
            {onOpenSignIn && (
              <button className="primary" type="button" onClick={onOpenSignIn}>
                Employee sign in
              </button>
            )}
          </div>
        </div>
      </div>
    );
  }

  const activeCount = properties.filter((p) => p.status === "active").length;

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>Properties &amp; knowledge</h1>
          <p>
            Structured inventory and policy documents queried live by Dhvani.
          </p>
        </div>
        <div className="page-actions">
          <div className="seg">
            <button
              type="button"
              className={tab === "listings" ? "chosen" : ""}
              onClick={() => setTab("listings")}
            >
              Listings ({properties.length})
            </button>
            <button
              type="button"
              className={tab === "knowledge" ? "chosen" : ""}
              onClick={() => setTab("knowledge")}
            >
              Knowledge base ({docs.length})
            </button>
          </div>
          <button
            className="secondary"
            type="button"
            onClick={() => void refreshAll()}
          >
            <RefreshCw />
            Refresh
          </button>
        </div>
      </div>

      {error && <div role="alert">{error}</div>}

      <div className="kpi-grid">
        <div className="kpi">
          <small>Active listings</small>
          <strong>{activeCount}</strong>
        </div>
        <div className="kpi">
          <small>Withdrawn listings</small>
          <strong>{properties.length - activeCount}</strong>
        </div>
        <div className="kpi">
          <small>Knowledge docs</small>
          <strong>{docs.length}</strong>
        </div>
      </div>

      {tab === "listings" ? (
        <>
          {isAdmin && (
            <div className="card">
              <div className="card-head">
                <h3>
                  <FileUp style={{ display: "inline", marginRight: 6 }} />
                  Import listings (CSV / Excel .xlsx)
                </h3>
                <small>
                  Duplicates are skipped automatically; invalid rows are
                  reported.
                </small>
              </div>
              <div className="card-body">
                <input
                  className="ws-file"
                  type="file"
                  accept=".csv,.xlsx"
                  disabled={busy}
                  onChange={handleFileImport}
                />
                {report && (
                  <div className="alert-ok" role="status">
                    Imported: <b>{report.importedCount}</b> · Duplicates
                    skipped: <b>{report.skippedDuplicates.length}</b> · Invalid
                    rows: <b>{report.invalidRows.length}</b>
                    {report.invalidRows.map((row) => (
                      <div key={`${row.row}-${row.reason}`}>
                        Row {row.row} ({row.reference || "—"}): {row.reason}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}

          <div className="card">
            <div className="card-head">
              <h3>Inventory ({filteredProperties.length})</h3>
              <div className="page-actions">
                <input
                  className="ws-input"
                  style={{ width: 240 }}
                  type="search"
                  placeholder="Filter locality, ref, type…"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                />
                <label
                  style={{
                    display: "inline-flex",
                    alignItems: "center",
                    gap: 6,
                    fontSize: 13,
                  }}
                >
                  <input
                    type="checkbox"
                    checked={includeWithdrawn}
                    onChange={(e) => setIncludeWithdrawn(e.target.checked)}
                  />
                  Show withdrawn
                </label>
              </div>
            </div>
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Reference</th>
                    <th>Type</th>
                    <th>Locality</th>
                    <th>Price (INR)</th>
                    <th>Status</th>
                    {isAdmin && <th>Action</th>}
                  </tr>
                </thead>
                <tbody>
                  {filteredProperties.map((item) => (
                    <tr key={item.id}>
                      <td>
                        <b>{item.reference}</b>
                      </td>
                      <td>
                        <span className="ws-badge ws-badge-accent">
                          {item.transaction}
                        </span>{" "}
                        {item.bedrooms ? `${item.bedrooms} BHK ` : ""}
                        {item.propertyType}
                      </td>
                      <td>{item.locality}</td>
                      <td>₹{item.priceInr.toLocaleString("en-IN")}</td>
                      <td>
                        <span
                          className={
                            item.status === "active"
                              ? "ws-badge ws-badge-good"
                              : "ws-badge ws-badge-warn"
                          }
                        >
                          {item.status}
                        </span>
                      </td>
                      {isAdmin && (
                        <td>
                          <button
                            type="button"
                            className="secondary"
                            onClick={() => void toggleStatus(item)}
                          >
                            {item.status === "active" ? "Withdraw" : "Restore"}
                          </button>
                        </td>
                      )}
                    </tr>
                  ))}
                  {!filteredProperties.length && (
                    <tr>
                      <td colSpan={isAdmin ? 6 : 5}>
                        <div className="empty-state">
                          <h3>No listings found</h3>
                          <p>
                            Import a CSV or Excel sheet above to populate live
                            inventory.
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
      ) : (
        <div className="two-col">
          {isAdmin && (
            <div className="card">
              <div className="card-head">
                <h3>Add policy or FAQ</h3>
              </div>
              <form className="card-body" onSubmit={handleAddKnowledge}>
                <div className="ws-field">
                  <label>Document title</label>
                  <input
                    className="ws-input"
                    type="text"
                    required
                    placeholder="e.g. Security deposit policy"
                    value={docTitle}
                    onChange={(e) => setDocTitle(e.target.value)}
                  />
                </div>
                <div className="ws-field">
                  <label>Category</label>
                  <select
                    className="ws-select"
                    value={docCategory}
                    onChange={(e) =>
                      setDocCategory(
                        e.target.value as KnowledgeItem["category"],
                      )
                    }
                  >
                    <option value="policy">policy</option>
                    <option value="faq">faq</option>
                    <option value="brochure">brochure</option>
                  </select>
                </div>
                <div className="ws-field">
                  <label>Content</label>
                  <textarea
                    className="ws-textarea"
                    required
                    rows={4}
                    placeholder="Background policy, FAQ, or brochure notes"
                    value={docContent}
                    onChange={(e) => setDocContent(e.target.value)}
                  />
                </div>
                <div className="form-actions">
                  <button className="primary" type="submit" disabled={busy}>
                    Save document
                  </button>
                </div>
              </form>
            </div>
          )}

          <div className="card">
            <div className="card-head">
              <h3>Saved documents ({docs.length})</h3>
            </div>
            <div className="card-body">
              {docs.map((doc) => (
                <div key={doc.id} className="analysis-section">
                  <div className="inbox-top">
                    <b>{doc.title}</b>
                    <span className="ws-badge ws-badge-accent">
                      {doc.category}
                    </span>
                  </div>
                  <p>{doc.content}</p>
                </div>
              ))}
              {!docs.length && (
                <div className="empty-state">
                  <h3>No knowledge documents yet</h3>
                  <p>
                    Add FAQs or office policies so Dhvani can cite them
                    accurately.
                  </p>
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
