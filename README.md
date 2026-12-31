# LineageOS 23.2 (Android 16 QPR2) Patches for Motorola Razr Fold (`moto-blanc` / Robot Shell)

Reproducible `git format-patch` series, `local_manifests`, NikGapps Stock / MindTheGapps integration scripts, and `user` build instructions for building **Robot Shell** LineageOS 23.2 Waydroid images (`system.img` + `vendor.img`) for **Motorola Razr Fold (`blanc` / SM8845 / Adreno 829)**.

## Standalone Android App Repositories

The 4 brand-new Robot Shell system apps live in dedicated repositories (automatically pulled by `local_manifests/03-moto-blanc-apps.xml`):

- [`moto-blanc-dev/android_packages_apps_LinuxHost`](https://github.com/moto-blanc-dev/android_packages_apps_LinuxHost) — Native Linux Wayland/XWayland window host inside Android WMS & SurfaceFlinger
- [`moto-blanc-dev/android_packages_apps_LinuxServices`](https://github.com/moto-blanc-dev/android_packages_apps_LinuxServices) — Host Linux `systemd` service manager UI
- [`moto-blanc-dev/android_packages_apps_ArchPackages`](https://github.com/moto-blanc-dev/android_packages_apps_ArchPackages) — Host Arch Linux Pacman/AUR package manager UI
- [`moto-blanc-dev/android_packages_apps_LinuxPolkitAgent`](https://github.com/moto-blanc-dev/android_packages_apps_LinuxPolkitAgent) — Polkit authentication agent bridging host privilege prompts to Android UI & biometrics

## Patched Repositories (`patches/`)

| Repository | Purpose |
| --- | --- |
| `device/waydroid/waydroid` | Razr Fold (`blanc_g`) certified identity, foldable profile, dual-display HWC2.4, AIDL Radio/BT/USB/Camera/Fingerprint/NFC/Iris Codec2, Linux system apps |
| `hardware/waydroid` | `hwcomposer.blanc` (dual internal displays, TE VSYNC, DRM syncobj), Audio/Camera/Radio/BT/USB/Sensors/SideFPS AIDL HALs |
| `hardware/interfaces` | Battery Health HAL bridge (`hal.sock`), production `libminradio` sanitizer cleanup |
| `external/mesa3d` | Mainline MSM Adreno 829 chip IDs & VPC cache sizes |
| `external/v4l2_codec2` | Qualcomm Iris VPU40 stateful V4L2 M2M HW decode/encode & AV1 decode |
| `frameworks/base` | Foldable cutouts, OLED DPMS, PAM/Gatekeeper lockscreen, Desktop Windowing, `RobotBridgeSyncService`, LinuxHost TaskDescription headers |
| `frameworks/native` | Dual Wayland touch FIFOs with per-display port association, clamped axis bounds, and removal of simulated Waydroid hardware keyboard |
| `packages/apps/Launcher3` | LinuxHost TaskDescription labels/icons & foldable taskbar layout |
| `packages/inputmethods/LatinIME` | Fcitx5/LibIME Chinese Pinyin input integration |
| `packages/modules/Wifi` | `BlancWifiBridge` (NetworkManager Wi-Fi + SoftAP hotspot bridge) |
| `packages/modules/Connectivity` | `BlancNetworkBridge` (Wi-Fi/Cellular NetworkCapabilities mirror, `rmnet*` handling) |
| `vendor/lineage` | Remove LineageOS OTA `Updater` (updates managed by host Arch Linux) |
| `vendor/extra` | Enable `vendor.hwcomposer-2-4` |

## Reproducible Build Instructions (从零复现编译)

### 1. Sync LineageOS 23.2 + Waydroid + Standalone Apps

```bash
mkdir -p lineage-23.2 && cd lineage-23.2
repo init -u https://github.com/LineageOS/android.git -b lineage-23.2 --git-lfs
mkdir -p .repo/local_manifests
cp /path/to/lineage-23.2-moto-blanc-patches/local_manifests/*.xml .repo/local_manifests/
repo sync -c -j$(nproc) --force-sync --no-clone-bundle --no-tags
```

### 2. Apply Waydroid Base Patches & Moto Blanc Patches

```bash
# Apply Waydroid's upstream LineageOS 23.2 base patches first
./vendor/extra/waydroid-patches/apply-patches.sh

# Apply all Motorola Razr Fold (blanc) patches
/path/to/lineage-23.2-moto-blanc-patches/scripts/apply-patches.sh "$(pwd)"
```

### 3. Configure Release Signing Keys (`user` build)

Generate or place release signing keys under `vendor/lineage-priv/keys/` (with `keys.mk` setting `PRODUCT_DEFAULT_DEV_CERTIFICATE := vendor/lineage-priv/keys/releasekey`) following the [LineageOS Signing Builds guide](https://wiki.lineageos.org/signing_builds).

### 4. Configure `ccache`

```bash
export USE_CCACHE=1
export CCACHE_EXEC=$(command -v ccache)
export CCACHE_DIR=/path/to/ccache
ccache -M 100G
```

### 5. Build Vanilla (`user`) Variant

```bash
/path/to/lineage-23.2-moto-blanc-patches/scripts/build-lineage.sh \
  --tree "$(pwd)" \
  --variant vanilla \
  --out-dir ./release-images
```

### 6. Build GApps (`user` + NikGapps Stock 16) Variant

Download `NikGapps-stock-arm64-16-*.zip` (Android 16 QPR2 Stock) and run:

```bash
/path/to/lineage-23.2-moto-blanc-patches/scripts/build-lineage.sh \
  --tree "$(pwd)" \
  --variant gapps \
  --gapps-zip /path/to/NikGapps-stock-arm64-16-20260222-signed.zip \
  --out-dir ./release-images
```

`build-lineage.sh` automatically detects NikGapps archives and invokes `unpack-nikgapps.py`, replacing the corresponding LineageOS/AOSP stock apps via Soong `overrides` while keeping Robot Shell Linux apps intact. MindTheGapps ZIPs remain supported via `unpack-mindthegapps.py`.

Both commands output device-named compressed Waydroid archives (`lineage-23.2-moto-blanc-vanilla-<date>.tar.zst` and `lineage-23.2-moto-blanc-gapps-<date>.tar.zst`) with `.sha256` checksums containing `system.img`, `vendor.img`, and `robot-lineage-version.txt`.
