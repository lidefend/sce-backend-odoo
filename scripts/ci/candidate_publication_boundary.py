#!/usr/bin/env python3
"""Fail-closed boundary for explicit PR candidate publication validation."""

from __future__ import annotations

import argparse
import fnmatch
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
POLICY_PATH = ROOT / "config/ci/risk_tiering_v1.json"
RELEASE_BRANCH_REQUIRED = "candidate_publication_requires_release_branch"


class CandidatePublicationBoundaryError(ValueError):
    """The explicit candidate path is not bound to a formal release node."""

    def __init__(self, detail: str):
        super().__init__(detail)
        self.reason_code = RELEASE_BRANCH_REQUIRED


def load_release_branch_patterns(path: Path = POLICY_PATH) -> tuple[str, ...]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    patterns = payload.get("candidate_publication_heads")
    if (
        not isinstance(patterns, list)
        or not patterns
        or any(
            not isinstance(pattern, str) or not pattern.strip()
            for pattern in patterns
        )
    ):
        raise CandidatePublicationBoundaryError(
            "candidate publication branch policy is missing or invalid"
        )
    return tuple(pattern.strip() for pattern in patterns)


def _branch_name(value: str) -> str:
    value = str(value or "").strip()
    prefix = "refs/heads/"
    if value.startswith(prefix):
        return value[len(prefix):]
    return value


def assess_candidate_publication(
    *,
    event_name: str,
    ref: str = "",
    head_ref: str = "",
    candidate_requested: bool = False,
    patterns: tuple[str, ...] | None = None,
) -> dict:
    if not candidate_requested:
        return {
            "allowed": True,
            "reason_code": "candidate_publication_not_requested",
            "candidate_ref": "",
        }
    if event_name == "pull_request":
        candidate_ref = _branch_name(head_ref)
    elif event_name == "workflow_dispatch":
        candidate_ref = _branch_name(ref)
    else:
        candidate_ref = ""
    allowed_patterns = patterns or load_release_branch_patterns()
    allowed = bool(candidate_ref) and any(
        fnmatch.fnmatchcase(candidate_ref, pattern)
        for pattern in allowed_patterns
    )
    if allowed:
        return {
            "allowed": True,
            "reason_code": "formal_release_candidate_branch",
            "candidate_ref": candidate_ref,
        }
    raise CandidatePublicationBoundaryError(
        "explicit candidate publication is limited to release/* branches; "
        f"event={event_name!r} head_ref={head_ref!r} ref={ref!r}"
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--event",
        choices=("pull_request", "workflow_dispatch"),
        required=True,
    )
    parser.add_argument("--ref", default="")
    parser.add_argument("--head-ref", default="")
    parser.add_argument(
        "--candidate-requested",
        choices=("true", "false"),
        default="true",
    )
    args = parser.parse_args()
    try:
        result = assess_candidate_publication(
            event_name=args.event,
            ref=args.ref,
            head_ref=args.head_ref,
            candidate_requested=args.candidate_requested == "true",
        )
    except CandidatePublicationBoundaryError as exc:
        print(json.dumps({
            "allowed": False,
            "reason_code": exc.reason_code,
            "detail": str(exc),
        }, ensure_ascii=False, sort_keys=True))
        return 42
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
