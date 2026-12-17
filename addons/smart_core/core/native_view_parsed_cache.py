# -*- coding: utf-8 -*-
"""Explicit request-scoped parsed-view carrier (BNVA-019 Stage 3C-02A).

Within one request the Layout Adapter (``app.view.config``) and the Business
Structure Adapter (``native_view_projection``) consume the same merged arch
without calling ``get_view()`` or ``etree.fromstring()`` twice.

The carrier is created at the request entry and passed explicitly to both
adapters.  It is NOT a module-level global and does not rely on ``id(cursor)``:
each cache entry is bound to one concrete cursor object plus the user and the
effective view context, and a closed or mismatched cursor can never hit.
"""
from __future__ import annotations

from collections import OrderedDict
from copy import Error as CopyError, deepcopy
from typing import Any

_MAX_ENTRIES = 32
_CONTEXT_KEYS = ("lang", "tz", "allowed_company_ids", "contract_action_id")


def _context_digest(env: Any) -> tuple[tuple[str, str], ...]:
    context = dict(getattr(env, "context", {}) or {})
    return tuple(
        sorted(
            (key, str(context[key]))
            for key in _CONTEXT_KEYS
            if key in context
        )
    )


def _same_context(left: Any, right: Any) -> bool:
    """A cache hit must preserve native context value types."""
    if type(left) is not type(right):
        return False
    if isinstance(left, dict):
        return left.keys() == right.keys() and all(_same_context(left[key], right[key]) for key in left)
    if isinstance(left, (tuple, list)):
        return len(left) == len(right) and all(_same_context(a, b) for a, b in zip(left, right))
    if type(left) in (str, int, bool, float, type(None)):
        return left == right
    return left is right


class RequestScopedCarrier:
    """One request, one cursor, one user, one effective view context."""

    def __init__(self, env: Any):
        self._owner_env = env
        self._cursor = getattr(env, "cr", None)
        self._uid = int(getattr(env, "uid", 0) or 0)
        self._su = bool(getattr(env, "su", False))
        self._context_digest = _context_digest(env)
        self._entries: "OrderedDict[tuple, dict[str, Any]]" = OrderedDict()
        self._relation_dialogs: dict[tuple, dict[str, Any]] = {}
        self._actor_fields: dict[str, dict[str, Any]] = {}
        self._create_defaults = None

    def _matches_actor(self, env: Any) -> bool:
        cursor = getattr(env, "cr", None)
        if cursor is None or cursor is not self._cursor:
            return False
        if bool(getattr(cursor, "closed", False)):
            return False
        if int(getattr(env, "uid", 0) or 0) != self._uid:
            return False
        if bool(getattr(env, "su", False)) != self._su:
            return False
        return True

    def _matches(self, env: Any) -> bool:
        return self._matches_actor(env) and _context_digest(env) == self._context_digest

    def store(
        self,
        env: Any,
        model: str,
        view_type: str,
        view_id: int,
        view_data: dict[str, Any],
    ) -> None:
        if not self._matches(env):
            return
        key = (model, view_type, view_id)
        self._entries[key] = view_data
        self._entries.move_to_end(key)
        while len(self._entries) > _MAX_ENTRIES:
            self._entries.popitem(last=False)

    def fetch(
        self,
        env: Any,
        model: str,
        view_type: str,
        view_id: int,
    ) -> dict[str, Any] | None:
        if not self._matches(env):
            return None
        return self._entries.get((model, view_type, view_id))

    def relation_dialogs(self, env: Any) -> dict[tuple, dict[str, Any]] | None:
        """Share completed dialog projections in the exact original environment."""
        if env is self._owner_env and self._matches(env):
            return self._relation_dialogs
        return None

    def remember_actor_fields(self, env: Any, model: str, fields: dict[str, Any]) -> None:
        if not self._su and env is self._owner_env and self._matches(env):
            try:
                self._actor_fields[model] = deepcopy(fields)
            except (CopyError, TypeError):
                # Legacy descriptor extensions can supply values that cannot be copied.
                self._actor_fields.pop(model, None)

    def take_actor_fields(self, env: Any, model: str) -> dict[str, Any] | None:
        if not self._su and env is self._owner_env and self._matches(env):
            return self._actor_fields.pop(model, None)
        return None

    def remember_create_defaults(self, recordset: Any, fields: list[str], defaults: dict) -> None:
        if not self._matches_actor(recordset.env):
            return
        try:
            self._create_defaults = (
                recordset._name, frozenset(fields), deepcopy(dict(recordset.env.context)), deepcopy(defaults),
            )
        except (CopyError, TypeError):
            self._create_defaults = None

    def take_create_defaults(self, recordset: Any, fields: list[str]) -> dict | None:
        entry = self._create_defaults
        self._create_defaults = None
        if entry is None or not self._matches_actor(recordset.env):
            return None
        model, field_set, context, defaults = entry
        if model == recordset._name and field_set == frozenset(fields) and _same_context(context, dict(recordset.env.context)):
            return defaults
        return None

    def close(self) -> None:
        self._entries.clear()
        self._relation_dialogs.clear()
        self._actor_fields.clear()
        self._create_defaults = None
        self._owner_env = None
        self._cursor = None

