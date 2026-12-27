from nexus.masking import mask_mapping, mask_text


def test_masks_secrets_emails_phones_and_names():
    text = (
        "api_key=sk-synthetic-DEMOONLY-9f3a2c user alex.rivera@example.test "
        "phone +1-555-014-2219 contact_name=Alex Rivera Bearer abc.def-123"
    )
    masked, counts = mask_text(text)
    assert "sk-synthetic" not in masked
    assert "alex.rivera@example.test" not in masked
    assert "555-014-2219" not in masked
    assert "Alex Rivera" not in masked
    assert counts["secret"] >= 2 and counts["email"] == 1 and counts["phone"] == 1 and counts["name"] == 1


def test_operational_text_is_untouched():
    text = "too many connections; pool exhausted on DB-01"
    masked, counts = mask_text(text)
    assert masked == text
    assert sum(counts.values()) == 0


def test_mask_mapping_walks_nested_values():
    masked, counts = mask_mapping({"a": ["password: hunter2"], "b": {"c": "x@example.test"}, "n": 3})
    assert "hunter2" not in str(masked)
    assert masked["n"] == 3
    assert counts["secret"] == 1 and counts["email"] == 1
