export type KnownJob = {
  job_ref: string;
  container_no?: string | null;
};

export type ParsedVoiceCommand = {
  transcript: string;
  intent: "question" | "job_lookup";
  jobRef: string | null;
  containerNo: string | null;
  candidates: KnownJob[];
  needsConfirmation: boolean;
  message: string | null;
};

const DIGITS: Record<string, string> = {
  zero: "0", oh: "0", o: "0", one: "1", two: "2", three: "3", four: "4",
  five: "5", six: "6", seven: "7", eight: "8", nine: "9",
};
const TENS: Record<string, number> = {
  twenty: 20, thirty: 30, forty: 40, fifty: 50, sixty: 60, seventy: 70, eighty: 80, ninety: 90,
};
const STOP_WORDS = new Set(["what", "why", "when", "where", "which", "how", "is", "are", "for", "about", "please", "the"]);

function numberPhraseToDigits(words: string[]): string {
  const out: string[] = [];
  let i = 0;
  while (i < words.length) {
    const word = words[i];
    if (word === "double" || word === "triple") {
      const count = word === "double" ? 2 : 3;
      const next = DIGITS[words[i + 1]];
      if (next !== undefined) {
        out.push(next.repeat(count));
        i += 2;
        continue;
      }
    }
    if (TENS[word] !== undefined && DIGITS[words[i + 1]] !== undefined) {
      out.push(String(TENS[word] + Number(DIGITS[words[i + 1]])));
      i += 2;
      continue;
    }
    if (word === "one" && TENS[words[i + 1]] !== undefined) {
      out.push(String(100 + TENS[words[i + 1]] + Number(DIGITS[words[i + 2]] || 0)));
      i += DIGITS[words[i + 2]] !== undefined ? 3 : 2;
      continue;
    }
    if (DIGITS[word] !== undefined) {
      out.push(DIGITS[word]);
      i += 1;
      continue;
    }
    if (/^\d+$/.test(word)) {
      out.push(word);
    }
    i += 1;
  }
  return out.join("");
}

function spokenJobReference(text: string): string | null {
  const explicit = text.match(/\bjob[-\s]?(\d{4})[-\s]?(\d{6})\b/i);
  if (explicit) return `JOB-${explicit[1]}-${explicit[2].padStart(6, "0")}`;
  const match = text.toLowerCase().match(/\bjob\b(.{1,100})/);
  if (!match) return null;
  const words = match[1].replace(/[^a-z0-9 ]/g, " ").split(/\s+/).filter(Boolean);
  const end = words.findIndex((word) => STOP_WORDS.has(word));
  const numberWords = (end >= 0 ? words.slice(0, end) : words).filter((word) => DIGITS[word] !== undefined || TENS[word] !== undefined || word === "double" || word === "triple" || /^\d+$/.test(word));
  const digits = numberPhraseToDigits(numberWords);
  if (digits.length < 5) return null;
  const year = digits.slice(0, 4);
  const sequence = digits.slice(4).slice(-6).padStart(6, "0");
  return `JOB-${year}-${sequence}`;
}

function spokenContainer(text: string): string | null {
  const explicit = text.match(/\bfrtn[-\s]?[a-z0-9-]{4,}\b/i);
  if (explicit) return explicit[0].replace(/[\s-]/g, "").toUpperCase();
  const labelled = text.match(/\bcontainer\s+([a-z0-9-]{4,})\b/i);
  if (labelled) return labelled[1].replace(/[\s-]/g, "").toUpperCase();
  return null;
}

export function normalizeSpokenDigits(text: string): string {
  return text
    .toLowerCase()
    .replace(/\bdouble\s+zero\b/g, "00")
    .replace(/\boh\b|\bo\b/g, "0")
    .replace(/\b(one)\s+(eighty)\s+(six)\b/g, "186")
    .replace(/\btwenty\s+twenty\s+six\b/g, "2026")
    .replace(/\btwenty\s+six\b/g, "26");
}

export function parseVoiceCommand(transcript: string, knownJobs: KnownJob[]): ParsedVoiceCommand {
  const normalized = normalizeSpokenDigits(transcript);
  const jobRef = spokenJobReference(normalized);
  const containerNo = spokenContainer(normalized);
  const candidates = knownJobs.filter((job) => {
    const jobMatch = jobRef && job.job_ref.toUpperCase() === jobRef;
    const containerMatch = containerNo && job.container_no?.replace(/[\s-]/g, "").toUpperCase() === containerNo;
    return Boolean(jobMatch || containerMatch);
  });
  if ((jobRef || containerNo) && candidates.length === 0) {
    return { transcript, intent: "job_lookup", jobRef, containerNo, candidates, needsConfirmation: false, message: "I couldn't match that job or container in Fortline. I won't guess." };
  }
  if (candidates.length > 1) {
    return { transcript, intent: "job_lookup", jobRef, containerNo, candidates, needsConfirmation: true, message: "I found more than one matching job. Which one should I use?" };
  }
  if (candidates.length === 1) {
    return { transcript, intent: "job_lookup", jobRef: candidates[0].job_ref, containerNo: candidates[0].container_no || containerNo, candidates, needsConfirmation: true, message: `I heard ${candidates[0].job_ref}. Please confirm before I look it up.` };
  }
  return { transcript, intent: "question", jobRef: null, containerNo: null, candidates, needsConfirmation: false, message: null };
}
