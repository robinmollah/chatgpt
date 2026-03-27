from typing import Any, Dict

ADD_NUMBERS_SCHEMA: Dict[str, Any] = {
    "type": "function",
    "name": "add_numbers",
    "description": "Adds two numbers together and returns the sum.",
    "parameters": {
        "type": "object",
        "properties": {
            "a": {"type": "number", "description": "The first number."},
            "b": {"type": "number", "description": "The second number."},
        },
        "required": ["a", "b"],
        "additionalProperties": False,
    },
    "strict": True,
}


def add_numbers(a: float, b: float) -> float:
    return a + b
