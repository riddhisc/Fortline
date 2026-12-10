import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AskPage } from "./Ask";
import { api } from "../api";

describe("Ask Fortline voice panel", () => {
  afterEach(() => cleanup());
  it("renders browser speech controls and an editable transcript", async () => {
    vi.spyOn(api, "knownPortlineJobs").mockResolvedValue([{ job_ref: "JOB-2026-000186", container_no: null }]);
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={client}><AskPage /></QueryClientProvider>);
    expect(screen.getByRole("region", { name: "Voice mode" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Push to talk" })).toBeTruthy();
    expect(screen.getByRole("checkbox", { name: /speak replies/i })).toBeTruthy();
    expect(screen.getByRole("textbox", { name: /editable voice transcript/i })).toBeTruthy();
    expect(await screen.findByText(/Browser speech recognition may send audio/i)).toBeTruthy();
  });

  it("does not show a generic error fallback when known jobs are healthy", async () => {
    vi.spyOn(api, "knownPortlineJobs").mockResolvedValue([{ job_ref: "JOB-2026-000186", container_no: null }]);
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={client}><AskPage /></QueryClientProvider>);
    await screen.findByText(/Browser speech recognition may send audio/i);
    expect(screen.queryByText(/generic error|API is offline|something went wrong/i)).toBeNull();
  });
});
