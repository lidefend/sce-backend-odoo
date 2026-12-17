"""Bind a server-selected relation operation to the actor and transaction."""

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass


@dataclass(frozen=True)
class RelationSearchOperation:
    source: dict
    parent: object
    native_node: object
    model: str
    include_presentation: bool


_operation = ContextVar("native_relation_search_operation", default=None)


@contextmanager
def bind_relation_search_operation(handler, operation):
    env = handler.env
    handler._relation_search_operation = operation
    token = _operation.set((env.cr, env.uid, env.su, operation))
    try:
        yield
    finally:
        _operation.reset(token)
        handler._relation_search_operation = None


def relation_search_operation(env, model):
    active = _operation.get()
    if active:
        cursor, uid, su, operation = active
        if env.cr is cursor and env.uid == uid and env.su == su and operation.source["model"] == model:
            return operation
    return None
