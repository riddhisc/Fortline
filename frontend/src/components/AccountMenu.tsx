import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, logout } from "../api";

const initials = (name: string, email: string) => {
  const source = (name || email.split("@")[0] || "?").replace(/[._-]+/g, " ").trim();
  const parts = source.split(/\s+/).filter(Boolean);
  return ((parts[0]?.[0] || "?") + (parts.length > 1 ? parts[parts.length - 1][0] : "")).toUpperCase();
};

const ROLE_HELP: Record<string, string> = {
  admin: "Full access, including user and integration administration.",
  analyst: "Can work exceptions, documents and approvals. Cannot manage users.",
  viewer: "Read-only access.",
};

/** Avatar that opens a small account card: who is signed in, their role, and Sign out. */
export function AccountMenu() {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const me = useQuery({ queryKey: ["me"], queryFn: api.me, retry: false, staleTime: 5 * 60_000 });

  useEffect(() => {
    if (!open) return;
    const close = (event: MouseEvent | KeyboardEvent) => {
      if (event instanceof KeyboardEvent ? event.key === "Escape" : !box.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", close);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", close); };
  }, [open]);

  const user = me.data;
  return (
    <div ref={box} className="relative">
      <button type="button" className="avatar cursor-pointer" aria-haspopup="menu" aria-expanded={open} aria-label="Account" title="Account" onClick={() => setOpen((v) => !v)}>
        {user ? initials(user.full_name, user.email) : "··"}
      </button>
      {open && (
        <div role="menu" className="absolute right-0 z-50 mt-2 w-72 rounded-xl border border-ink/15 bg-surface p-4 text-sm shadow-lg">
          {user ? (
            <>
              <p className="font-semibold">{user.full_name || user.email}</p>
              {!user.is_demo && <p className="text-xs text-muted">{user.email}</p>}
              <p className="mt-2 inline-block rounded-full border border-accent/25 bg-accent/10 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-accent">{user.is_demo ? `Demo account · ${user.role}` : user.role}</p>
              <p className="mt-2 text-xs leading-5 text-muted">
                {user.is_demo ? "You are exploring a shared demo with sample data. Nothing here is a real customer shipment. " : ""}
                {ROLE_HELP[user.role] || ""}
              </p>
              <button type="button" className="theme-toggle mt-3 w-full justify-center" onClick={() => { setOpen(false); logout(); }}>
                {user.is_demo ? "Leave demo and sign in" : "Sign out"}
              </button>
            </>
          ) : (
            <p className="text-xs text-muted">{me.isError ? "Could not load your account." : "Loading..."}</p>
          )}
        </div>
      )}
    </div>
  );
}
