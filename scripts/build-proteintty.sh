#!/usr/bin/env bash
set -euo pipefail

destination="${1:?Usage: scripts/build-proteintty.sh /path/to/build-directory}"
revision=9b00fafd32c704707ba11f402886e6cfa794c855

mkdir -p "$destination"
git -C "$destination" init --quiet
git -C "$destination" fetch --quiet --depth=1 https://github.com/eganeganegan/ProteinTTY.git "$revision"
git -C "$destination" checkout --quiet --detach FETCH_HEAD
cmake -S "$destination" -B "$destination/build" -DCMAKE_BUILD_TYPE=Release -DASCII_PROTEIN_BUILD_TESTS=OFF
cmake --build "$destination/build" --parallel 2 --target ascii-protein
if [[ -n "${GITHUB_PATH:-}" ]]; then
  printf '%s\n' "$destination/build" >> "$GITHUB_PATH"
else
  printf '%s\n' "$destination/build/ascii-protein"
fi
