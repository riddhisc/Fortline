"""Keyword router. The LLM planner is optional; this path needs no network."""

import re
from datetime import date, timedelta

OUT_OF_SCOPE = ("weather", "politics", "election", "cricket", "stock price", "recipe")
KNOWN_PORTS = {
    "mundra": "Mundra",
    "nhava sheva": "Nhava Sheva",
    "chennai": "Chennai",
    "kolkata": "Kolkata",
    "cochin": "Cochin",
}


def _window(question: str, today: date) -> tuple[date, date]:
    q = question.lower()
    days = 30
    if "today" in q or "week" in q:
        days = 7
    if "month" in q:
        days = 30
    days = min(days, 90)
    return today - timedelta(days=days), today


def _port(question: str) -> str | None:
    q = question.lower()
    for key, label in KNOWN_PORTS.items():
        if key in q:
            return label
    match = re.search(r"through\s+([a-z][a-z\s]+?)(?:\s+delayed|\s+this|\s+last|\?|$)", q)
    if match:
        raw = match.group(1).strip()
        return KNOWN_PORTS.get(raw, raw.title())
    return None


def plan_question(question: str, today: date) -> dict:
    text = (question or "").strip()
    q = text.lower()
    if not text:
        return {"tools": [], "refusal": "empty", "message": "Ask a question about shipments, delays, or documents."}
    if any(word in q for word in OUT_OF_SCOPE):
        return {
            "tools": [],
            "refusal": "out_of_scope",
            "message": "I can't answer that with the available tools.",
        }
    date_from, date_to = _window(text, today)
    port = _port(text)
    calls: list[tuple[str, dict]] = []
    ref = re.search(r"shp-\d+", q, re.I)
    job = re.search(r"job-\d{4}-\d{6}", q, re.I)
    if job:
        job_ref = job.group(0).upper()
        calls.append(("get_job_journey", {"job_ref": job_ref}))
        calls.append(("get_road_leg", {"job_ref": job_ref}))
    if ref:
        shipment_ref = ref.group(0).upper()
        calls.append(("shipment_timeline", {"shipment_ref": shipment_ref}))
        calls.append(("shipment_document_check", {"shipment_ref": shipment_ref}))
    if any(word in q for word in ("delay", "delayed", "late", "carrier")):
        calls.append(("delays_by_port", {"date_from": date_from.isoformat(), "date_to": date_to.isoformat(), "port": port}))
        calls.append(("delays_by_carrier", {"date_from": date_from.isoformat(), "date_to": date_to.isoformat(), "port": port}))
        calls.append(("rules_fired", {"date_from": date_from.isoformat(), "date_to": date_to.isoformat()}))
    if any(word in q for word in ("supplier", "mismatch", "document")):
        calls.append(("mismatches_by_supplier", {"date_from": date_from.isoformat(), "date_to": date_to.isoformat()}))
        calls.append(("repeat_offenders", {"entity": "supplier", "window_days": (date_to - date_from).days}))
    if any(word in q for word in ("attention", "today", "needs", "open exception")):
        calls.append(("open_exceptions_summary", {"date_from": date_from.isoformat(), "date_to": date_to.isoformat()}))
    if "rule" in q and not any(name == "rules_fired" for name, _ in calls):
        calls.append(("rules_fired", {"date_from": date_from.isoformat(), "date_to": date_to.isoformat()}))

    deduped = []
    seen = set()
    for name, args in calls:
        if name in seen:
            continue
        seen.add(name)
        deduped.append({"name": name, "args": args})
    if not deduped:
        return {"tools": [], "refusal": "no_tool", "message": "I can't answer that with the available tools."}
    return {"tools": deduped[:5], "refusal": None, "message": ""}
