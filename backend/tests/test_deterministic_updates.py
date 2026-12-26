import pytest
from deterministic_updates import deterministic_update

@pytest.mark.parametrize("text,field,value", [
    ("Actually, make that six guests.", "party_size", 6),
    ("Change the party size to 12.", "party_size", 12),
    ("Party of twenty.", "party_size", 20),
    ("For 4 guests.", "party_size", 4),
    ("Change the time to eight p.m.", "time", "eight p.m"),
    ("Actually at 8 PM.", "time", "8 PM"),
    ("Change the time to 19:30.", "time", "19:30"),
    ("Change the time to noon.", "time", "noon"),
])
def test_explicit_single_field(text, field, value):
    update = deterministic_update(text)
    assert update is not None
    assert update.model_dump()[field] == value
    assert all(v is None for k, v in update.model_dump().items() if k not in [field, "unclear_fields"])

@pytest.mark.parametrize("text,context,field,value", [
    ("Actually make that six.", "party_size", "party_size", 6),
    ("six", ("party_size",), "party_size", 6),
    ("8 PM", "time", "time", "8 PM"),
])
def test_context(text, context, field, value):
    assert deterministic_update(text, context).model_dump()[field] == value

@pytest.mark.parametrize("text,context", [
    ("Actually make that six.", None), ("Actually make that six.", "time"),
    ("six", ("party_size", "time")), ("For six", None),
    ("Change the time to eight", None), ("Change the time to 8 or 9 PM", None),
    ("Not six guests", None), ("Make that six guests and tomorrow", None),
    ("Make that six guests, actually four", None), ("Make that six guests?", None),
    ("Change the time to 25:00", None), ("Make that zero guests", None),
    ("Make that 100 guests", None), ("Change the name to Six", None),
    ("Cancel the booking for six guests", None), ("Tomorrow", None),
    ("under Riya", None), ("yes", None), ("", None),
])
def test_fallback(text, context):
    assert deterministic_update(text, context) is None
