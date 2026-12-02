# 📄 smart_core/core/handler_registry.py
import importlib
import pkgutil
from collections.abc import Iterable
from typing import Dict, Type
from .base_handler import BaseIntentHandler
from .intent_operation_policy import declared_execution_policies

BASE_HANDLER_REGISTRY: Dict[str, Type[BaseIntentHandler]] = {}
# Compatibility alias for imports that only need the platform-owned handler
# catalog. Runtime dispatch must use the Registry-scoped map from
# extension_loader.handlers_for_env().
HANDLER_REGISTRY = BASE_HANDLER_REGISTRY
SOURCE_KIND = "intent_handler_registry_projection"
SOURCE_AUTHORITIES = ("smart_core.handlers", "intent_handler_runtime_base")
NO_BUSINESS_FACT_AUTHORITY = True


class IntentRegistrationError(RuntimeError):
    code = "INTENT_REGISTRATION_CONFLICT"

    def __init__(
        self,
        key: str,
        previous: Type[BaseIntentHandler],
        incoming: Type[BaseIntentHandler],
        *,
        previous_owner: str = "",
        incoming_owner: str = "",
    ):
        self.key = key
        self.previous = previous
        self.incoming = incoming
        self.previous_owner = previous_owner
        self.incoming_owner = incoming_owner
        super().__init__(
            "intent registration conflict for '%s': %s%s -> %s%s"
            % (
                key,
                previous.__module__,
                "." + previous.__name__,
                incoming.__module__,
                "." + incoming.__name__,
            )
        )


def source_authority_contract() -> dict:
    return {
        "kind": SOURCE_KIND,
        "authorities": list(SOURCE_AUTHORITIES),
        "projection_only": True,
        "rebuildable": True,
        "no_business_fact_authority": NO_BUSINESS_FACT_AUTHORITY,
        "runtime_registry_only": True,
    }


def _iter_modules_recursively(pkg):
    """递归遍历包及其子包"""
    for modinfo in pkgutil.walk_packages(pkg.__path__, prefix=pkg.__name__ + "."):
        yield modinfo


def _should_skip_module(fullname: str) -> bool:
    name = fullname.rsplit(".", 1)[-1]
    # 跳过私有、测试、临时模块（可按需调整）
    return name.startswith(("_", "test_", "tests", "tmp_")) or "enhanced_" in name


def _declared_aliases(handler_cls: Type[BaseIntentHandler]) -> tuple[str, ...]:
    raw_aliases = getattr(handler_cls, "ALIASES", None)
    if raw_aliases is None:
        getter = getattr(handler_cls, "aliases", None)
        raw_aliases = getter() if callable(getter) else ()
    if isinstance(raw_aliases, str) or not isinstance(raw_aliases, Iterable):
        raise IntentRegistrationError(
            str(getattr(handler_cls, "INTENT_TYPE", "") or "<unknown>"),
            handler_cls,
            handler_cls,
        )
    aliases = []
    for value in raw_aliases or ():
        if not isinstance(value, str) or not value.strip():
            raise IntentRegistrationError(
                str(getattr(handler_cls, "INTENT_TYPE", "") or "<unknown>"),
                handler_cls,
                handler_cls,
            )
        alias = value.strip()
        if alias in aliases:
            raise IntentRegistrationError(alias, handler_cls, handler_cls)
        aliases.append(alias)
    return tuple(aliases)


def declared_handler_names(handler_cls: Type[BaseIntentHandler]) -> frozenset[str]:
    intent_type = str(getattr(handler_cls, "INTENT_TYPE", "") or "").strip()
    if not intent_type or intent_type == BaseIntentHandler.INTENT_TYPE:
        return frozenset()
    return frozenset({intent_type, *_declared_aliases(handler_cls)})


def register_handler_declaration(
    registry: Dict[str, Type[BaseIntentHandler]],
    handler_cls: Type[BaseIntentHandler],
    *,
    owner: str = "",
) -> tuple[str, tuple[str, ...]]:
    """Register one canonical intent and its aliases, failing on any collision."""
    intent_type = str(getattr(handler_cls, "INTENT_TYPE", "") or "").strip()
    if not intent_type or intent_type == BaseIntentHandler.INTENT_TYPE:
        raise IntentRegistrationError(intent_type or "<empty>", handler_cls, handler_cls)
    if not issubclass(handler_cls, BaseIntentHandler) or handler_cls.run is not BaseIntentHandler.run:
        raise RuntimeError("registered handlers must use BaseIntentHandler.run: %s" % handler_cls.__name__)
    aliases = _declared_aliases(handler_cls)
    if intent_type in aliases:
        raise IntentRegistrationError(intent_type, handler_cls, handler_cls)
    declared_execution_policies(handler_cls)
    execution_family = getattr(handler_cls, "execution_family", None)
    if callable(execution_family):
        execution_family()
    keys = (intent_type, *aliases)
    for key in keys:
        previous = registry.get(key)
        if previous is not None and previous is not handler_cls:
            raise IntentRegistrationError(
                key,
                previous,
                handler_cls,
                incoming_owner=owner,
            )
    # Publish canonical and alias ownership together only after every key is
    # known to be conflict-free. A failed declaration must not leave a partial
    # registry entry behind.
    for key in keys:
        registry[key] = handler_cls
    return intent_type, aliases


def register_all_handlers():
    from .. import handlers  # 确保 handlers 是个包（有 __init__.py）

    for modinfo in _iter_modules_recursively(handlers):
        if _should_skip_module(modinfo.name):
            continue
        module = importlib.import_module(modinfo.name)

        for attr_name in dir(module):
            # 跳过模块私有类（通常为抽象/基类）
            if attr_name.startswith("_"):
                continue
            attr = getattr(module, attr_name)
            if not (isinstance(attr, type) and issubclass(attr, BaseIntentHandler) and attr is not BaseIntentHandler):
                continue

            intent_type = getattr(attr, "INTENT_TYPE", None)
            if not intent_type:
                continue
            # 跳过未覆写 INTENT_TYPE 的占位基类，避免 base.intent 污染注册表
            if intent_type == BaseIntentHandler.INTENT_TYPE:
                continue

            register_handler_declaration(
                BASE_HANDLER_REGISTRY,
                attr,
                owner=module.__name__,
            )


def base_handlers() -> Dict[str, Type[BaseIntentHandler]]:
    """Return an isolated copy of the platform-owned base handler catalog."""
    return dict(BASE_HANDLER_REGISTRY)

# 在模块 import 时自动注册
register_all_handlers()
