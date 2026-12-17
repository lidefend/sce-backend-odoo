"""Request-local selected relation while replaying its authoritative form."""

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass


@dataclass
class _Replay:
    cursor: object
    uid: int
    su: bool
    source: dict
    compiled: dict


_replay = ContextVar("native_relation_search_replay", default=None)


@contextmanager
def relation_search_replay(env, source, compiled):
    replay = _Replay(env.cr, env.uid, env.su, source, compiled)
    token = _replay.set(replay)
    try:
        yield replay
    finally:
        _replay.reset(token)


def is_relation_search_replay(env):
    replay = _replay.get()
    return bool(replay and env.cr is replay.cursor and env.uid == replay.uid and env.su == replay.su)


def replay_for_model(env, model):
    if is_relation_search_replay(env):
        replay = _replay.get()
        if replay.source.get("model") == model:
            return replay
    return None


def relation_search_replay_field(env, model):
    replay = replay_for_model(env, model)
    return replay.source["field"] if replay else None
