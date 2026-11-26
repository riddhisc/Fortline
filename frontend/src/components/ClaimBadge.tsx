import { Check, CircleHelp } from "lucide-react";
import type { Claim } from "../api";

const copy = {
  confirmed: "Confirmed means every number in this sentence appears in the stored rows.",
  hypothesis: "Hypothesis means the data does not prove this. It is not a fact.",
};

export function ClaimBadge({ claim, onSelect }: { claim: Claim; onSelect?: () => void }) {
  const confirmed = claim.label === "confirmed";
  return (
    <button
      type="button"
      onClick={onSelect}
      className="flex w-full items-start gap-3 rounded-lg border border-slate-200 bg-white px-3 py-2 text-left hover:border-indigo-300"
    >
      <span
        className={`mt-0.5 inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-semibold ${
          confirmed ? "bg-emerald-100 text-emerald-800" : "bg-amber-100 text-amber-800"
        }`}
        title={copy[claim.label]}
      >
        {confirmed ? <Check size={12} aria-hidden /> : <CircleHelp size={12} aria-hidden />}
        {confirmed ? "Confirmed" : "Hypothesis"}
      </span>
      <span className="text-sm leading-5 text-slate-800">{claim.text}</span>
    </button>
  );
}
