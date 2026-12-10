import { FormEvent, useEffect, useMemo, useRef, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { api, type Investigation, type Step } from "../api";
import { ClaimBadge } from "../components/ClaimBadge";
import { parseVoiceCommand } from "../voice/command";

const SUGGESTIONS = [
  "Why were shipments through Mundra delayed this week?",
  "Which suppliers cause the most document mismatches?",
  "What needs attention today?",
  "Is shipment SHP-1001 consistent with its documents?",
];

type VoiceState = "idle" | "listening" | "thinking" | "speaking" | "error";
type SpeechRecognitionLike = {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  start: () => void;
  stop: () => void;
  onresult: ((event: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
  onerror: ((event: { error: string }) => void) | null;
  onend: (() => void) | null;
};

export function AskPage() {
  const [question, setQuestion] = useState(SUGGESTIONS[0]);
  const [result, setResult] = useState<Investigation | null>(null);
  const [active, setActive] = useState<string | null>(null);
  const [notice, setNotice] = useState("");
  const [voiceNotice, setVoiceNotice] = useState("");
  const [voiceState, setVoiceState] = useState<VoiceState>("idle");
  const [speechDerived, setSpeechDerived] = useState(false);
  const [confirmedJobRef, setConfirmedJobRef] = useState<string | null>(null);
  const [speakReplies, setSpeakReplies] = useState(true);
  const recognitionRef = useRef<SpeechRecognitionLike | null>(null);
  const startedAtRef = useRef(0);
  const knownJobs = useQuery({ queryKey: ["known-portline-jobs"], queryFn: api.knownPortlineJobs, staleTime: 30_000 });
  const parsed = useMemo(() => parseVoiceCommand(question, knownJobs.data || []), [question, knownJobs.data]);

  const prepare = useMutation({
    mutationFn: async () => { await api.seed(); await api.scan(); },
    onSuccess: () => setNotice("Demo data is loaded and the rules have been scanned."),
    onError: (error: Error) => setNotice(error.message),
  });
  const ask = useMutation({
    mutationFn: ({ value, meta }: { value: string; meta?: Record<string, unknown> }) => api.investigate(value, meta),
    onMutate: () => setVoiceState(speechDerived ? "thinking" : "idle"),
    onSuccess: (data) => {
      setResult(data); setActive(null); setVoiceState(speechDerived && speakReplies ? "speaking" : "idle");
      if (speechDerived && speakReplies) speakAnswer(data.summary, () => setVoiceState("idle"));
    },
    onError: (error: Error) => { setVoiceState("error"); setVoiceNotice(`I couldn't get an answer from Fortline. ${error.message}`); },
  });
  const draft = useMutation({
    mutationFn: (id: string) => api.proposeInvestigation(id),
    onSuccess: () => setNotice("Draft saved. Open Approvals to edit and approve it."),
  });

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "/" && document.activeElement?.tagName !== "INPUT" && document.activeElement?.tagName !== "TEXTAREA") {
        event.preventDefault(); document.getElementById("question")?.focus();
      }
      if (event.key === "Escape") setActive(null);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  function beginListening() {
    const browserWindow = window as Window & { SpeechRecognition?: new () => SpeechRecognitionLike; webkitSpeechRecognition?: new () => SpeechRecognitionLike };
    const SpeechRecognition = browserWindow.SpeechRecognition || browserWindow.webkitSpeechRecognition;
    if (!SpeechRecognition) { setVoiceState("error"); setVoiceNotice("Voice input is not supported in this browser. You can always type your question below."); return; }
    window.speechSynthesis?.cancel();
    const recognition = new SpeechRecognition();
    recognition.lang = "en-IN"; recognition.interimResults = true; recognition.continuous = false;
    recognition.onresult = (event) => {
      const text = Array.from(event.results).map((item) => item[0]?.transcript || "").join(" ").trim();
      if (text) { setQuestion(text); setSpeechDerived(true); setConfirmedJobRef(null); setVoiceNotice("Transcript captured. Edit it if needed, then confirm any job reference before asking."); }
    };
    recognition.onerror = (event) => {
      const messages: Record<string, string> = { "not-allowed": "Microphone access was denied. Allow the microphone or use the typed fallback.", "no-speech": "I didn't hear speech. Try again or type your question.", network: "The browser speech service is unavailable. You can still use typed questions." };
      setVoiceState("error"); setVoiceNotice(messages[event.error] || "Voice input failed. You can still type your question.");
    };
    recognition.onend = () => setVoiceState((state) => state === "listening" ? "idle" : state);
    recognitionRef.current = recognition; setVoiceNotice("Listening… speak your question, job reference, or container number."); setVoiceState("listening"); recognition.start();
  }
  function stopListening() { recognitionRef.current?.stop(); setVoiceState("idle"); }
  function stopSpeaking() { window.speechSynthesis?.cancel(); setVoiceState("idle"); }

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    if (!question.trim()) return;
    if (speechDerived && knownJobs.isSuccess && parsed.message && parsed.candidates.length === 0) { setVoiceState("error"); setVoiceNotice(parsed.message); return; }
    if (speechDerived && parsed.needsConfirmation && confirmedJobRef !== parsed.jobRef) { setVoiceNotice(parsed.message || "Please confirm the job reference first."); return; }
    setResult(null); startedAtRef.current = performance.now();
    const value = confirmedJobRef ? `${question} ${confirmedJobRef}` : question;
    const meta = speechDerived ? { transcript: question, parsed_intent: parsed.intent, matched_job_ref: confirmedJobRef || parsed.jobRef, recognition_language: "en-IN", started_at_ms: startedAtRef.current } : undefined;
    ask.mutate({ value, meta });
  }

  const drawer = findEvidence(result, active);
  const needsReadback = speechDerived && knownJobs.isSuccess && parsed.candidates.length > 0 && confirmedJobRef !== parsed.jobRef;
  const answerSummary = result && result.steps.length > 0 && result.steps.every((step) => step.row_count === 0) ? "I don't have that in Fortline." : result?.summary;
  return (
    <div className="mx-auto max-w-6xl">
      <div className="mb-4 flex items-end justify-between gap-4"><div><h1 className="text-2xl font-semibold tracking-tight">Ask Fortline</h1><p className="mt-1 text-sm text-[#8fa5a1]">Confirmed claims cite rows. Hypotheses are labeled and never treated as facts.</p></div><button className="rounded-md border border-white/20 bg-white/[.04] px-3 py-2 text-sm font-medium" onClick={() => prepare.mutate()} disabled={prepare.isPending}>{prepare.isPending ? "Loading demo…" : "Load demo data"}</button></div>
      {notice && <p className="mb-3 rounded-md bg-indigo-400/10 px-3 py-2 text-sm text-indigo-100">{notice}</p>}
      <section className="rounded-xl border border-indigo-300/20 bg-indigo-400/10 p-4" aria-label="Voice mode">
        <div className="flex flex-wrap items-center justify-between gap-3"><div><h2 className="font-semibold text-indigo-100">Voice mode</h2><p className="text-xs text-indigo-200">Browser speech recognition, demo quality; your browser may send audio to its speech service.</p></div><div className="flex items-center gap-2"><label className="flex items-center gap-2 text-xs text-indigo-100"><input type="checkbox" checked={speakReplies} onChange={(event) => setSpeakReplies(event.target.checked)} /> Speak replies</label>{voiceState === "speaking" && <button type="button" className="rounded-md border border-indigo-300/30 bg-white/[.04] px-3 py-1.5 text-xs font-semibold" onClick={stopSpeaking}>Stop speaking</button>}<button type="button" className="rounded-md bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white disabled:opacity-60" onClick={voiceState === "listening" ? stopListening : beginListening} disabled={voiceState === "thinking"}>{voiceState === "listening" ? "Stop listening" : "Push to talk"}</button></div></div>
        <p className="mt-3 text-xs font-semibold uppercase tracking-wide text-indigo-300">State: {voiceState}</p>{voiceNotice && <p className="mt-1 text-sm text-indigo-100" role="status">{voiceNotice}</p>}
        {speechDerived && parsed.message && parsed.candidates.length === 0 && knownJobs.isSuccess && <p className="mt-2 rounded-md bg-amber-400/15 px-3 py-2 text-sm text-amber-100">{parsed.message}</p>}
        {needsReadback && <div className="mt-2 rounded-md bg-white/[.04] p-3 text-sm text-indigo-100"><p>{parsed.message}</p><div className="mt-2 flex flex-wrap gap-2">{parsed.candidates.map((job) => <button key={job.job_ref} type="button" className="rounded-md border border-indigo-300/30 px-2 py-1 text-xs font-semibold" onClick={() => { setConfirmedJobRef(job.job_ref); setVoiceNotice(`Confirmed ${job.job_ref}. I will use that job.`); }}>{job.job_ref}{job.container_no ? ` · ${job.container_no}` : ""}</button>)}</div></div>}
      </section>
      <form onSubmit={onSubmit} className="mt-4 flex gap-2"><label className="sr-only" htmlFor="question">Question or voice transcript</label><textarea id="question" value={question} onChange={(event) => { setQuestion(event.target.value); setSpeechDerived(false); setConfirmedJobRef(null); }} rows={2} className="w-full rounded-lg border border-white/20 bg-white/[.04] px-3 py-2 text-sm" aria-label="Editable voice transcript or typed question" /><button className="h-fit rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white disabled:opacity-60" disabled={ask.isPending || (speechDerived && knownJobs.isSuccess && (parsed.candidates.length === 0 || needsReadback))}>{ask.isPending ? "Thinking…" : "Ask"}</button></form>
      <div className="mt-3 flex flex-wrap gap-2">{SUGGESTIONS.map((item) => <button key={item} className="rounded-full bg-white/[.04] px-3 py-1 text-xs text-slate-300 ring-1 ring-white/10" onClick={() => { setQuestion(item); setSpeechDerived(false); }} type="button">{item}</button>)}</div>
      {ask.isError && <p className="mt-4 text-sm text-red-300">{(ask.error as Error).message} <button className="underline" onClick={() => ask.mutate({ value: question })} type="button">Retry</button></p>}
      <div className="mt-6 grid gap-4 lg:grid-cols-2" aria-live="polite"><section className="rounded-xl border border-white/10 bg-white/[.04] p-4"><h2 className="text-xs font-semibold uppercase tracking-wide text-[#8fa5a1]">Investigation trace</h2><ol className="mt-3 space-y-2">{(result?.steps || []).map((step) => <li key={step.step_no} className="flex items-center justify-between rounded-md bg-white/[.04] px-3 py-2 text-sm"><span className="font-mono text-xs">{step.tool_name}</span><span className="tabular-nums text-[#8fa5a1]">{step.row_count} rows · {step.duration_ms} ms</span></li>)}{!result && <li className="text-sm text-[#8fa5a1]">The trace appears here after you ask.</li>}</ol></section><section className="rounded-xl border border-white/10 bg-white/[.04] p-4"><h2 className="text-xs font-semibold uppercase tracking-wide text-[#8fa5a1]">Answer</h2>{result ? <div className="mt-3 space-y-3">{confirmedJobRef && <p className="font-mono text-xs text-[#8fa5a1]">Job reference: {confirmedJobRef}</p>}<p className="text-sm font-medium">{answerSummary}</p>{result.claims.map((claim) => <ClaimBadge key={claim.text} claim={claim} onSelect={() => setActive(claim.evidence_refs[0] || null)} />)}{result.limitations.length > 0 && <ul className="list-disc pl-5 text-xs text-[#8fa5a1]">{result.limitations.map((item) => <li key={item}>{item}</li>)}</ul>}{result.recommended_actions[0] && <div className="rounded-lg border border-indigo-300/20 bg-indigo-400/10 p-3"><p className="text-sm">{result.recommended_actions[0].reason}</p><button className="mt-2 rounded-md bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white" onClick={() => draft.mutate(result.id)} type="button">Draft email</button></div>}</div> : <p className="mt-3 text-sm text-[#8fa5a1]">Load the demo, then ask about Mundra.</p>}</section></div>
      {drawer && <aside className="mt-4 rounded-xl border border-white/10 bg-white/[.04] p-4"><div className="flex items-center justify-between"><h2 className="text-sm font-semibold">Evidence {active}</h2><button className="text-xs text-[#8fa5a1]" onClick={() => setActive(null)} type="button">Close</button></div><p className="mt-1 font-mono text-xs text-[#8fa5a1]">{drawer.step.tool_name}</p><pre className="mt-3 max-h-72 overflow-auto rounded-md bg-slate-950 p-3 text-xs text-slate-100">{JSON.stringify(drawer.row, null, 2)}</pre></aside>}
    </div>
  );
}

function speakAnswer(summary: string, onEnd: () => void) { if (!window.speechSynthesis || !summary) { onEnd(); return; } const utterance = new SpeechSynthesisUtterance(summary.split(/(?<=[.!?])\s+/).slice(0, 2).join(" ")); utterance.lang = "en-IN"; utterance.onend = onEnd; utterance.onerror = onEnd; window.speechSynthesis.cancel(); window.speechSynthesis.speak(utterance); }

function findEvidence(result: Investigation | null, ref: string | null): { step: Step; row: Record<string, unknown> } | null { if (!result || !ref) return null; const match = /step(\d+):row(\d+)/.exec(ref); if (!match) return null; const step = result.steps.find((item) => item.step_no === Number(match[1])); if (!step) return null; return { step, row: step.rows[Number(match[2])] || {} }; }
