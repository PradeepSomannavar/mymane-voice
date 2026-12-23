import { useEffect, useState } from "react";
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

export function PropertiesPanel({ session }: { session: AuthSession | null }) {
  const [properties, setProperties] = useState<PropertyItem[]>([]);
  const [docs, setDocs] = useState<KnowledgeItem[]>([]);
  const [includeWithdrawn, setIncludeWithdrawn] = useState(true);
  const [report, setReport] = useState<ImportReport | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const [docTitle, setDocTitle] = useState("");
  const [docCategory, setDocCategory] =
    useState<KnowledgeItem["category"]>("policy");
  const [docContent, setDocContent] = useState("");

  const isAdmin =
    session?.employee.role === "owner" || session?.employee.role === "manager";

  async function refreshAll() {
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
  }

  useEffect(() => {
    void refreshAll();
  }, [session, includeWithdrawn]);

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
      <p>
        Sign in from <b>Employee sign in</b> to manage properties, CSV/Excel
        imports, and knowledge base policies.
      </p>
    );
  }

  return (
    <div style={{ display: "grid", gap: 14 }}>
      {error && <div role="alert">{error}</div>}
      {isAdmin && (
        <div style={{ display: "grid", gap: 6 }}>
          <h4>Import listings (CSV / Excel .xlsx)</h4>
          <input
            type="file"
            accept=".csv,.xlsx"
            disabled={busy}
            onChange={handleFileImport}
          />
          {report && (
            <div role="status" style={{ fontSize: 13 }}>
              Imported: <b>{report.importedCount}</b> · Duplicates skipped:{" "}
              <b>{report.skippedDuplicates.length}</b> · Invalid rows:{" "}
              <b>{report.invalidRows.length}</b>
              {report.invalidRows.map((row) => (
                <div key={`${row.row}-${row.reason}`}>
                  Row {row.row} ({row.reference || "—"}): {row.reason}
                </div>
              ))}
            </div>
          )}
        </div>
      )}
      <div style={{ display: "grid", gap: 8 }}>
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
          }}
        >
          <h4>Listings ({properties.length})</h4>
          <label style={{ fontSize: 13 }}>
            <input
              type="checkbox"
              checked={includeWithdrawn}
              onChange={(e) => setIncludeWithdrawn(e.target.checked)}
            />{" "}
            Show withdrawn
          </label>
        </div>
        {properties.map((item) => (
          <div
            key={item.id}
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
              <b>{item.reference}</b> · {item.locality} ·{" "}
              {item.bedrooms ? `${item.bedrooms} BHK ` : ""}
              {item.propertyType} ({item.transaction}) · ₹
              {item.priceInr.toLocaleString("en-IN")} · <i>{item.status}</i>
            </span>
            {isAdmin && (
              <button
                type="button"
                className="secondary"
                onClick={() => void toggleStatus(item)}
              >
                {item.status === "active" ? "Withdraw" : "Restore"}
              </button>
            )}
          </div>
        ))}
        {!properties.length && <p>No listings stored yet.</p>}
      </div>
      <div style={{ display: "grid", gap: 8 }}>
        <h4>Knowledge base ({docs.length})</h4>
        {isAdmin && (
          <form
            onSubmit={handleAddKnowledge}
            style={{ display: "grid", gap: 6 }}
          >
            <input
              type="text"
              required
              placeholder="Document title (e.g. Deposit policy)"
              value={docTitle}
              onChange={(e) => setDocTitle(e.target.value)}
            />
            <select
              value={docCategory}
              onChange={(e) =>
                setDocCategory(e.target.value as KnowledgeItem["category"])
              }
            >
              <option value="policy">policy</option>
              <option value="faq">faq</option>
              <option value="brochure">brochure</option>
            </select>
            <textarea
              required
              rows={3}
              placeholder="Background policy, FAQ, or brochure text"
              value={docContent}
              onChange={(e) => setDocContent(e.target.value)}
            />
            <button className="primary" type="submit" disabled={busy}>
              Save document
            </button>
          </form>
        )}
        {docs.map((doc) => (
          <div
            key={doc.id}
            style={{
              padding: "6px 8px",
              border: "1px solid var(--border, #e2e8f0)",
              borderRadius: 4,
              fontSize: 13,
            }}
          >
            <b>{doc.title}</b> · <code>{doc.category}</code>
            <p style={{ margin: "4px 0 0" }}>{doc.content}</p>
          </div>
        ))}
      </div>
    </div>
  );
}
