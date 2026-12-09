"""redact_sensitive_processor covers nested data and credentials inside free text (issue #38)."""

import json

from src.core.logging import redact_sensitive_processor

OPENAI_KEY = "sk-" + "A1b2C3d4E5f6G7h8I9j0K1l2"
GOOGLE_KEY = "AIza" + "SyD-abcdefghijklmnopqrstuvwxyz012345"
BEARER = "Bearer " + "eyJhbGciOiJIUzI1NiJ9.payload.signature"


def run(event: dict) -> dict:
    return dict(redact_sensitive_processor(None, "info", event))


def dumped(event: dict) -> str:
    return json.dumps(run(event), default=str)


def test_top_level_sensitive_keys_are_still_redacted():
    out = run({"event": "login", "password": "hunter2", "Authorization": BEARER})
    assert out["password"] == "[REDACTED]"
    assert out["Authorization"] == "[REDACTED]"
    assert out["event"] == "login"


def test_nested_mappings_and_lists_are_redacted():
    event = {
        "event": "provider call",
        "request": {"headers": {"X-Api-Key-Name": "ok", "api_key": OPENAI_KEY}, "body": {"password": "p"}},
        "attempts": [{"token": "t1"}, {"token": "t2", "status": 500}],
        "pair": ("user", {"secret": "s"}),
    }
    out = run(event)
    assert out["request"]["headers"]["api_key"] == "[REDACTED]"
    assert out["request"]["body"]["password"] == "[REDACTED]"
    assert out["attempts"] == [{"token": "[REDACTED]"}, {"token": "[REDACTED]", "status": 500}]
    assert out["pair"] == ("user", {"secret": "[REDACTED]"})
    assert out["request"]["headers"]["X-Api-Key-Name"] == "ok"


def test_credentials_inside_free_text_are_scrubbed():
    for leaked in (OPENAI_KEY, GOOGLE_KEY, BEARER):
        text = dumped(
            {"event": "upstream failed", "error": f"401 from provider: invalid credential {leaked} (retry)"}
        )
        assert leaked not in text
        assert "[REDACTED]" in text
        assert "upstream failed" in text and "retry" in text


def test_exception_objects_are_scrubbed():
    out = run({"event": "failed", "error": RuntimeError(f"bad key {OPENAI_KEY}")})
    assert OPENAI_KEY not in out["error"]
    assert out["error"].startswith("bad key ")


def test_credentials_nested_in_lists_of_strings_are_scrubbed():
    assert OPENAI_KEY not in dumped({"event": "x", "lines": ["ok", f"key={OPENAI_KEY}"]})


def test_newlines_are_still_flattened_at_any_depth():
    out = run({"event": "a\nb", "ctx": {"note": "line1\r\nline2\tend"}})
    assert out["event"] == "a b"
    assert out["ctx"]["note"] == "line1  line2 end"


def test_caller_objects_are_not_modified():
    payload = {"api_key": OPENAI_KEY, "items": [f"Bearer {'x' * 20}"]}
    run({"event": "x", "payload": payload})
    assert payload == {"api_key": OPENAI_KEY, "items": [f"Bearer {'x' * 20}"]}


def test_cycles_and_deep_nesting_do_not_stall():
    cyclic: dict = {"name": "loop"}
    cyclic["self"] = cyclic
    out = run({"event": "x", "data": cyclic})
    assert out["data"]["name"] == "loop"
    deep: dict = {}
    node = deep
    for _ in range(50):
        node["next"] = {}
        node = node["next"]
    json.dumps(run({"event": "x", "deep": deep}))


def test_ordinary_values_pass_through():
    out = run(
        {"event": "ok", "count": 3, "ratio": 0.5, "flag": True, "missing": None, "word": "sky-high tokenizer"}
    )
    assert out == {
        "event": "ok",
        "count": 3,
        "ratio": 0.5,
        "flag": True,
        "missing": None,
        "word": "sky-high tokenizer",
    }
