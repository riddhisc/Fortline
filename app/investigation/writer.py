"""Turn tool rows into labeled claims. Numbers are copied from the rows."""

from app.investigation.tools.registry import TOOL_DOCS


def _ref(step_no: int, index: int) -> str:
    return f"step{step_no}:row{index}"


def write_answer(question: str, steps: list[dict]) -> dict:
    if not steps:
        names = ", ".join(tool["name"] for tool in TOOL_DOCS)
        return {
            "summary": "I can't answer that with the available tools.",
            "claims": [],
            "recommended_actions": [],
            "limitations": [f"MARITERA can answer with these tools: {names}."],
        }

    claims: list[dict] = []
    limitations: list[str] = []
    any_rows = False
    saw_delays = False
    for step in steps:
        rows = step["rows"]
        if not rows:
            limitations.append(f"{step['tool_name']} returned no rows.")
            continue
        any_rows = True
        name = step["tool_name"]
        step_no = step["step_no"]
        row = rows[0]
        if name == "delays_by_port":
            saw_delays = row.get("late_count", 0) > 0
            claims.append(
                {
                    "text": (
                        f"{row['late_count']} of {row['total_count']} {row['port']} shipments "
                        "are past their expected arrival date."
                    ),
                    "label": "confirmed",
                    "evidence_refs": [_ref(step_no, 0)],
                }
            )
            if row.get("late_with_qty_mismatch"):
                claims.append(
                    {
                        "text": (
                            f"{row['late_with_qty_mismatch']} of the late {row['port']} shipments "
                            "also have an invoice and packing list quantity mismatch."
                        ),
                        "label": "confirmed",
                        "evidence_refs": [_ref(step_no, 0)],
                    }
                )
        elif name == "delays_by_carrier":
            claims.append(
                {
                    "text": f"{row['late_count']} late shipments are with {row['carrier']}.",
                    "label": "confirmed",
                    "evidence_refs": [_ref(step_no, 0)],
                }
            )
        elif name == "mismatches_by_supplier":
            claims.append(
                {
                    "text": f"{row['supplier']} accounts for {row['mismatch_count']} document mismatches.",
                    "label": "confirmed",
                    "evidence_refs": [_ref(step_no, 0)],
                }
            )
        elif name == "rules_fired":
            claims.append(
                {
                    "text": f"{row['rule_code']} fired {row['count']} times.",
                    "label": "confirmed",
                    "evidence_refs": [_ref(step_no, 0)],
                }
            )
        elif name == "repeat_offenders":
            claims.append(
                {
                    "text": f"{row['name']} appears on {row['exception_count']} exceptions.",
                    "label": "confirmed",
                    "evidence_refs": [_ref(step_no, 0)],
                }
            )
        elif name == "open_exceptions_summary":
            claims.append(
                {
                    "text": (
                        f"{row['open_count']} open exceptions need attention, "
                        f"including {row['high_count']} high severity."
                    ),
                    "label": "confirmed",
                    "evidence_refs": [_ref(step_no, 0)],
                }
            )
        elif name == "shipment_timeline":
            claims.append(
                {
                    "text": f"{row['reference_no']} has {row['event_count']} tracking events and status {row['status']}.",
                    "label": "confirmed",
                    "evidence_refs": [_ref(step_no, 0)],
                }
            )
        elif name == "shipment_document_check":
            if row["quantities_match"]:
                text = (
                    f"{row['reference_no']} invoice quantity {int(row['invoice_qty'])} matches "
                    f"packing quantity {int(row['packing_qty'])}."
                )
            else:
                text = (
                    f"{row['reference_no']} invoice quantity {int(row['invoice_qty'])} does not match "
                    f"packing quantity {int(row['packing_qty'])}."
                )
            claims.append({"text": text, "label": "confirmed", "evidence_refs": [_ref(step_no, 0)]})

    if not any_rows:
        return {
            "summary": "No rows matched that question.",
            "claims": [],
            "recommended_actions": [],
            "limitations": limitations or ["The tools returned no rows."],
        }

    if saw_delays:
        claims.append(
            {
                "text": "Port congestion may explain part of the delay, but the data has no congestion field.",
                "label": "hypothesis",
                "evidence_refs": [],
            }
        )
        limitations.append("No congestion field is stored, so the cause of the delay is not proven.")

    confirmed = [claim["text"] for claim in claims if claim["label"] == "confirmed"]
    summary = confirmed[0] if confirmed else "The tools returned rows, but no confirmed claim was written."
    actions = []
    carrier_steps = [step for step in steps if step["tool_name"] == "delays_by_carrier" and step["rows"]]
    if carrier_steps and carrier_steps[0]["rows"][0]["late_count"] >= 5:
        top = carrier_steps[0]["rows"][0]
        actions.append(
            {
                "type": "email_forwarder",
                "reason": f"{top['late_count']} late shipments are with {top['carrier']}.",
                "exception_ids": [],
            }
        )
    return {
        "summary": summary,
        "claims": claims,
        "recommended_actions": actions,
        "limitations": limitations,
    }
