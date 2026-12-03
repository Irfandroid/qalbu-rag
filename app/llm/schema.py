"""JSON schema shared by the grounded LLM adapters."""

RESPONSE_SCHEMA: dict[str, object] = {
    "type": "object",
    "required": ["answer", "references"],
    "properties": {
        "answer": {"type": "string"},
        "references": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["parent_id"],
                "properties": {"parent_id": {"type": "string"}},
            },
        },
        "safety_note": {"type": "string"},
    },
}
