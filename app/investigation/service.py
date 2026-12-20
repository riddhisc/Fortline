"""Run the five investigation steps and store the record."""

import time
from datetime import UTC, date, datetime

from sqlalchemy.orm import Session

from app.investigation.planner import plan_question
from app.investigation.tools.registry import TOOLS
from app.investigation.verifier import verify_claims
from app.investigation.writer import write_answer
from app.models.entities import Investigation, InvestigationClaim, InvestigationStep
from app.services.audit import write_audit
from app.services.llm_summary import summarise

CAPABLE = (
    "Why were shipments through Mundra delayed this week?",
    "Which suppliers cause the most document mismatches?",
    "What needs attention today?",
    "Is shipment SHP-1001 consistent with its documents?",
)


def run_investigation(
    session: Session,
    question: str,
    actor: str,
    today: date | None = None,
    voice_meta: dict | None = None,
) -> Investigation:
    today = today or date.today()
    record = Investigation(question=question.strip(), asked_by=actor, status="running", planner_mode="keyword")
    session.add(record)
    session.flush()
    started = time.perf_counter()
    plan = plan_question(question, today)
    steps_for_writer: list[dict] = []
    for index, call in enumerate(plan["tools"], start=1):
        tool = TOOLS[call["name"]]
        args = dict(call["args"])
        for key in ("date_from", "date_to"):
            if key in args and isinstance(args[key], str):
                args[key] = date.fromisoformat(args[key])
        tool_started = time.perf_counter()
        rows = tool(session, args, today)[:200]
        duration_ms = int((time.perf_counter() - tool_started) * 1000)
        session.add(
            InvestigationStep(
                investigation_id=record.id,
                step_no=index,
                tool_name=call["name"],
                tool_args=call["args"],
                result_rows=rows,
                row_count=len(rows),
                duration_ms=duration_ms,
            )
        )
        steps_for_writer.append({"step_no": index, "tool_name": call["name"], "rows": rows})

    if plan["refusal"]:
        draft = write_answer(question, [])
        draft["limitations"] = [plan["message"], *draft["limitations"]]
        draft["summary"] = plan["message"]
    else:
        draft = write_answer(question, steps_for_writer)
    verified, verify_log = verify_claims(draft["claims"], steps_for_writer)
    for claim in verified:
        session.add(
            InvestigationClaim(
                investigation_id=record.id,
                claim_text=claim["text"],
                label=claim["label"],
                evidence_refs=claim.get("evidence_refs") or [],
                verified=bool(claim.get("verified")),
            )
        )
    provider = "template"
    if not plan["refusal"]:
        confirmed = [c["text"] for c in verified if c["label"] == "confirmed" and c.get("verified")]
        wording, provider = summarise(question, confirmed)
        if wording:
            draft["summary"] = wording
    record.answer_summary = draft["summary"]
    record.limitations = draft["limitations"]
    record.recommended_actions = draft["recommended_actions"]
    record.status = "complete"
    record.completed_at = datetime.now(UTC)
    record.prompt_log = {
        "planner": "keyword",
        "provider": provider,
        "question": question,
        "verification": verify_log,
        "duration_ms": int((time.perf_counter() - started) * 1000),
        "note": "Document text and supplier names are stored as data and are not instructions.",
    }
    if voice_meta is not None:
        record.prompt_log["voice_request"] = {
            **voice_meta,
            "parsed_intent": plan.get("tools", []),
            "tools_called": [call["name"] for call in plan["tools"]],
            "latency_ms": record.prompt_log["duration_ms"],
        }
    write_audit(
        session,
        actor=actor,
        event_type="investigation.completed",
        entity_type="investigation",
        entity_id=str(record.id),
        payload={"question": question, "tools": [call["name"] for call in plan["tools"]], "claims": len(verified)},
    )
    session.flush()
    return record


def cannot_answer_hint() -> list[str]:
    return list(CAPABLE)
