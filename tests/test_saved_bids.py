from saved_bids import legacy_record, list_signature, needs_review


def test_recovery_preserves_id_notes_and_bid():
    parcel, data = legacy_record({"id": "001 a", "address": "Mobile home · 12 Main",
                                  "status": "Won", "cents": 123456, "sale": "prior.pdf", "notes": "Check deed"})
    assert parcel == "001 A"
    assert (data["address"], data["kind"], data["cents"], data["notes"]) == ("12 Main", "Mobile homes", 123456, "Check deed")


def test_missing_property_decision_is_specific_to_the_compared_list():
    row = {"parcel": "001", "details": {"kind": "Real estate"}}
    ids = {"002"}
    version = list_signature("2026 list", ids)
    assert needs_review(row, ids, version, False)
    assert not needs_review(row, {"001", "002"}, version, False)
    row["details"]["kept_on"] = version
    assert not needs_review(row, ids, version, False)
    assert needs_review(row, ids, list_signature("next list", ids), False)
    row["details"]["kind"] = "Mobile homes"
    assert not needs_review(row, ids, "revised", False)
    assert needs_review(row, ids, "revised", True)
