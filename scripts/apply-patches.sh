#!/usr/bin/env bash
# Apply all Motorola Razr Fold (blanc) Robot Shell patches onto a synced
# LineageOS 23.2 + Waydroid dev/lineage-23.2 tree (after Waydroid autopatch base-patches-36).
set -euo pipefail

TOP_DIR="${1:?Usage: $0 <lineage-23.2-tree>}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PATCH_ROOT="${SCRIPT_DIR}/../patches"

REPOS=(
  external/mesa3d
  external/v4l2_codec2
  vendor/lineage
  vendor/extra
  device/waydroid/waydroid
  hardware/waydroid
  hardware/interfaces
  frameworks/base
  frameworks/native
  packages/apps/Launcher3
  packages/inputmethods/LatinIME
  packages/modules/Wifi
  packages/modules/Connectivity
)

for repo in "${REPOS[@]}"; do
  pdir="${PATCH_ROOT}/${repo}"
  [ -d "${pdir}" ] || continue
  echo "=== Applying patches to ${repo} ==="
  for patch in "${pdir}"/*.patch; do
    [ -f "${patch}" ] || continue
    git -C "${TOP_DIR}/${repo}" am --3way "${patch}"
  done
done

echo "All Motorola Razr Fold (blanc) LineageOS 23.2 patches applied cleanly."
