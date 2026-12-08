from __future__ import annotations

from functools import lru_cache
from typing import Any

from jsonschema import Draft202012Validator

from .system_init_contract_schema_generated import SYSTEM_INIT_V2_SCHEMA


class SystemInitContractError(ValueError):
    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__("SYSTEM_INIT_CONTRACT_INVALID: " + "; ".join(errors))


@lru_cache(maxsize=1)
def load_system_init_schema() -> dict[str, Any]:
    schema = SYSTEM_INIT_V2_SCHEMA
    if not isinstance(schema, dict):
        raise RuntimeError("system-init schema root must be an object")
    Draft202012Validator.check_schema(schema)
    return schema


def _path(error: Any) -> str:
    segments = "$"
    for value in error.absolute_path:
        segments += f"[{value}]" if isinstance(value, int) else f".{value}"
    return segments


def _mode_errors(
    data: dict[str, Any],
    *,
    contract_mode: str,
    build_mode: str,
    include_workspace_home: bool,
) -> list[str]:
    schema = load_system_init_schema()
    errors: list[str] = []

    contract_modes = schema.get("x-sce-contract-modes") or {}
    contract_rule = contract_modes.get(contract_mode) if isinstance(contract_modes, dict) else None
    if not isinstance(contract_rule, dict):
        errors.append(f"$.contract_mode unsupported mode {contract_mode!r}")
        contract_rule = {}
    for field in contract_rule.get("required") or []:
        if field not in data:
            errors.append(f"$.{field} is required in contract_mode={contract_mode}")
    for field in contract_rule.get("forbidden") or []:
        if field in data:
            errors.append(f"$.{field} is forbidden in contract_mode={contract_mode}")

    build_modes = schema.get("x-sce-build-modes") or {}
    build_rule = build_modes.get(build_mode) if isinstance(build_modes, dict) else None
    if not isinstance(build_rule, dict):
        errors.append(f"build_mode unsupported value {build_mode!r}")
        build_rule = {}
    for field in build_rule.get("required") or []:
        if field not in data:
            errors.append(f"$.{field} is required in build_mode={build_mode}")
    for field in build_rule.get("forbidden") or []:
        if field in data:
            errors.append(f"$.{field} is forbidden in build_mode={build_mode}")

    if include_workspace_home and "workspace_home" not in data:
        errors.append("$.workspace_home is required when workspace_home is requested")
    if not include_workspace_home and "workspace_home" in data:
        errors.append("$.workspace_home is forbidden when workspace_home is not requested")
    return errors


def validate_system_init_data(
    data: Any,
    *,
    contract_mode: str,
    build_mode: str,
    include_workspace_home: bool,
) -> list[str]:
    if not isinstance(data, dict):
        return ["$ must be an object"]
    validator = Draft202012Validator(load_system_init_schema())
    errors = [
        f"{_path(error)} {error.message}"
        for error in sorted(validator.iter_errors(data), key=lambda value: list(value.absolute_path))
    ]
    errors.extend(
        _mode_errors(
            data,
            contract_mode=contract_mode,
            build_mode=build_mode,
            include_workspace_home=include_workspace_home,
        )
    )
    return list(dict.fromkeys(errors))


def require_valid_system_init_data(
    data: Any,
    *,
    contract_mode: str,
    build_mode: str,
    include_workspace_home: bool,
) -> None:
    errors = validate_system_init_data(
        data,
        contract_mode=contract_mode,
        build_mode=build_mode,
        include_workspace_home=include_workspace_home,
    )
    if errors:
        raise SystemInitContractError(errors)
