"""Unit tests for the OpenAI-compatible response parser (pure function)."""

import pytest

from api.llm import LLMError, parse_chat_completion


def test_content_only_response():
    payload = {"choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": "Hello!"}}]}
    response = parse_chat_completion(payload)
    assert response.content == "Hello!"
    assert response.tool_calls == []
    assert response.finish_reason == "stop"


def test_tool_calls_parsed_with_string_arguments():
    payload = {
        "choices": [
            {
                "finish_reason": "tool_calls",
                "message": {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "call_1",
                            "type": "function",
                            "function": {
                                "name": "fleet__search_available_cars",
                                "arguments": '{"pickup_date": "2026-12-20", "return_date": "2026-12-24"}',
                            },
                        }
                    ],
                },
            }
        ]
    }
    response = parse_chat_completion(payload)
    assert response.tool_calls[0].name == "fleet__search_available_cars"
    assert response.tool_calls[0].arguments["pickup_date"] == "2026-12-20"


def test_malformed_arguments_become_empty_dict():
    payload = {
        "choices": [
            {
                "message": {
                    "tool_calls": [
                        {"id": "call_1", "function": {"name": "t", "arguments": "{not json"}}
                    ]
                }
            }
        ]
    }
    assert parse_chat_completion(payload).tool_calls[0].arguments == {}


def test_content_blocks_joined():
    payload = {
        "choices": [
            {"message": {"content": [{"type": "text", "text": "Hello "}, {"type": "text", "text": "world"}]}}
        ]
    }
    assert parse_chat_completion(payload).content == "Hello world"


def test_no_choices_raises():
    with pytest.raises(LLMError):
        parse_chat_completion({"error": {"message": "rate limited"}})
