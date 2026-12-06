# Unified Evidence Identity and Safe Reuse — V3 contract

Implementation: opt-in functions in existing `scripts/ops/evidence_scope.py`; no executor switched. `verify.evidence.identity.unit` runs new boundary tests plus existing evidence-scope/consumer regressions.

## Identity

`evidence_scope.identity.v1` requires Check ID, full Base/Candidate/Tree SHAs, local/pr/release stage, resolved dependency closure, nonempty unique assertion IDs plus canonical assertion-set SHA256, argv and tool versions. Six manifests bind test source, production source, dependency graph/input files, Fixture, configuration and execution tools to SHA256 and executable mode. Empty optional manifests need explicit N/A reason/reverse condition; tests, tools and dependencies cannot be empty.

Environment requires runtime and configuration SHA256. Database scope must explicitly be none with a reason, or snapshot with identity/data/schema digests. Names alone are not data identity. `fingerprint_files` hashes a caller-resolved set, rejecting missing, linked, escaping, duplicate or concurrently modified files. It does not discover dependencies or certify closure. The existing planner/source-specific adapter owns that proof and must capture all effective inputs, including configuration not tracked by Git. Current identity must be captured/revalidated around execution by its collector; a caller string `resolved` is not independent closure evidence.

Identity manifests are canonicalized. Reuse fingerprint excludes Base/Candidate/Tree only: these remain full provenance on the authenticated receipt and returned source/candidate. All input bytes, paths, modes, assertions, stage, environment and commands remain included. Stage changes conservatively RUN; V4 may define specific cross-stage proof, but V3 has no such promotion.

## Original execution and authority boundary

`evidence_scope.execution.v1` carries the full source identity, status=passed, execution_kind=executed, integer exit_code=0, positive integer test_count, complete executed_assertions, nonempty log SHA256, timezone-aware issued_at/expires_at. Lifetime is positive and at most 24 hours, retaining the backend's existing maximum; a narrower source authority can impose its own limit. Reuse never issues a new receipt or extends expiry.

`decide_evidence` takes receipt/log bytes and a trusted CODE callback `verify_origin`. The callback must use its source's existing verifier, verify the original execution, then bind the exact normalized receipt SHA256, log SHA256, source identity digest and authority name. Integrity-only verification is not sufficient. No command accepts a producer-provided verified=true JSON document. No default callback or permissive fallback exists. A source without a certified adapter BLOCKs. This API is a typed integration boundary, not a claim that all legacy receipt formats are already interoperable.

Callbacks are trusted code dependencies and must be included in tools/dependency manifests. A consumer must not substitute a callback that merely copies producer hashes. Tests pin an external observation before tampering to exercise this boundary; that test authority is not production evidence. Legacy receipts are unsupported until their adapters prove full closure. This PR does not install authority adapters into Local/PR/Release consumers (V4).

## Decisions

| Condition | Decision |
| --- | --- |
| Valid current identity, absent evidence | RUN |
| Authenticated complete original execution, unchanged inputs and unexpired | REUSE |
| Authenticated evidence expired or known input/stage/assertion set changed | RUN |
| Unknown dependencies/environment/DB/authority, malformed or conflicting identity | BLOCK |
| Log corruption, fake/reused/declared success, zero tests, incomplete executed assertion set | BLOCK |
| New required assertion set differs from complete old receipt | RUN (old proof cannot cover new scope) |

BLOCK takes precedence over RUN for malformed/untrusted evidence. An incomplete receipt cannot hide behind expiry or changed inputs. Invalid/duplicate JSON fields are rejected. Revisions changing alone can permit content-level reuse but never current-HEAD merge qualification. Every result explicitly has `merge_eligible=false`, `release_eligible=false`, `test_pass_claim=false`. Required CI remains independent.

## Acceptance and limits

Boundary tests cover each manifest, real file content mutations, paths/modes, Fixture/config, tool versions, argv, environment, database data/schema/identity, assertions, stage, missing/expired evidence, authority/log tampering, old HEAD, zero/failed/declared/reused results and unknown dependencies. Existing unit engine and consumer tests stay in place. No ORM/browser or enterprise database operation is needed for these P4 tests.

Independent review and new exact-head CI remain required. V3 cannot claim cross-channel reuse efficiency before V4 integration and V5 measured dual-runs. Rollback is this independent PR; existing consumers remain unchanged.
