import { useState } from "react";
import { api, type Preview } from "../api";

const FIELDS = [
  "reference_no",
  "supplier_name",
  "carrier",
  "origin_port",
  "destination_port",
  "incoterm",
  "expected_arrival_date",
  "status",
  "currency",
];

export function ImplementationPage() {
  const [step, setStep] = useState(1);
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [mapping, setMapping] = useState<Record<string, string>>({});
  const [customer, setCustomer] = useState("Aruna Exports");
  const [report, setReport] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function onFile(next: File | null) {
    setFile(next);
    setReport("");
    setError("");
    if (!next) return;
    setBusy(true);
    try {
      const data = await api.preview(next);
      setPreview(data);
      const initial: Record<string, string> = {};
      for (const field of FIELDS) initial[field] = data.suggested_map[field] || "";
      setMapping(initial);
      setStep(2);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function run() {
    if (!file) return;
    setBusy(true);
    setError("");
    try {
      const columnMap = Object.fromEntries(Object.entries(mapping).filter(([, header]) => header));
      const profile = await api.saveProfile({
        name: `${customer} shipment feed`,
        customer_name: customer,
        entity_type: "shipments",
        column_map: columnMap,
      });
      const result = await api.runImplementation(file, profile.id);
      setReport(result.markdown);
      setStep(4);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto max-w-4xl">
      <h1 className="text-2xl font-semibold">Implementation</h1>
      <p className="mt-1 text-sm text-[#8fa5a1]">
        Guided setup: upload a customer sample, map columns, validate, and download the implementation report.
      </p>
      <ol className="mt-4 flex flex-wrap gap-2 text-xs font-semibold uppercase tracking-wide text-[#8fa5a1]">
        {["Upload", "Map columns", "Validate", "Report"].map((label, index) => (
          <li key={label} className={`rounded-full px-3 py-1 ${step === index + 1 ? "bg-indigo-600 text-white" : "bg-white/[.04] ring-1 ring-white/10"}`}>
            {index + 1}. {label}
          </li>
        ))}
      </ol>
      <label className="mt-4 block text-sm font-medium" htmlFor="customer">Customer</label>
      <input id="customer" className="mt-1 w-full max-w-sm rounded-md border bg-white/[.04] px-2 py-1 text-sm" value={customer} onChange={(event) => setCustomer(event.target.value)} />
      <label className="mt-4 block rounded-xl border border-dashed border-white/20 bg-white/[.04] px-4 py-8 text-center text-sm text-[#8fa5a1]">
        <input type="file" accept=".csv,text/csv" aria-label="Customer CSV" onChange={(event) => onFile(event.target.files?.[0] || null)} />
        <span className="mt-2 block">Step 1: drop a customer CSV. Try data/samples/customer_shipments.csv.</span>
      </label>
      {busy && <p className="mt-3 text-sm text-[#8fa5a1]">Working…</p>}
      {error && <p className="mt-3 text-sm text-red-300">{error}</p>}
      {preview && (
        <div className="mt-4 rounded-xl border border-white/10 bg-white/[.04] p-4">
          <h2 className="text-sm font-semibold">Step 2: column mapping</h2>
          <div className="mt-3 grid gap-3 sm:grid-cols-2">
            {FIELDS.map((field) => (
              <label key={field} className="text-xs font-medium text-slate-300">
                {field}
                <select
                  className="mt-1 w-full rounded-md border px-2 py-1 text-sm"
                  value={mapping[field] || ""}
                  onChange={(event) => setMapping({ ...mapping, [field]: event.target.value })}
                  aria-label={field}
                >
                  <option value="">Not mapped</option>
                  {preview.headers.map((header) => (
                    <option key={header} value={header}>{header}</option>
                  ))}
                </select>
              </label>
            ))}
          </div>
          <button
            className="mt-4 rounded-md bg-indigo-600 px-3 py-2 text-sm font-semibold text-white"
            type="button"
            onClick={() => {
              setStep(3);
              void run();
            }}
            disabled={busy}
          >
            Step 3: save profile and validate
          </button>
        </div>
      )}
      {report && (
        <article className="mt-4 whitespace-pre-wrap rounded-xl border border-white/10 bg-white/[.04] p-4 font-sans text-sm leading-6">
          <div className="mb-3 flex items-center justify-between gap-3">
            <h2 className="text-sm font-semibold">Step 4: implementation report</h2>
            <a
              className="rounded-md border px-3 py-1.5 text-xs font-semibold"
              href={`data:text/markdown;charset=utf-8,${encodeURIComponent(report)}`}
              download="implementation-report.md"
            >
              Download markdown
            </a>
          </div>
          {report}
        </article>
      )}
    </div>
  );
}
