"""Conservative final-transcript rules for a single booking field."""
import re

from booking_draft import BookingUpdate, RequestedFields, is_explicit_time

WORDS = dict(zip("one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split(), range(1, 21)))
NUMBER = r"(?:[1-9][0-9]?|" + "|".join(WORDS) + r")"


def deterministic_update(transcript: str, requested_field: RequestedFields | None = None) -> BookingUpdate | None:
    # Anchoring the entire utterance excludes negation, extra constraints, other
    # fields, questions and in-sentence changes. Preserve time wording for grounding.
    text = transcript.strip().rstrip(".!").strip()
    text = re.sub(r"^(?:actually,?\s+|please\s+)", "", text, flags=re.I)
    field = requested_field
    if isinstance(field, tuple):
        field = field[0] if len(field) == 1 else None
    party = re.fullmatch(
        rf"(?:change (?:the |my )?party size to |party of |"
        rf"(?:make (?:that|it) |for )(?={NUMBER}\s+guests?))"
        rf"(?P<number>{NUMBER})(?:\s+guests?)?", text, re.I)
    if party is None and field == "party_size":
        party = re.fullmatch(rf"(?:(?:make (?:that|it)|for) )?(?P<number>{NUMBER})(?:\s+guests?)?", text, re.I)
    if party:
        value = party["number"].lower()
        return BookingUpdate(date=None, time=None,
            party_size=int(value) if value.isdigit() else WORDS[value],
            guest_name=None, unclear_fields=[])
    time = re.fullmatch(r"(?:change (?:the |my )?time to |make (?:that|it) |at )(?P<time>.+)", text, re.I)
    phrase = time["time"] if time else text if field == "time" else None
    # Keep a smaller grammar than is_explicit_time, which checks grounding only.
    if phrase and re.fullmatch(
        r"(?:(?:0?[1-9]|1[0-2])(?::[0-5][0-9])?|"
        r"one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)"
        r"\s*(?:a\.?\s*m\.?|p\.?\s*m\.?)|"
        r"(?:[01][0-9]|2[0-3]):[0-5][0-9]|noon|midnight", phrase, re.I
    ) and is_explicit_time(phrase):
        return BookingUpdate(date=None, time=phrase, party_size=None, guest_name=None, unclear_fields=[])
    return None
