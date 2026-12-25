#!/usr/bin/env bash
# Software bill of materials (CycloneDX) of what ships: API and worker, web app.
# Reads the lockfiles only. Fails when a locked runtime package is missing from the result.
# Usage: scripts/sbom.sh [output directory]
set -euo pipefail
cd "$(dirname "$0")/.."
out=$(realpath "${1:-.}")
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

uv export --frozen --all-packages --no-dev --format cyclonedx1.5 -o "$out/sbom-python.cdx.json" > /dev/null
uv export --frozen --all-packages --no-dev --no-emit-workspace --no-hashes --no-annotate --no-header \
  --format requirements-txt | sed -nE 's/^([A-Za-z0-9._-]+)(\[[^]]*\])?==([^ ;]+).*/\1@\3/p' | sort -u > "$work/python.want"
jq -r '.components[] | select(.purl) | "\(.name)@\(.version)"' "$out/sbom-python.cdx.json" | sort -u > "$work/python.got"

# `npm sbom --omit dev` also drops packages that development tools share, React among them.
# So it gets a lockfile that never had the development packages.
jq 'del(.devDependencies)' apps/web/package.json > "$work/package.json"
jq 'del(.packages[""].devDependencies) | .packages |= with_entries(select(.value.dev != true))' \
  apps/web/package-lock.json > "$work/package-lock.json"
(cd "$work" && npm sbom --package-lock-only --sbom-format cyclonedx) > "$out/sbom-web.cdx.json"
jq -r '.packages | to_entries[] | select(.key != "" and .value.dev != true)
  | "\(.key | sub(".*node_modules/"; ""))@\(.value.version)"' apps/web/package-lock.json | sort -u > "$work/web.want"
jq -r '.components[] | "\(if .group then .group + "/" else "" end)\(.name)@\(.version)"' \
  "$out/sbom-web.cdx.json" | sort -u > "$work/web.got"

for part in python web; do
  [ -s "$work/$part.want" ] || { echo "sbom: no locked $part packages found" >&2; exit 1; }
  diff "$work/$part.want" "$work/$part.got" || { echo "sbom: $part differs from the lockfile" >&2; exit 1; }
  echo "sbom-$part.cdx.json: $(wc -l < "$work/$part.got") packages, same as the lockfile"
done
