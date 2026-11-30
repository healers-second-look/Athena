"""Shared tool types, JSON-schema validation, and execution with tracing."""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from secondlook.llm.trace import set_attributes, span
from secondlook.llm.types import ToolSpec

ToolFn = Callable[["ToolContext", dict[str, Any]], "ToolResult"]


def _redis_error_types() -> tuple[type[BaseException], ...]:
    types: list[type[BaseException]] = [OSError, ConnectionError, LookupError]
    try:
        import redis.exceptions as redis_exc
    except ImportError:
        return tuple(types)
    types.append(redis_exc.RedisError)
    return tuple(types)


_GRAPH_ERRORS = _redis_error_types()


@dataclass(frozen=True)
class ToolContext:
    """Read-only dependencies injected into tool handlers."""

    graph: Any = None
    case_store: Any = None
    now: datetime | None = None


@dataclass(frozen=True)
class ToolResult:
    """Compact tool output plus stable citation ids."""

    content: dict[str, Any]
    source_ids: tuple[str, ...] = ()
    error: str | None = None

    def to_message_text(self) -> str:
        payload = {"content": self.content, "source_ids": list(self.source_ids)}
        if self.error:
            payload["error"] = self.error
        return json.dumps(payload, sort_keys=True, separators=(",", ":"))


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    parameters: dict[str, Any]
    fn: ToolFn

    def spec(self) -> ToolSpec:
        return ToolSpec(name=self.name, description=self.description, parameters=self.parameters)


def _type_name(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int) and not isinstance(value, bool):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return type(value).__name__


def _validate_value(value: Any, schema: Mapping[str, Any], path: str) -> str | None:
    schema_type = schema.get("type")
    if schema_type is not None:
        if isinstance(schema_type, list):
            if _type_name(value) not in schema_type:
                return f"{path}: expected type {schema_type}, got {_type_name(value)}"
        elif _type_name(value) != schema_type:
            return f"{path}: expected type {schema_type}, got {_type_name(value)}"

    if "enum" in schema and value not in schema["enum"]:
        return f"{path}: value not in enum"

    if isinstance(value, str):
        max_len = schema.get("maxLength")
        if max_len is not None and len(value) > max_len:
            return f"{path}: string longer than maxLength {max_len}"

    if isinstance(value, (int, float)) and not isinstance(value, bool):
        minimum = schema.get("minimum")
        maximum = schema.get("maximum")
        if minimum is not None and value < minimum:
            return f"{path}: below minimum {minimum}"
        if maximum is not None and value > maximum:
            return f"{path}: above maximum {maximum}"

    if isinstance(value, list):
        max_items = schema.get("maxItems")
        if max_items is not None and len(value) > max_items:
            return f"{path}: more than maxItems {max_items}"
        item_schema = schema.get("items")
        if item_schema is not None:
            for idx, item in enumerate(value):
                err = _validate_value(item, item_schema, f"{path}[{idx}]")
                if err:
                    return err

    if isinstance(value, dict) and schema.get("type") == "object":
        props = schema.get("properties", {})
        addl = schema.get("additionalProperties", True)
        if addl is False:
            extra = set(value) - set(props)
            if extra:
                return f"{path}: unexpected properties {sorted(extra)}"
        for key, subschema in props.items():
            if key in value:
                err = _validate_value(value[key], subschema, f"{path}.{key}")
                if err:
                    return err
    return None


def validate_arguments(schema: dict[str, Any], args: dict[str, Any]) -> str | None:
    """Return an error message when args fail schema validation."""
    root = {**schema, "type": schema.get("type", "object")}
    if root.get("type") != "object":
        return "tool schema root must be object"
    err = _validate_value(args, root, "arguments")
    if err:
        return err
    required = schema.get("required", [])
    missing = [key for key in required if key not in args]
    if missing:
        return f"arguments: missing required {missing}"
    return None


def execute(tool: Tool, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
    """Validate, run the handler inside a tool span, and map domain errors."""
    validation = validate_arguments(tool.parameters, args)
    if validation:
        return ToolResult(content={}, error=f"invalid arguments: {validation}")

    with span("tool", tool.name, n_sources=0) as active:
        try:
            result = tool.fn(ctx, args)
        except _GRAPH_ERRORS as exc:
            result = ToolResult(content={}, error=str(exc))
        except ValueError as exc:
            result = ToolResult(content={}, error=str(exc))
        if active is not None:
            set_attributes(n_sources=len(result.source_ids), has_error=result.error is not None)
        if active is not None and result.error:
            active.error = "ToolError"
        return result


def truncate_text(text: str, *, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[: limit - 1] + "…"


def ctx_now(ctx: ToolContext) -> datetime:
    return ctx.now if ctx.now is not None else datetime.now(UTC)
