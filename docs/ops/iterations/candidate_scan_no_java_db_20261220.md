# Candidate Scan Without Java Vulnerability Database

## Scope

- Layer: P4 release scanning.
- Baseline main: `2046068fac08d8a5d7c281111c56967c538dc2d8`.
- Affected paths: immutable candidate scan script and its scan contract tests.

## Reason

The repository and product images contain no project Java source or JAR
dependencies. The Nginx base image includes one Debian-managed helper JAR from
`gettext-base`; that package remains covered by the image OS vulnerability
scan. Trivy nevertheless downloads its separate Java vulnerability database
when it sees that JAR.

The candidate scan will skip the Java-only vulnerability database while
continuing full-severity OS, Python, Node/frontend and secret scanning.

## Boundary

No product source, base image, blocking threshold or report identity changes.
No registry publication or deployment occurs.

## Verification

- `bash -n scripts/release/immutable_candidate_scan.sh`: passed.
- `python3 scripts/release/test_candidate_scan_contract.py`: 10 tests passed.
- The pinned Trivy 0.63.0 image exposes `--skip-java-db-update`; full
  `vuln,secret` scanning and every severity remain unchanged for both images.
