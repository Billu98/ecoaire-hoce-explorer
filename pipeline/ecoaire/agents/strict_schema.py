import re
from typing import Any

from ..config import ROOT


def _split_top_level(source: str) -> list[str]:
    parts = []
    start = 0
    square = curly = 0
    for index, char in enumerate(source):
        if char == "[":
            square += 1
        elif char == "]":
            square -= 1
        elif char == "{":
            curly += 1
        elif char == "}":
            curly -= 1
        elif char == "," and square == 0 and curly == 0:
            parts.append(source[start:index].strip())
            start = index + 1
    parts.append(source[start:].strip())
    return [part for part in parts if part]


def _type_schema(type_spec: str) -> dict[str, Any]:
    type_spec = type_spec.strip()
    if type_spec == "string":
        return {"type": "string"}
    if type_spec == "number":
        return {"type": "number"}
    if type_spec == "number|string":
        return {"type": ["number", "string"]}
    enum_match = re.fullmatch(r"enum\[(.*)\]", type_spec, re.DOTALL)
    if enum_match:
        values = [value.strip().strip("\"'") for value in _split_top_level(enum_match.group(1))]
        return {"type": "string", "enum": values}
    object_match = re.fullmatch(r"object\{(.*)\}", type_spec, re.DOTALL)
    if object_match:
        properties = {}
        for item in _split_top_level(object_match.group(1)):
            name, value_type = item.split(":", 1)
            properties[name.strip()] = _type_schema(value_type)
        return {
            "type": "object",
            "properties": properties,
            "required": list(properties),
            "additionalProperties": False,
        }
    list_match = re.fullmatch(r"list\[(.*)\]", type_spec, re.DOTALL)
    if list_match:
        return {"type": "array", "items": _type_schema(list_match.group(1))}
    raise ValueError(f"Unsupported field type: {type_spec}")


def _nullable(schema: dict[str, Any]) -> dict[str, Any]:
    if schema["type"] == "array":
        return {"type": ["array", "null"], "items": schema["items"]}
    types = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
    result = {**schema, "type": [*types, "null"]}
    if "enum" in schema:
        result["enum"] = [*schema["enum"], None]
    return result


def strict_extractor_schema(group_spec: dict[str, Any]) -> dict[str, Any]:
    fields = group_spec["fields"]
    properties = {}
    for field_name, spec in fields.items():
        value_schema = _nullable(_type_schema(spec["type"]))
        properties[field_name] = {
            "type": "object",
            "properties": {
                "status": {
                    "type": "string",
                    "enum": ["reported", "inferred", "not_reported"],
                },
                "value": value_schema,
                "evidence": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "chunk_id": {"type": "string"},
                            "quote": {"type": "string"},
                        },
                        "required": ["chunk_id", "quote"],
                        "additionalProperties": False,
                    },
                },
                "confidence": {"type": "number"},
                "note": {"type": "string"},
            },
            "required": ["status", "value", "evidence", "confidence", "note"],
            "additionalProperties": False,
        }
    return {
        "type": "object",
        "properties": {
            "fields": {
                "type": "object",
                "properties": properties,
                "required": list(properties),
                "additionalProperties": False,
            }
        },
        "required": ["fields"],
        "additionalProperties": False,
    }


def planner_schema(group_spec: dict[str, Any]) -> dict[str, Any]:
    properties = {
        field_name: {"type": "array", "items": {"type": "string"}}
        for field_name in group_spec["fields"]
    }
    return {
        "type": "object",
        "properties": {
            "queries": {
                "type": "object",
                "properties": properties,
                "required": list(properties),
                "additionalProperties": False,
            }
        },
        "required": ["queries"],
        "additionalProperties": False,
    }
