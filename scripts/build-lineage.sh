#!/usr/bin/env bash
# Reproducible user-build script for LineageOS 23.2 Robot Shell images (Vanilla & GApps)
# for Motorola Razr Fold (moto-blanc) with ccache.
set -euo pipefail

TOP_DIR="${LINEAGE_DIR:-/mnt/lineage-23.2}"
VARIANT="vanilla"
GAPPS_ZIP=""
OUT_DIR="${OUT_ARCHIVE_DIR:-$(pwd)/out}"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --tree) TOP_DIR="$2"; shift 2 ;;
    --variant) VARIANT="$2"; shift 2 ;;
    --gapps-zip) GAPPS_ZIP="$2"; shift 2 ;;
    --out-dir) OUT_DIR="$2"; shift 2 ;;
    -h|--help)
      echo "Usage: $0 --tree <dir> --variant <vanilla|gapps> [--gapps-zip <MindTheGapps.zip>] [--out-dir <dir>]"
      exit 0
      ;;
    *) echo "Unknown arg: $1" >&2; exit 1 ;;
  esac
done

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [[ "${VARIANT}" == "gapps" ]]; then
  if [[ -n "${GAPPS_ZIP}" ]]; then
    python3 "${SCRIPT_DIR}/unpack-mindthegapps.py" "${GAPPS_ZIP}" "${TOP_DIR}/vendor/gapps/arm64"
  elif [[ ! -f "${TOP_DIR}/vendor/gapps/arm64/arm64-vendor.mk" ]]; then
    echo "ERROR: --variant gapps requires --gapps-zip <MindTheGapps-16.0.0-arm64-*.zip>" >&2
    exit 1
  fi
  export ANDROID_USE_GAPPS=true
elif [[ "${VARIANT}" == "vanilla" ]]; then
  export ANDROID_USE_GAPPS=false
else
  echo "ERROR: --variant must be 'vanilla' or 'gapps'" >&2
  exit 1
fi

cd "${TOP_DIR}"
export USE_CCACHE=1
export CCACHE_EXEC="${CCACHE_EXEC:-$(command -v ccache)}"
export CCACHE_DIR="${CCACHE_DIR:-${HOME}/.cache/ccache}"

set +u
source build/envsetup.sh
if ! lunch lineage_waydroid_arm64_only-bp4a-user; then
  lunch lineage_waydroid_arm64_only-user
fi
set -u

mka systemimage vendorimage

DATE_TAG="$(date +%Y%m%d)"
IMG_DIR="${TOP_DIR}/out/target/product/waydroid_arm64_only"
mkdir -p "${OUT_DIR}"
ARCHIVE="${OUT_DIR}/lineage-23.2-moto-blanc-${VARIANT}-${DATE_TAG}.tar.zst"
STAGE="$(mktemp -d)"
trap 'rm -rf "${STAGE}"' EXIT
ln -s "${IMG_DIR}/system.img" "${STAGE}/system.img"
ln -s "${IMG_DIR}/vendor.img" "${STAGE}/vendor.img"
cat > "${STAGE}/robot-lineage-version.txt" <<VER
variant=${VARIANT}
device=moto-blanc
version=23.2-${DATE_TAG}
build_type=user
$(cd "${IMG_DIR}" && sha256sum system.img vendor.img | awk '{print $2 "=" $1}')
VER
tar -C "${STAGE}" -chf - system.img vendor.img robot-lineage-version.txt \
  | zstd -T0 -9 -o "${ARCHIVE}"
(cd "${OUT_DIR}" && sha256sum "$(basename "${ARCHIVE}")" > "$(basename "${ARCHIVE}").sha256")
echo "Built: ${ARCHIVE}"
