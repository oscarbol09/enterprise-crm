"""
Extraction of the analysis object from free-form provider replies, and per-provider model selection.

Providers do not reliably return bare JSON even when asked to: Claude has no JSON response mode,
and chat models like to wrap the object in a Markdown block or add a sentence before or after it.
"""

import json
import types

import litellm
import pytest
from src.core.config import settings
from src.services.ai_service import (
    AIConfigurationError,
    AIProviderError,
    MultiModelRouter,
    parse_llm_analysis_json,
)

VALID = {
    "executive_summary": "El cliente confirma presupuesto para el segundo trimestre.",
    "key_commitments_identified": ["Enviar propuesta revisada"],
    "detected_sentiment": "positive",
    "suggested_next_step": "Agendar llamada con compras",
    "action_proposals": [],
}


def _doc(**overrides: object) -> str:
    return json.dumps({**VALID, **overrides}, ensure_ascii=False)


@pytest.mark.parametrize(
    "reply",
    [
        _doc(),
        f"\n\n   {_doc()}   \n",
        f"```json\n{_doc()}\n```",
        f"```\n{_doc()}\n```",
        f"Claro, aquí está el resultado:\n\n```JSON\n{_doc()}\n```\n\n¿Necesitas algo más?",
        f"Resultado del análisis: {_doc()} Fin.",
    ],
    ids=["bare", "padded", "json-fence", "plain-fence", "fence-with-chatter", "inline-with-chatter"],
)
def test_extracts_the_analysis_object_from_common_reply_shapes(reply: str) -> None:
    parsed = parse_llm_analysis_json(reply)
    assert parsed.executive_summary == VALID["executive_summary"]
    assert parsed.detected_sentiment == "positive"


def test_braces_inside_string_values_do_not_confuse_extraction() -> None:
    reply = "Nota previa {sin cerrar\n" + _doc(executive_summary="Usa la plantilla {cliente} } en el correo")
    assert parse_llm_analysis_json(reply).executive_summary == "Usa la plantilla {cliente} } en el correo"


def test_skips_objects_that_do_not_match_the_contract_and_takes_the_first_that_does() -> None:
    reply = (
        'Metadatos: {"model": "x", "latency_ms": 812}\n'
        f"```json\n{_doc(executive_summary='primero válido')}\n```\n"
        f"```json\n{_doc(executive_summary='segundo válido')}\n```"
    )
    assert parse_llm_analysis_json(reply).executive_summary == "primero válido"


def test_reports_the_schema_error_when_json_is_present_but_never_valid() -> None:
    with pytest.raises(AIProviderError, match="schema validation") as excinfo:
        parse_llm_analysis_json(_doc(detected_sentiment="euphoric"))
    assert "detected_sentiment" in str(excinfo.value)


def test_scan_is_bounded_so_a_flood_of_objects_cannot_hide_a_late_payload() -> None:
    flood = " ".join(f'{{"n": {i}}}' for i in range(30))
    with pytest.raises(AIProviderError, match="schema validation"):
        parse_llm_analysis_json(f"{flood} {_doc()}")


@pytest.mark.parametrize("reply", ["No pude analizar la nota.", "{roto", "```json\n```"])
def test_rejects_replies_without_any_json_object(reply: str) -> None:
    with pytest.raises(AIProviderError, match="schema validation"):
        parse_llm_analysis_json(reply)


@pytest.mark.parametrize("reply", ["", "  \n\t ", None])
def test_rejects_empty_replies(reply: str | None) -> None:
    with pytest.raises(AIProviderError, match="empty response"):
        parse_llm_analysis_json(reply)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("provider", "setting"),
    [("gemini", "GEMINI_MODEL"), ("claude", "ANTHROPIC_MODEL"), ("openai", "OPENAI_MODEL")],
)
async def test_litellm_receives_the_model_configured_for_each_provider(
    monkeypatch: pytest.MonkeyPatch, provider: str, setting: str
) -> None:
    monkeypatch.setattr(settings, setting, f"custom/{provider}-model")
    seen: dict[str, object] = {}

    async def fake_acompletion(**kwargs: object) -> types.SimpleNamespace:
        seen.update(kwargs)
        message = types.SimpleNamespace(content=_doc())
        return types.SimpleNamespace(
            choices=[types.SimpleNamespace(message=message)],
            usage=types.SimpleNamespace(prompt_tokens=10, completion_tokens=5),
        )

    monkeypatch.setattr(litellm, "acompletion", fake_acompletion)
    result = await MultiModelRouter._call_litellm(provider, "key", "system", "user", 0.1)

    assert seen["model"] == f"custom/{provider}-model"
    assert result["model_name"] == f"custom/{provider}-model"


async def test_unknown_provider_is_a_configuration_error_not_a_silent_fallback() -> None:
    with pytest.raises(AIConfigurationError, match="mistral"):
        await MultiModelRouter._call_litellm("mistral", "key", "system", "user", 0.1)
