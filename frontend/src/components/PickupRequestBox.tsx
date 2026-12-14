import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { api, type ExceptionRow } from "../api";
import { PortlineLink } from "./PortlineLink";

/** Shown on free-days exceptions: ask Portline to send a truck for the container, without leaving MARITERA. */
export function PickupRequestBox({ row }: { row: ExceptionRow }) {
  const [toAddress, setToAddress] = useState("");
  const [message, setMessage] = useState("");
  const send = useMutation({
    mutationFn: () => api.requestPickup(row.id, { to_address: toAddress.trim() }),
    onSuccess: (res) => setMessage(`Pickup requested in Portline for ${res.container_no} (job ${res.job_ref}).`),
    onError: (error: Error) => setMessage(error.message),
  });

  if (row.rule_code !== "free_days_pickup_gap" && row.canonical_rule_code !== "free_days_pickup_gap") return null;
  if (!["open", "investigating", "pending_info"].includes(row.status)) return null;

  return (
    <div className="mt-3 rounded-lg border border-accent/25 bg-panel p-3 text-xs">
      <p className="font-semibold">Request a pickup</p>
      <p className="mt-0.5 text-muted">No truck is assigned and free days are running out. Tell Portline where to deliver the container.</p>
      <form className="mt-2 flex flex-wrap gap-2" onSubmit={(e) => { e.preventDefault(); setMessage(""); send.mutate(); }}>
        <input className="min-w-0 flex-1 rounded-md border px-2 py-1" required placeholder="Delivery address (warehouse / consignee)" aria-label="Delivery address" value={toAddress} onChange={(e) => setToAddress(e.target.value)} />
        <button className="rounded-md bg-accent-solid px-3 py-1 font-semibold text-on-accent" type="submit" disabled={send.isPending}>
          {send.isPending ? "Sending…" : "Request pickup"}
        </button>
      </form>
      {message && <p className="mt-2">{message} {send.isSuccess && <PortlineLink>Open Portline</PortlineLink>}</p>}
    </div>
  );
}
