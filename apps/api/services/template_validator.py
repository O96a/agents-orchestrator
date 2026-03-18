"""
services/template_validator.py — JSON Schema validation for agent templates.

Issue #15: Agent Template Validation & Schema
"""

import logging
from typing import Any

import jsonschema

logger = logging.getLogger(__name__)

# JSON Schema for agent template YAML files (agents-orchestrator/v1)
AGENT_TEMPLATE_SCHEMA: dict[str, Any] = {
    "$schema": "http://json-schema.org/draft-07/schema#",
    "type": "object",
    "required": ["apiVersion", "kind", "metadata", "spec"],
    "additionalProperties": False,
    "properties": {
        "apiVersion": {"type": "string", "const": "agents-orchestrator/v1"},
        "kind": {"type": "string", "const": "AgentTemplate"},
        "metadata": {
            "type": "object",
            "required": ["name", "version"],
            "additionalProperties": True,
            "properties": {
                "name": {
                    "type": "string",
                    "pattern": "^[a-z0-9-]+$",
                    "minLength": 1,
                    "maxLength": 100,
                },
                "version": {"type": "string", "minLength": 1},
                "displayName": {"type": "string"},
                "description": {"type": "string"},
                "category": {"type": "string"},
                "tags": {"type": "array", "items": {"type": "string"}},
            },
        },
        "spec": {
            "type": "object",
            "required": ["container", "resources", "security"],
            "additionalProperties": True,
            "properties": {
                "container": {
                    "type": "object",
                    "required": ["image"],
                    "properties": {
                        "image": {"type": "string", "minLength": 1},
                        "entrypoint": {
                            "type": "array",
                            "items": {"type": "string"},
                        },
                        "command": {
                            "type": "array",
                            "items": {"type": "string"},
                        },
                        "env": {
                            "type": "object",
                            "additionalProperties": {"type": "string"},
                        },
                    },
                },
                "resources": {
                    "type": "object",
                    "required": ["memory", "cpu"],
                    "properties": {
                        "memory": {"type": "string", "minLength": 1},
                        "cpu": {"type": "string", "minLength": 1},
                    },
                },
                "security": {
                    "type": "object",
                    "properties": {
                        "runAsUser": {"type": "integer", "minimum": 0},
                        "readOnlyRootfs": {"type": "boolean"},
                        "noNewPrivileges": {"type": "boolean"},
                        "dropCapabilities": {
                            "type": "array",
                            "items": {"type": "string"},
                        },
                    },
                },
                "network": {
                    "type": "object",
                    "properties": {
                        "defaultMode": {
                            "type": "string",
                            "enum": ["isolated", "collaborative"],
                        },
                    },
                },
                "plugins": {
                    "type": "array",
                    "items": {"type": "string"},
                },
            },
        },
    },
}


class TemplateValidationError(ValueError):
    """Raised when a template fails JSON Schema validation."""

    def __init__(self, message: str, errors: list[str]):
        super().__init__(message)
        self.errors = errors


def validate_template(raw: dict[str, Any]) -> None:
    """
    Validate a raw template dict against the JSON Schema.

    Raises TemplateValidationError with a list of human-readable error messages
    if validation fails.
    """
    validator = jsonschema.Draft7Validator(AGENT_TEMPLATE_SCHEMA)
    errors = sorted(validator.iter_errors(raw), key=str)
    if errors:
        messages = [
            f"{'.'.join(str(p) for p in e.absolute_path) or 'root'}: {e.message}"
            for e in errors
        ]
        raise TemplateValidationError(
            f"Template validation failed with {len(messages)} error(s)",
            messages,
        )


def validate_template_safe(raw: dict[str, Any]) -> list[str]:
    """
    Validate and return a list of error strings (empty = valid).
    Never raises — suitable for bulk validation reporting.
    """
    try:
        validate_template(raw)
        return []
    except TemplateValidationError as exc:
        return exc.errors
    except Exception as exc:  # noqa: BLE001
        logger.warning("Unexpected validation error: %s", exc)
        return [str(exc)]
