"""Downgrade or drop claims that are not supported by stored rows."""

import re

NUMBER_RE = re.compile(r"\d+(?:\.\d+)?")


def _norm(value: str) -> str:
    try:
        number = float(value)
    except ValueError:
        return value
    if number.is_integer():
        return str(int(number))
    return str(number)


def _numbers_in(value, found: set[str]) -> None:
    if isinstance(value, bool) or value is None:
        return
    if isinstance(value, int | float):
        found.add(_norm(str(value)))
        return
    if isinstance(value, str):
        for match in NUMBER_RE.findall(value):
            found.add(_norm(match))
        return
    if isinstance(value, dict):
        for item in value.values():
            _numbers_in(item, found)
        return
    if isinstance(value, list):
        for item in value:
            _numbers_in(item, found)


def verify_claims(claims: list[dict], steps: list[dict]) -> tuple[list[dict], list[dict]]:
    index: dict[str, dict] = {}
    for step in steps:
        for position, row in enumerate(step["rows"]):
            index[f"step{step['step_no']}:row{position}"] = row

    kept: list[dict] = []
    log: list[dict] = []
    for claim in claims:
        if claim["label"] == "hypothesis":
            everything: set[str] = set()
            for row in index.values():
                _numbers_in(row, everything)
            invented = [n for n in (_norm(m) for m in NUMBER_RE.findall(claim["text"])) if n not in everything]
            if invented:
                log.append({"text": claim["text"], "action": "dropped", "reason": f"numbers not in evidence: {invented}"})
                continue
            kept.append({**claim, "verified": True})
            continue
        refs = claim.get("evidence_refs") or []
        if not refs or any(ref not in index for ref in refs):
            log.append({"text": claim["text"], "action": "downgraded", "reason": "missing evidence ref"})
            kept.append({**claim, "label": "hypothesis", "verified": False})
            continue
        available: set[str] = set()
        for ref in refs:
            _numbers_in(index[ref], available)
        stated = [_norm(match) for match in NUMBER_RE.findall(claim["text"])]
        missing = [number for number in stated if number not in available]
        if missing:
            log.append({"text": claim["text"], "action": "dropped", "reason": f"numbers not in evidence: {missing}"})
            continue
        kept.append({**claim, "verified": True})
    return kept, log
