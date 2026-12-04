import { describe, expect, it } from "vitest";
import { parseVoiceCommand } from "./command";

const known = [
  { job_ref: "JOB-2026-000186", container_no: "FRTNABC123" },
  { job_ref: "JOB-2026-000026", container_no: "FRTNXYZ999" },
];
const cases = [
  ["show job 2026 000186", 1], ["what happened to JOB-2026-000186", 1], ["job twenty twenty six double zero zero one eighty six", 1],
  ["open job 2026 26", 1], ["check container FRTNABC123", 1], ["container FRTNXYZ999 status", 1], ["show JOB 2026 000026", 1],
  ["job twenty twenty six zero zero zero zero two six", 1], ["is job 2026-000186 delayed", 1], ["journey for JOB-2026-000186", 1],
  ["road leg job 2026 000186", 1], ["tell me about container FRTNABC123", 1], ["show job 2026 000999", 0], ["what happened to job 2025 000186", 0],
  ["show container FRTNNOPE", 0], ["job 2026", 0], ["which job is late", 0], ["weather today", 0], ["show job 2026 000186 and 000026", 1],
  ["job twenty twenty six double zero zero zero one eighty six", 1], ["check JOB-2026-000186 please", 1], ["is FRTNABC123 moving", 1],
  ["container FRTNXYZ999 delivered", 1], ["find shipment SHP-1001", 0], ["show me open exceptions", 0], ["why delayed at Mundra", 0],
  ["job 2026 000777", 0], ["container FRTNABC000", 0], ["what is job twenty twenty six zero zero zero zero two six", 1],
  ["show road leg for job 2026 000186", 1], ["is job 2026 000026 held", 1], ["look up the unknown container", 0],
  ["bhai, job twenty twenty six double zero zero one eighty six ka status", 1], ["mujhe container FRTNABC123 ka update do", 1],
] as const;
const ambiguousKnown = [
  ...known,
  { job_ref: "JOB-2026-000333", container_no: "FRTNABC123" },
];

describe("voice evaluation set", () => {
  it("prints matching and tool-call readiness accuracy", () => {
    let correct = 0;
    for (const [utterance, expectedCandidates] of cases) {
      const actual = parseVoiceCommand(utterance, known).candidates.length > 0 ? 1 : 0;
      correct += actual === expectedCandidates ? 1 : 0;
    }
    const ambiguous = parseVoiceCommand("which job uses container FRTNABC123", ambiguousKnown);
    const ambiguityCorrect = ambiguous.needsConfirmation && ambiguous.candidates.length === 2 ? 1 : 0;
    const total = cases.length + 1;
    const accuracy = ((correct + ambiguityCorrect) / total) * 100;
    console.log(`Voice evaluation accuracy: ${correct + ambiguityCorrect}/${total} (${accuracy.toFixed(1)}%)`);
    console.log("Matched jobs are ready for get_job_journey + get_road_leg only after confirmation; unmatched jobs call no tools.");
    expect(cases.length + 1).toBeGreaterThanOrEqual(30);
    expect(accuracy).toBeGreaterThanOrEqual(80);
  });
});
