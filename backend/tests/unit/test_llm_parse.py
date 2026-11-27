"""Unit tests for the Gemini payload builder and response parser (pure functions)."""

import pytest

from api.llm import LLMError, build_gemini_payload, parse_gemini_response

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "fleet__search_available_cars",
            "description": "search cars",
            "parameters": {
                "type": "object",
                "properties": {"pickup_date": {"type": "string", "description": "Pickup date"}},
                "required": ["pickup_date"],
            },
        },
    }
]


def test_system_prompt_becomes_system_instruction():
    payload = build_gemini_payload(
        [{"role": "system", "content": "You are EasyChat."}, {"role": "user", "content": "hi"}],
        tools=[],
    )
    assert payload["systemInstruction"] == {"parts": [{"text": "You are EasyChat."}]}
    assert payload["contents"] == [{"role": "user", "parts": [{"text": "hi"}]}]


def test_tool_call_and_result_translation():
    messages = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "find cars"},
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {
                    "id": "c1",
                    "type": "function",
                    "function": {
                        "name": "fleet__search_available_cars",
                        "arguments": '{"pickup_date": "2026-12-20", "return_date": "2026-12-24"}',
                    },
                }
            ],
        },
        {
            "role": "tool",
            "tool_call_id": "c1",
            "name": "fleet__search_available_cars",
            "content": '{"days": 4, "cars": []}',
        },
    ]
    payload = build_gemini_payload(messages, tools=TOOLS)
    contents = payload["contents"]
    # model turn carries the functionCall…
    assert contents[1]["role"] == "model"
    assert contents[1]["parts"][0]["functionCall"] == {
        "name": "fleet__search_available_cars",
        "args": {"pickup_date": "2026-12-20", "return_date": "2026-12-24"},
    }
    # …and the result comes back as functionResponse matched BY NAME
    assert contents[2]["role"] == "user"
    assert contents[2]["parts"][0]["functionResponse"] == {
        "name": "fleet__search_available_cars",
        "response": {"days": 4, "cars": []},
    }


def test_consecutive_tool_results_merge_into_one_content():
    messages = [
        {"role": "user", "content": "go"},
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {"id": "a", "type": "function", "function": {"name": "t_one", "arguments": "{}"}},
                {"id": "b", "type": "function", "function": {"name": "t_two", "arguments": "{}"}},
            ],
        },
        {"role": "tool", "tool_call_id": "a", "name": "t_one", "content": '{"ok": 1}'},
        {"role": "tool", "tool_call_id": "b", "name": "t_two", "content": '{"ok": 2}'},
    ]
    payload = build_gemini_payload(messages, tools=[])
    assert len(payload["contents"]) == 3  # user, model (2 calls), user (2 merged responses)
    assert len(payload["contents"][2]["parts"]) == 2


def test_tool_definitions_map_to_sanitized_function_declarations():
    tools = [
        {
            "type": "function",
            "function": {
                "name": "t",
                "description": "d",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "min_seats": {
                            "anyOf": [{"type": "integer"}, {"type": "null"}],
                            "default": None,
                            "description": "min seats",
                        }
                    },
                    "additionalProperties": False,
                },
            },
        }
    ]
    payload = build_gemini_payload([], tools=tools)
    declaration = payload["tools"][0]["functionDeclarations"][0]
    assert declaration["name"] == "t"
    assert declaration["parameters"]["properties"]["min_seats"] == {
        "type": "integer",
        "nullable": True,
        "description": "min seats",
    }
    assert "additionalProperties" not in declaration["parameters"]


def test_thinking_budget_in_generation_config():
    payload = build_gemini_payload(
        [{"role": "user", "content": "hi"}], tools=[], thinking_budget=0
    )
    assert payload["generationConfig"]["thinkingConfig"] == {"thinkingBudget": 0}


def test_parse_text_only_response():
    payload = {
        "candidates": [
            {
                "finishReason": "STOP",
                "content": {"role": "model", "parts": [{"text": "Hello!"}]},
            }
        ]
    }
    response = parse_gemini_response(payload)
    assert response.content == "Hello!"
    assert response.tool_calls == []
    assert response.finish_reason == "STOP"


def test_parse_function_call_with_object_args():
    payload = {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {
                            "functionCall": {
                                "name": "fleet__search_available_cars",
                                "args": {"min_seats": 7},
                            }
                        }
                    ]
                }
            }
        ]
    }
    response = parse_gemini_response(payload)
    assert response.tool_calls[0].name == "fleet__search_available_cars"
    assert response.tool_calls[0].arguments == {"min_seats": 7}


def test_parse_multiple_function_calls_in_one_response():
    parts = [
        {"functionCall": {"name": "a", "args": {}}},
        {"functionCall": {"name": "b", "args": {"x": 1}}},
    ]
    response = parse_gemini_response({"candidates": [{"content": {"parts": parts}}]})
    assert [c.name for c in response.tool_calls] == ["a", "b"]
    assert [c.id for c in response.tool_calls] == ["call_0", "call_1"]


def test_parse_text_and_function_call_mixed_parts():
    parts = [{"text": "Let me check the fleet."}, {"functionCall": {"name": "t", "args": {}}}]
    response = parse_gemini_response({"candidates": [{"content": {"parts": parts}}]})
    assert response.content == "Let me check the fleet."
    assert response.tool_calls[0].name == "t"


def test_blocked_prompt_raises_llm_error():
    with pytest.raises(LLMError):
        parse_gemini_response({"promptFeedback": {"blockReason": "SAFETY"}})


def test_no_candidates_raises_llm_error():
    with pytest.raises(LLMError):
        parse_gemini_response({})
