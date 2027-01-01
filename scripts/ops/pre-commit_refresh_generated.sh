#!/usr/bin/env bash
# Replay the registered generators on the staged facts; a partial commit must
# never borrow product facts or generated XML edits from the working copy.
set -euo pipefail
mode=${1:---stage}
case "$mode" in --stage|--check) ;; *) exit 2 ;; esac
root=$(git rev-parse --show-toplevel)
cd "$root"
tree=$(git write-tree)
snapshot=$(mktemp -d)
trap 'rm -rf "$snapshot"' EXIT
(
  unset GIT_INDEX_FILE GIT_DIR GIT_WORK_TREE GIT_PREFIX
  git clone --quiet --shared --no-checkout "$root" "$snapshot"
  cd "$snapshot"
  git read-tree "$tree"
  git checkout-index --all
  dependencies=(frontend/node_modules frontend/packages/ui/node_modules frontend/apps/web/node_modules)
  for path in "${dependencies[@]}"; do
    if [[ -d "$root/$path" ]]; then ln -s "$root/$path" "$path"; fi
  done
  make --no-print-directory refresh.generated_evidence.outputs
  # Ignore the dependency mounts when collecting generator-created paths.
  for path in "${dependencies[@]}"; do
    if [[ -L "$path" ]]; then unlink "$path"; fi
  done
  # Include recreated projections when the candidate staged their deletion.
  git ls-files --others --exclude-standard -z | xargs -0 -r git add -N --
  git diff --no-ext-diff --no-renames --name-only -z > .git/changed
  git show "$tree:scripts/ops/generated_evidence_paths.py" > .git/output-policy.py
  python3 .git/output-policy.py "$tree" < .git/changed
  git diff --no-ext-diff --binary > .git/generated.patch
)
if [[ -s "$snapshot/.git/generated.patch" ]]; then
  echo "Derived outputs differ from the staged facts:"
  tr '\0' '\n' < "$snapshot/.git/changed"
  if [[ "$mode" == --check ]]; then exit 1; fi
  clean_outputs=()
  while IFS= read -r -d '' path; do
    if git diff --quiet -- "$path" && { [[ ! -e "$path" ]] || git ls-files --error-unmatch -- "$path" >/dev/null 2>&1; }; then
      clean_outputs+=("$path")
    fi
  done < "$snapshot/.git/changed"
  git apply --cached --whitespace=nowarn "$snapshot/.git/generated.patch"
  if (( ${#clean_outputs[@]} )); then git checkout-index --force -- "${clean_outputs[@]}"; fi
fi
if [[ "$mode" == --stage ]]; then
  make --no-print-directory audit.verification.lane_coverage.check
fi
