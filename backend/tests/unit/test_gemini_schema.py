"""Unit tests for the FastMCP/JSON-Schema → Gemini schema sanitizer.

Gemini's function-declaration schema rejects Pydantic-isms like ``anyOf`` with a
``null`` branch and unknown keys (``default``, ``additionalProperties``, ``title``);
this sanitizer is what makes the FastMCP tool schemas attachable at all.
"""

from api.llm import sanitize_gemini_schema


def test_optional_any_of_becomes_nullable_type():
    schema = {
        "anyOf": [{"type": "integer"}, {"type": "null"}],
        "default": None,
        "description": "min seats",
    }
    assert sanitize_gemini_schema(schema) == {
        "type": "integer",
        "nullable": True,
        "description": "min seats",
    }


def test_unknown_keys_are_dropped():
    schema = {
        "type": "object",
        "properties": {"p": {"type": "string"}},
        "required": ["p"],
        "additionalProperties": False,
        "title": "Params",
    }
    assert sanitize_gemini_schema(schema) == {
        "type": "object",
        "properties": {"p": {"type": "string"}},
        "required": ["p"],
    }


def test_array_items_sanitized_recursively():
    schema = {
        "type": "array",
        "items": {"anyOf": [{"type": "string"}, {"type": "null"}], "default": None},
    }
    assert sanitize_gemini_schema(schema) == {
        "type": "array",
        "items": {"type": "string", "nullable": True},
    }


def test_empty_properties_removed():
    assert sanitize_gemini_schema({"type": "object", "properties": {}}) == {"type": "object"}


def test_genuine_union_keeps_any_of():
    schema = {"anyOf": [{"type": "string"}, {"type": "integer"}]}
    assert sanitize_gemini_schema(schema) == {"anyOf": [{"type": "string"}, {"type": "integer"}]}


def test_real_fastmcp_optional_param_end_to_end():
    """Exact shape FastMCP emits for `min_seats: Annotated[int | None, Field(...)] = None`."""
    schema = {
        "anyOf": [{"type": "integer"}, {"type": "null"}],
        "default": None,
        "description": "Minimum seats required, e.g. 7 for a family",
        "title": "Min Seats",
    }
    sanitized = sanitize_gemini_schema(schema)
    assert sanitized["type"] == "integer"
    assert sanitized["nullable"] is True
    assert sanitized["description"] == "Minimum seats required, e.g. 7 for a family"
    assert "default" not in sanitized
    assert "title" not in sanitized
