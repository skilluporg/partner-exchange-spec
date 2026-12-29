#!/usr/bin/env bash
# Fail when the contract has a breaking change.
#
#   ci/breaking.sh                compare the working tree with the latest release
#                                 tag. With no tag, compare with origin/$BASE_BRANCH
#                                 (the target of a pull request), or origin/main
#   ci/breaking.sh BASE HEAD      compare two folders
set -euo pipefail

ci_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
spec=openapi/events.openapi.yaml
placeholder=0.0.0-placeholder
tmp=""

cleanup() {
  if [ -n "$tmp" ]; then
    git -C "$ci_dir/.." worktree remove --force "$tmp/base" >/dev/null 2>&1 || true
    rm -rf "$tmp"
  fi
}
trap cleanup EXIT

version() {
  python3 -c 'import sys, yaml; print(yaml.safe_load(open(sys.argv[1]))["info"]["version"])' "$1"
}

if [ "$#" -eq 2 ]; then
  base="$1"
  head="$2"
elif [ "$#" -eq 0 ]; then
  head="$(cd "$ci_dir/.." && pwd)"
  ref="$(git -C "$head" tag --list 'v*' --sort=-version:refname | head -n 1)"
  ref="${ref:-origin/${BASE_BRANCH:-main}}"
  echo "Comparing with $ref"
  tmp="$(mktemp -d)"
  git -C "$head" worktree add --quiet --detach "$tmp/base" "$ref"
  base="$tmp/base"
else
  echo "usage: breaking.sh [BASE HEAD]" >&2
  exit 2
fi

if [ ! -f "$head/$spec" ]; then
  echo "::error::$spec is missing"
  exit 1
fi
if [ ! -f "$base/$spec" ]; then
  echo "::notice::Breaking change check skipped: the base has no $spec"
  exit 0
fi

base_version="$(version "$base/$spec")"
head_version="$(version "$head/$spec")"
if [ "$base_version" = "$placeholder" ] && [ "$head_version" != "$placeholder" ]; then
  echo "::notice::Breaking change check skipped: the placeholder is being replaced by $head_version"
  exit 0
fi

"${OASDIFF:-oasdiff}" breaking --fail-on ERR \
  --severity-levels "$ci_dir/oasdiff-severity.txt" \
  "$base/$spec" "$head/$spec"
