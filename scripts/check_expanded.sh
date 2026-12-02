#!/usr/bin/env bash
# Every schema's v<n>.json is what `legible expand` writes from its v<n>.yaml,
# byte for byte (CONTRIBUTING.md). LEGIBLE names the binary; default `legible`.
set -uo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
LEGIBLE=${LEGIBLE:-legible}
OUT=$(mktemp)
trap 'rm -f "$OUT"' EXIT
fail=0
count=0
for yaml in "$ROOT"/schemas/*/v*.yaml; do
  json=${yaml%.yaml}.json
  rel=${json#"$ROOT"/}
  count=$((count + 1))
  if ! "$LEGIBLE" expand "$yaml" --base https://legiblerecords.org/schemas/ >"$OUT"; then
    echo "FAIL ${yaml#"$ROOT"/}: legible expand failed"; fail=1; continue
  fi
  if ! cmp -s "$OUT" "$json"; then
    echo "FAIL $rel is not what legible expand writes from its YAML:"
    diff "$json" "$OUT" | head -20
    fail=1
  fi
done
echo "$count schemas checked against legible expand ($("$LEGIBLE" --version))"
exit $fail
