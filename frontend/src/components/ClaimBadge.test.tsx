import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ClaimBadge } from "./ClaimBadge";

describe("ClaimBadge", () => {
  it("shows confirmed and hypothesis as text, not colour alone", () => {
    render(
      <ClaimBadge
        claim={{ text: "18 of 40 Mundra shipments are late", label: "confirmed", evidence_refs: ["step1:row0"], verified: true }}
      />,
    );
    expect(screen.getByText("Confirmed")).toBeTruthy();
    render(
      <ClaimBadge
        claim={{ text: "Port congestion may explain part of the delay", label: "hypothesis", evidence_refs: [], verified: true }}
      />,
    );
    expect(screen.getByText("Hypothesis")).toBeTruthy();
  });
});
