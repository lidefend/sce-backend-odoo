# Candidate Scan Skips System Java Directory

## Scope

- Layer: P4 release scanning.
- Baseline main: `cf5cb115cb411cda61e284b00243dfe9cd12ccdf`.
- Affected paths: candidate scan entrypoint and scan contract tests.

## Reason

The product contains no Java source or Java dependencies. The Nginx base image
includes `/usr/share/java/libintl-0.23.1.jar` from the Debian `gettext-base`
package, which remains reported through the OS package vulnerability scan.

Trivy rejects `--skip-java-db-update` on a first run when it sees that system
JAR. The verified boundary is to skip only `/usr/share/java` from file analysis
for the frontend image while retaining OS, Python, Node/frontend and secret
scanning for both images.

## Verification target

With the pinned Trivy 0.63.0 and no Java DB, the replay must finish without a
Java DB attempt and retain the Debian `os-pkgs` result set.

## Local verification

- `bash -n scripts/release/immutable_candidate_scan.sh`: passed.
- `python3 scripts/release/test_candidate_scan_contract.py`: 10 tests passed.
- Pinned Trivy 0.63.0 replay against the local frontend image with no Java DB
  completed and returned the `os-pkgs` result set (`result_count=1`, no scan
  error).
