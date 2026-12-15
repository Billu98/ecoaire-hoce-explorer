import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..config import ROOT

PROMPT_DIR = ROOT / "pipeline" / "specs" / "prompts"
_DIRECTIVE = re.compile(r"^(?:(?P<name>[A-Za-z_]+):\s*)?for each(?:\s+[^:]+)?:\s*(?P<body>.*)$", re.DOTALL)
_QUOTES = re.compile(r"^quotes:\s*(?P<body>.*)$", re.DOTALL)


@dataclass(frozen=True)
class Prompt:
    name: str
    instructions: str
    input_template: str
    output_schema: dict[str, Any] | None
    output: str | None


def load_prompt(name: str) -> Prompt:
    source = (PROMPT_DIR / f"{name}.md").read_text(encoding="utf-8")
    sections: dict[str, list[str]] = {}
    current = None
    for line in source.splitlines():
        if line.startswith("## "):
            heading = line[3:].strip()
            if heading in {"instructions", "input", "output_schema", "output"}:
                current = heading
                sections.setdefault(current, [])
                continue
        if current is not None:
            sections[current].append(line)
    schema_text = "\n".join(sections.get("output_schema", [])).strip()
    output_schema = (
        json.JSONDecoder().raw_decode(schema_text)[0] if schema_text else None
    )
    return Prompt(
        name=name,
        instructions="\n".join(sections.get("instructions", [])).strip(),
        input_template="\n".join(sections.get("input", [])).strip(),
        output_schema=output_schema,
        output="\n".join(sections.get("output", [])).strip() or None,
    )


def _matching_brace(text: str, start: int) -> int:
    depth = 0
    for index in range(start, len(text)):
        if text[index] == "{":
            depth += 1
        elif text[index] == "}":
            depth -= 1
            if depth == 0:
                return index
    raise ValueError(f"Unclosed template directive in: {text[start:]}")


def _render(
    template: str,
    values: dict[str, Any],
    repeats: dict[str, list[dict[str, Any]]],
    default_repeat: str | None,
) -> str:
    output = []
    cursor = 0
    while cursor < len(template):
        start = template.find("{", cursor)
        if start < 0:
            output.append(template[cursor:])
            break
        output.append(template[cursor:start])
        end = _matching_brace(template, start)
        content = template[start + 1 : end]
        directive = _DIRECTIVE.match(content)
        quotes = _QUOTES.match(content)
        if directive or quotes:
            if directive:
                repeat_name = directive.group("name") or default_repeat
                body = directive.group("body").replace("\\n", "\n")
            else:
                repeat_name = "quotes"
                body = quotes.group("body")
                if len(body) >= 2 and body[0] == body[-1] and body[0] in {"'", '"'}:
                    body = body[1:-1]
            if repeat_name is None:
                raise ValueError(f"No repetition source for {{{content}}}")
            entries = repeats.get(repeat_name, values.get(repeat_name, []))
            output.extend(
                _render(body, {**values, **entry}, repeats, default_repeat)
                for entry in entries
            )
        elif content in values:
            output.append(str(values[content]))
        else:
            raise KeyError(f"Missing prompt value: {content}")
        cursor = end + 1
    return "".join(output)


def render_prompt(
    prompt: Prompt | str,
    values: dict[str, Any],
    *,
    repeats: dict[str, list[dict[str, Any]]] | None = None,
    default_repeat: str | None = None,
) -> str:
    spec = load_prompt(prompt) if isinstance(prompt, str) else prompt
    repeat_values = repeats or {}
    instructions = _render(spec.instructions, values, repeat_values, default_repeat)
    input_text = _render(spec.input_template, values, repeat_values, default_repeat)
    parts = [instructions, input_text]
    if spec.output:
        parts.append(_render(spec.output, values, repeat_values, default_repeat))
    return "\n\n".join(part for part in parts if part).strip()


def output_schema(name: str) -> dict[str, Any]:
    prompt = load_prompt(name)
    if prompt.output_schema is None:
        raise ValueError(f"Prompt {name} has no structured output schema")
    return prompt.output_schema
