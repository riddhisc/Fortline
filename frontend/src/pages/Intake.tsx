import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api";

export function IntakePage() {
  const profiles = useQuery({ queryKey: ["profiles"], queryFn: api.profiles });
  const [profileId, setProfileId] = useState("");
  const [entity, setEntity] = useState("shipments");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function onFile(file: File | null) {
    if (!file) return;
    setBusy(true);
    setError("");
    setMessage("");
    try {
      const profile = (profiles.data || []).find((row) => row.id === profileId);
      const result = await api.ingest(entity, file, profile?.column_map);
      setMessage(
        result.already_imported
          ? "Already imported earlier."
          : `Accepted ${result.row_count} rows, rejected ${result.error_count}.`,
      );
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto max-w-3xl">
      <h1 className="text-2xl font-semibold">Data intake</h1>
      <p className="mt-1 text-sm text-[#8fa5a1]">
        Drag-and-drop upload using a saved mapping profile. CSV for all types; PDF for invoices and packing lists.
      </p>
      <div className="mt-4 grid gap-3 sm:grid-cols-2">
        <label className="text-sm">
          Entity
          <select className="mt-1 w-full rounded-md border bg-white/[.04] px-2 py-1" value={entity} onChange={(event) => setEntity(event.target.value)} aria-label="Entity">
            <option value="shipments">Shipments</option>
            <option value="invoices">Invoices</option>
            <option value="packing-lists">Packing lists</option>
            <option value="tracking">Tracking</option>
          </select>
        </label>
        <label className="text-sm">
          Mapping profile
          <select className="mt-1 w-full rounded-md border bg-white/[.04] px-2 py-1" value={profileId} onChange={(event) => setProfileId(event.target.value)} aria-label="Mapping profile">
            <option value="">Auto / default headers</option>
            {(profiles.data || []).map((profile) => (
              <option key={profile.id} value={profile.id}>{profile.name}</option>
            ))}
          </select>
        </label>
      </div>
      <label className="mt-4 block rounded-xl border border-dashed border-white/20 bg-white/[.04] px-4 py-10 text-center text-sm text-[#8fa5a1]">
        <input
          type="file"
          accept=".csv,text/csv,.pdf,application/pdf"
          aria-label="Upload file"
          onChange={(event) => void onFile(event.target.files?.[0] || null)}
        />
        <span className="mt-2 block">Drop a CSV or PDF here.</span>
      </label>
      {busy && <p className="mt-3 text-sm text-[#8fa5a1]">Uploading…</p>}
      {message && <p className="mt-3 rounded-md bg-emerald-400/10 px-3 py-2 text-sm text-emerald-100">{message}</p>}
      {error && <p className="mt-3 text-sm text-red-300">{error}</p>}
      {(profiles.data || []).length === 0 && (
        <p className="mt-3 text-sm text-[#8fa5a1]">No saved profiles yet. Create one on the Implementation screen.</p>
      )}
    </div>
  );
}
