from app.investigation.verifier import verify_claims


def test_missing_ref_is_downgraded_and_fake_number_is_dropped():
    steps = [{"step_no": 1, "tool_name": "delays_by_port", "rows": [{"late_count": 18, "total_count": 40}]}]
    claims = [
        {"text": "18 of 40 shipments are late", "label": "confirmed", "evidence_refs": ["step9:row0"]},
        {"text": "99 shipments vanished", "label": "confirmed", "evidence_refs": ["step1:row0"]},
        {"text": "18 of 40 shipments are late", "label": "confirmed", "evidence_refs": ["step1:row0"]},
    ]
    kept, log = verify_claims(claims, steps)
    assert kept[0]["label"] == "hypothesis"
    assert kept[0]["verified"] is False
    assert any(item["action"] == "dropped" for item in log)
    assert kept[-1]["verified"] is True
    assert len(kept) == 2
