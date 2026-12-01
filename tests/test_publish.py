import pytest

from bot.collect import ET, NS, key
from bot.publish import validate


def test_validate_ok():
    s, iss = validate({"score": 6, "issues": [{"category": "source", "severity": "high", "fix": "x"}]})
    assert s == 6 and iss[0].category == "source"


@pytest.mark.parametrize("bad", [
    {"score": 11, "issues": []},
    {"score": 5, "issues": [{"category": "foo", "severity": "high", "fix": "x"}]},
])
def test_validate_rejects(bad):
    with pytest.raises(ValueError):
        validate(bad)


def test_key_fits_callback_data():
    assert len("disagree:" + key("https://glavred.net/" + "x" * 300)) <= 64


def test_human_message_used_and_capped():
    from bot.publish import human_message, MAX_HUMAN
    assert human_message(None) is None
    assert human_message({"message": "  "}) is None
    assert human_message({"message": " Привіт! "}) == "Привіт!"
    long = human_message({"message": "а" * (MAX_HUMAN + 50)})
    assert len(long) == MAX_HUMAN and long.endswith("…")
