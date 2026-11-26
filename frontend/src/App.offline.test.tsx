import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { BrowserRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { App } from "./App";
import { api } from "./api";

describe("Resilience UX: API offline state", () => {
  it("renders friendly offline state with start command and retry button when /health fails", async () => {
    vi.spyOn(api, "health").mockRejectedValue(new Error("Failed to fetch"));

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });

    render(
      <QueryClientProvider client={queryClient}>
        <BrowserRouter>
          <App />
        </BrowserRouter>
      </QueryClientProvider>
    );

    const offlineAlert = await screen.findByRole("status");
    expect(offlineAlert).toBeInTheDocument();
    expect(offlineAlert).toHaveTextContent("Fortline API is offline");
    expect(offlineAlert).toHaveTextContent("scripts/dev.ps1");
    expect(screen.getByRole("button", { name: /retry now/i })).toBeInTheDocument();
  });
});
