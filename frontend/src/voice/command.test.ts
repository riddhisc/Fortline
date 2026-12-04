import { describe, expect, it } from "vitest";
import { normalizeSpokenDigits, parseVoiceCommand } from "./command";

const known = [
  { job_ref: "JOB-2026-000186", container_no: "FRTNABC123" },
  { job_ref: "JOB-2026-000026", container_no: "FRTNXYZ999" },
];

describe("voice command normalisation and matching", () => {
  it("normalises common spoken digit forms", () => {
    expect(normalizeSpokenDigits("double zero oh twenty six one eighty six")).toBe("00 0 26 186");
  });

  it("matches an explicit job and requires read-back confirmation", () => {
    const parsed = parseVoiceCommand("What happened to JOB-2026-000186?", known);
    expect(parsed.jobRef).toBe("JOB-2026-000186");
    expect(parsed.candidates).toHaveLength(1);
    expect(parsed.needsConfirmation).toBe(true);
  });

  it("does not guess an unknown job", () => {
    const parsed = parseVoiceCommand("show job 2026 000777", known);
    expect(parsed.candidates).toHaveLength(0);
    expect(parsed.message).toContain("won't guess");
  });

  it("reports ambiguity instead of choosing a job", () => {
    const parsed = parseVoiceCommand("show container FRTNABC123", [
      ...known,
      { job_ref: "JOB-2026-000333", container_no: "FRTNABC123" },
    ]);
    expect(parsed.candidates).toHaveLength(2);
    expect(parsed.needsConfirmation).toBe(true);
  });
});
